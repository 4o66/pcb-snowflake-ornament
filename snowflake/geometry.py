"""The ornament as four solids, one per filament color, built from 2D regions extruded through z.

Layer stack (0.2 mm layers, 0.4 mm nozzle; z = 0 is the bed, the back of the ornament):

  z 0.0-0.2   back: white traces, white maker's mark          (first layer)
  z 0.0-0.4   yellow pad faces and 12 yellow blind vias       (back gold, two layers)
  z 0.0-2.4   green board; yellow barrel lining every hole
  z 2.0-2.4   yellow pad faces                                (front gold, two layers)
  z 2.2-2.4   front: white traces                             (board top layer)
  z 2.2-2.8   white chip legs, the lowest layer set into the board
  z 2.4-3.6   black chip: beveled corners, drafted sides
  z 3.2-3.6   white logo inlay; z 3.4-3.6 white text inlay and the pin-1 dot recess
"""
import math

import numpy as np
import manifold3d as mf
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from . import arms
from .art import polys

LH = 0.2              # layer height
BOARD = 2.4           # board thickness, 12 layers
LINE = 0.42           # one extrusion line (0.4 nozzle)
BARREL = LINE         # via barrel wall, one line
FACE_H = 2 * LH       # yellow pad faces and blind vias: two layers
LEG_H = 3 * LH        # chip legs: three layers...
LEG_Z0 = BOARD - LH   # ...the lowest set into the board's top layer
LEG_IN = 1.6          # each leg runs this far in under the chip edge
PIN_C = 2.2           # back traces end under the pins at +-PIN_C (no front trace there)
VIA_AT, VIA_R = 8.0, 0.6   # blind vias on the back, under the pins
LOGO_D = 2 * LH       # logo inlay depth
TEXT_D = LH           # text inlay depth (top layer only)
CHIP_H = 6 * LH       # chip height
CHIP = 7.0            # chip half-width at its base
CHIP_BEVEL = 0.5      # 45 deg bevel on each vertical corner
CHIP_DRAFT = 6.0      # draft on every side, degrees: the top is slightly smaller
ART_MARGIN = 0.5      # chip art keeps this far from the chip top's edge and the pin-1 dot
COLORS = ("green", "yellow", "black", "white")

# Corner routing: at each chip corner the 2.1 mm main diagonal and a 1.7 mm side branch start at the same
# point. Their white lines are rerouted so each runs to its own pin without touching the other.
MAIN_X, SIDE_Y, STEP_AT = 8.1, 8.2, 9.0
LEG_C = 4.4           # outermost leg centers


# ---------------------------------------------------------------- 2D -> 3D

def extrude(g, z0, z1):
    rings = []
    for p in polys(g):
        rings.append(np.array(p.exterior.coords)[:-1])
        rings += [np.array(i.coords)[:-1] for i in p.interiors]
    if not rings:
        return mf.Manifold()
    return mf.CrossSection(rings, mf.FillRule.EvenOdd).extrude(z1 - z0).translate((0, 0, z0))


def union(ms):
    out = mf.Manifold()
    for m in ms:
        out = out + m
    return out


def chip_ring():
    a, c = CHIP, CHIP_BEVEL
    return [(-a + c, -a), (a - c, -a), (a, -a + c), (a, a - c), (a - c, a), (-a + c, a), (-a, a - c), (-a, -a + c)]


def chip_scale():
    """Top-to-base size ratio of the drafted chip."""
    return (CHIP - CHIP_H * math.tan(math.radians(CHIP_DRAFT))) / CHIP


def chip_body(z0, z1):
    """The chip: beveled square at z0, drafted inward up to z1."""
    k = chip_scale()
    return mf.CrossSection([np.array(chip_ring())], mf.FillRule.EvenOdd) \
        .extrude(z1 - z0, scale_top=(k, k)).translate((0, 0, z0))


def mesh(m):
    """(vertices, triangles, closed) straight from manifold3d. Closed: every edge used exactly twice, in
    opposite directions."""
    me = m.to_mesh()
    v = me.vert_properties[:, :3]
    f = me.tri_verts
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    fwd = {tuple(x) for x in e.tolist()}
    closed = len(fwd) == len(e) and all((b, a) in fwd for a, b in fwd)
    return np.asarray(v, dtype=float), np.asarray(f, dtype=np.int64), closed


# ---------------------------------------------------------------- features

def pin1_dot():
    return Point(-5.7, 5.7).buffer(0.6, 64)


def barrels(holes, gold):
    """A one-line yellow ring lining each hole, standing in for a via's plating."""
    rings = [h.buffer(BARREL, 48).difference(h) for h in polys(holes)]
    return unary_union(rings).intersection(gold.buffer(1e-6))


def chip_legs():
    legs = []
    a, b = CHIP - LEG_IN, 8.6
    for i in range(5):
        c = -LEG_C + i * 2.2
        legs += [box(c - .45, a, c + .45, b), box(c - .45, -b, c + .45, -a),
                 box(a, c - .45, b, c + .45), box(-b, c - .45, -a, c + .45)]
    return unary_union(legs)


def blind_vias():
    """Yellow dots on the back under the chip pins: the center pin of each side (where the straight arms'
    traces end) and the +-PIN_C pins (where the diagonal arms' traces end)."""
    pts = []
    for c in (0.0, PIN_C, -PIN_C):
        pts += [(c, VIA_AT), (c, -VIA_AT), (VIA_AT, c), (-VIA_AT, c)]
    return unary_union([Point(p).buffer(VIA_R, 64) for p in pts])


def centerlines():
    """(centerline, trace width) of every trace the arms draw, all 8 arms rotated into place."""
    out, orig = [], arms.Arm.trace
    for k in range(8):
        got = []

        def trace(self, pts, w=arms.TW2):
            got.append((LineString(pts), w))
            orig(self, pts, w)
        arms.Arm.trace = trace
        try:
            arms.VARIANTS[k % 4]()
        finally:
            arms.Arm.trace = orig
        out += [(affinity.rotate(l, k * 45, origin=(0, 0)), w) for l, w in got]
    return out


def white_lines(face="top"):
    """White trace centerlines with the corners rerouted: [(line, trace width)]. On the front the corner pair
    runs to the outermost pins (+-LEG_C); on the back to the +-PIN_C pins' blind vias."""
    pin = LEG_C if face == "top" else PIN_C
    routed = []
    for l, w in centerlines():
        c = list(l.coords)
        x0, y0 = c[0]
        if abs(abs(x0) - abs(y0)) < 0.4 and 7 < abs(x0) < 8:
            sx, sy = math.copysign(1, x0), math.copysign(1, y0)
            if w > 2.0:                                   # main diagonal
                c = [(sx * MAIN_X, sy * pin), (sx * MAIN_X, sy * MAIN_X)] + c[1:]
            elif abs(c[1][0] - x0) < 1e-6:                # side branch, leaving along y
                xs, d = abs(x0), STEP_AT - SIDE_Y
                c = [(sx * pin, sy * SIDE_Y), (sx * (xs - d), sy * SIDE_Y), (sx * xs, sy * STEP_AT)] + c[1:]
            else:
                raise ValueError("unexpected corner trace %s" % c)
            l = LineString(c)
        routed.append((l, w))
    return routed


def white_traces(face="top"):
    """(2D region of the white line, one extrusion wide; its visible centerline). Front: stops at pads, holes,
    the chip and the legs. Back: stops at pads, holes and the blind vias."""
    g = arms.build()
    body = g["body"]
    gold = g["gold"].intersection(body)
    if face == "top":
        keepout = unary_union([gold, g["holes"], box(-CHIP, -CHIP, CHIP, CHIP), chip_legs()])
    else:
        keepout = unary_union([gold, g["holes"], blind_vias()])
    lines = white_lines(face)
    region = unary_union([l.buffer(LINE / 2, cap_style=2, join_style=1) for l, _ in lines]) \
        .intersection(body).difference(keepout)
    visible = unary_union([l for l, _ in lines]).difference(keepout.buffer(0.01))
    return region, visible


# ---------------------------------------------------------------- the ornament

def layers(cfg):
    """Every 2D region and its z band: dict(name: (region, z0, z1, color)), plus the board outline."""
    from . import art as A
    g = arms.build()
    body, holes = g["body"], g["holes"]
    gold = g["gold"].intersection(body)
    top = BOARD + CHIP_H
    a = A.chip_art(cfg)
    mark = A.makers_mark(cfg)
    L = {
        "board": (body, 0, BOARD, "green"),
        "gold back": (gold, 0, FACE_H, "yellow"),
        "gold front": (gold, BOARD - FACE_H, BOARD, "yellow"),
        "barrels": (barrels(holes, gold), 0, BOARD, "yellow"),
        "blind vias": (blind_vias(), 0, FACE_H, "yellow"),
        "traces front": (white_traces("top")[0], BOARD - LH, BOARD, "white"),
        "traces back": (white_traces("back")[0], 0, LH, "white"),
        "legs": (chip_legs(), LEG_Z0, LEG_Z0 + LEG_H, "white"),
        "logo": (a["logo"], top - LOGO_D, top, "white"),
        "pin-1 dot": (pin1_dot(), top - LH, top, None),
    }
    if not a["text"].is_empty:
        L["text"] = (a["text"], top - TEXT_D, top, "white")
    warn = list(a["warnings"])
    if mark is not None:
        L["makers mark"] = (mark, 0, LH, "white")
        # the mark sits in the middle of the back, inside the back traces and the blind vias
        near = L["traces back"][0].union(L["blind vias"][0])
        if mark.distance(near) < ART_MARGIN:
            b = mark.bounds
            warn.append("maker's mark (%.1f x %.1f mm) comes within %.1f mm of the back traces or blind vias: "
                        "make it smaller (makers_mark_height)" % (b[2] - b[0], b[3] - b[1], ART_MARGIN))
    return L, dict(body=body, gold=gold, holes=holes, loop_c=g["loop_c"], warnings=warn)


def ornament(cfg):
    """dict(color: manifold3d solid) and the layer table."""
    L, info = layers(cfg)
    ex = {k: extrude(r, z0, z1) for k, (r, z0, z1, c) in L.items()}
    yellow = union([ex[k] for k, v in L.items() if v[3] == "yellow"])
    white = union([ex[k] for k, v in L.items() if v[3] == "white"])
    green = ex["board"] - yellow - white
    black = chip_body(BOARD, BOARD + CHIP_H) - white - ex["pin-1 dot"]
    return dict(green=green, yellow=yellow, black=black, white=white), L, info
