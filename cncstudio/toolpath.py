# SPDX-License-Identifier: GPL-2.0-only
"""Segments of the program for the view and the checks."""
import numpy as np

from CNC import CNC

RAPID, CUT = 0, 1
MOVES = (1, 2, 3, 73, 81, 82, 83, 85, 86, 89)  # they cut
AXES = "XYZ"


class Toolpath:
    def __init__(self):
        self.clear()

    def clear(self):
        self.seg = np.zeros((0, 6), np.float32)    # x y z x y z
        self.kind = np.zeros(0, np.uint8)          # RAPID or CUT
        self.owner = np.zeros((0, 2), np.int32)    # block, line
        self.enabled = np.zeros(0, bool)
        self.minutes = 0.0
        self.tools = []
        self.errors = []
        self.words = set()
        self.maxSpindle = 0.0
        self.spindleFirst = True   # spindle on before the first cut
        self.feedFirst = True      # feed set before the first cut
        self.sinkingRapids = 0     # G0 in X/Y below Z0
        # Work zero (G54 is 1) the end of a segment refers to, by axis, and
        # 0 for the one active when the program starts
        self.frame = np.zeros((0, 3), np.uint8)

    def build(self, gcode):
        self.clear()
        cnc = gcode.cnc
        scope = gcode.previewScope()
        cnc.initPath(0, 0, 0)
        cnc.resetAllMargins()
        seg, kind, owner, enabled = [], [], [], []
        frames, frame, wcs = [], [0, 0, 0], 0
        spindle = feed = cutting = False
        for i, block in enumerate(gcode.blocks):
            block.resetPath()
            first = True
            for j, line in enumerate(block):
                try:
                    words = gcode.previewLine(line, scope)
                    if words is None:
                        block.addPath(None)
                        continue
                    cnc.motionStart(words)
                    xyz = cnc.motionPath()
                    cnc.motionEnd()
                    if block.enable:
                        wcs = zero(words) or wcs
                        for k, a in enumerate(AXES):
                            if any(w[0].upper() == a for w in words):
                                if cnc.g53:
                                    frame[k] = 0
                                elif cnc.absolute:
                                    frame[k] = wcs
                except Exception as e:
                    self.errors.append((i, j, line, str(e)))
                    block.addPath(None)
                    continue
                if block.enable:
                    for w in words:
                        c = w[0].upper()
                        if c in "GM":
                            self.words.add(c + (w[1:].lstrip("0") or "0"))
                            if c == "M" and w[1:].lstrip("0") in ("3", "4"):
                                spindle = True
                        elif c == "S":
                            try:
                                self.maxSpindle = max(self.maxSpindle,
                                                      float(w[1:]))
                            except ValueError:
                                pass
                        elif c == "F":
                            feed = True
                    if cnc.m6 and cnc.tool not in self.tools:
                        self.tools.append(cnc.tool)
                if not xyz or len(xyz) < 2:
                    block.addPath(None)
                    continue
                cnc.pathLength(block, xyz)
                cut = cnc.gcmd in (1, 2, 3)
                if cut:
                    block.pathMargins(xyz)
                    cnc.pathMargins(block)
                    if first:
                        block.startPath(cnc.x, cnc.y, cnc.z)
                        first = False
                if block.enable:
                    if cnc.gcmd in MOVES and not cutting:
                        cutting = True
                        self.spindleFirst, self.feedFirst = spindle, feed
                    if cnc.gcmd == 0:
                        self.sinkingRapids += any(
                            min(a[2], b[2]) < -1e-4 and
                            abs(a[0] - b[0]) + abs(a[1] - b[1]) > 1e-4
                            for a, b in zip(xyz, xyz[1:]))
                block.addPath(len(seg) + 1)
                for a, b in zip(xyz, xyz[1:]):
                    seg.append((*a, *b))
                    kind.append(RAPID if cnc.gcmd == 0 else CUT)
                    owner.append((i, j))
                    frames.append(tuple(frame))
                    enabled.append(block.enable)
            block.endPath(cnc.x, cnc.y, cnc.z)
        if seg:
            self.seg = np.array(seg, np.float32)
            self.kind = np.array(kind, np.uint8)
            self.owner = np.array(owner, np.int32)
            self.enabled = np.array(enabled, bool)
            self.frame = np.array(frames, np.uint8)
        self.minutes = cnc.totalTime

    def _bounds(self, mask):
        s = self.seg[mask]
        if not len(s):
            return None
        p = s.reshape(-1, 3)
        return p.min(0).astype(float), p.max(0).astype(float)

    def cutBounds(self):
        return self._bounds(self.enabled & (self.kind == CUT))

    def allBounds(self):
        """Cuts and rapids. The first rapid starts wherever the machine
        is, its start is not a position of the program."""
        s = self.seg[self.enabled]
        if not len(s):
            return None
        p = np.concatenate((
            s[:, 3:], self.seg[self.enabled & (self.kind == CUT)][:, :3]))
        return p.min(0).astype(float), p.max(0).astype(float)


    def reach(self, shifts):
        """As allBounds, each move with its own work zero. shifts: number of
        a zero: its distance to the active one"""
        p = self.seg[self.enabled][:, 3:].astype(float)
        if not len(p):
            return None
        table = np.zeros((7, 3))
        for k, d in shifts.items():
            table[k] = d
        f = self.frame[self.enabled]
        p += np.stack([table[f[:, a], a] for a in range(3)], 1)
        return p.min(0), p.max(0)

    def zeros(self):
        """Numbers of the work zeros the program names"""
        return sorted(set(self.frame[self.enabled].ravel().tolist()) - {0})


def zero(words):
    """1 to 6 for G54 to G59, or 0"""
    for w in words:
        if w[0] in "Gg":
            try:
                n = float(w[1:])
            except ValueError:
                continue
            if n in (54, 55, 56, 57, 58, 59):
                return int(n) - 53
    return 0


def reported(axis):
    """Travel GRBL reports, None before"""
    try:
        return float(CNC.vars.get("grbl_" + dict(x="130", y="131",
                                                 z="132")[axis]))
    except (TypeError, ValueError):
        return None


profile = False  # a machine of the library is chosen


def travel(axis):
    """Travel of the machine: the shorter of the profile and of GRBL"""
    value, own = reported(axis), float(getattr(CNC, "travel_" + axis))
    if value is None:
        return own
    return min(value, own) if profile else value
