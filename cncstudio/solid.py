# SPDX-License-Identifier: GPL-2.0-only
"""The finished part: the stock as a grid of heights, lowered by each move
of the cutter. A rapid that goes through the material is marked in red."""
import math

import numpy as np
from PySide6.QtCore import QThread, Signal

from . import cutters
from .toolpath import CUT, RAPID

CELLS = 700_000
WOOD, COPPER = "wood", "copper"
TONES = {  # surface, first cut, deepest cut
    WOOD: ((.89, .74, .53), (.74, .56, .35), (.47, .31, .16)),
    COPPER: ((.80, .49, .27), (.78, .75, .55), (.55, .53, .36)),
}
RED = .93, .20, .22


class Stock:
    """What the thread gives"""

    def __init__(self):
        self.gouges = self.through = 0
        self.vertices = self.index = None


def shapeOf(c):
    """Radius of the cutter at its widest, and height of its cutting edge
    above its tip at a distance from its axis"""
    rows = cutters.profile(c)
    if len(rows) == 1:
        return rows[0][0], None
    r, z = np.array(rows).T
    return float(r[-1]), lambda d: np.interp(d, r, z)


def roofOf(c):
    """Height above the tip where a cutter that is wider at its bottom ends,
    at a distance from its axis. The material above it stays"""
    m, r = cutters.model(c), c["diameter"] / 2
    if m not in cutters.UNDERCUT:
        return None
    n, high = cutters.neck(c) / 2, cutters.length(c)
    if m == "lollipop":
        return lambda d: np.where(d <= n, np.inf, r + np.sqrt(
            np.maximum(r * r - d * d, 0)))
    return lambda d: np.where(
        d <= n, np.inf, high * np.clip(
            (r - d) / max(r - n, 1e-6), 0, 1) if m == "dovetail" else high)


def merge(seg, kind, step):
    """Joins the moves shorter than a part of a cell, at the lowest Z"""
    out, start = [], None
    rows = seg.tolist()
    for (x0, y0, z0, x1, y1, z1), k in zip(rows, kind.tolist()):
        if start is not None:
            sx, sy, sz, low, sk, ex, ey, ez = start
            if sk == k and abs(ex - x0) + abs(ey - y0) + abs(ez - z0) < 1e-4:
                far = abs(x1 - sx) + abs(y1 - sy) + abs(z1 - sz)
                if far < step:
                    start = sx, sy, sz, min(low, z1), k, x1, y1, z1
                    continue
            out.append((sx, sy, min(sz, low), ex, ey, ez, sk))
        start = x0, y0, z0, min(z0, z1), k, x1, y1, z1
        if abs(x1 - x0) + abs(y1 - y0) + abs(z1 - z0) >= step:
            out.append((x0, y0, z0, x1, y1, z1, k))
            start = None
    if start is not None:
        sx, sy, sz, low, sk, ex, ey, ez = start
        out.append((sx, sy, min(sz, low), ex, ey, ez, sk))
    return out


def machine(seg, kind, c, thickness, cells=CELLS, told=None, stopped=None):
    """Heights, cells hit by a rapid, x and y of the grid, or None when
    nothing is below the surface"""
    under = np.minimum(seg[:, 2], seg[:, 5]) < -1e-4
    if not (under & (kind == CUT)).any():
        return None
    s = seg[under & (kind == CUT)]
    lo = np.minimum(s[:, :2].min(0), s[:, 3:5].min(0)).astype(float)
    hi = np.maximum(s[:, :2].max(0), s[:, 3:5].max(0)).astype(float)
    (widest, edge), roof = shapeOf(c), roofOf(c)
    deep = float(-min(s[:, 2].min(), s[:, 5].min()))
    r = min(widest, cutters.width(c, deep) / 2)
    margin = r + max(1.0, .04 * float((hi - lo).max()))
    lo, hi = lo - margin, hi + margin
    size = hi - lo
    cell = max(math.sqrt(size[0] * size[1] / cells), r / 8, .01)
    nx, ny = (int(v / cell) + 2 for v in size)
    xs, ys = lo[0] + cell * np.arange(nx), lo[1] + cell * np.arange(ny)
    H = np.zeros((ny, nx), np.float32)
    G = np.zeros((ny, nx), bool)
    rows = merge(seg[under], kind[under], .4 * cell)
    piece = max(4 * r, 24 * cell)
    for n, (x0, y0, z0, x1, y1, z1, k) in enumerate(rows):
        if n % 400 == 0:
            if stopped and stopped():
                return None
            if told:
                told(n / len(rows))
        # a long slanted move is cut up: its box would be mostly empty
        a, b = abs(x1 - x0), abs(y1 - y0)
        parts = max(1, math.ceil(min(a, b) / piece))
        for i in range(parts):
            t0, t1 = i / parts, (i + 1) / parts
            stamp(H, G, xs, ys, cell, lo, r, edge,
                  x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0,
                  z0 + (z1 - z0) * t0, x0 + (x1 - x0) * t1,
                  y0 + (y1 - y0) * t1, z0 + (z1 - z0) * t1, k == RAPID,
                  roof)
    return H, G, xs, ys


def stamp(H, G, xs, ys, cell, lo, widest, edge, x0, y0, z0, x1, y1, z1,
          rapid, roof=None):
    low = min(z0, z1)
    if low >= -1e-5:
        return
    r = max(widest, .71 * cell)
    i0 = max(0, int((min(x0, x1) - r - lo[0]) / cell))
    i1 = min(len(xs), int((max(x0, x1) + r - lo[0]) / cell) + 2)
    j0 = max(0, int((min(y0, y1) - r - lo[1]) / cell))
    j1 = min(len(ys), int((max(y0, y1) + r - lo[1]) / cell) + 2)
    if i0 >= i1 or j0 >= j1:
        return  # a rapid out of the stock
    x, y = xs[i0:i1][None, :] - x0, ys[j0:j1][:, None] - y0
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    long = dx * dx + dy * dy
    if long < 1e-12:
        d2, z = x * x + y * y, low
    else:
        t = np.clip((x * dx + y * dy) / long, 0, 1)
        d2 = (x - t * dx) ** 2 + (y - t * dy) ** 2
        z = z0 + t * dz if abs(dz) > 1e-6 else low
    inside = d2 <= r * r
    if edge is not None:
        z = z + edge(np.maximum(np.sqrt(d2) - cell / 2, 0))
    if roof is not None:
        inside &= z + roof(np.sqrt(d2)) > 0
    new = np.where(inside, np.minimum(z, 0), 0).astype(np.float32)
    part = H[j0:j1, i0:i1]
    if rapid:
        G[j0:j1, i0:i1] |= new < part - .02
    np.minimum(part, new, out=part)


def mesh(H, G, xs, ys, thickness, tones):
    """Triangles with their colours, lit from the front left"""
    cell = xs[1] - xs[0]
    gone = H <= -thickness + 1e-4
    Z = np.maximum(H, -thickness)
    gy, gx = np.gradient(Z, cell)
    light = np.clip((gx * .45 + gy * .55 + .8) / np.sqrt(
        gx * gx + gy * gy + 1), 0, 1.2)
    top, first, last = (np.array(t, np.float32) for t in tones)
    deep = max(float(-Z.min()), 1e-6)
    k = np.clip(-Z / deep, 0, 1)[..., None]
    col = np.where(Z[..., None] > -1e-4, top, first + (last - first) * k)
    col[G] = RED
    col = np.clip(col * (.35 + .8 * light[..., None]), 0, 1)
    ny, nx = Z.shape
    v = np.empty((ny * nx, 7), np.float32)
    v[:, 0], v[:, 1] = np.tile(xs, ny), np.repeat(ys, nx)
    v[:, 2], v[:, 3:6], v[:, 6] = Z.ravel(), col.reshape(-1, 3), 1
    # a square goes through when its four corners do
    keep = ~(gone[:-1, :-1] & gone[1:, :-1] & gone[:-1, 1:] & gone[1:, 1:])
    a = (np.arange(ny - 1)[:, None] * nx + np.arange(nx - 1))[keep]
    index = np.stack((a, a + 1, a + nx + 1, a, a + nx + 1, a + nx), 1)
    # the sides of the stock
    sides = []
    base = len(v)
    for row, shade in ((np.arange(nx), .62), (np.arange(nx) + nx * (ny - 1),
                                              .45),
                       (np.arange(ny) * nx, .5),
                       (np.arange(ny) * nx + nx - 1, .72)):
        up = v[row].copy()
        up[:, 3:6] = first * shade
        down = up.copy()
        down[:, 2] = -thickness
        n = len(row)
        b = base + np.arange(n - 1)
        index = np.concatenate((index, np.stack(
            (b, b + 1, b + n + 1, b, b + n + 1, b + n), 1)))
        sides += [up, down]
        base += 2 * n
    out = Stock()
    out.vertices = np.concatenate((v, *sides))
    out.index = index.astype(np.uint32).ravel()
    out.gouges, out.through = int(G.sum()), int(gone.sum())
    out.cell = float(cell)
    return out


class Work(QThread):
    made = Signal(object)
    told = Signal(float)

    def __init__(self, path, c, thickness, tones):
        super().__init__()
        on = path.enabled.copy()
        if len(on) and path.kind[0] == RAPID:
            on[0] = False  # starts wherever the machine is
        self.data = path.seg[on], path.kind[on], dict(c), thickness
        self.tones = tones

    def run(self):
        seg, kind, c, thickness = self.data
        out = Stock()
        try:
            got = machine(seg, kind, c, thickness, told=self.told.emit,
                          stopped=self.isInterruptionRequested) \
                if len(seg) else None
            if got:
                out = mesh(*got, thickness, TONES[self.tones])
        except Exception:  # memory, odd values: no picture, nothing else
            import Utils
            Utils.addException()
        if not self.isInterruptionRequested():
            self.made.emit(out)
