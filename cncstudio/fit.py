# SPDX-License-Identifier: GPL-2.0-only
"""Where a cutter is too large for the shape it has to follow."""
from shapely import STRtree
from shapely.geometry import MultiPolygon, Point, Polygon

from . import cutters, library
from .passes import chains
from .toolpath import CUT

EPS = 0.02  # mm
INSIDE, OUTSIDE = "inside", "outside"


def shapes(engine, blocks):
    """The closed outlines of blocks of the program"""
    p, out = engine.path, []
    for i in blocks:
        on = (p.owner[:, 0] == i) & (p.kind == CUT)
        for ring in chains(p.seg[on][:, [0, 1, 3, 4]]):
            if abs(ring[0][0] - ring[-1][0]) \
                    + abs(ring[0][1] - ring[-1][1]) > .05:
                continue
            s = Polygon(ring).buffer(0)
            if s.area > .01:
                out.append(s.simplify(.003))
    return out


def parts(g):
    return [p for p in getattr(g, "geoms", [g])
            if isinstance(p, (Polygon, MultiPolygon)) and p.area > 1e-4]


def missed(shape, d, side=INSIDE):
    """Zones the cutter can't enter. The corners, always rounded to its
    radius, are not one of them"""
    r = d / 2
    if side == OUTSIDE:
        x0, y0, x1, y1 = shape.bounds
        shape = Polygon([(x0 - 3 * d, y0 - 3 * d), (x1 + 3 * d, y0 - 3 * d),
                         (x1 + 3 * d, y1 + 3 * d), (x0 - 3 * d, y1 + 3 * d)]
                        ).difference(shape)
    reach = shape.buffer(EPS - r, quad_segs=16).buffer(r, quad_segs=16)
    left = shape.difference(reach).buffer(-EPS / 2)
    if reach.is_empty:
        return parts(shape)
    out = []
    for p in parts(left):
        # between its corners too: the middle of a narrow passage
        far = max(Point(c).distance(reach) for c in
                  p.exterior.segmentize(r / 3).coords)
        if far > .46 * r:  # a square corner leaves 0.41 r
            out.append(p)
    return out


def zones(outlines, d, side=INSIDE, islands=False):
    if islands and outlines:
        rows = sorted(outlines, key=lambda s: -s.area)
        done = []
        for s in rows:  # a shape in another is left standing
            for k, big in enumerate(done):
                if big.contains(s.representative_point()):
                    done[k] = big.difference(s)
                    break
            else:
                done.append(s)
        outlines = [p for s in done for p in parts(s)]
    return [z for s in outlines for z in missed(s, d, side)]


def better(lib, outlines, d, side, islands):
    """The largest end mill of the library that goes everywhere"""
    for c in sorted(lib.cutters, key=lambda c: -c["diameter"]):
        if c["kind"] in (library.MILL, library.BALL) \
                and cutters.general(c) and c["diameter"] < d \
                and not zones(outlines, c["diameter"], side, islands):
            return c
    return None


def evenOdd(outlines):
    """An outline in another is a hole, and copper again in a hole"""
    out = Polygon()
    for s in sorted(outlines, key=lambda s: -s.area):
        out = out.symmetric_difference(s)
    return out


def tooClose(copper, wide):
    """Tracks and pads closer than the width engraved: a bridge of copper
    stays. Places, and the smallest gap"""
    rows = parts(evenOdd(copper))
    if len(rows) < 2:
        return [], None
    tree = STRtree(rows)
    a, b = tree.query(rows, predicate="dwithin", distance=wide - EPS)
    out, least = [], None
    for i, j in zip(a.tolist(), b.tolist()):
        if i < j:
            gap = rows[i].distance(rows[j])
            least = gap if least is None else min(gap, least)
            z = rows[i].buffer(wide / 2).intersection(
                rows[j].buffer(wide / 2))
            out += parts(z)
    return out, least
