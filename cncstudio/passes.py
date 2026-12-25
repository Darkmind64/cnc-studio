# SPDX-License-Identifier: GPL-2.0-only
"""Printed circuit: one program for each cutter, from the files of KiCad."""
import os
import re

import fileformats
from CNC import CNC
from GCode import Block

from . import library
from .i18n import N, T

COPPER, OUTLINE, DRILL = "copper", "outline", "drill"


def findFiles(folder, back=False):
    """Copper, outline and drill files of a KiCad plot folder"""
    names = sorted(os.listdir(folder))
    side = "B" if back else "F"

    def find(*patterns):
        for p in patterns:
            for n in names:
                if re.search(p, n, re.I):
                    return os.path.join(folder, n)
        return ""
    return {
        COPPER: find(rf"[-_.]{side}[._]Cu\.g\w+$",
                     r"\.gbl$" if back else r"\.gtl$"),
        OUTLINE: find(r"Edge[._]Cuts\.g\w+$", r"\.gm1$", r"\.gko$"),
        DRILL: find(r"(?<!N)PTH\.drl$", r"\.drl$", r"\.xln$"),
    }


def blocksOf(filename, diameter):
    """Blocks a file gives, without header and footer"""
    from GCode import GCode
    part = GCode()
    CNC.vars["diameter"] = diameter
    fileformats.find(filename, "import").load(part, filename)
    return [b for b in part.blocks if b.name() not in ("Header", "Footer")]


class Pass:
    def __init__(self, title, cutter, blocks, kind):
        self.title, self.cutter, self.kind = title, cutter, kind
        self.blocks = blocks  # (name, enabled, lines)
        self.done = False


class Builder:
    """Runs the tools of the engine on the engine's own program, and takes
    the result of each cutter apart"""

    def __init__(self, engine, back=False):
        self.engine, self.back = engine, back
        self.box = None
        self.notes = []

    # Board corner at X0 Y0, turned over for the back side
    def place(self):
        e = self.engine
        g = e.gcode
        items = [(i, None) for i, b in enumerate(g.blocks)
                 if b.name() not in ("Header", "Footer")]
        x0, y0, x1, _y1 = self.box
        if self.back:
            g.scaleLines(items, -1.0, 1.0)
            x0 = -x1
        g.moveLines(items, -x0, -y0)

    def measure(self, blocks):
        self.load(blocks)
        lo, hi = self.engine.path.cutBounds()
        self.box = lo[0], lo[1], hi[0], hi[1]

    def load(self, blocks, enable=None):
        e = self.engine
        g = e.gcode
        g.init()
        g.headerFooter()
        g.insBlocks(1, blocks, "Import")
        if enable:
            for b in g.blocks[1:-1]:
                b.enable = enable(b)
        e.previewCount = None
        e.editor.blocks = [i for i, b in enumerate(g.blocks)
                           if 0 < i < len(g.blocks) - 1 and b.enable]
        e.refresh()

    def run(self, name, **values):
        e = self.engine
        tool = e.tools[name]
        old = dict(tool.values)
        for k, v in values.items():
            tool[k] = v
        before = len(e.gcode.undoredo.undoList)
        try:
            tool.execute(e)
        finally:
            tool.values.clear()
            tool.values.update(old)
        e.refresh()
        if len(e.gcode.undoredo.undoList) <= before:
            raise RuntimeError(T(f"L'outil {name} n'a rien produit",
                                 f"The tool {name} gave nothing"))

    def take(self, title, cutter, kind):
        g = self.engine.gcode
        return Pass(title, cutter, [
            (b.name(), b.enable, list(b)) for b in g.blocks
            if b.enable or b.operationTest("tab")], kind)

    def build(self, files, engraver, depth, outliner, thickness, tabs):
        stock = CNC.vars["thickness"], CNC.vars["surface"]
        CNC.vars.update(thickness=thickness + 0.5, surface=0.0)
        try:
            return self._build(files, engraver, depth, outliner, thickness,
                               tabs)
        finally:
            CNC.vars.update(thickness=stock[0], surface=stock[1])

    def _build(self, files, engraver, depth, outliner, thickness, tabs):
        lib = self.engine.library
        out = []
        if not files.get(COPPER):
            raise ValueError(T("Choisissez au moins la couche de cuivre.",
                               "Choose at least the copper layer."))
        outline = (blocksOf(files[OUTLINE], 0.1) if files.get(OUTLINE)
                   else None)
        lib.apply(engraver)
        wide = library.width(engraver, depth)
        copper = blocksOf(files[COPPER], wide)
        self.measure(outline or [b for b in copper if "copper" in b.name()])

        # --- engraving: between the copper of the tracks
        self.load(copper, lambda b: "isolation" in b.name())
        if not self.engine.editor.blocks:
            raise ValueError(T("Aucune isolation trouvée dans ce fichier.",
                               "No isolation found in this file."))
        self.place()
        self.run("Cut", surface=0.0, depth=-depth, stepz=depth,
                 strategy="flat")
        out.append(self.take(T("Gravure des pistes", "Track engraving"),
                             engraver, COPPER))

        # --- drilling: a pass for each diameter
        if files.get(DRILL):
            for b in blocksOf(files[DRILL], 0.8):
                m = re.search(r" D([\d.]+)", b.name())
                size = float(m[1]) if m else 0.8
                if b.name().endswith("slots"):
                    self.notes.append(N(T(
                        f"Trous oblongs de {size:g} mm non traités : à "
                        "faire à la main.", f"Slots of {size:g} mm left "
                        "out: to be done by hand.")))
                    continue
                c = lib.drillFor(size)
                lib.apply(c)
                self.load([b])
                self.place()
                self.run("Drill", mode="center", depth=-thickness - 0.2,
                         peck=c["stepz"], distance="", number="", dwell="",
                         power="")
                out.append(self.take(N(T(f"Perçage {size:g} mm",
                                         f"Drilling {size:g} mm")),
                                     c, DRILL))

        # --- cut-out: holes of the board first, its outside last
        if outline:
            lib.apply(outliner)
            self.load(outline)
            self.place()
            self.split()
            if tabs:
                self.run("Tabs", ntabs=tabs, dtabs=0.0, z="",
                         thick=min(0.6, thickness / 2), dx=1.5)
            self.selectPaths()
            self.run("Cut", surface=0.0, depth=-thickness - 0.1,
                     stepz=outliner["stepz"], strategy="flat",
                     islandsLeave=1, islandsSelectedOnly=0)
            out.append(self.take(T("Découpe de la carte", "Board cut-out"),
                                 outliner, OUTLINE))
        lib.apply()
        return out

    def selectPaths(self):
        g = self.engine.gcode
        self.engine.editor.blocks = [
            i for i, b in enumerate(g.blocks)
            if b.enable and 0 < i < len(g.blocks) - 1]

    def split(self):
        """Offsets the inner contours inwards and the largest outwards"""
        e = self.engine
        g = e.gcode
        paths = [p for i in e.editor.blocks for p in g.toPath(i)]

        def area(p):
            x0, y0, x1, y1 = p.bbox()
            return (x1 - x0) * (y1 - y0)
        paths.sort(key=area)
        done = []
        for p, side in [(p, "inside") for p in paths[:-1]] + [
                (paths[-1], "outside")]:
            b = Block(T("Contour", "Outline") if side == "outside"
                      else T("Ouverture", "Opening"))
            b.extend(g.fromPath(p))
            self.load([b])
            self.run("Profile", endmill="", direction=side, offset=0.0,
                     overcut=0, pocket=0)
            done += [x for x in g.blocks[1:-1] if x.enable]
        self.load(done)
        # tabs only hold the board, on the outside contour
        e.editor.blocks = [len(g.blocks) - 2]


def show(engine, p):
    """Loads a pass as the program, the relief is kept"""
    g = engine.gcode
    engine.library.apply(p.cutter)
    g.init()
    for name, enable, lines in p.blocks:
        b = Block(name)
        b.enable = enable
        b.extend(lines)
        g.blocks.append(b)
    engine.previewCount = None
    engine.editor.selectAll()
    engine.refresh()


def keep(engine, p):
    """Keeps the changes made to a pass"""
    p.blocks = [(b.name(), b.enable, list(b)) for b in engine.gcode.blocks]
