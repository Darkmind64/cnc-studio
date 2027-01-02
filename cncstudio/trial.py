# SPDX-License-Identifier: GPL-2.0-only
"""Trials on the machine before a program: the way around it, in the air, and
a touch of the work where the program first enters it."""
import math
import re

import numpy as np
from CNC import CNC

from .i18n import N, T
from .toolpath import CUT

BOX, SHAPE = "box", "shape"
DEEPEST = 0.2   # mm, a touch only leaves a mark
PLUNGE = 60.0   # mm/min at the most
SPINUP = 4      # s


def around(path, kind=BOX):
    """Points of the way around what is cut, closed: its rectangle, or its
    shape as a string tight around it"""
    box = path.cutBounds()
    if box is None:
        return []
    (x0, y0, _a), (x1, y1, _b) = box
    points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if kind == SHAPE:
        from shapely.geometry import MultiPoint
        s = path.seg[path.enabled & (path.kind == CUT)]
        hull = MultiPoint(np.unique(np.concatenate(
            (s[:, :2], s[:, 3:5])).astype(float).round(3), axis=0)
            ).convex_hull
        if hull.geom_type == "Polygon":
            points = list(hull.simplify(.05).exterior.coords)[:-1]
    # from the corner nearest to the work zero
    i = min(range(len(points)), key=lambda i: math.hypot(*points[i]))
    points = points[i:] + points[:i]
    return [(float(x), float(y)) for x, y in [*points, points[0]]]


def trace(engine, kind, height, feed):
    """Spindle stopped, at a height above the work zero. Goes there high
    enough, comes down at the first point only"""
    points = around(engine.path, kind)
    if not points:
        return False
    # the highest of the relief, if it was probed: never under the height
    if engine.mapDone():
        height += max(0.0, *(p[2] for p in engine.gcode.probe.points))
    height = min(height, engine.ceiling())
    box = (np.array([*np.min(points, 0), height]),
           np.array([*np.max(points, 0), height]))
    beyond = engine.outside(*box)
    if beyond:
        engine.sig.failed.emit(T("Le parcours sort de la course",
                                 "The way leaves the travel"),
                               ", ".join(beyond))
        return False
    up = max(engine.safeZ(), height)
    lines = ["G90G21G94", "M5"]
    if CNC.vars["wz"] < up:
        lines.append(f"G0Z{up:.3f}")
    lines.append(f"G0X{points[0][0]:.3f}Y{points[0][1]:.3f}")
    lines.append(f"G1Z{height:.3f}F{min(feed, 300):.0f}")
    lines += [f"G1X{x:.3f}Y{y:.3f}F{feed:.0f}" for x, y in points[1:]]
    lines.append(f"G0Z{up:.3f}")
    engine.job = "trace"
    engine.submit(lines, job=True)
    return True


def contact(path):
    """Where the program first goes under the work zero, and how deep it goes
    there: x, y, z. None if it never does"""
    s = path.seg[path.enabled & (path.kind == CUT)].astype(float)
    under = np.nonzero(s[:, 5] < -1e-4)[0]
    if not len(under):
        return None
    i = int(under[0])
    x0, y0, z0, x1, y1, z1 = s[i]
    if z0 > 0:  # a slope: where it crosses the surface
        t = z0 / (z0 - z1)
        x, y = x0 + t * (x1 - x0), y0 + t * (y1 - y0)
    else:
        x, y = x0, y0
    # down to the end of the plunge
    while i + 1 < len(s) and s[i + 1][5] < z1 - 1e-6 \
            and math.hypot(s[i + 1][3] - x, s[i + 1][4] - y) < 1e-3:
        i += 1
        z1 = s[i][5]
    return x, y, z1


def rpm(engine):
    """The speed of the program, or the one of the cutter"""
    for b in engine.gcode.blocks:
        if b.enable:
            for line in b:
                m = re.search(r"S(\d+(?:\.\d+)?)", re.sub(
                    r"\(.*?\)|;.*", "", str(line)), re.I)
                if m and float(m[1]) > 0:
                    return float(m[1])
    return float(engine.library.cutter().get("rpm") or 0)


class Touch:
    """What a touch does, before it does it"""

    def __init__(self, engine):
        self.engine, self.problem = engine, ""
        e = engine
        at = contact(e.path)
        if at is None:
            self.problem = T(
                "Le programme ne descend jamais sous le zéro Z.",
                "The program never goes under the Z zero.")
            return
        named = e.path.zeros()
        if [n for n in named if f"G{53 + n}" != CNC.vars["WCS"]]:
            self.problem = T(
                "Le programme utilise un autre zéro pièce que celui qui est "
                "actif.", "The program uses another work zero than the active "
                "one.")
            return
        self.x, self.y, self.deep = at[0], at[1], max(at[2], -DEEPEST)
        self.whole = self.deep == at[2]
        self.z = self.deep + e.relief(self.x, self.y)
        self.rpm = rpm(e)
        if not self.rpm:
            self.problem = T("Aucune vitesse de broche n'est définie.",
                             "No spindle speed is set.")
            return
        self.up = e.safeZ()
        if self.up < self.z + .5:
            self.problem = T(
                "Pas assez de place au-dessus de la pièce pour remonter.",
                "Not enough room above the work to go up again.")
            return
        box = (np.array([min(self.x, 0), min(self.y, 0), self.z]),
               np.array([max(self.x, 0), max(self.y, 0), self.up]))
        beyond = e.outside(*box)
        if beyond:
            self.problem = T("Sort de la course : ", "Leaves the travel: ") \
                + ", ".join(beyond)

    def text(self):
        depth = T(f"{-self.deep:.2f} mm, comme le programme",
                  f"{-self.deep:.2f} mm, as the program") if self.whole \
            else T(f"{-self.deep:.2f} mm au lieu de la passe entière",
                   f"{-self.deep:.2f} mm instead of the whole pass")
        return N(T(
            f"La broche tourne à {self.rpm:.0f} tr/min, la fraise va en "
            f"X {self.x:.2f} Y {self.y:.2f}, descend de {depth}, remonte, "
            "s'arrête, puis revient à X0 Y0.\n\nVérifiez la fraise, les "
            "brides et le capot.",
            f"The spindle turns at {self.rpm:.0f} rpm, the cutter goes to "
            f"X {self.x:.2f} Y {self.y:.2f}, down by {depth}, up again, stops "
            "and comes back to X0 Y0.\n\nCheck the cutter, the clamps and the "
            "cover."))

    def lines(self):
        near = min(self.z + 1.0, self.up)
        feed = min(PLUNGE, self.engine.library.cutter().get("feedz")
                   or PLUNGE)
        return ["G90G21G94", *(
            [f"G0Z{self.up:.3f}"] if CNC.vars["wz"] < self.up else []),
            f"M3S{self.rpm:.0f}", f"G4P{SPINUP}",
            f"G0X{self.x:.3f}Y{self.y:.3f}", f"G0Z{near:.3f}",
            f"G1Z{self.z:.3f}F{feed:.0f}", "G4P0.3",
            f"G0Z{self.up:.3f}", "M5", "G0X0Y0"]

    def run(self):
        self.engine.job = "touch"
        self.engine.submit(self.lines(), job=True)


def nudge(engine, d):
    """Raises the Z zero by d, or lowers it, without a move"""
    w = CNC.vars["wz"] - d - engine.relief(CNC.vars["wx"], CNC.vars["wy"])
    engine.setZero("z", w)

