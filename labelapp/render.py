"""Render cable labels as 1-bit-ready images sized for the PT-E550W print head.

The printer has a 128-pin head across the tape (180 dots per inch) and prints 180 dots per inch
along the tape, or 360 in high-resolution mode. How many pins land on the tape depends on the tape
width, so every label image is exactly ``print_pins`` tall (from the PT-E550W pin table in the
``ptouch`` library) and as long as the text needs, at 180 or 360 dots per inch along the tape
(recorded in ``img.info["dpi_along"]``).
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from PIL import Image, ImageDraw
import ptouch
from ptouch.printers import PTE550W

from .text import font_info, get_font, to_image

DPI = 180
FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"


def mm_to_px(mm: float, dpi: int = DPI) -> int:
    return round(mm * dpi / 25.4)


def along_dpi(s: "Settings") -> int:
    """Dots per inch along the tape: 360 in high-resolution mode, else 180."""
    return 2 * DPI if s.high_res else DPI


def label_mm(img: Image.Image, margin_mm: float = 0) -> float:
    """Physical length of a rendered label, plus the feed margin at each end."""
    return img.width / img.info.get("dpi_along", DPI) * 25.4 + 2 * margin_mm


# key -> (display name, ptouch tape class, physical width in mm for the preview)
TAPES = {
    "tze24": ("TZe 24 mm", ptouch.Tape24mm, 24),
    "tze18": ("TZe 18 mm", ptouch.Tape18mm, 18),
    "tze12": ("TZe 12 mm", ptouch.Tape12mm, 12),
    "tze9": ("TZe 9 mm", ptouch.Tape9mm, 9),
    "tze6": ("TZe 6 mm", ptouch.Tape6mm, 6),
    "tze3.5": ("TZe 3.5 mm", ptouch.Tape3_5mm, 3.5),
    "hse23.6": ("HSe heat-shrink 23.6 mm (2:1)", ptouch.HeatShrinkTube23_6mm, 23.6),
    "hse17.7": ("HSe heat-shrink 17.7 mm (2:1)", ptouch.HeatShrinkTube17_7mm, 17.7),
    "hse11.7": ("HSe heat-shrink 11.7 mm (2:1)", ptouch.HeatShrinkTube11_7mm, 11.7),
    "hse8.8": ("HSe heat-shrink 8.8 mm (2:1)", ptouch.HeatShrinkTube8_8mm, 8.8),
    "hse5.8": ("HSe heat-shrink 5.8 mm (2:1)", ptouch.HeatShrinkTube5_8mm, 5.8),
    "hse3-21": ("HSe heat-shrink 21.0 mm (3:1)", ptouch.HeatShrinkTube3_1_21_0mm, 21.0),
    "hse3-11.2": ("HSe heat-shrink 11.2 mm (3:1)", ptouch.HeatShrinkTube3_1_11_2mm, 11.2),
    "hse3-9": ("HSe heat-shrink 9.0 mm (3:1)", ptouch.HeatShrinkTube3_1_9_0mm, 9.0),
    "hse3-5.2": ("HSe heat-shrink 5.2 mm (3:1)", ptouch.HeatShrinkTube3_1_5_2mm, 5.2),
}


# The PT-E550W's built-in labeling application types (name, implemented yet?).
# General: the text as-is (still broken after a dash); repeats go along the label with spaces.
# Cable Wrap: broken after the dash, the whole block stacked `repeat` times, then a blank line.
# Rotation is a separate setting (the Default cable-wrap preset turns text 90 degrees CCW).
LABEL_TYPES = {
    "general": ("General", True),
    "faceplate": ("Faceplate", False),
    "cable_wrap": ("Cable Wrap", True),
    "cable_flag": ("Cable Flag", False),
    "patch_panel": ("Patch Panel", False),
    "punch_block": ("Punch Block", False),
    "heat_shrink": ("Heat Shrink Tube", False),
}

SIZE_MODES = {
    "fixed": "Fixed size",
    "fit_each": "Largest that fits (each label)",
    "fit_all": "Same size for all: largest that fits every label",
}

OVERFLOW = {
    "shrink": "Shrink it until it fits",
    "wrap": 'Wrap long lines with "-" (rotated labels)',
    "warn": "Leave it and warn me",
}

ROTATIONS = {"none": "None", "ccw": "90° counter-clockwise", "cw": "90° clockwise"}

PRINT_TEXT = {
    "label": "Full cable name",
    "from": "From end only",
    "to": "To end only",
    "matched": "The end this preset matched",
}

# Settings that describe the whole print job (or only the on-screen preview), so presets can't change them.
JOB_LEVEL = {"margin_mm", "cut", "high_res", "tape_color", "ink_color"}

# How the tape is cut. Every job ends with a full cut.
CUTS = {
    "half": "Half-cut between labels",                      # one strip for the whole job
    "cable": "Half-cut between a cable's labels, cut after each cable",  # one strip per cable
    "full": "Cut each label",
}


def print_pins(tape_key: str) -> int:
    return PTE550W.PIN_CONFIGS[TAPES[tape_key][1]].print_pins


FONT_TYPES = (".ttf", ".otf", ".pfb", ".pfa")  # TrueType, OpenType, Type 1 (e.g. URW Letter Gothic)


def list_fonts() -> list[str]:
    return sorted(p.name for p in FONT_DIR.glob("*") if p.suffix.lower() in FONT_TYPES)


_FONT_MENU: dict[str, dict] = {}


def font_menu() -> list[dict]:
    """Every font with a readable name, grouped: monospaced first, then by family and weight."""
    out = []
    for f in list_fonts():
        if f not in _FONT_MENU:
            _FONT_MENU[f] = {"file": f, **font_info(str(FONT_DIR / f))}
        out.append(_FONT_MENU[f])
    return sorted(out, key=lambda m: (not m["mono"], m["family"], m["weight"]))


@dataclass
class Settings:
    label_type: str = "cable_wrap"  # see LABEL_TYPES
    rotate: str = "ccw"           # none | ccw | cw (turn the text 90 degrees)
    tape: str = "tze18"           # the only tape this printer is used with
    print_text: str = "label"     # label | from | to | matched (the end that matched the preset)
    font: str = "LiberationSansNarrow-Bold.ttf"  # narrow, so rotated 6 pt lines fit across 18 mm
    size_mode: str = "fixed"      # fixed | fit_each | fit_all (see SIZE_MODES)
    font_size_pt: float = 6       # used when size_mode is fixed (0 also means fit_each)
    overflow: str = "shrink"      # what to do when text would be cut off: shrink | wrap | warn
    width_pct: float = 100        # character width, like the printer's Width setting (67 = x2/3 narrow)
    info_line: bool = False       # add "HDMI · 10ft UTP" under the name
    info_scale: float = 0.6       # info line size relative to the main text
    letter_spacing_pt: float = 0
    line_spacing: float = 1.0     # multiplier on the font's line height
    padding_mm: float = 2.0       # blank tape before/after the text, inside the label
    min_length_mm: float = 0      # fixed label length (0 = fit the text)
    align: str = "center"         # left | center | right (lines within the text, and the text on a fixed-length label)
    repeat: int = 3               # General: times along the label; Cable Wrap: times stacked
    repeat_gap_spaces: int = 5    # spaces between repeats
    border: bool = False
    invert: bool = False          # white text on a black block
    copies: int = 2               # copies of each label (single/stacked: one per cable end)
    margin_mm: float = 2.0        # printer feed margin before/after each label (2-127)
    cut: str = "half"             # see CUTS
    high_res: bool = True         # 360 dpi along the tape: much crisper small text, prints slower
    # preview only
    tape_color: str = "#ffffff"
    ink_color: str = "#000000"

    @classmethod
    def from_dict(cls, d: dict | None) -> "Settings":
        d = dict(d or {})
        if "overflow" not in d and "shrink_to_fit" in d:  # setting from before overflow existed
            d["overflow"] = "shrink" if d["shrink_to_fit"] else "warn"
        names = {f.name: f for f in fields(cls)}
        kw = {}
        conv = {"float": float, "int": lambda v: int(round(float(v))), "str": str, "bool": bool}
        for k, v in d.items():
            if k in names and v is not None and v != "":
                kw[k] = conv[names[k].type](v)  # annotations are strings (from __future__ import annotations)
        s = cls(**kw)
        if s.tape not in TAPES:
            raise ValueError(f"Unknown tape '{s.tape}'")
        if s.label_type not in LABEL_TYPES:
            raise ValueError(f"Unknown label type '{s.label_type}'")
        if not LABEL_TYPES[s.label_type][1]:
            raise ValueError(f"{LABEL_TYPES[s.label_type][0]} labels aren't supported yet")
        if s.font not in list_fonts():
            raise ValueError(f"Font '{s.font}' not found in {FONT_DIR}")
        # Keep every number in a sensible range, whatever a request sends: the page's own inputs
        # stay inside these, and anything bigger would only build enormous images.
        s.font_size_pt = min(max(s.font_size_pt, 0.0), 200.0)
        s.letter_spacing_pt = min(max(s.letter_spacing_pt, -5.0), 20.0)
        s.line_spacing = min(max(s.line_spacing, 0.5), 4.0)
        s.info_scale = min(max(s.info_scale, 0.2), 2.0)
        s.padding_mm = min(max(s.padding_mm, 0.0), 100.0)
        s.min_length_mm = min(max(s.min_length_mm, 0.0), 1000.0)
        s.margin_mm = min(max(s.margin_mm, 2.0), 127.0)
        s.copies = max(1, min(s.copies, 20))
        s.repeat = max(1, min(s.repeat, 10))
        s.repeat_gap_spaces = max(0, min(s.repeat_gap_spaces, 40))
        if not 25 <= s.width_pct <= 300:
            raise ValueError("Character width must be between 25% and 300%")
        if s.size_mode not in SIZE_MODES:
            raise ValueError(f"Unknown size mode '{s.size_mode}'")
        if s.overflow not in OVERFLOW:
            raise ValueError(f"Unknown overflow choice '{s.overflow}'")
        if s.rotate not in ROTATIONS:
            raise ValueError(f"Unknown rotation '{s.rotate}'")
        if s.cut not in CUTS:
            raise ValueError(f"Unknown cut choice '{s.cut}'")
        if s.align not in ("left", "center", "right"):
            raise ValueError(f"Unknown alignment '{s.align}'")
        if s.print_text not in PRINT_TEXT:
            raise ValueError(f"Unknown text choice '{s.print_text}'")
        return s


@dataclass
class LabelSpec:
    """What one printed label says: big lines plus an optional small info line."""
    cable: str
    lines: list[str]
    info: str = ""
    end: str = ""     # "src" / "dst" for end-specific labels


def label_lines(label: str) -> list[str]:
    """Labels with a dash always print From / To stacked: break after the first dash, keeping it.

    "SW1.HDMIOUT2-MONITOR.HDMI" -> ["SW1.HDMIOUT2-", "MONITOR.HDMI"]; no dash -> one line.
    """
    head, dash, tail = label.partition("-")
    if dash and head.strip() and tail.strip():
        return [head.strip() + "-", tail.strip()]
    return [label.strip()]


def label_text(cable: dict, s: Settings, matched_end: str | None = None) -> str:
    """The words to print, per the print_text setting (falls back to the full name)."""
    choice = {
        "from": cable.get("src"),
        "to": cable.get("dst"),
        "matched": matched_end,
    }.get(s.print_text)
    return (choice or cable["label"]).strip()


def _repeat(lines: list[str], s: Settings) -> list[str]:
    """Cable Wrap: stack the whole block `repeat` times with a blank line between copies
    ("first-/second" x3 = first-, second, "", first-, second, "", first-, second).
    General: repeat each line along the label with `repeat_gap_spaces` spaces between."""
    if s.repeat <= 1:
        return lines
    if s.label_type == "cable_wrap":
        out = []
        for i in range(s.repeat):
            out += ([""] if i else []) + lines
        return out
    gap = " " * s.repeat_gap_spaces
    return [gap.join([ln] * s.repeat) if ln.strip() else ln for ln in lines]


def quick_spec(text: str, s: Settings) -> LabelSpec:
    """A hand-typed label: printed exactly as typed. Enter = new line, dashes don't split."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    if not any(ln.strip() for ln in lines):
        raise ValueError("Type something to print")
    if len(lines) > 12:
        raise ValueError("A label can have at most 12 lines")
    return LabelSpec("Quick label", _repeat(lines, s))


def specs_for(cable: dict, s: Settings, matched_end: str | None = None) -> list[LabelSpec]:
    info_bits = [cable.get("kind", ""), " ".join(x for x in (cable.get("length", ""), cable.get("media", "")) if x)]
    info = " · ".join(x for x in info_bits if x) if s.info_line else ""
    lines = _repeat(label_lines(label_text(cable, s, matched_end)), s)
    if s.label_type == "cable_wrap":
        lines = lines + [""]  # a blank line after the label
    spec = LabelSpec(cable["label"], lines, info)
    return [spec] * s.copies


def _line_dpis(s: Settings) -> tuple[int, int]:
    """(dpi along a line of text, dpi across lines). Rotated text runs across the tape."""
    along = along_dpi(s)
    return (DPI, along) if s.rotate in ("ccw", "cw") else (along, DPI)


def _font_dpis(s: Settings) -> tuple[int, int]:
    """DPIs to size the font at: the line direction is squeezed or stretched by width_pct."""
    dx, dy = _line_dpis(s)
    return max(1, round(dx * s.width_pct / 100)), dy


def _block_size(spec: LabelSpec, s: Settings, pt: float):
    """Return (rows, width, height) where rows = [(text, font, line_height, letter_spacing_px)]."""
    dx, dy = _line_dpis(s)
    path = str(FONT_DIR / s.font)
    sp = round(s.letter_spacing_pt * dx / 72)
    fx, fy = _font_dpis(s)
    rows = []
    for t in spec.lines:
        f = get_font(path, pt, fx, fy)
        asc, desc = f.getmetrics()
        rows.append((t, f, round((asc + desc) * s.line_spacing), sp))
    if spec.info:
        f = get_font(path, max(1.0, pt * s.info_scale), fx, fy)
        asc, desc = f.getmetrics()
        rows.append((spec.info, f, round((asc + desc) * s.line_spacing), 0))
    width = max(f.getlength(t, spx) for t, f, _, spx in rows) or 1
    # the last row doesn't need the extra line spacing below it
    height = sum(h for _, _, h, _ in rows[:-1]) + sum(rows[-1][1].getmetrics())
    return rows, width, height


MIN_SHRINK_PT = 3.0  # shrinking never goes below this; smaller is unreadable at 180 dpi


def _geometry(s: Settings) -> tuple[int, int, bool]:
    """(label height in dots, dots available for text across the tape, rotated?)"""
    height = print_pins(s.tape)
    vpad = 2 if s.border or s.invert else 0
    return height, height - 2 * vpad - (4 if s.border else 0), s.rotate in ("ccw", "cw")


def _across(spec: LabelSpec, s: Settings, pt: float, rotated: bool):
    """Draw the text at a size; return (block, how far its ink reaches across the tape).
    Rotated text: each line's length runs across the tape; otherwise the stack of lines does."""
    rows, bw, _ = _block_size(spec, s, pt)
    blk, _ = _text_block(rows, bw, s)
    b = blk.getbbox() or (0, 0, 1, 1)
    return blk, (b[2] - b[0]) if rotated else (b[3] - b[1])


def max_fit_pt(spec: LabelSpec, s: Settings, below: float | None = None) -> float:
    """Largest size (1/4 pt steps) at which this label's ink fits across the tape with no
    shrinking or wrapping. `below` caps the search (used when looking for one size for many
    labels: a label that already fits the current smallest size costs just one render)."""
    _, avail, rotated = _geometry(s)
    if below is not None:
        if _across(spec, s, below, rotated)[1] <= avail:
            return below
        lo, hi = 4, int(below * 4) - 1
    else:
        lo, hi = 4, 4 * (avail * 72 * 2 // DPI)  # generous upper bound
    best = 1.0
    while lo <= hi:
        mid = (lo + hi) // 2
        if _across(spec, s, mid / 4, rotated)[1] <= avail:
            best, lo = mid / 4, mid + 1
        else:
            hi = mid - 1
    return best


def _wrap_lines(lines: list[str], font, spx: int, max_w: int) -> list[str]:
    """Break any line longer than max_w: end the piece with "-" and continue on the next line
    (the same "ends with a dash, then a new line" shape as the dash rule)."""
    out = []
    for line in lines:
        rest = line
        while rest and font.getlength(rest, spx) > max_w:
            cut = 0
            for i in range(1, len(rest)):
                piece = rest[:i]
                piece = piece if piece.endswith("-") else piece + "-"
                if font.getlength(piece, spx) <= max_w:
                    cut = i
                else:
                    break
            if cut == 0:  # not even one character fits; leave it to shrinking
                break
            piece = rest[:cut]
            out.append(piece if piece.endswith("-") else piece + "-")
            rest = rest[cut:].lstrip()
        out.append(rest)
    return out


def _text_block(rows, bw: int, s: Settings) -> tuple[Image.Image, int]:
    """Draw the lines (255 = ink) and crop to the text plus any blank lines before/after it.

    Returns (block, leading) where leading = blank rows above the first ink row. Centring on drawn
    ink rather than the font's line box keeps capitals centred and stops big text clipping early.
    """
    import numpy as np

    total = sum(lh for _, _, lh, _ in rows)
    margin = max(f.size for _, f, _, _ in rows)  # room for glyph overhang
    top0 = total + margin
    canvas = np.zeros((2 * top0 + total, bw + 2 * margin), bool)
    yy = top0
    for text, f, lh, spx in rows:
        if text.strip():
            tw = f.getlength(text, spx)
            dx = {"left": 0, "right": bw - tw}.get(s.align, (bw - tw) // 2)
            f.draw(canvas, margin + dx, yy, text, spx)
        yy += lh
    layer = to_image(canvas)
    box = layer.getbbox() or (0, top0, layer.width, top0 + 1)

    def blank_run(seq):
        n = 0
        for text, _, lh, _ in seq:
            if text.strip():
                break
            n += lh
        return n
    has_text = any(t.strip() for t, *_ in rows)
    leading = blank_run(rows) if has_text else 0
    trailing = blank_run(reversed(rows))
    left, right = min(box[0], margin), max(box[2], margin + bw)  # widen for overhanging glyphs
    return layer.crop((left, box[1] - leading, right, box[3] + trailing)), leading


def render_label(spec: LabelSpec, s: Settings, pt_override: float | None = None) -> Image.Image:
    """Render one label as an 'L' image exactly print_pins tall (black text on white).

    x runs along the tape (at along_dpi), y across it (180 dpi). With rotate = ccw/cw the text
    block is turned 90 degrees, so each line runs across the tape and the lines stack along it.
    pt_override: the size to use, already chosen for a group of labels (size_mode fit_all).
    """
    height, avail, rotated = _geometry(s)
    name = TAPES[s.tape][0]
    along = along_dpi(s)

    mode = "fit_each" if (s.size_mode == "fixed" and s.font_size_pt <= 0) else s.size_mode
    if pt_override is not None:
        pt = pt_override
    elif mode == "fixed":
        pt = s.font_size_pt
    else:  # fit_each, or fit_all with nothing else to compare against (e.g. a quick label)
        pt = max_fit_pt(spec, s)
    block, across = _across(spec, s, pt, rotated)
    notes = [f"Largest size that fits: {pt:g} pt."] if pt_override is None and mode != "fixed" else []

    if across > avail and s.overflow == "wrap":
        if rotated:
            dx, dy = _line_dpis(s)
            font = get_font(str(FONT_DIR / s.font), pt, *_font_dpis(s))
            spx = round(s.letter_spacing_pt * dx / 72)
            for margin in range(0, 6):  # glyph overhang can poke past the advance width; tighten a dot at a time
                wrapped = replace(spec, lines=_wrap_lines(spec.lines, font, spx, avail - margin))
                blk, acr = _across(wrapped, s, pt, rotated)
                if acr <= avail:
                    notes.append(f'Wrapped long lines with "-" to fit {name}.')
                    spec, block, across = wrapped, blk, acr
                    break
        else:
            notes.append("Wrapping only helps rotated labels (here the text is too tall, not too long), so it was shrunk instead.")

    if across > avail and s.overflow in ("shrink", "wrap"):
        if pt > MIN_SHRINK_PT:
            fit = max(max_fit_pt(spec, s, below=pt), MIN_SHRINK_PT)
            block, across = _across(spec, s, fit, rotated)
            if across <= avail:
                notes.append(f"Shrunk from {pt:g} pt to {fit:g} pt to fit {name}.")
            else:
                notes.append(f"Shrunk from {pt:g} pt to the {MIN_SHRINK_PT:g} pt minimum, and it still doesn't fit.")
            pt = fit

    warnings = []
    if rotated:
        block = block.rotate(90 if s.rotate == "ccw" else 270, expand=True)  # PIL turns counter-clockwise
        box = block.getbbox() or (0, 0, block.width, 1)
        ink = block.crop((0, box[1], block.width, box[3]))  # keep blank lines along the tape
        if ink.height > avail:
            warnings.append(
                f"The longest line is {ink.height / DPI * 25.4:.1f} mm long but {name} only prints "
                f"{avail / DPI * 25.4:.1f} mm across, so it will be cut off. Use a smaller size.")
        y_block = (height - ink.height) // 2
    else:
        box = block.getbbox() or (0, 0, block.width, 1)
        ink = block
        ink_h = box[3] - box[1]
        if ink_h > avail:
            warnings.append(
                f"Text is {ink_h / DPI * 25.4:.1f} mm tall but {name} only prints "
                f"{avail / DPI * 25.4:.1f} mm, so the top and bottom will be cut off. "
                f"Use a smaller size or wider tape.")
        # centre text + surrounding blank lines, but never push ink off the tape if it can fit
        y_block = (height - block.height) // 2
        y_ink = min(max(y_block + box[1], 0), max(height - ink_h, 0))
        y_block = y_ink - box[1]

    pad = mm_to_px(s.padding_mm, along)
    width = max(ink.width + 2 * pad, mm_to_px(s.min_length_mm, along), 8)
    x = {"left": pad, "right": width - pad - ink.width}.get(s.align, (width - ink.width) // 2)

    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    fg = 0
    if s.invert:
        draw.rectangle([0, 0, width - 1, height - 1], fill=0)
        fg = 255
    if s.border:
        draw.rectangle([1, 1, width - 2, height - 2], outline=fg, width=2)
    img.paste(Image.new("L", ink.size, fg), (x, y_block), ink)
    img.info["warnings"] = warnings
    img.info["notes"] = notes
    img.info["pt"] = pt
    img.info["dpi_along"] = along
    return img


def preview_png(img: Image.Image, s: Settings, scale: int = 2) -> bytes:
    """Show the label on the full tape width, with the feed margins, in the preview colours.

    High-resolution labels have twice as many dots along the tape, so they're shown 1:1 along
    and 2x across, keeping the true shape and every dot that will be printed.
    """
    name, tape_cls, tape_mm = TAPES[s.tape]
    along = img.info.get("dpi_along", DPI)
    k = along // DPI
    tape_h = max(mm_to_px(tape_mm), img.height + 4)
    margin = mm_to_px(s.margin_mm, along)
    W, H = img.width + 2 * margin, tape_h
    out = Image.new("RGB", (W, H), s.tape_color)
    ink = Image.new("RGB", img.size, s.ink_color)
    paper = Image.new("RGB", img.size, s.tape_color)
    mask = img.point(lambda v: 255 if v < 128 else 0)  # where the head fires
    paper.paste(ink, (0, 0), mask)
    out.paste(paper, (margin, (H - img.height) // 2))
    draw = ImageDraw.Draw(out)
    for x in (0, W - 1):  # cut lines
        for yy in range(0, H, 6):
            draw.line([(x, yy), (x, yy + 2)], fill="#888888")
    out = out.resize((max(1, W * scale // k), H * scale), Image.NEAREST)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()
