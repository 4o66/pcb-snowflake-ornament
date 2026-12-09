"""Chip-top art and the maker's mark: SVG outlines and text, as 2D shapely geometry in mm.

- svg_geom(path): the filled shapes of an SVG, y up, in the file's own units (each path even-odd).
- text_geom(text, font, cap_height): text outlines from a TrueType font, the cap height in mm.
- chip_art(cfg): the logo over the text, centered on the chip top; checked to fit.
- makers_mark(cfg): the mark for the back, from any SVG.
"""
import hashlib
import math

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from shapely import affinity
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union
from svgelements import SVG, Close, Line, Move, Path, Shape

from . import config


def polys(g):
    if g is None or g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    return [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon) and not p.is_empty]


# ---------------------------------------------------------------- SVG

def _subpath_points(sp, step=0.05):
    """Points along one subpath: straight segments keep their exact ends, curves are sampled."""
    pts = []
    for seg in sp:
        if isinstance(seg, Move):
            pts.append((seg.end.x, seg.end.y))
        elif isinstance(seg, (Line, Close)):
            if seg.end is not None:
                pts.append((seg.end.x, seg.end.y))
        else:
            n = max(8, int(math.ceil(seg.length() / step)))
            pts += [(q.x, q.y) for q in (seg.point(t) for t in np.linspace(0, 1, n + 1)[1:])]
    return pts


def svg_geom(path):
    """Union of the SVG's filled shapes (each shape even-odd), y flipped so it is up. Units are the
    file's user units after its viewBox; only the shape matters, callers scale it."""
    out = []
    for e in SVG.parse(path, ppi=25.4).elements():          # 25.4 ppi: one user unit per mm
        if not isinstance(e, Shape):
            continue
        p = Path(e)
        span = max(1e-9, max(p.bbox()[2] - p.bbox()[0], p.bbox()[3] - p.bbox()[1]))
        g = Polygon()
        for sp in p.as_subpaths():
            pts = _subpath_points(Path(sp), step=span / 400)
            pts = [(x, -y) for x, y in pts]
            if len(pts) > 2:
                g = g.symmetric_difference(Polygon(pts).buffer(0))
        out.append(g)
    return unary_union(out)


# ---------------------------------------------------------------- text

class _FlattenPen(BasePen):
    def __init__(self, glyphset, steps=16):
        super().__init__(glyphset)
        self.rings, self.cur, self.steps = [], [], steps

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        for t in np.linspace(0, 1, self.steps + 1)[1:]:
            u = 1 - t
            self.cur.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                             u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        for t in np.linspace(0, 1, self.steps + 1)[1:]:
            u = 1 - t
            self.cur.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                             u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))

    def _closePath(self):
        if len(self.cur) > 2:
            self.rings.append(self.cur)
        self.cur = []

    _endPath = _closePath


def text_geom(text, font_path, cap_height):
    """Outlines of one line of text, left end at x = 0, baseline at y = 0; cap height in mm. Glyphs are
    placed by their advance widths (no kerning: the bundled font is monospaced)."""
    font = TTFont(font_path)
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    s = cap_height / font["OS/2"].sCapHeight
    x, out = 0.0, []
    for ch in text:
        if ord(ch) not in cmap:
            raise ValueError("the font has no glyph for %r" % ch)
        g = gs[cmap[ord(ch)]]
        pen = _FlattenPen(gs)
        g.draw(pen)
        shape = Polygon()
        for r in pen.rings:
            shape = shape.symmetric_difference(Polygon(r).buffer(0))
        out.append(affinity.translate(shape, x, 0))
        x += g.width
    return affinity.scale(unary_union(out), s, s, origin=(0, 0))


# ---------------------------------------------------------------- layout

def fit(g, width=None, height=None, scale=None):
    """Scale g (to a width, a height, or by a factor), then center it in x with its bottom on y = 0."""
    x0, y0, x1, y1 = g.bounds
    s = scale or (width / (x1 - x0) if width else height / (y1 - y0))
    g = affinity.scale(g, s, s, origin=(0, 0))
    x0, y0, x1, y1 = g.bounds
    return affinity.translate(g, -(x0 + x1) / 2, -y0)


def chip_art(cfg):
    """The logo over the text, centered on the chip top. Returns dict(logo, text, warnings)."""
    from . import geometry as G
    warn = []
    logo = fit(svg_geom(config.path(cfg["logo"])), height=cfg["logo_height"])
    text = cfg["text"].strip()
    parts = [logo]
    if text:
        t = fit(text_geom(text, config.path(cfg["font"]), cfg["text_cap_height"]), scale=1.0)
        if t.bounds[2] - t.bounds[0] > cfg["text_max_width"]:
            warn.append("text %r is %.1f mm wide; scaled down to text_max_width %.1f mm"
                        % (text, t.bounds[2] - t.bounds[0], cfg["text_max_width"]))
            t = fit(t, width=cfg["text_max_width"])
        lw = logo.bounds[2] - logo.bounds[0]
        if lw > cfg["text_max_width"] + 1:
            warn.append("logo is %.1f mm wide; check it fits the chip" % lw)
        h, th = logo.bounds[3], t.bounds[3]
        total = h + cfg["logo_text_gap"] + th
        logo = affinity.translate(logo, 0, total / 2 - h)
        t = affinity.translate(t, 0, -total / 2)
    else:
        t = Polygon()
        logo = affinity.translate(logo, 0, -logo.bounds[3] / 2)
    # simplify: outlines are sampled finely; 5 microns is far below what a 0.4 nozzle shows
    logo = logo.simplify(0.005, preserve_topology=True)
    t = t.simplify(0.005, preserve_topology=True) if not t.is_empty else t
    art = unary_union([logo, t])
    top = G.CHIP - G.CHIP_H * math.tan(math.radians(G.CHIP_DRAFT))      # chip top half-width
    room = box(-top + G.ART_MARGIN, -top + G.ART_MARGIN, top - G.ART_MARGIN, top - G.ART_MARGIN)
    if not room.contains(art):
        warn.append("chip art (%.1f x %.1f mm) runs closer than %.1f mm to the chip top's edge (%.2f mm square)"
                    % (art.bounds[2] - art.bounds[0], art.bounds[3] - art.bounds[1], G.ART_MARGIN, 2 * top))
    if art.distance(G.pin1_dot()) < G.ART_MARGIN:
        warn.append("chip art comes within %.1f mm of the pin-1 dot" % G.ART_MARGIN)
    return dict(logo=logo, text=t, warnings=warn)


# 4o66's maker's mark, as published. LICENSE.md allows it only on the published design, unmodified; build.py
# recognizes the file by this hash wherever it is copied, and enforces that.
MARK_4O66_SHA256 = "9be549d6e00a680bcd3623b3127d9fe8fcaef0a428681da2249db1bf545d382e"


def is_4o66_mark(cfg):
    p = cfg.get("makers_mark")
    if not p:
        return False
    with open(config.path(p), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest() == MARK_4O66_SHA256


def makers_mark(cfg):
    """The maker's mark (the SVG named by "makers_mark"), centered on the origin and mirrored so it reads
    correctly from the back of the ornament. None if "makers_mark" is false.

    At the SVG's own size in mm, centered on the middle of its viewBox, unless "makers_mark_height" is set:
    then its outline is scaled to that height and centered on its own bounds."""
    if not cfg.get("makers_mark"):
        return None
    p = config.path(cfg["makers_mark"])
    doc = SVG.parse(p, ppi=25.4)
    m = svg_geom(p)
    if cfg.get("makers_mark_height"):
        b = m.bounds
        k = cfg["makers_mark_height"] / (b[3] - b[1])
        m = affinity.scale(m, k, k, origin=((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
        b = m.bounds
        m = affinity.translate(m, -(b[0] + b[2]) / 2, -(b[1] + b[3]) / 2)
    else:
        m = affinity.translate(m, -doc.width / 2, doc.height / 2)
    return affinity.scale(m, -1, 1, origin=(0, 0))
