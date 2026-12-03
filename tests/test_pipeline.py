"""End-to-end check without a printer: extract -> render -> encode -> decode the raster job
and compare it to the rendered images pixel for pixel.

Run:  python -m pytest tests -q      (or: python tests/test_pipeline.py path/to/schematic.pdf)
"""

import json
import struct
import sys
from pathlib import Path

import packbits
from PIL import Image
from ptouch.printers import PTE550W

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labelapp.printer import print_labels  # noqa: E402
from labelapp.render import TAPES, LabelSpec, Settings, render_label, specs_for  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def decode_job(job: bytes):
    """Parse a PT raster job into pages: [{'info': {...}, 'lines': [bytes, ...], 'end': int}]."""
    i, pages, cur = 0, [], None
    while i < len(job):
        b = job[i]
        if b == 0x00:
            i += 1
        elif job[i:i + 2] == b"\x1b\x40":
            i += 2
        elif job[i:i + 3] == b"\x1bia":
            i += 4
            cur = {"info": {}, "lines": []}
        elif job[i:i + 3] == b"\x1biz":
            n1, media, width, _, length = struct.unpack("<BBBBL", job[i + 3:i + 11])
            cur["info"].update(media=media, width=width, length=length)
            i += 13
        elif job[i:i + 3] in (b"\x1biM", b"\x1biA", b"\x1biK"):
            cur["info"][chr(job[i + 2])] = job[i + 3]
            i += 4
        elif job[i:i + 3] == b"\x1bid":
            cur["info"]["margin"] = job[i + 3] | job[i + 4] << 8
            i += 5
        elif b == 0x4D:  # M: compression
            cur["info"]["compression"] = job[i + 1]
            i += 2
        elif b == 0x47:  # G: raster line
            n = job[i + 1] | job[i + 2] << 8
            data = job[i + 3:i + 3 + n]
            cur["lines"].append(packbits.decode(data) if cur["info"].get("compression") == 2 else data)
            i += 3 + n
        elif b == 0x5A:  # Z: blank line
            cur["lines"].append(b"\x00" * PTE550W.BYTES_PER_LINE)
            i += 1
        elif b in (0x0C, 0x1A):  # print / print+feed
            cur["end"] = b
            pages.append(cur)
            i += 1
        else:
            raise ValueError(f"Unexpected byte 0x{b:02x} at {i}")
    return pages


def page_to_image(page) -> Image.Image:
    lines = page["lines"]
    img = Image.new("1", (len(lines), PTE550W.TOTAL_PINS), 1)
    px = img.load()
    for x, line in enumerate(lines):
        for byte_i, byte in enumerate(line):
            for bit in range(8):
                if byte & (1 << (7 - bit)):
                    px[x, byte_i * 8 + bit] = 0
    return img


def check(pdf_path: str, settings: dict) -> str:
    from labelapp.extract import extract_cables

    cables = extract_cables(Path(pdf_path).read_bytes())["cables"]
    s = Settings.from_dict(settings)
    specs = [sp for c in cables for sp in specs_for(c, s)]
    imgs = [render_label(sp, s) for sp in specs]
    pages = decode_job(print_labels(imgs, s, dry_run=True))
    assert len(pages) == len(imgs), (len(pages), len(imgs))

    cfg = PTE550W.PIN_CONFIGS[TAPES[s.tape][1]]
    for n, (img, page) in enumerate(zip(imgs, pages)):
        assert page["info"]["length"] == img.width == len(page["lines"]), "ESC i z length = raster lines sent"
        assert bool(page["info"]["K"] & 0x40) == (img.info["dpi_along"] == 360), "high-res flag matches the image"
        assert page["info"]["width"] == TAPES[s.tape][1].width_mm
        got = page_to_image(page).crop((0, cfg.left_pins, img.width, cfg.left_pins + cfg.print_pins))
        want = img.point(lambda v: 0 if v < 128 else 255).convert("1")
        black = lambda im: [v == 0 for v in im.convert("L").tobytes()]
        assert black(got) == black(want), f"label {n} pixels differ"
        assert any(black(want)), "label is blank"
        # nothing may print outside the tape's printable pins
        outside = page_to_image(page)
        for y in list(range(cfg.left_pins)) + list(range(cfg.left_pins + cfg.print_pins, 128)):
            assert all(outside.getpixel((x, y)) != 0 for x in range(img.width))
    last = pages[-1]["end"]
    assert last == 0x1A, "last label must be print+feed so the tape is cut"
    return f"{len(pages)} labels on {s.tape}: raster matches rendered pixels"


def _sample() -> Path:
    """A schematic to test with: $LABELAPP_SAMPLE_PDF, else the first PDF in test_schematic/."""
    import os
    if os.environ.get("LABELAPP_SAMPLE_PDF"):
        return Path(os.environ["LABELAPP_SAMPLE_PDF"])
    found = sorted((ROOT / "test_schematic").glob("*.pdf"))
    return found[0] if found else Path("/mnt/user-data/uploads/3ee4e092-ENGR336_Signal_Flow_Draft_Victor_Version.pdf")


SAMPLE = _sample()


def test_sample_drawing():
    if not SAMPLE.exists():
        import pytest
        pytest.skip("no sample drawing: put a schematic PDF in test_schematic/ or set LABELAPP_SAMPLE_PDF")
    for settings in ({"tape": "tze12"}, {"tape": "tze24", "info_line": True},
                     {"tape": "tze9", "cut": "full"}, {"tape": "tze18", "high_res": False},
                     {"tape": "hse11.7", "border": True}, {"tape": "tze18", "invert": True, "repeat": 3}):
        print(check(str(SAMPLE), settings))


if __name__ == "__main__":
    print(check(sys.argv[1] if len(sys.argv) > 1 else str(SAMPLE), {"tape": "tze12"}))


def test_presets_match_and_resolve():
    from labelapp import presets as P

    cfg = P.validate({"base": {}, "presets": [
        {"id": "user", "name": "User cables", "match": ["USER", "CAM/MIC"],
         "overrides": {"font_size_pt": 36, "label_type": "general", "margin_mm": 9}}]})
    assert cfg["presets"][0]["overrides"] == {"font_size_pt": 36, "label_type": "general"}, "job-level keys stripped"
    assert P.auto_preset({"src": "USER HDMI", "dst": "SW1.HDMIIN2"}, cfg) == "user"
    assert P.auto_preset({"src": "USERHDMI", "dst": "X"}, cfg) == "user"
    assert P.auto_preset({"src": "CAM/MIC.USB", "dst": "SW2.HOST1"}, cfg) == "user"
    assert P.auto_preset({"src": "CAM1.HDMIOUT", "dst": "CAMTX1.HDMIIN"}, cfg) == "default"
    pid, s = P.settings_for("user", cfg)
    assert (pid, s.font_size_pt, s.tape, s.margin_mm) == ("user", 36, "tze18", 2.0)


def test_big_text_is_centred_and_flagged():
    s = Settings.from_dict({"font_size_pt": 36, "tape": "tze12", "label_type": "general", "rotate": "none", "repeat": 1,
                            "font": "DejaVuSansCondensed-Bold.ttf", "shrink_to_fit": False})
    from labelapp.render import LabelSpec
    ok = render_label(LabelSpec("x", ["USER HDMI-SW1.HDMIIN2"]), s)
    clipped = render_label(LabelSpec("x", ["CAM/MIC.USB-SW2.HOST1"]), s)
    assert ok.info["warnings"] == [] and clipped.info["warnings"]
    # vertically centred on the ink: blank rows above and below differ by at most one dot
    rows = [any(ok.getpixel((x, y)) < 128 for x in range(ok.width)) for y in range(ok.height)]
    top, bottom = rows.index(True), rows[::-1].index(True)
    assert abs(top - bottom) <= 1, (top, bottom)


def test_dash_breaks_line_and_is_kept():
    from labelapp.render import label_lines
    assert label_lines("SW1.HDMIOUT2-MONITOR.HDMI") == ["SW1.HDMIOUT2-", "MONITOR.HDMI"]
    assert label_lines("USER HDMI-SW1.HDMIIN2") == ["USER HDMI-", "SW1.HDMIIN2"]
    assert label_lines("A-B-C") == ["A-", "B-C"]          # only the first dash breaks
    assert label_lines("CAMPUSNET") == ["CAMPUSNET"]
    assert label_lines("TRAILING-") == ["TRAILING-"]
    specs = specs_for({"label": "SW1.LAN-NET1.LAN"}, Settings.from_dict({"copies": 3, "label_type": "general", "repeat": 1}))
    assert len(specs) == 3 and specs[0].lines == ["SW1.LAN-", "NET1.LAN"]


def test_cable_wrap_and_user_cable_rules():
    """Default = cable wrap: 6 pt on 18 mm, broken after the dash, blank line after.
    User cables = the user end as drawn, printed twice with five spaces between, 36 pt, General."""
    from labelapp import presets as P
    import json
    cfg = P.validate(json.loads((Path(__file__).resolve().parent.parent / "presets.default.json").read_text()))

    wrap = {"label": "SW1.HDMIOUT2-MONITOR.HDMI", "src": "SW1.HDMIOUT2", "dst": "MONITOR.HDMI"}
    pid, s = P.settings_for(P.auto_preset(wrap, cfg), cfg)
    assert (pid, s.label_type, s.font_size_pt, s.tape, s.rotate, s.repeat) == ("default", "cable_wrap", 6, "tze18", "ccw", 3)
    sp = specs_for(wrap, s, P.matched_end(wrap, pid, cfg))
    assert sp[0].lines == ["SW1.HDMIOUT2-", "MONITOR.HDMI", ""] * 3
    img = render_label(sp[0], s)
    cols = [any(img.getpixel((x, y)) < 128 for y in range(img.height)) for x in range(img.width)]
    left, right = cols.index(True), cols[::-1].index(True)
    assert right > left, "rotated CCW, the blank line after the label leaves room at the right-hand end"
    assert img.info["warnings"] == []

    for cable, text in (({"label": "USER HDMI-SW1.HDMIIN2", "src": "USER HDMI", "dst": "SW1.HDMIIN2"}, "USER HDMI"),
                        ({"label": "CAM/MIC.USB-SW2.HOST1", "src": "CAM/MIC.USB", "dst": "SW2.HOST1"}, "CAM/MIC.USB"),
                        ({"label": "SW1.HDMIIN2-USER HDMI", "src": "SW1.HDMIIN2", "dst": "USER HDMI"}, "USER HDMI")):
        pid, s = P.settings_for(P.auto_preset(cable, cfg), cfg)
        assert (pid, s.label_type, s.font_size_pt, s.tape, s.rotate) == ("user", "general", 36, "tze18", "none")
        sp = specs_for(cable, s, P.matched_end(cable, pid, cfg))
        assert sp[0].lines == [f"{text}     {text}"], sp[0].lines
        assert render_label(sp[0], s).info["warnings"] == []


def test_quick_label_prints_as_typed():
    from labelapp.render import quick_spec
    s = Settings.from_dict({"font_size_pt": 14, "label_type": "general", "repeat": 1})
    assert quick_spec("RACK A-1\nPATCH-PANEL 2", s).lines == ["RACK A-1", "PATCH-PANEL 2"]   # no dash split
    assert quick_spec("A\r\nB\n", s).lines == ["A", "B", ""]                                 # blank lines kept
    assert quick_spec("HI", Settings.from_dict({"label_type": "general", "repeat": 2, "repeat_gap_spaces": 3})).lines == ["HI   HI"]
    assert quick_spec("A-\nB", Settings.from_dict({"label_type": "cable_wrap", "repeat": 2})).lines == ["A-", "B", "", "A-", "B"]
    import pytest
    with pytest.raises(ValueError):
        quick_spec(" \n ", s)

    def ink_rows(text, **kw):
        st = Settings.from_dict({"font_size_pt": 14, "rotate": "none", "repeat": 1, "label_type": "general", **kw})
        img = render_label(quick_spec(text, st), st)
        rows = [any(img.getpixel((x, y)) < 128 for x in range(img.width)) for y in range(img.height)]
        cols = [any(img.getpixel((x, y)) < 128 for y in range(img.height)) for x in range(img.width)]
        return rows.index(True), cols.index(True), img

    mid, *_ = ink_rows("TEXT")
    below, *_ = ink_rows("\n\nTEXT")
    above, *_ = ink_rows("TEXT\n\n")
    assert above < mid < below, "leading blank lines push text down, trailing ones push it up"

    # alignment: the short line starts further right when centred / right-aligned
    _, left_x, _ = ink_rows("WIDE WIDE WIDE\nX", align="left")
    st = Settings.from_dict({"font_size_pt": 14, "align": "right", "rotate": "none", "repeat": 1, "label_type": "general"})
    img = render_label(quick_spec("WIDE WIDE WIDE\nX", st), st)
    # the "X" row (lower half) ends at the same column as the wide row
    def last_col(y0, y1):
        return max(x for x in range(img.width) for y in range(y0, y1) if img.getpixel((x, y)) < 128)
    assert abs(last_col(0, img.height // 2) - last_col(img.height // 2, img.height)) <= 2


def test_rotation_turns_the_text_block():
    from labelapp.render import LabelSpec, _block_size, _text_block
    base = {"font_size_pt": 8, "repeat": 1, "label_type": "general", "tape": "tze24", "padding_mm": 0}
    spec = LabelSpec("x", ["LONG LINE", "B"])
    for hi in (False, True):
        for rot, angle in (("ccw", 90), ("cw", 270)):
            st = Settings.from_dict({**base, "rotate": rot, "high_res": hi})
            rows, bw, _ = _block_size(spec, st, 8)
            block, _ = _text_block(rows, bw, st)
            exp = block.rotate(angle, expand=True)
            exp = exp.crop(exp.getbbox())
            img = render_label(spec, st)
            ink = img.point(lambda v: 255 if v < 128 else 0)
            got = ink.crop(ink.getbbox())
            assert got.size == exp.size, (rot, hi, got.size, exp.size)
            assert got.tobytes() == exp.point(lambda v: 255 if v else 0).tobytes(), (rot, hi)
            assert img.info["dpi_along"] == (360 if hi else 180)
    # rotated: the longest line runs across the tape, so its length must fit the print head
    long = render_label(LabelSpec("x", ["W" * 40]), Settings.from_dict({**base, "rotate": "ccw", "shrink_to_fit": False}))
    assert long.info["warnings"] and "across" in long.info["warnings"][0]


def test_high_res_doubles_detail_not_size():
    """Same physical label length either way; high-res has twice the dots along the tape."""
    from labelapp.render import label_mm
    spec = specs_for({"label": "SW1.HDMIOUT2-MONITOR.HDMI"}, Settings())[0]
    lo = render_label(spec, Settings.from_dict({"high_res": False}))
    hi = render_label(spec, Settings.from_dict({"high_res": True}))
    assert abs(label_mm(lo) - label_mm(hi)) < 1.0, (label_mm(lo), label_mm(hi))
    assert hi.height == lo.height == 112


def test_rendering_is_thread_safe():
    """The web server renders previews on several threads at once. FreeType isn't thread-safe,
    and sharing it without a lock crashed the app (malloc 'pointer being freed was not allocated')
    when switching fonts quickly. Each thread's output must also match a single-threaded render."""
    import random
    import threading
    from labelapp.render import list_fonts
    fonts = list_fonts()
    jobs = [{"font": f, "font_size_pt": pt, "rotate": rot, "high_res": hi}
            for f in fonts for pt in (0, 6, 14) for rot in ("none", "ccw") for hi in (False, True)]
    spec = specs_for({"label": "VIA1.HDMI1-TV1.HDMIIN1"}, Settings.from_dict({"repeat": 1}))[0]
    expected = {i: render_label(spec, Settings.from_dict(j)).tobytes() for i, j in enumerate(jobs)}
    errors = []

    def worker(seed):
        r = random.Random(seed)
        for _ in range(60):
            i = r.randrange(len(jobs))
            try:
                if render_label(spec, Settings.from_dict(jobs[i])).tobytes() != expected[i]:
                    errors.append(f"different output for {jobs[i]}")
            except Exception as e:  # pragma: no cover
                errors.append(repr(e))
    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors[:3]


def test_blank_glyphs_fall_back(monkeypatch):
    """On one Mac, Liberation Sans Narrow Bold at 6 pt rendered V and T as blank bitmaps with the
    font's own hinting, so "VIA1" printed as "IA1". Simulate that by loading glyphs without
    rendering them (every bitmap empty): every visible letter must still get ink."""
    import freetype
    import numpy as np
    from labelapp import text
    monkeypatch.setattr(text, "LOAD", freetype.FT_LOAD_TARGET_MONO)  # no FT_LOAD_RENDER -> blank
    f = text.FTFont(str(Path(__file__).resolve().parent.parent / "fonts" / "LiberationSansNarrow-Bold.ttf"), 6, 180, 360)
    word = "VIA1.LAN-CAMPUSNET"
    xs = f._advances(word, 0)
    canvas = np.zeros((60, xs[-1] + 40), bool)
    f.draw(canvas, 20, 10, word)
    for i, ch in enumerate(word):
        assert canvas[:, 20 + xs[i]:20 + xs[i + 1] + 1].any(), f"{ch!r} printed blank"
    assert {"V", "T"} <= f.fallbacks


def test_text_that_would_be_cut_off_shrinks_by_default():
    import numpy as np
    from labelapp.render import LabelSpec, MIN_SHRINK_PT
    base = {"font_size_pt": 36, "tape": "tze12", "label_type": "general", "rotate": "none", "repeat": 1,
            "font": "DejaVuSansCondensed-Bold.ttf"}
    spec = LabelSpec("x", ["CAM/MIC.USB-SW2.HOST1"])
    img = render_label(spec, Settings.from_dict(base))           # shrink_to_fit defaults to on
    assert img.info["warnings"] == [] and 30 < img.info["pt"] < 36, img.info
    assert "Shrunk from 36 pt" in img.info["notes"][0]
    rows = np.where((np.array(img) < 128).any(1))[0]
    assert rows.max() - rows.min() + 1 <= img.height              # ink fits inside the tape
    # biggest size that fits: a quarter point more would be cut off again
    bigger = render_label(spec, Settings.from_dict({**base, "font_size_pt": img.info["pt"] + 0.25, "shrink_to_fit": False}))
    assert bigger.info["warnings"]
    # text that already fits keeps its size
    fits = render_label(spec, Settings.from_dict({**base, "font_size_pt": 20}))
    assert fits.info["pt"] == 20 and fits.info["notes"] == []
    # hopeless: stops at the minimum and still warns
    tiny = render_label(LabelSpec("x", ["W" * 60]), Settings.from_dict({**base, "rotate": "ccw", "font_size_pt": 8}))
    assert tiny.info["pt"] == MIN_SHRINK_PT and tiny.info["warnings"]


def test_wrap_long_lines_with_dash():
    """overflow=wrap: a too-long rotated line breaks with a trailing "-" and carries on below."""
    from labelapp.render import _wrap_lines, _line_dpis, get_font, FONT_DIR, print_pins
    s = Settings.from_dict({"font_size_pt": 8, "overflow": "wrap"})
    spec = specs_for({"label": "SW1.HDMIOUT3A-PRJTX1.HDMIIN"}, s)[0]
    img = render_label(spec, s)
    assert img.info["pt"] == 8 and not img.info["warnings"]
    assert any("Wrapped" in n for n in img.info["notes"])
    dx, dy = _line_dpis(s)
    lines = _wrap_lines(["SW1.HDMIOUT3A-", "PRJTX1.HDMIIN"], get_font(str(FONT_DIR / s.font), 8, dx, dy), 0, 112)
    assert len(lines) > 2 and all(l.endswith("-") for l in lines[:-1])
    assert "".join(l.rstrip("-") for l in lines) == "SW1.HDMIOUT3APRJTX1.HDMIIN"
    # unrotated text is too tall, not too long: wrapping can't help, so it shrinks instead
    flat = render_label(LabelSpec("x", ["Agy"]), Settings.from_dict(
        {"font_size_pt": 72, "overflow": "wrap", "rotate": "none", "label_type": "general", "repeat": 1}))
    assert flat.info["pt"] < 72 and not flat.info["warnings"]


def test_same_size_for_all():
    """size_mode=fit_all: one size per preset, the largest at which every label fits unshrunk."""
    from fastapi.testclient import TestClient
    from labelapp.app import app
    from labelapp.render import max_fit_pt
    labels = ["RX1.RS232-TV1.RS232IN", "PRJRX1.HDMIOUT-PRJ1.HDMIIN1"]
    s = Settings.from_dict({"size_mode": "fit_all"})
    each = [max_fit_pt(specs_for({"label": l}, s)[0], s) for l in labels]
    assert each[0] > each[1]
    cfg = json.loads((ROOT / "presets.default.json").read_text())
    cfg["base"]["size_mode"] = "fit_all"
    cables = [{"label": l} for l in labels]
    r = TestClient(app, base_url="http://localhost").post("/api/preview", json={"cables": cables[:1], "presets": cfg, "fit_cables": cables})
    body = r.json()
    assert r.status_code == 200, body
    note = " ".join(body["labels"][0]["notes"]) if "labels" in body else json.dumps(body)
    assert f"{each[1]:g} pt" in note


def test_character_width():
    """width_pct narrows letters (the printer's Width setting), so long lines fit at a bigger size."""
    from labelapp.render import max_fit_pt
    base = {"font": "JetBrainsMono-Bold.ttf", "size_mode": "fit_each"}
    spec = specs_for({"label": "PRJRX1.HDMIOUT-PRJ1.HDMIIN1"}, Settings.from_dict(base))[0]
    full = max_fit_pt(spec, Settings.from_dict(base))
    narrow = max_fit_pt(spec, Settings.from_dict({**base, "width_pct": 67}))
    assert narrow > full * 1.3
    img = render_label(spec, Settings.from_dict({**base, "width_pct": 67, "size_mode": "fixed", "font_size_pt": narrow}))
    assert not img.info["warnings"]


def _cuts(job: bytes) -> list[str]:
    """What follows each label in a job: "full" (auto cut) or "half" (half cut)."""
    return ["full" if p["info"]["M"] & 0x40 else "half" if p["info"]["K"] & 0x04 else "none" for p in decode_job(job)]


def test_cut_after_each_cable():
    """With cut "cable", a cable's copies are half-cut apart and the tape is cut after its last one."""
    from fastapi.testclient import TestClient
    from labelapp.app import app

    cables = [{"label": f"SW1.OUT{n}-TV{n}.IN", "src": f"SW1.OUT{n}", "dst": f"TV{n}.IN", "copies": k}
              for n, k in ((1, 4), (2, 1), (3, 2))]
    client = TestClient(app, base_url="http://localhost")

    def cuts(cut):
        presets = {"base": {"cut": cut, "print_text": "label"}, "presets": []}
        r = client.post("/api/print", json={"cables": cables, "presets": presets, "dry_run": True})
        assert r.status_code == 200, r.text
        return _cuts(r.content)

    # 4 + 1 + 2 labels; the job's very last label is also cut by the final feed
    assert cuts("cable") == ["half", "half", "half", "full", "full", "half", "full"]
    assert cuts("half") == ["half"] * 7
    assert cuts("full") == ["full"] * 7


def test_unknown_cut_is_refused():
    import pytest
    with pytest.raises(ValueError):
        Settings.from_dict({"cut": "sideways"})


def test_preview_says_how_many_of_each_label_print():
    """The preview shows each distinct label once, with how many of it the job prints."""
    from fastapi.testclient import TestClient
    from labelapp.app import app

    cables = [{"label": "SW1.OUT1-TV1.IN", "src": "SW1.OUT1", "dst": "TV1.IN", "copies": 6},
              {"label": "SW1.OUT2-TV2.IN", "src": "SW1.OUT2", "dst": "TV2.IN"}]
    presets = {"base": {"copies": 2, "print_text": "label"}, "presets": []}
    r = TestClient(app, base_url="http://localhost").post("/api/preview", json={"cables": cables, "presets": presets})
    assert r.status_code == 200, r.text
    assert [(l["cable"], l["count"]) for l in r.json()["labels"]] == [("SW1.OUT1-TV1.IN", 6), ("SW1.OUT2-TV2.IN", 2)]
