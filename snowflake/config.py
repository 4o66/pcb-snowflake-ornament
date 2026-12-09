"""config.json: what a user changes (text, logo, maker's mark, filament order). Paths in it are relative to
the repository root."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "name": "pcb-snowflake",
    "title": "PCB snowflake ornament",
    "text": "2026",
    "logo": "logo.svg",
    "logo_height": 6.2,
    "logo_text_gap": 2.0,
    "font": "fonts/Inconsolata-Bold.ttf",
    "text_cap_height": 3.5,
    "text_max_width": 11.0,
    "makers_mark": "mark/4o66.svg",      # an SVG of the mark for the back, or false for none
    "makers_mark_height": None,          # None: the SVG's own size in mm; a number: scale it to this height
    "filaments": {"white": 1, "green": 2, "black": 3, "yellow": 4},
}


def path(p):
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def load(fn="config.json"):
    cfg = dict(DEFAULTS)
    f = path(fn)
    if os.path.exists(f):
        with open(f) as fh:
            user = json.load(fh)
        unknown = set(user) - set(DEFAULTS) - {"_comment"}
        if unknown:
            raise ValueError("config.json: unknown keys %s" % sorted(unknown))
        cfg.update(user)
    if cfg["makers_mark"] is True:
        cfg["makers_mark"] = DEFAULTS["makers_mark"]
    return cfg
