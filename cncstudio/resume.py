# SPDX-License-Identifier: GPL-2.0-only
"""Starts an interrupted program again from one of its lines.

The place is found from the last position, not from the lines the machine had
accepted: it keeps several in advance and forgets them on a STOP. It is also
written to disk while machining, for a power cut."""
import copy
import hashlib
import json
import os
import re
import time

import numpy as np

import Utils
from CNC import CNC

from .i18n import T
from .toolpath import CUT

BACK = 60    # lines searched before the last one accepted
NEAR = 0.3   # mm
# What a restart can't restore
LOST = {"G92", "G92.1", "G10", "G43", "G43.1", "G43.2", "G28", "G30", "G53",
        "G93", "G95"}


def signature(gcode):
    h = hashlib.sha1()
    for b in gcode.blocks:
        h.update(f"\0{int(bool(b.enable))}".encode())
        for line in b:
            h.update(str(line).encode("utf-8", "replace") + b"\n")
    return h.hexdigest()


def cuts(path):
    """(block, line) of the cutting lines, in order, and their segments"""
    on = np.flatnonzero(path.enabled & (path.kind == CUT))
    if not len(on):
        return [], []
    own = path.owner[on]
    new = np.r_[True, np.any(own[1:] != own[:-1], axis=1)]
    first = np.flatnonzero(new)
    return ([tuple(map(int, own[i])) for i in first],
            [on[a:b] for a, b in zip(first, [*first[1:], len(on)])])


def locate(engine, at, position):
    """Index in cuts() of the line being cut when the machine stopped"""
    rows, segs = cuts(engine.path)
    if not rows:
        return None
    last = max((i for i, r in enumerate(rows) if at and r <= tuple(at)),
               default=0)
    x, y, z = position
    p = np.array((x, y, z - engine.relief(x, y)))
    best = None
    for i in range(last, max(-1, last - BACK), -1):
        s = engine.path.seg[segs[i]].astype(float)
        a, d = s[:, :3], s[:, 3:] - s[:, :3]
        n = np.maximum((d * d).sum(1), 1e-12)
        t = np.clip(((p - a) * d).sum(1) / n, 0, 1)
        far = float(np.sqrt((((a + d * t[:, None]) - p) ** 2).sum(1)).min())
        if best is None or far < best[0] - 1e-3:
            best = far, i
    # between two cuts, or not found: earlier, cutting air does no harm
    return best[1] if best[0] <= NEAR else max(0, last - 25)


class State:
    """What the machine has to be told before a line: modes and position"""

    def __init__(self, gcode, block, line):
        self.words, self.lost = {}, set()
        self.S, self.spindle, self.coolant = None, None, []
        cnc = copy.copy(gcode.cnc)
        cnc.initPath(0, 0, 0)
        scope = gcode.previewScope()
        self.explicit = True
        for i, b in enumerate(gcode.blocks[:block + 1]):
            if not b.enable:
                continue
            for j, text in enumerate(b):
                here = (i, j) == (block, line)
                if i == block and j > line:
                    break
                words = gcode.previewLine(text, scope)
                if words is None:
                    if str(text).strip().startswith("%") and not here \
                            and not re.match(r"%(wait|\s*$)", str(text)):
                        self.lost.add(str(text).strip())
                    continue
                if here:
                    self.explicit = any(re.fullmatch(
                        r"G0*(\d|8\d)(\.\d)?", w, re.I) and float(w[1:]) in
                        (0, 1, 2, 3, 81, 82, 83, 85, 86, 89) for w in words)
                    self.start = cnc.x, cnc.y, cnc.z
                    self.keep(cnc)
                    return
                if "[" in str(text):
                    self.lost.add(str(text).strip())
                self.follow(words)
                cnc.motionStart(words)
                cnc.motionPath()
                cnc.motionEnd()
        raise ValueError("line not found")

    def keep(self, cnc):
        self.motion = cnc.gcmd
        self.absolute, self.unit = cnc.absolute, cnc.unit
        self.feed = cnc.feed

    def follow(self, words):
        for w in words:
            c, v = w[0].upper(), w[1:].lstrip("0") or "0"
            if c == "S":
                self.S = w[1:]
            elif c == "M" and v in "345" and v:
                self.spindle = None if v == "5" else v
            elif c == "M" and v in "789" and v:
                self.coolant = [] if v == "9" else [*self.coolant, v]
            elif c == "G":
                name = "G" + v
                if name in LOST:
                    self.lost.add(name)
                for group in (("17", "18", "19"), ("20", "21"),
                              ("90", "91"), ("61", "64"),
                              ("90.1", "91.1"), ("98", "99"),
                              ("54", "55", "56", "57", "58", "59")):
                    if v in group:
                        self.words[group[0]] = name


def number(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def job(engine, block, line):
    """Copy of the program that begins at a line, and the shift of its lines
    in that block"""
    g = engine.gcode
    st = State(g, block, line)
    if st.lost:
        raise ValueError(T(
            "Une commande placée avant cette ligne ne peut pas être "
            "rétablie : ", "A command before this line can't be restored: ")
            + ", ".join(sorted(st.lost)[:3]))
    x, y, z = st.start
    top = engine.safeZ()
    box = engine.path.allBounds()
    if box:
        top = max(top, min(float(box[1][2]), engine.ceiling()))
    lead = ["G21G90G17G94"]
    if "54" in st.words:
        lead.append(st.words["54"])
    lead.append(f"G0Z{number(top)}")
    if st.spindle:
        lead += [f"M{st.spindle}" + (f"S{st.S}" if st.S else ""), "G4P3"]
    lead += [f"M{c}" for c in dict.fromkeys(st.coolant)]
    lead.append(f"G0X{number(x)}Y{number(y)}")
    air = min(top, max(z, 0.0) + 0.5)
    lead.append(f"G0Z{number(air)}")
    if z < air:
        lead.append(f"G1Z{number(z)}"
                    f"F{number(abs(float(CNC.vars['cutfeedz'])) or 60)}")
    feed = st.feed or float(CNC.vars["cutfeed"])
    lead.append(f"G1F{number(feed)}")
    lead += [st.words[k] for k in ("17", "61", "90.1", "98")
             if k in st.words and st.words[k] != "G17"]
    if st.words.get("20") == "G20":
        lead.append("G20")
    if not st.absolute:
        lead.append("G91")
    first = str(g.blocks[block][line])
    if not st.explicit and st.motion is not None:
        first = f"G{st.motion} {first}"
    out = copy.copy(g)
    out.blocks = []
    for i, b in enumerate(g.blocks):
        c = copy.copy(b)
        if i < block:
            c.enable = False
        elif i == block:
            c[:] = [*lead, first, *b[line + 1:]]
        out.blocks.append(c)
    return out, line - len(lead)


class Memory:
    """The interrupted program, also on disk"""

    def __init__(self, engine):
        self.engine = engine
        self.path = os.path.join(Utils.configDir, "resume.json")
        self.data, self.saved = None, 0.0
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            block, line = map(int, d["at"])
            x, y, z = map(float, d["position"])
            self.data = dict(file=str(d["file"]), key=str(d["key"]),
                             at=[block, line], position=[x, y, z],
                             done=float(d["done"]), when=int(d["when"]))
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            pass

    def begin(self):
        self.key = signature(self.engine.gcode)
        self.forget()

    def note(self, disk=True):
        e = self.engine
        cur = e.current()
        if cur is None:
            return
        self.data = dict(
            file=os.path.abspath(e.gcode.filename) if e.gcode.filename
            else "", key=self.key, at=list(cur),
            position=[float(CNC.vars["w" + a]) for a in "xyz"],
            done=round(min(1.0, e.progress()), 3), when=int(time.time()))
        self.saved = time.time()
        if disk:
            tmp = self.path + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.data, f)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
            except OSError:
                pass  # the machining goes on without it

    def forget(self):
        self.data = None
        try:
            os.remove(self.path)
        except OSError:
            pass

    def matches(self):
        return bool(self.data) and bool(self.engine.path.seg.size) \
            and self.data["key"] == signature(self.engine.gcode)
