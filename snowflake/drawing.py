"""Drawings: two ANSI B sheets (SVG, DXF and a two-page PDF).

Sheet 1: front view 1:1, section A-A (y = 0) 2:1, details B (chip pin, legs, blind via, traces) and
C (pad faces and plated barrel) 10:1, color key.
Sheet 2: back view 1:1, section B-B (x = 0) 10:1 through the chip art, the maker's mark, the blind vias
and the back traces, and the layer stack table.

Every label is checked: none sits on the geometry, on another label or on another callout's leader.
"""
import math
import os
import shutil
import subprocess
from xml.sax.saxutils import escape

from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from . import arms
from . import config
from . import art as A
from . import geometry as G
from .art import polys as _polys

COLORS = {
    "green": ("green board", "#2E8B3E", 3),
    "yellow": ("yellow pads", "#E8B830", 2),
    "black": ("black chip", "#1A1A1A", 250),
    "white": ("white traces, legs and art", "#FFFFFF", 7),
}
ORDER = ("green", "yellow", "black", "white")
FAILS = []


def check(ok, what):
    print("  %s %s" % ("ok  " if ok else "FAIL", what))
    if not ok:
        FAILS.append(what)


def polys(g):
    return [p for p in _polys(g) if p.area > 1e-6]


def bands(pos, neg=()):
    """pos, neg: [(region, z0, z1)]. Returns [(region, z0, z1)]: in each height band, the union of the
    positive regions present there minus the negative ones (what manifold's booleans make of them)."""
    zs = sorted({round(z, 6) for _, a, b in list(pos) + list(neg) for z in (a, b)})
    out = []
    for z0, z1 in zip(zs, zs[1:]):
        def on(lst):
            return [g for g, a, b in lst if a <= z0 + 1e-9 and b >= z1 - 1e-9]
        g = unary_union(on(pos))
        n = on(neg)
        if n:
            g = g.difference(unary_union(n))
        # drop slivers thinner than 2 um (left where a region's edge runs along a subtracted one's);
        # FreeCAD would make zero-volume solids of them
        g = g.buffer(-1e-3, join_style=2).buffer(1e-3, join_style=2).intersection(g)
        if polys(g):
            out.append((g, z0, z1))
    return out


# ---------------------------------------------------------------- drawing sheet

SHEET_W, SHEET_H = 431.8, 279.4      # ANSI B, landscape
MARGIN = 10.0
TITLE_H = 28.0
FONT = "Helvetica, Arial, sans-serif"
LEADER = "#707070"                   # leaders, dimension and cutting-plane lines: thin, neutral
LEADER_W = 0.18
OUTLINE_W = 0.12


def text_box(x, y, h, s, anchor="start"):
    w = 0.62 * h * len(s)
    x0 = x - (w / 2 if anchor == "middle" else w if anchor == "end" else 0)
    return box(x0, y - 0.78 * h, x0 + w, y + 0.24 * h)


class Sheet:
    """Sheet millimeters, y down. Records what it draws so overlaps can be checked."""

    def __init__(self):
        self.regions = []     # (color, polygon)
        self.lines = []       # (pts, width, stroke, dash)
        self.solids = []      # filled triangles (arrowheads)
        self.texts = []       # (x, y, h, s, anchor, bold)
        self.geom = []        # drawn part geometry (in-scope data)
        self.labels = []      # (owner, box)
        self.leaders = []     # (owner, LineString)
        self.n = 0

    def owner(self):
        self.n += 1
        return self.n

    def region(self, color, g, outline=True):
        for p in polys(g):
            self.regions.append((color, p, outline))
            self.geom.append(p)

    def line(self, pts, w=LEADER_W, stroke=LEADER, dash=None, owner=None):
        self.lines.append((pts, w, stroke, dash))
        if owner is not None:
            self.leaders.append((owner, LineString(pts)))

    def text(self, x, y, h, s, anchor="start", bold=False, owner=None):
        self.texts.append((x, y, h, s, anchor, bold))
        self.labels.append((owner if owner is not None else self.owner(), text_box(x, y, h, s, anchor)))

    def arrow(self, tip, toward, size=2.0, owner=None):
        dx, dy = toward[0] - tip[0], toward[1] - tip[1]
        n = math.hypot(dx, dy)
        ux, uy = dx / n, dy / n
        bx, by = tip[0] + ux * size, tip[1] + uy * size
        w = size / 3.5
        self.solids.append([tip, (bx - uy * w, by + ux * w), (bx + uy * w, by - ux * w)])

    def dot(self, p, r=0.45):
        c = Point(p).buffer(r, 16)
        self.solids.append(list(c.exterior.coords)[:-1])

    def callout(self, target, at, lines, h=3.0, anchor="start", arrow=False):
        """Leader from target (on the geometry) to a label whose first baseline starts at `at`."""
        o = self.owner()
        boxes = [text_box(at[0], at[1] + i * h * 1.35, h, s, anchor) for i, s in enumerate(lines)]
        bb = unary_union(boxes).bounds
        # leader meets the label's near side at the first line's middle
        ly = at[1] - 0.27 * h
        lx = bb[0] - 1.0 if target[0] < bb[0] else bb[2] + 1.0
        self.line([target, (lx, ly)], owner=o)
        if arrow:
            self.arrow(target, (lx, ly), 1.8)
        else:
            self.dot(target)
        for i, s in enumerate(lines):
            self.text(at[0], at[1] + i * h * 1.35, h, s, anchor, owner=o)

    def dim(self, p1, p2, off, value, text_side=1, h=3.0, outside=False, gap=1.0):
        """Aligned dimension of sheet points p1-p2, dimension line moved by the vector off. Text
        under a horizontal dimension, beside a vertical one (text_side +1 right, -1 left)."""
        o = self.owner()
        ox, oy = off
        n = math.hypot(ox, oy)
        ux, uy = ox / n, oy / n
        a = (p1[0] + ox, p1[1] + oy)
        b = (p2[0] + ox, p2[1] + oy)
        for p, q in ((p1, a), (p2, b)):
            self.line([(p[0] + ux * gap, p[1] + uy * gap), (q[0] + ux * 1.5, q[1] + uy * 1.5)], owner=o)
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        dx, dy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        if outside:
            ea = (a[0] - dx * 4.5, a[1] - dy * 4.5)
            eb = (b[0] + dx * 4.5, b[1] + dy * 4.5)
            self.line([ea, eb], owner=o)
            self.arrow(a, ea, 1.6)
            self.arrow(b, eb, 1.6)
        else:
            self.line([a, b], owner=o)
            self.arrow(a, b, 2.0)
            self.arrow(b, a, 2.0)
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        s = ("%.2f" % value).rstrip("0").rstrip(".") if value < 1 else "%.1f" % value
        if abs(dy) < 1e-9:
            self.text(mx, my + 1.5 + h, h, s, "middle", owner=o)
        elif text_side > 0:
            self.text(mx + 1.5, my + 0.35 * h, h, s, "start", owner=o)
        else:
            self.text(mx - 1.5, my + 0.35 * h, h, s, "end", owner=o)

    # ---- output
    def svg(self, path, title):
        o = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="%gmm" height="%gmm" viewBox="0 0 %g %g">'
             % (SHEET_W, SHEET_H, SHEET_W, SHEET_H),
             '<title>%s</title>' % escape(title),
             '<rect x="0" y="0" width="%g" height="%g" fill="#FFFFFF"/>' % (SHEET_W, SHEET_H),
             '<g stroke-linejoin="round" fill-rule="evenodd">']
        for color, p, outline in self.regions:
            d = " ".join("M" + " L".join("%.3f %.3f" % c for c in list(r.coords)[:-1]) + " Z"
                         for r in [p.exterior] + list(p.interiors))
            o.append('<path d="%s" fill="%s" stroke="%s" stroke-width="%g"/>'
                     % (d, COLORS[color][1], "#000000" if outline else "none", OUTLINE_W))
        o.append('</g><g fill="none" stroke-linecap="round" stroke-linejoin="round">')
        for pts, w, stroke, dash in self.lines:
            d = "M" + " L".join("%.3f %.3f" % p for p in pts)
            o.append('<path d="%s" stroke="%s" stroke-width="%g"%s/>'
                     % (d, stroke, w, ' stroke-dasharray="%s"' % dash if dash else ""))
        o.append('</g><g fill="%s" stroke="none">' % LEADER)
        for pts in self.solids:
            o.append('<polygon points="%s"/>' % " ".join("%.3f,%.3f" % p for p in pts))
        o.append('</g><g fill="#000000" font-family="%s">' % FONT)
        for x, y, h, s, anchor, bold in self.texts:
            o.append('<text x="%.3f" y="%.3f" font-size="%g" text-anchor="%s"%s>%s</text>'
                     % (x, y, h, anchor, ' font-weight="bold"' if bold else "", escape(s)))
        o.append('</g></svg>')
        with open(path, "w") as f:
            f.write("\n".join(o) + "\n")

    def dxf(self, path):
        """Sheet millimeters, y up, origin at the sheet's lower left. Views keep their drawn scales
        (the top view is 1:1). One layer per filament color, plus OUTLINE, DIM, TEXT and SHEET."""
        import ezdxf
        from ezdxf.enums import TextEntityAlignment
        doc = ezdxf.new("R2010", setup=True)
        doc.units = ezdxf.units.MM
        for color, (name, hexc, aci) in COLORS.items():
            doc.layers.add(color.upper(), color=aci)
        for n, aci in (("OUTLINE", 7), ("DIM", 8), ("TEXT", 7), ("SHEET", 7)):
            doc.layers.add(n, color=aci)
        msp = doc.modelspace()

        def xy(p):
            return (p[0], SHEET_H - p[1])
        for color, p, outline in self.regions:
            hatch = msp.add_hatch(color=COLORS[color][2], dxfattribs={"layer": color.upper()})
            hatch.paths.add_polyline_path([xy(c) for c in list(p.exterior.coords)[:-1]], is_closed=True,
                                          flags=ezdxf.const.BOUNDARY_PATH_EXTERNAL)
            for r in p.interiors:
                hatch.paths.add_polyline_path([xy(c) for c in list(r.coords)[:-1]], is_closed=True,
                                              flags=ezdxf.const.BOUNDARY_PATH_OUTERMOST)
            if outline:
                for r in [p.exterior] + list(p.interiors):
                    msp.add_lwpolyline([xy(c) for c in list(r.coords)[:-1]], close=True,
                                       dxfattribs={"layer": "OUTLINE"})
        for pts, w, stroke, dash in self.lines:
            msp.add_lwpolyline([xy(p) for p in pts],
                               dxfattribs={"layer": "SHEET" if stroke == "#000000" else "DIM"})
        for pts in self.solids:
            if len(pts) == 3:
                msp.add_solid([xy(p) for p in pts] + [xy(pts[2])], dxfattribs={"layer": "DIM"})
            else:
                c = Polygon(pts).centroid
                msp.add_circle(xy((c.x, c.y)), 0.45, dxfattribs={"layer": "DIM"})
        al = {"start": TextEntityAlignment.LEFT, "middle": TextEntityAlignment.CENTER,
              "end": TextEntityAlignment.RIGHT}
        for x, y, h, s, anchor, bold in self.texts:
            t = msp.add_text(s.replace("©", "(C)").replace("Ø", "%%c"), height=h * 0.72,
                             dxfattribs={"layer": "TEXT"})
            t.set_placement(xy((x, y)), align=al[anchor])
        doc.saveas(path)

    def overlap_checks(self, name):
        """Callout rule: no label on drawn geometry, on another label, or on another callout's leader."""
        geom = unary_union(self.geom)
        bad = []
        for i, (o, b) in enumerate(self.labels):
            if b.intersects(geom):
                bad.append("label %r overlaps the geometry" % self._label_text(b))
            for o2, l in self.leaders:
                if o2 != o and b.intersects(l):
                    bad.append("label %r covers another callout's leader" % self._label_text(b))
            for j, (o2, b2) in enumerate(self.labels):
                if j > i and b.intersects(b2):
                    bad.append("labels %r and %r overlap" % (self._label_text(b), self._label_text(b2)))
        check(not bad, "%s: %d labels, %d leader and dimension lines; no label on the geometry, on another "
              "label or on another callout's leader" % (name, len(self.labels), len(self.leaders)))
        for b in bad:
            print("       " + b)

    def _label_text(self, b):
        for (x, y, h, s, anchor, bold), (o, bb) in zip(self.texts, self.labels):
            if bb is b:
                return s
        return "?"


def placed(g, ox, oy, s):
    """Model (x, y) or (x, z) to sheet: scale s, y up becomes y down, origin at sheet (ox, oy)."""
    return affinity.translate(affinity.scale(g, s, -s, origin=(0, 0)), ox, oy)




# ---------------------------------------------------------------- regions and sections

def regions(L):
    """Per color, [(region, z0, z1)] in height bands, as the solids are built (geometry.ornament)."""
    yel = [(r, a, b) for r, a, b, c in L.values() if c == "yellow"]
    wht = [(r, a, b) for r, a, b, c in L.values() if c == "white"]
    top = G.BOARD + G.CHIP_H
    chip = box(-G.CHIP, -G.CHIP, G.CHIP, G.CHIP)
    dot = L["pin-1 dot"]
    cuts = [w for w in wht if w[2] > G.BOARD] + [(dot[0], dot[1], dot[2])]
    return dict(
        green=bands([L["board"][:3]], yel + [w for w in wht if w[1] < G.BOARD]),
        yellow=bands(yel),
        # prismatic stand-in for the drafted chip; volumes are corrected with draft_loss()
        black=bands([(chip, G.BOARD, top)], cuts),
        white=bands(wht),
    )


def volume(bs):
    return sum(g.area * (z1 - z0) for g, z0, z1 in bs)


def draft_loss():
    """Volume the draft takes off a prism of the chip's base (a frustum against a prism)."""
    k = G.chip_scale()
    return G.CHIP_H * Polygon(G.chip_ring()).area * (1 - (1 + k + k * k) / 3)


def section(regs, axis="y", c=0.0):
    """Cut by the plane axis = c. Returns {color: polygons in (u, z)}, u = x for a cut at y = c and
    u = y for a cut at x = c. The chip is drawn drafted."""
    far = 1e3
    cut = LineString([(-far, c), (far, c)]) if axis == "y" else LineString([(c, -far), (c, far)])
    k = 0 if axis == "y" else 1
    out = {}
    for color, bs in regs.items():
        rects = []
        for g, z0, z1 in bs:
            inter = g.intersection(cut)
            for seg in getattr(inter, "geoms", [inter]):
                if seg.is_empty or seg.length < 1e-9:
                    continue
                us = [p[k] for p in seg.coords]
                rects.append(box(min(us), z0, max(us), z1))
        out[color] = unary_union(rects)
    z0, z1, s = G.BOARD, G.BOARD + G.CHIP_H, G.chip_scale()
    inter = cut.intersection(Polygon(G.chip_ring()))
    if not inter.is_empty:
        us = [p[k] for p in inter.coords]
        ua, ub = min(us), max(us)
        trap = Polygon([(ua, z0), (ub, z0), (ub * s, z1), (ua * s, z1)])
        holes = out.get("white", Polygon())
        d = G.pin1_dot().intersection(cut)
        if not d.is_empty and d.length:
            ds = [p[k] for p in d.coords]
            holes = holes.union(box(min(ds), z1 - G.LH, max(ds), z1))
        out["black"] = trap.difference(holes)
    return out


def fmt(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def zr(a, b):
    return "z %s-%s" % (fmt(a), fmt(b))


def title_block(sh, cfg, vols, sheet_no, W, H, top):
    L, T, R, Bt = MARGIN, MARGIN, SHEET_W - MARGIN, SHEET_H - MARGIN
    blk = "#000000"
    sh.line([(L, T), (R, T), (R, Bt), (L, Bt), (L, T)], 0.5, blk)
    ty = Bt - TITLE_H
    c1, c2 = L + 170, L + 300
    sh.line([(L, ty), (R, ty)], 0.35, blk)
    sh.line([(c1, ty), (c1, Bt)], 0.35, blk)
    sh.line([(c2, ty), (c2, Bt)], 0.35, blk)
    sh.text(L + 4, ty + 9, 5.0, cfg["title"], bold=True)
    sh.text(L + 4, ty + 16, 3.2, "Sheet %d of 2" % sheet_no)
    sh.text(L + 4, ty + 22.5, 3.2, "Geometry: snowflake/geometry.py (config.json)")
    sh.text(c1 + 4, ty + 7, 3.2, "Material: four colors, 0.4 mm nozzle, 0.2 mm layers")
    sh.text(c1 + 4, ty + 13, 3.2, "Volume: %.1f mm3 in all" % sum(vols.values()))
    sh.text(c1 + 4, ty + 19, 3.2, "Overall: %.1f x %.1f x %.1f" % (W, H, top))
    sh.text(c1 + 4, ty + 25, 3.2, "(x by y by z, back on z = 0)")
    sh.text(c2 + 4, ty + 7, 3.2, "Scales as marked (on ANSI B)   Units: mm")
    sh.text(c2 + 4, ty + 13, 3.2, "Drawn by build.py")
    sh.text(c2 + 4, ty + 19, 3.2, "Model: CC BY 4.0. Maker's mark: see LICENSE.md")
    sh.text(c2 + 4, ty + 25, 3.2, "© 2026 4o66")
    if A.is_4o66_mark(cfg):
        # 4o66's Quill and Gear, the monochrome outline, stroke only, at the right end of the title block.
        # Only on the published design: a changed design carries its own mark, or none (LICENSE.md).
        h = TITLE_H - 6.0
        for pts in outline_loops(config.path("mark/4o66-outline.svg")):
            sh.line([(R - 4 - h * 0.7163 + x * h / 100, ty + 3 + y * h / 100) for x, y in pts + pts[:1]],
                    0.2, blk)
    return ty


def outline_loops(path):
    """The closed polylines of an outline SVG written as M x y L x y ... Z paths, in its own units."""
    import re
    out = []
    for d in re.findall(r'<path d="([^"]+)"', open(path).read()):
        nums = [float(v) for v in re.findall(r"-?[0-9.]+", d)]
        out.append(list(zip(nums[0::2], nums[1::2])))
    return out


def finish(sh, name, ty, outdir, title):
    svg = os.path.join(outdir, name + ".svg")
    dxf = os.path.join(outdir, name + ".dxf")
    sh.svg(svg, title)
    sh.dxf(dxf)
    sh.overlap_checks(name)
    inner = box(MARGIN, MARGIN, SHEET_W - MARGIN, ty)
    allin = all(inner.contains(p) for p in sh.geom) and all(inner.contains(b) for o, b in sh.labels
                                                           if b.bounds[1] < ty - 0.5)
    check(allin, "%s: geometry and callouts inside the border, above the title block" % name)
    return svg


def cutting_plane(sh, a, b, letter, toward):
    """Dashed plane a-b with view arrows at both ends pointing along `toward` (sheet vector)."""
    o = sh.owner()
    sh.line([a, b], LEADER_W, LEADER, "6 1.5 1 1.5", owner=o)
    tx, ty = toward
    for e in (a, b):
        tail = (e[0] + tx * 5, e[1] + ty * 5)
        sh.line([e, tail], 0.35, LEADER, owner=o)
        sh.arrow(tail, e, 2.0)
        sh.text(tail[0] + 1.5, tail[1] - (0.5 if ty else 1.5), 3.5, letter, "start", bold=True, owner=o)


# ---------------------------------------------------------------- sheet 1: front

def sheet1(cfg, L, info, regs, vols, outdir):
    sh = Sheet()
    body = info["body"]
    x0, y0, x1, y1 = body.bounds
    W, H = x1 - x0, y1 - y0
    BOARD, top = G.BOARD, G.BOARD + G.CHIP_H
    legs = G.chip_legs()
    chip = Polygon(G.chip_ring())
    art = unary_union([L[k][0] for k in ("logo", "text") if k in L])

    # ---- front view, 1:1
    s = 1.0
    ox, oy = 90.0, 40.0 + y1
    P = lambda x, y: (ox + x * s, oy - y * s)       # noqa: E731
    sh.region("green", placed(body, ox, oy, s))
    sh.region("yellow", placed(info["gold"], ox, oy, s))
    sh.region("white", placed(legs.difference(chip), ox, oy, s))
    sh.region("black", placed(chip, ox, oy, s))
    dot = placed(G.pin1_dot(), ox, oy, s)
    sh.line(list(dot.exterior.coords), 0.12, "#8A8A8A")
    sh.region("white", placed(art, ox, oy, s), outline=False)
    sh.region("white", placed(L["traces front"][0], ox, oy, s), outline=False)
    sh.text(P(x0, 0)[0], 33.0, 3.5, "FRONT VIEW  1:1", bold=True)
    sh.dim(P(x0, y0), P(x1, y0), (0, 10), W)
    sh.dim(P(x0, y1), P(x0, y0), (-10, 0), H, text_side=-1)
    cutting_plane(sh, P(x0 - 6, 0), P(x1 + 6, 0), "A", (0, -1))
    lc = info["loop_c"]
    a = math.radians(40)
    sh.callout(P(lc[0] + 2.6 * math.cos(a), lc[1] + 2.6 * math.sin(a)), (P(x1, 0)[0] - 30, 24.0),
               ["LOOP HOLE Ø5.2 THRU"], arrow=True)
    lb = L["logo"][0].bounds
    # the chip callout's leader leaves the chip between two legs and runs out through the open gap between
    # the 0 and 45 degree arms, crossing no trace or pad (checked below)
    chip_lead = sh.n + 1
    sh.callout(P(6.0, 3.3), (150.0, 62.0),
               ["CHIP 14 x 14 x 1.2, %s° DRAFT, %s x 45° CORNER BEVELS" % (fmt(G.CHIP_DRAFT), fmt(G.CHIP_BEVEL)),
                "PIN-1 DOT Ø1.2 x 0.2 DEEP",
                "20 LEGS 0.9 x 3.2 x %s, %s UNDER THE CHIP, 0.2 INTO THE BOARD" % (fmt(G.LEG_H), fmt(G.LEG_IN)),
                "LOGO (logo.svg) %.1f TALL, %s DEEP; TEXT \"%s\" %s DEEP (WHITE)"
                % (lb[3] - lb[1], fmt(G.LOGO_D), cfg["text"], fmt(G.TEXT_D)),
                "FRONT TRACES: ONE LINE 0.42 WIDE, %s (WHITE)" % zr(BOARD - G.LH, BOARD)])

    lead = [l for o, l in sh.leaders if o == chip_lead][0]
    model = affinity.scale(affinity.translate(lead, -ox, -oy), 1 / s, -1 / s, origin=(0, 0))
    pad = box(-arms.SQ, -arms.SQ, arms.SQ, arms.SQ)            # the square the chip sits on
    off_chip = model.intersection(body.difference(pad.buffer(0.01)))
    check(off_chip.length < 1e-6, "front view: past the chip's pad, the chip callout's leader crosses no "
          "arm, trace or pad (%.2f mm on them)" % off_chip.length)

    # ---- section A-A, 2:1
    sec = section(regs, "y", 0.0)
    s2 = 2.0
    sx, sy = 255.0, 46.0
    for c in ORDER:
        sh.region(c, placed(sec[c], sx, sy, s2))
    sh.text(sx + x0 * s2, sy - top * s2 - 9, 3.5, "SECTION A-A  2:1", bold=True)
    Q = lambda x, z: (sx + x * s2, sy - z * s2)     # noqa: E731
    sh.dim(Q(-G.CHIP, top), Q(G.CHIP, top), (0, -7), 2 * G.CHIP)
    det = {"B": (4.0, 12.0, 0, top), "C": (35.5, 43.5, 0, BOARD)}
    for k, (xa, xb, za, zb) in det.items():
        o = sh.owner()
        r = [Q(xa, za - 0.5), Q(xb, za - 0.5), Q(xb, zb + 0.6), Q(xa, zb + 0.6), Q(xa, za - 0.5)]
        sh.line(r, LEADER_W, LEADER, "1.5 1", owner=o)
        sh.text((r[0][0] + r[1][0]) / 2, r[0][1] + 5, 3.5, k, "middle", bold=True, owner=o)

    # ---- details, 10:1
    s3 = 10.0
    yb = 140.0
    places = {"B": 165.0, "C": 300.0}
    D = {}
    for k, (xa, xb, za, zb) in det.items():
        dx = places[k] - xa * s3
        clip = box(xa, -1, xb, 10)
        for c in ORDER:
            sh.region(c, placed(sec[c].intersection(clip), dx, yb, s3))
        sh.text(places[k], yb + 9, 3.5, "DETAIL %s  10:1" % k, bold=True)
        D[k] = lambda x, z, dx=dx: (dx + x * s3, yb - z * s3)
    B, C = D["B"], D["C"]
    sh.dim(B(4.0, 0), B(4.0, BOARD), (-8, 0), BOARD, text_side=-1)
    sh.dim(B(4.0, BOARD), B(4.0, top), (-8, 0), G.CHIP_H, text_side=-1)
    sh.dim(B(12.0, G.LEG_Z0), B(12.0, G.LEG_Z0 + G.LEG_H), (9, 0), G.LEG_H, outside=True)
    sh.callout(B(7.8, G.LEG_Z0 + G.LEG_H / 2), (B(9.5, 0)[0], B(0, top + 0.9)[1]),
               ["WHITE LEG " + zr(G.LEG_Z0, G.LEG_Z0 + G.LEG_H)])
    sh.callout(B(5.5, top - 0.6), (B(4.0, 0)[0] - 2, B(0, top + 1.6)[1]), ["BLACK CHIP " + zr(BOARD, top)])
    sh.callout(B(11.0, BOARD - 0.1), (B(13.7, 0)[0], B(0, top + 0.9)[1]),
               ["FRONT TRACE " + zr(BOARD - G.LH, BOARD)])
    sh.callout(B(10.8, 0.1), (B(12.5, 0)[0], yb + 18), ["BACK TRACE " + zr(0, G.LH)])
    sh.callout(B(G.VIA_AT, G.FACE_H / 2), (B(5.0, 0)[0], yb + 25),
               ["BLIND VIA Ø%s, YELLOW %s" % (fmt(2 * G.VIA_R), zr(0, G.FACE_H))])
    sh.dim(C(35.5, 0), C(35.5, BOARD), (-8, 0), BOARD, text_side=-1)
    sh.dim(C(43.5, BOARD - G.FACE_H), C(43.5, BOARD), (8, 0), G.FACE_H, outside=True)
    sh.dim(C(43.5, 0), C(43.5, G.FACE_H), (8, 0), G.FACE_H, outside=True)
    sh.callout(C(38.0, BOARD - 0.1), (C(35.5, 0)[0] - 4, B(0, top + 1.6)[1]),
               ["GOLD FACE %s, FRONT AND BACK" % fmt(G.FACE_H)])
    sh.callout(C(38.85 - 0.21, 1.2), (C(35.5, 0)[0] + 2, yb + 18),
               ["PLATED BARREL, ONE LINE 0.42", "YELLOW " + zr(0, BOARD)])
    sh.callout(C(41.15, 1.2), (C(41.3, 0)[0] + 12, yb + 31), ["VIA HOLE Ø2.3"], arrow=True)

    # ---- color key
    kx, ky = 165.0, 186.0
    fil = cfg["filaments"]
    sh.text(kx, ky, 3.5, "COLORS (FILAMENT SLOT)  AND HEIGHTS, mm", bold=True)
    key = [("green", "Green board (%d): %s outside the gold, barrels and white, %%.1f mm3" % (fil["green"], zr(0, BOARD))),
           ("yellow", "Yellow (%d): pad and loop faces %s and %s; barrels %s; 12 blind vias %s, %%.1f mm3"
            % (fil["yellow"], zr(0, G.FACE_H), zr(BOARD - G.FACE_H, BOARD), zr(0, BOARD), zr(0, G.FACE_H))),
           ("black", "Black chip (%d): %s, %s° draft, around the legs; pin-1 dot recess, %%.1f mm3"
            % (fil["black"], zr(BOARD, top), fmt(G.CHIP_DRAFT))),
           ("white", "White (%d): traces %s and %s, mark %s; legs %s; logo and text inlays, %%.1f mm3"
            % (fil["white"], zr(BOARD - G.LH, BOARD), zr(0, G.LH), zr(0, G.LH), zr(G.LEG_Z0, G.LEG_Z0 + G.LEG_H)))]
    for i, (c, t) in enumerate(key):
        y = ky + 7 + i * 6.5
        sh.region(c, box(kx, y - 3.2, kx + 8, y + 0.8))
        sh.text(kx + 11, y, 3.0, t % vols[c])
    sh.text(kx, ky + 7 + 4 * 6.5 + 2, 3.0, "Section A-A is the plane y = 0 (the arms at 0 and 180 degrees). "
            "Details B and C are cut from it.")
    ty = title_block(sh, cfg, vols, 1, W, H, top)
    return finish(sh, cfg["name"] + "-sheet1", ty, outdir, cfg["title"])


# ---------------------------------------------------------------- sheet 2: back

BB = -0.4     # section B-B: the plane x = BB cuts the logo, the text, the maker's mark and two blind vias

def sheet2(cfg, L, info, regs, vols, outdir):
    sh = Sheet()
    body = info["body"]
    x0, y0, x1, y1 = body.bounds
    W, H = x1 - x0, y1 - y0
    BOARD, top = G.BOARD, G.BOARD + G.CHIP_H
    M = lambda g: affinity.scale(g, -1, 1, origin=(0, 0))     # noqa: E731  seen from the back

    # ---- back view, 1:1
    s = 1.0
    ox, oy = 90.0, 40.0 + y1
    P = lambda x, y: (ox - x * s, oy - y * s)      # noqa: E731  model x runs right to left
    sh.region("green", placed(M(body), ox, oy, s))
    sh.region("yellow", placed(M(info["gold"].union(L["blind vias"][0])), ox, oy, s))
    sh.region("white", placed(M(L["traces back"][0]), ox, oy, s), outline=False)
    if "makers mark" in L:
        sh.region("white", placed(M(L["makers mark"][0]), ox, oy, s), outline=False)
    sh.text(P(x1, 0)[0], 33.0, 3.5, "BACK VIEW  1:1", bold=True)
    sh.dim(P(x1, y0), P(x0, y0), (0, 10), W)
    cutting_plane(sh, P(BB, y1 + 5), P(BB, y0 - 5), "B", (1, 0))
    # Both leaders leave the chip's pad through the open gap between the right-hand arm and the one above it,
    # the mark's more steeply, so they never cross. Past the pad they cross no arm, trace or via (checked
    # below); inside the pad a thin leader may cross a back trace.
    pad = box(-arms.SQ, -arms.SQ, arms.SQ, arms.SQ)
    vias = polys(L["blind vias"][0])
    mark = L["makers mark"][0] if "makers mark" in L else None
    LX = 149.0                                     # where a leader meets a label that starts at x = 150

    def obstacles(skip):
        g = [body.difference(pad.buffer(0.01))] + [v for v in vias if v is not skip]
        if mark is not None and skip is not mark:
            g.append(mark)
        return placed(M(unary_union(g)), ox, oy, s)

    def route(cands, skip, up, angles):
        """(target, label y) for the first candidate whose 22.5 degree leader is clear; the label's y follows."""
        best = None
        for deg in angles:
            t = math.tan(math.radians(deg))
            for c in cands:
                tx, ty = P(*c)
                ly = ty - (LX - tx) * t if up else ty + (LX - tx) * t
                hit = LineString([(tx, ty), (LX, ly)]).intersection(obstacles(skip(c))).length
                if best is None or hit < best[0] - 1e-9:
                    best = (hit, (tx, ty), ly + 0.27 * 3.0)
            if best[0] < 1e-6:
                break
        return best

    vc = [(v.centroid.x, v.centroid.y) for v in vias]
    hv, vt, vy = route(vc, lambda c: min(vias, key=lambda v: v.centroid.distance(Point(c))), True,
                        (20.0, 17.5, 22.5, 15.0))
    via_lead = sh.n + 1
    sh.callout(vt, (150.0, vy),
               ["12 BLIND VIAS Ø%s UNDER THE CHIP PINS, YELLOW %s" % (fmt(2 * G.VIA_R), zr(0, G.FACE_H)),
                "BACK TRACES: ONE LINE 0.42 WIDE, %s (WHITE)" % zr(0, G.LH),
                "STRAIGHT ARMS END UNDER THE CENTER PIN, DIAGONAL ARMS UNDER THE ±%s PINS" % fmt(G.PIN_C)])
    check(hv < 1e-6, "back view: the blind-via callout's leader leaves through the gap between two arms, "
          "past the pad crossing no arm, trace, via or mark (%.2f mm on them)" % hv)
    if mark is not None:
        mb = mark.bounds
        inside = mark.buffer(-0.1)
        grid = [(mb[0] + (mb[2] - mb[0]) * i / 12, mb[1] + (mb[3] - mb[1]) * j / 12)
                for i in range(13) for j in range(13)]
        mc = [c for c in grid if inside.contains(Point(c))] or [(mark.centroid.x, mark.centroid.y)]
        hm, mt, my = route(mc, lambda c: mark, True, (32.0, 30.0, 34.0, 28.0, 36.0))
        own = "SEE LICENSE.md" if A.is_4o66_mark(cfg) else "(%s)" % cfg["makers_mark"]
        sh.callout(mt, (150.0, my),
                   ["MAKER'S MARK %.1f x %.1f, ONE LAYER %s (WHITE)" % (mb[2] - mb[0], mb[3] - mb[1], zr(0, G.LH)),
                    "MIRRORED: READS CORRECTLY FROM THE BACK. " + own])
        check(hm < 1e-6, "back view: the maker's mark callout's leader leaves through the gap between two "
              "arms, past the pad crossing no arm, trace or via (%.2f mm on them)" % hm)

    # ---- section B-B, 10:1, the middle 20 mm
    sec = section(regs, "x", BB)
    s3 = 10.0
    ua, ub = -10.0, 10.0
    sx, yb = 205.0 - ua * s3, 168.0
    clip = box(ua, -1, ub, 10)
    for c in ORDER:
        sh.region(c, placed(sec[c].intersection(clip), sx, yb, s3))
    sh.text(205.0, yb + 9, 3.5, "SECTION B-B  10:1  (x = %s, middle 20 mm)" % fmt(BB), bold=True)
    S = lambda u, z: (sx + u * s3, yb - z * s3)    # noqa: E731
    sh.dim(S(ua, 0), S(ua, BOARD), (-8, 0), BOARD, text_side=-1)
    sh.dim(S(ua, BOARD), S(ua, top), (-8, 0), G.CHIP_H, text_side=-1)
    lb, tb = L["logo"][0].bounds, (L["text"][0].bounds if "text" in L else None)
    sh.callout(S((lb[1] + lb[3]) / 2, top - 0.2), (S(3.0, 0)[0], S(0, top + 2.2)[1]),
               ["LOGO INLAY %s DEEP, WHITE %s" % (fmt(G.LOGO_D), zr(top - G.LOGO_D, top))])
    if tb:
        sh.callout(S((tb[1] + tb[3]) / 2, top - 0.1), (S(-9.5, 0)[0], S(0, top + 2.2)[1]),
                   ["TEXT INLAY %s DEEP, WHITE %s" % (fmt(G.TEXT_D), zr(top - G.TEXT_D, top))])
    sh.callout(S(-6.9, top - 0.6), (S(-9.5, 0)[0], S(0, top + 1.2)[1]),
               ["CHIP %s° DRAFT" % fmt(G.CHIP_DRAFT)])
    if "makers mark" in L:
        mk = sec["white"].intersection(box(-3.5, -0.01, 3.5, G.LH + 0.01))
        mx = mk.centroid.x if not mk.is_empty else 0.0
        sh.callout(S(mx, 0.1), (S(-2.0, 0)[0], yb + 18), ["MAKER'S MARK " + zr(0, G.LH)])
    sh.callout(S(G.VIA_AT, G.FACE_H / 2), (S(3.5, 0)[0], yb + 25),
               ["BLIND VIA " + zr(0, G.FACE_H)])

    # ---- layer stack
    kx, ky = 165.0, 204.0
    sh.text(kx, ky, 3.5, "LAYER STACK (0.2 mm LAYERS; z = 0 IS THE BED, THE BACK)", bold=True)
    rows = sorted(((v[1], v[2], k, v[3]) for k, v in L.items() if v[3]), key=lambda r: (r[0], -r[1]))
    half = (len(rows) + 1) // 2
    for i, (a, b, k, c) in enumerate(rows):
        x = kx + (i // half) * 125
        y = ky + 7 + (i % half) * 5.5
        sh.region(c, box(x, y - 3.0, x + 6, y + 0.6))
        sh.text(x + 9, y, 3.0, "%s  %s  (%d layer%s)" % (k.replace("makers", "maker's"), zr(a, b), round((b - a) / G.LH),
                                                         "" if round((b - a) / G.LH) == 1 else "s"))
    ty = title_block(sh, cfg, vols, 2, W, H, top)
    return finish(sh, cfg["name"] + "-sheet2", ty, outdir, cfg["title"])


# ---------------------------------------------------------------- all

def make(cfg, L, info, solids, outdir):
    os.makedirs(outdir, exist_ok=True)
    regs = regions(L)
    man = {c: m.volume() for c, m in solids.items()}
    vols = {}
    for c in ORDER:
        vols[c] = volume(regs[c]) - (draft_loss() if c == "black" else 0.0)
        rel = abs(vols[c] - man[c]) / man[c]
        check(rel <= 0.005, "drawing regions for %-6s %8.2f mm3 match the solid %8.2f mm3 (%+.3f %%)"
              % (c, vols[c], man[c], 100 * (vols[c] - man[c]) / man[c]))
    svgs = [sheet1(cfg, L, info, regs, vols, outdir), sheet2(cfg, L, info, regs, vols, outdir)]
    pdf = make_pdf(svgs, os.path.join(outdir, cfg["name"] + "-drawings.pdf"))
    return svgs, pdf


def make_pdf(svgs, out):
    ink = shutil.which("inkscape") or "/opt/homebrew/bin/inkscape"
    if not os.path.exists(ink):
        print("  PDF skipped: needs Inkscape")
        return None
    from pypdf import PdfWriter
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "DYLD_", "QT_"))}
    pages = []
    for s in svgs:
        p = s[:-4] + ".pdf"
        subprocess.run([ink, "--export-type=pdf", "--export-text-to-path", "--export-filename=" + p, s],
                       check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pages.append(p)
    w = PdfWriter()
    for p in pages:
        w.append(p)
    with open(out, "wb") as fh:
        w.write(fh)
    for p in pages:
        os.remove(p)
    check(os.path.getsize(out) > 1000, "wrote %s (2 pages)" % os.path.basename(out))
    return out
