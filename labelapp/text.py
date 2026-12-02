"""Hinted 1-bit text rendering with separate horizontal and vertical resolution.

The PT-E550W prints 180 dots per inch across the tape, and 180 or 360 (high-resolution mode)
along it. Pillow can only draw fonts at one resolution for both axes, so small text drawn for
180 x 360 had to be stretched afterwards, which smears or breaks strokes. FreeType can hint each
glyph straight onto a 180 x 360 grid, which keeps 6 pt text crisp.

Thread safety: FreeType objects must never be used from two threads at once, and the web server
renders previews on several threads. So:
  * every FreeType call happens while holding one global lock;
  * each font file is opened once and kept for the life of the process (never freed, so a face
    can't be destroyed while another request is still using it);
  * glyph bitmaps are copied into plain numpy arrays and cached per (font, size, resolution), so
    drawing text needs no FreeType calls at all.

FTFont mimics the bits of Pillow's FreeTypeFont that the renderer uses (getmetrics, getlength,
size) plus a draw method, so the layout code doesn't care which engine it's using.
"""

from __future__ import annotations

import os
import re
import threading

import freetype
import numpy as np
from PIL import Image

# Normally use the font's own hinting (sharpest, and narrow enough for rotated 6 pt on 18 mm).
# Some FreeType builds run a font's hinting instructions differently: on one Mac, Liberation Sans
# Narrow Bold at 6 pt came out with *blank* V and T glyphs. So any letter that should have ink
# but renders empty is redrawn with FreeType's auto-hinter, and failing that, unhinted.
LOAD = freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_MONO
FALLBACKS = (LOAD | freetype.FT_LOAD_FORCE_AUTOHINT, LOAD | freetype.FT_LOAD_NO_HINTING)

_LOCK = threading.RLock()          # guards every FreeType call
_FACES: dict[str, freetype.Face] = {}   # one face per font file, kept forever
_FONTS: dict[tuple, "FTFont"] = {}      # (path, pt, dpi_x, dpi_y) -> FTFont (pure Python data)
_MAX_FONTS = 512


def _face(path: str) -> freetype.Face:
    """Caller must hold _LOCK."""
    face = _FACES.get(path)
    if face is None:
        face = _FACES[path] = freetype.Face(path)
        _attach_metrics(face, path)
    return face


def _attach_metrics(face: freetype.Face, path: str) -> None:
    """Type 1 fonts keep their kerning in a separate .afm file next to the .pfb."""
    if path.lower().endswith((".pfb", ".pfa")):
        afm = path[:-4] + ".afm"
        if os.path.exists(afm):
            try:
                face.attach_file(afm)
            except freetype.FT_Exception:
                pass


def _bits(bm) -> np.ndarray | None:
    """A mono FreeType bitmap as a private boolean array, or None if it has no ink."""
    if not (bm.rows and bm.width):
        return None
    try:
        raw = bytes(bm.buffer)
    except ValueError:  # size set but no pixel data (glyph wasn't rendered)
        return None
    bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(bm.rows, bm.pitch), axis=1)[:, :bm.width]
    return bits.astype(bool) if bits.any() else None


class FTFont:
    """Metrics and glyph bitmaps for one font at one size and resolution.

    Glyphs are loaded lazily, under the global lock, and stored as numpy arrays; everything
    else (measuring, drawing) is plain Python and safe to run on any thread.
    """

    def __init__(self, path: str, pt: float, dpi_x: int, dpi_y: int):
        self.path, self.pt, self.dpi_x, self.dpi_y = path, pt, dpi_x, dpi_y
        self.size = max(1, round(pt * dpi_y / 72))  # em height in y pixels, like Pillow's .size
        self._glyphs: dict[str, tuple] = {}
        self._kerning: dict[tuple[str, str], int] = {}
        self.fallbacks: set[str] = set()  # letters that needed the auto-hinter (see FALLBACKS)
        with _LOCK:
            face = self._sized_face()
            m = face.size
            self.ascent = (m.ascender + 63) >> 6
            self.descent = (-m.descender + 63) >> 6
            self._has_kerning = bool(face.has_kerning)

    def _sized_face(self) -> freetype.Face:
        """Caller must hold _LOCK. Faces are shared between sizes, so set ours every time."""
        face = _face(self.path)
        face.set_char_size(int(round(self.pt * 64)), int(round(self.pt * 64)), self.dpi_x, self.dpi_y)
        return face

    def getmetrics(self) -> tuple[int, int]:
        return self.ascent, self.descent

    def _load(self, text: str) -> None:
        """Make sure every glyph (and kerning pair) in text is cached."""
        need = [ch for ch in dict.fromkeys(text) if ch not in self._glyphs]
        pairs = [(a, b) for a, b in zip(text, text[1:]) if (a, b) not in self._kerning] if self._has_kerning else []
        if not need and not pairs:
            return
        with _LOCK:
            face = self._sized_face()
            for ch in need:
                face.load_char(ch, LOAD)
                slot = face.glyph
                bits = _bits(slot.bitmap)
                if bits is None and ch.strip():
                    for flags in FALLBACKS:  # a visible character must never print blank
                        face.load_char(ch, flags)
                        slot = face.glyph
                        bits = _bits(slot.bitmap)
                        if bits is not None:
                            self.fallbacks.add(ch)
                            break
                self._glyphs[ch] = (bits, slot.bitmap_left, slot.bitmap_top, slot.advance.x)
            for a, b in pairs:
                k = face.get_kerning(face.get_char_index(a), face.get_char_index(b))
                self._kerning[(a, b)] = k.x

    def _advances(self, text: str, spacing_px: int) -> list[int]:
        """Pen x (in pixels) where each character starts, plus the end position."""
        self._load(text)
        xs, pen, prev = [], 0, None  # pen in 26.6 fixed point
        for ch in text:
            if prev is not None and self._has_kerning:
                pen += self._kerning.get((prev, ch), 0)
            xs.append((pen + 32) >> 6)
            pen += self._glyphs[ch][3] + spacing_px * 64
            prev = ch
        xs.append((pen - spacing_px * 64 + 32) >> 6 if text else 0)
        return xs

    def getlength(self, text: str, spacing_px: int = 0) -> int:
        return self._advances(text, spacing_px)[-1]

    def draw(self, canvas: np.ndarray, x: int, y_top: int, text: str, spacing_px: int = 0) -> None:
        """OR the text into a boolean canvas; y_top is the top of the line box (ascent above baseline)."""
        baseline = y_top + self.ascent
        for ch, cx in zip(text, self._advances(text, spacing_px)):
            bits, left, top, _ = self._glyphs[ch]
            if bits is None:
                continue
            y0, x0 = baseline - top, x + cx + left
            h, w = bits.shape
            ys, xs = max(y0, 0), max(x0, 0)
            ye, xe = min(y0 + h, canvas.shape[0]), min(x0 + w, canvas.shape[1])
            if ye > ys and xe > xs:
                canvas[ys:ye, xs:xe] |= bits[ys - y0:ye - y0, xs - x0:xe - x0]


def get_font(path: str, pt: float, dpi_x: int, dpi_y: int) -> FTFont:
    key = (path, float(pt), dpi_x, dpi_y)
    font = _FONTS.get(key)
    if font is None:
        font = FTFont(path, float(pt), dpi_x, dpi_y)
        with _LOCK:
            if len(_FONTS) >= _MAX_FONTS:  # these hold only Python data, so dropping them is safe
                _FONTS.clear()
            font = _FONTS.setdefault(key, font)
    return font


def to_image(canvas: np.ndarray) -> Image.Image:
    """Boolean canvas -> 'L' image with 255 where there is ink."""
    return Image.fromarray(canvas.astype(np.uint8) * 255)


_WEIGHTS = ["thin", "extralight", "light", "book", "regular", "medium", "semibold", "bold", "extrabold", "black"]


def font_info(path: str) -> dict:
    """Family, style, weight rank and whether the font is monospaced, for the font menu."""
    with _LOCK:
        face = freetype.Face(path)
        family = face.family_name.decode(errors="replace")
        style = face.style_name.decode(errors="replace")
        mono = bool(face.is_fixed_width)
        if not mono:  # some fonts (Type 1 especially) don't set the flag: compare advance widths
            widths = set()
            for ch in "iMW.l0":
                if face.get_char_index(ch):
                    face.load_char(ch, freetype.FT_LOAD_NO_SCALE)
                    widths.add(face.glyph.advance.x)
            mono = len(widths) == 1
    if " " not in family:  # "LetterGothic" -> "Letter Gothic"
        family = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", family)
    slant = ""
    for word in ("Italic", "Oblique"):  # "LetterGothic Italic" + "Bold" -> "Letter Gothic", "Bold Italic"
        for name in (family, style):
            if word in name.split():
                slant = word
        family = " ".join(w for w in family.split() if w != word)
        style = " ".join(w for w in style.split() if w != word)
    if style in ("Book", ""):
        style = "Regular"
    words = style.split()
    width = " ".join(w for w in words if w.lower().replace("-", "") not in _WEIGHTS)
    weight = next((w for w in words if w.lower().replace("-", "") in _WEIGHTS), "Regular")
    if width:  # "Condensed Bold" -> family "DejaVu Sans Condensed", style "Bold"
        family, style = f"{family} {width}", weight
    rank = _WEIGHTS.index(weight.lower().replace("-", "")) + (0.5 if slant else 0)
    style = style.replace("Semibold", "SemiBold")
    if slant:
        style = f"{style} {slant}" if style != "Regular" else slant
    return {"family": family, "style": style, "weight": rank, "mono": mono}
