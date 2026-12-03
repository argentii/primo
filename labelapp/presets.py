"""Label presets: a Default set of settings plus named presets that override parts of it.

Stored in presets.json next to the app, or in $PRIMO_DATA_DIR if set (created from
presets.default.json on first run), so they
survive restarts and are shared by every browser that opens the app. A preset applies to cables
whose From or To end starts with one of its match prefixes (spaces and case are ignored, so the
prefix USER matches both "USER HDMI" and "USERHDMI").
"""

from __future__ import annotations

import json
import os
import shutil
import re
import tempfile
from pathlib import Path

from .render import JOB_LEVEL, Settings

ROOT = Path(__file__).resolve().parent.parent
# PRIMO_DATA_DIR moves your saved presets (and their backups) out of the app folder, e.g. to a
# Docker volume so they survive rebuilding the image. presets.default.json stays with the app.
DATA_DIR = Path(os.environ.get("PRIMO_DATA_DIR") or ROOT)
PRESETS_FILE = DATA_DIR / "presets.json"
DEFAULTS_FILE = ROOT / "presets.default.json"
BASE_ID = "default"


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").upper()


MAX_PRESETS = 50


def validate(cfg: dict) -> dict:
    """Check a presets config and return a cleaned copy. Raises ValueError on problems."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("base"), dict):
        raise ValueError("presets config needs a 'base' settings object")
    base = Settings.from_dict(cfg["base"]).__dict__
    out, seen = [], {BASE_ID}
    presets = cfg.get("presets", [])
    if len(presets) > MAX_PRESETS:
        raise ValueError(f"At most {MAX_PRESETS} presets")
    for p in presets:
        pid = str(p.get("id", "")).strip()[:60]
        name = (str(p.get("name", "")).strip() or pid)[:60]
        if not pid or pid in seen:
            raise ValueError(f"Preset ids must be unique and not '{BASE_ID}' (got '{pid}')")
        seen.add(pid)
        overrides = {k: v for k, v in (p.get("overrides") or {}).items()
                     if k in base and k not in JOB_LEVEL}
        Settings.from_dict({**base, **overrides})  # make sure the combination is valid
        match = [str(m).strip()[:40] for m in (p.get("match") or []) if str(m).strip()][:20]
        out.append({"id": pid, "name": name, "match": match, "overrides": overrides})
    return {"version": int(cfg.get("version", 1)), "base": base, "presets": out}


OLD_DEFAULT_FONT = "DejaVuSansCondensed-Bold.ttf"


def _upgrade_v2(raw: dict) -> dict:
    """v2 -> v3: cable wraps are rotated 90 degrees CCW, stacked 3 times, in a narrow font.
    Keep everything the user set; only fill in what the new rules need."""
    base = raw["base"]
    old_font = base.get("font", OLD_DEFAULT_FONT)
    if base.get("label_type", "cable_wrap") == "cable_wrap":
        base["rotate"] = "ccw"
        if int(base.get("repeat", 1)) == 1:
            base["repeat"] = 3
        if old_font == OLD_DEFAULT_FONT:
            base["font"] = "LiberationSansNarrow-Bold.ttf"
    for p in raw.get("presets", []):
        ov = p.setdefault("overrides", {})
        if ov.get("label_type") == "general":
            ov.setdefault("rotate", "none")   # General labels stay horizontal
            ov.setdefault("repeat", 1)        # don't inherit the cable wraps' x3
        if base.get("font") != old_font:
            ov.setdefault("font", old_font)   # keep the look this preset had
    raw["version"] = 3
    return raw


def _upgrade_v3(raw: dict) -> dict:
    """v3 -> v4: print in high resolution (360 dpi along the tape) so small text is crisp."""
    raw["base"]["high_res"] = True
    raw["version"] = 4
    return raw


def _upgrade_v4(raw: dict) -> dict:
    """v4 -> v5: "shrink to fit" became "if text would be cut off" (shrink / wrap / warn), and
    "size 0 = fit tape" became its own Size choice."""
    for d in [raw["base"]] + [p.get("overrides", {}) for p in raw.get("presets", [])]:
        if "shrink_to_fit" in d:
            d["overflow"] = "shrink" if d.pop("shrink_to_fit") else "warn"
        if d.get("font_size_pt") in (0, 0.0):
            d["size_mode"] = "fit_each"
            d["font_size_pt"] = 6 if d is raw["base"] else d["font_size_pt"]
    raw["base"].setdefault("size_mode", "fixed")
    raw["base"].setdefault("overflow", "shrink")
    raw["version"] = 5
    return raw


UPGRADES = {2: _upgrade_v2, 3: _upgrade_v3, 4: _upgrade_v4}


def load() -> dict:
    defaults = validate(json.loads(DEFAULTS_FILE.read_text()))
    if not PRESETS_FILE.exists():
        return defaults
    try:
        raw = json.loads(PRESETS_FILE.read_text())
        version = int(raw.get("version", 1))
    except (OSError, ValueError, TypeError, AttributeError, json.JSONDecodeError):
        raw, version = None, 0
    if raw is not None and version in UPGRADES:
        shutil.copyfile(PRESETS_FILE, PRESETS_FILE.with_name(f"presets.backup-v{version}.json"))
        try:
            while int(raw.get("version", 1)) in UPGRADES:
                raw = UPGRADES[int(raw["version"])](raw)
            return save(raw)
        except (ValueError, TypeError, KeyError):
            raw = None
    current = None
    if raw is not None and version >= defaults["version"]:
        try:
            current = validate(raw)
        except (ValueError, TypeError):
            current = None
    if current is None:
        # Presets from a much older version of the app (or a broken hand edit): keep a copy, start fresh.
        os.replace(PRESETS_FILE, PRESETS_FILE.with_name(f"presets.backup-v{version}.json"))
        return save(defaults)
    return current


def save(cfg: dict) -> dict:
    clean = validate(cfg)
    clean["version"] = max(clean["version"], json.loads(DEFAULTS_FILE.read_text()).get("version", 1))
    fd, tmp = tempfile.mkstemp(dir=PRESETS_FILE.parent, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(clean, f, indent=2)
    os.replace(tmp, PRESETS_FILE)  # atomic, so a crash can't leave half a file
    return clean


def auto_preset(cable: dict, cfg: dict) -> str:
    """Id of the first preset whose prefixes match either end of the cable, else the Default."""
    ends = [cable.get("src") or "", cable.get("dst") or ""]
    if not any(ends):
        ends = [cable.get("label") or ""]
    ends = [_norm(e) for e in ends]
    for p in cfg["presets"]:
        if any(e.startswith(_norm(m)) for m in p["match"] for e in ends if e):
            return p["id"]
    return BASE_ID


def matched_end(cable: dict, preset_id: str, cfg: dict) -> str | None:
    """The cable end (as written) that one of this preset's prefixes matched, if any."""
    p = next((p for p in cfg["presets"] if p["id"] == preset_id), None)
    if not p:
        return None
    for end in (cable.get("src") or "", cable.get("dst") or ""):
        if end and any(_norm(end).startswith(_norm(m)) for m in p["match"]):
            return end
    return None


def settings_for(preset_id: str | None, cfg: dict) -> tuple[str, Settings]:
    """Resolve a preset id (or None/'' for Default) to (id, Settings)."""
    for p in cfg["presets"]:
        if p["id"] == preset_id:
            return p["id"], Settings.from_dict({**cfg["base"], **p["overrides"]})
    return BASE_ID, Settings.from_dict(cfg["base"])


def preset_name(preset_id: str, cfg: dict) -> str:
    return next((p["name"] for p in cfg["presets"] if p["id"] == preset_id), "Default")
