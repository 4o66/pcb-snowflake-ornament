"""Snowflake arms: 4 variants, opposite arms identical (180 deg point symmetry) so it hangs balanced, but
every arm is left/right asymmetric so all 8 read differently. Units mm, origin at the center, +y up."""
import math
from shapely.geometry import LineString, Point, box, Polygon
from shapely.ops import unary_union
from shapely import affinity

SQ = 9.0
TW, TW2 = 2.1, 1.7


class Arm:
    def __init__(self):
        self.tr, self.gold, self.holes = [], [], []

    def trace(self, pts, w=TW2):
        self.tr.append(LineString(pts).buffer(w / 2, cap_style=1, join_style=1))

    def via(self, c, rp, rh):
        self.gold.append(Point(c).buffer(rp, 64))
        if rh > 0:
            self.holes.append(Point(c).buffer(rh, 48))

    def pad(self, c, r):
        self.gold.append(Point(c).buffer(r, 64))

    def smd(self, cx, cy, w, h):
        self.gold.append(box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))

    def oval(self, cx, cy, length, r):
        self.gold.append(LineString([(cx - length / 2, cy), (cx + length / 2, cy)]).buffer(r, cap_style=1))

    def sqpad(self, cx, cy, a, rh):
        self.gold.append(box(cx - a / 2, cy - a / 2, cx + a / 2, cy + a / 2))
        self.holes.append(Point(cx, cy).buffer(rh, 48))


def arm_A():   # 0 / 180 deg
    a = Arm()
    a.trace([(SQ - 1, 0), (40, 0)], TW); a.via((40, 0), 2.7, 1.15)
    # + side: bus to via, with stub to SMD pad
    a.trace([(13, 0), (16.6, 3.6), (27, 3.6)]); a.via((27, 3.6), 1.9, 0.8)
    a.trace([(20, 3.6), (22.4, 6.0)], 1.4); a.smd(22.7, 6.0, 2.2, 2.2)
    # - side: via chain
    a.trace([(13, 0), (16.6, -3.6), (29, -3.6)]); a.via((23.5, -3.6), 1.6, 0.65); a.via((29, -3.6), 1.6, 0.65)
    # tip fork
    for s in (1, -1):
        a.trace([(30.5, 0), (33.1, 2.6 * s), (34.9, 2.6 * s)]); a.pad((34.9, 2.6 * s), 1.6)
    return a


def arm_B():   # 45 / 225 deg
    a = Arm()
    a.trace([(SQ + 2, 0), (37, 0)], TW); a.sqpad(37.3, 0, 4.8, 1.1)
    # + side: 0805-style resistor footprint inline, then small via
    a.trace([(11, 0), (14.2, 3.2), (29, 3.2)]); a.smd(22.2, 3.2, 1.5, 2.1); a.smd(25.4, 3.2, 1.5, 2.1)
    a.via((29, 3.2), 1.55, 0.6)
    # - side: long run to a fat via
    a.trace([(15, 0), (18.6, -3.6), (25, -3.6)]); a.via((25, -3.6), 2.2, 0.9)
    # single 45deg kick near the tip, opposite side to the small via
    a.trace([(30, 0), (32.4, -2.4)]); a.pad((32.4, -2.4), 1.25)
    return a


def arm_C():   # 90 / 270 deg (top one carries the hanging loop)
    a = Arm()
    a.trace([(SQ - 1, 0), (40, 0)], TW); a.via((40, 0), 2.7, 1.15)
    # + side: stitched trace, 3 tiny vias
    a.trace([(12, 0), (15.4, 3.4), (28, 3.4)])
    for x in (18.5, 23, 27.5):
        a.via((x, 3.4), 1.5, 0.6)
    # - side: dogleg out to a big via
    a.trace([(12, 0), (15.4, -3.4), (20, -3.4), (22.2, -5.6)]); a.via((22.6, -6.0), 2.0, 0.85)
    # tip fork: oval pads
    for s in (1, -1):
        a.trace([(30.5, 0), (33.1, 2.7 * s)]); a.oval(34.3, 2.7 * s, 2.0, 1.15)
    return a


def arm_D():   # 135 / 315 deg
    a = Arm()
    a.trace([(SQ + 2, 0), (38, 0)], TW)
    a.gold.append(Polygon([(33.5, 0.9), (33.5, -0.9), (38, -2.4), (38, 2.4)]))  # teardrop
    a.via((38, 0), 2.4, 1.0)
    # + side: fine-pitch pad row
    a.trace([(14, 0), (17.6, 3.6), (30, 3.6)], 1.4)
    for x in (25.0, 27.0, 29.0):
        a.smd(x, 3.6, 1.1, 2.3)
    # - side: early small via, later test point
    a.trace([(10.5, 0), (13.5, -3.0), (18, -3.0)]); a.via((18, -3.0), 1.7, 0.7)
    a.trace([(21, 0), (24.4, -3.4), (27.5, -3.4)]); a.pad((27.5, -3.4), 1.6)
    return a


VARIANTS = [arm_A, arm_B, arm_C, arm_D]


def build():
    tr, gold, holes = [], [], []
    for k in range(8):
        a = VARIANTS[k % 4]()
        rot = lambda g: affinity.rotate(unary_union(g), k * 45, origin=(0, 0))
        tr.append(rot(a.tr)); gold.append(rot(a.gold))
        if a.holes:
            holes.append(rot(a.holes))
    pad = box(-SQ, -SQ, SQ, SQ)
    chip = box(-6.2, -6.2, 6.2, 6.2)
    loop_c = (0, 40 + 6.2)
    gold.append(Point(loop_c).buffer(4.6, 96))
    holes.append(Point(loop_c).buffer(2.6, 96))
    tr.append(box(-1.4, 40, 1.4, loop_c[1]))
    hole_u = unary_union(holes)
    body = unary_union(tr + gold + [pad]).difference(hole_u)
    gold_u = unary_union(gold).difference(hole_u)
    return dict(body=body, gold=gold_u, holes=hole_u, chip=chip, pad=pad, loop_c=loop_c)


