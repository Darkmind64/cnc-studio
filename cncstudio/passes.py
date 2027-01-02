# SPDX-License-Identifier: GPL-2.0-only
"""Printed circuit: one program for each cutter, from the files of KiCad."""
import copy
import math
import os
import re

import fileformats.gerber
from CNC import CNC
from GCode import Block

from . import cutters, library
from .i18n import N, T

COPPER, OUTLINE, DRILL = "copper", "outline", "drill"
BOARD = "fr4"  # material of a circuit, whatever the one chosen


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
        DRILL: drills(folder),
    }


HOLES = re.compile(r"^(.*?)(?:[-_. ]?(N?PTH))?\.(drl|xln)$", re.I)


def drills(folder, first=""):
    """The drill files of a board: KiCad may part the plated holes from the
    others. first: the one chosen"""
    rows = [(m[1].lower(), (m[2] or "").upper(), n)
            for n in sorted(os.listdir(folder)) if (m := HOLES.match(n))]
    # the most complete first
    order = sorted(rows, key=lambda r: (r[2] != first, not r[2].lower(
        ).endswith(".drl"), ("PTH", "", "NPTH").index(r[1])))
    if not order:
        return []
    base, kind, name = order[0]
    other = {"PTH": ("NPTH",), "": ("NPTH",), "NPTH": ("PTH", "")}[kind]
    more = next((r[2] for k in other for r in rows
                 if r[:2] == (base, k)), None)
    return [os.path.join(folder, n) for n in (name, more) if n]


CLEARING = "Dégagement", "Clearing"  # blocks of the cuts added


def added(name):
    """A block of the cuts beside the first one"""
    return name.startswith(CLEARING)


def blocksOf(filename, diameter):
    """Blocks a file gives, without header and footer"""
    from GCode import GCode
    part = GCode()
    CNC.vars["diameter"] = diameter
    # the cut halfway between the tracks is not used here, and is slow
    gerber = fileformats.gerber
    voronoi, gerber.voronoiPaths = gerber.voronoiPaths, lambda *_a, **_k: []
    try:
        fileformats.find(filename, "import").load(part, filename)
    finally:
        gerber.voronoiPaths = voronoi
    return [b for b in part.blocks if b.name() not in ("Header", "Footer")]


class Pass:
    def __init__(self, title, cutter, blocks, kind):
        self.title, self.cutter, self.kind = title, cutter, kind
        self.blocks = blocks  # (name, enabled, lines)
        self.edited = False  # by hand
        self.done = False


class Builder:
    """Runs the tools of the engine on the engine's own program, and takes
    the result of each cutter apart"""

    def __init__(self, engine, back=False):
        self.engine, self.back = engine, back
        self.box = None
        self.warned = []  # about the engraving
        self.notes = []  # about the other passes
        self.bridges = []  # zones where two tracks stay joined
        self.copper = None  # (tracks, other copper left on the board)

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

    def build(self, files, engraver, depth, outliner, thickness, tabs,
              clear=0.0, engraving=True, rest=True):
        """clear: copper removed around the tracks, in mm. 0: one cut.
        engraving, rest: what to make, the engraving is always the first"""
        stock = CNC.vars["thickness"], CNC.vars["surface"]
        CNC.vars.update(thickness=thickness + 0.5, surface=0.0)
        try:
            return self._build(files, engraver, depth, outliner, thickness,
                               tabs, clear, engraving, rest)
        finally:
            CNC.vars.update(thickness=stock[0], surface=stock[1])

    def _build(self, files, engraver, depth, outliner, thickness, tabs,
               clear, engraving, rest):
        lib = self.engine.library
        out = []
        if not files.get(COPPER):
            raise ValueError(T("Choisissez au moins la couche de cuivre.",
                               "Choose at least the copper layer."))
        outline = (blocksOf(files[OUTLINE], 0.1) if files.get(OUTLINE)
                   else None)
        lib.apply(engraver)
        wide = cutters.width(engraver, depth)
        copper = blocksOf(files[COPPER], wide)
        self.measure(outline or [b for b in copper if "copper" in b.name()])
        if engraving:
            out.append(self.engrave(copper, outline, engraver, depth, wide,
                                    clear))
        if rest:
            out += self.others(files, outline, outliner, thickness, tabs)
        lib.apply()
        return out

    # --- engraving: between the copper of the tracks
    def engrave(self, copper, outline, engraver, depth, wide, clear):
        tracks = self.close([b for b in copper if "copper" in b.name()],
                            wide)
        board = None
        if outline:
            from . import fit
            # moved in place: the cut-out moves its own later
            self.load(copy.deepcopy(outline))
            self.place()
            self.engine.refresh()
            board = fit.evenOdd(fit.shapes(self.engine,
                                           self.engine.editor.blocks))
        self.copper = left(tracks, wide, clear, board)
        self.load(copper, lambda b: "isolation" in b.name())
        if not self.engine.editor.blocks:
            raise ValueError(T("Aucune isolation trouvée dans ce fichier.",
                               "No isolation found in this file."))
        self.place()
        self.run("Cut", surface=0.0, depth=-depth, stepz=depth,
                 strategy="flat")
        made = self.take(T("Gravure des pistes", "Track engraving"),
                         engraver, COPPER)
        if cuts(wide, clear) > 1 and tracks:
            x0, y0, x1, y1 = self.box
            rows = made.blocks
            # before the footer: it stops the spindle
            i = next((i for i, b in enumerate(rows) if b[0] == "Footer"),
                     len(rows))
            rows[i:i] = widen(
                tracks, wide, clear, depth, engraver,
                (x1 - x0, y1 - y0) if outline else None)
            self.load([])
            self.engine.gcode.init()
        return made

    def others(self, files, outline, outliner, thickness, tabs):
        lib, out = self.engine.library, []
        # --- drilling: a pass for each diameter
        if files.get(DRILL):
            slots, holes = [], {}
            for b in (b for f in files[DRILL] for b in blocksOf(f, 0.8)):
                m = re.search(r" D([\d.]+)", b.name())
                size = float(m[1]) if m else 0.8
                if b.name().endswith("slots"):
                    slots.append((size, b))
                else:
                    holes.setdefault(size, []).append(b)
            for size, blocks in holes.items():
                c = lib.suited(lib.drillFor(size), BOARD)
                lib.apply(c)
                self.load(blocks)
                self.place()
                self.run("Drill", mode="center", depth=-thickness - 0.2,
                         peck=c["stepz"], distance="", number="", dwell="",
                         power="")
                out.append(self.take(N(T(f"Perçage {size:g} mm",
                                         f"Drilling {size:g} mm")),
                                     c, DRILL))
            out += self.slots(slots, thickness)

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
        return out

    def close(self, copper, wide):
        """Tracks closer than the width engraved"""
        from . import fit
        if not copper:
            return []
        self.load(copper)
        self.place()
        self.engine.refresh()  # where they are now
        tracks = fit.shapes(self.engine, self.engine.editor.blocks)
        self.bridges, least = fit.tooClose(tracks, wide)
        if self.bridges:
            self.warned.append(N(T(
                f"{len(self.bridges)} endroit(s) où des pistes sont plus "
                f"proches ({least:.2f} mm) que la largeur gravée "
                f"({wide:.2f} mm) : elles resteraient reliées. Ils sont en "
                "rouge sur la vue. Gravez moins profond ou prenez une pointe "
                "plus fine.",
                f"{len(self.bridges)} place(s) where tracks are closer "
                f"({least:.2f} mm) than the width engraved ({wide:.2f} mm): "
                "they would stay joined. They are red in the view. Engrave "
                "less deep or take a thinner bit.")))
        return tracks

    # Slots: the largest cutter that goes in, the widest slots first
    def slots(self, slots, thickness):
        lib = self.engine.library
        mills = sorted((lib.suited(c, BOARD) for c in lib.cutters
                        if c["kind"] == library.MILL
                        and cutters.general(c)),
                       key=lambda c: -c["diameter"])
        by = {}
        for size, b in slots:
            c = next((c for c in mills if c["diameter"] <= size + 0.011),
                     None)
            if c is None:
                self.notes.append(N(T(
                    f"Trous oblongs de {size:g} mm non usinés : ajoutez une "
                    "fraise droite de ce diamètre ou plus fine.",
                    f"Slots of {size:g} mm not machined: add an end mill of "
                    "this diameter or thinner.")))
                continue
            by.setdefault(c["name"], (c, []))[1].append(b)
        out = []
        for c, blocks in by.values():
            lib.apply(c)
            self.load(blocks)
            self.place()
            e = self.engine
            made = []
            for i in list(e.editor.blocks):
                on = (e.path.owner[:, 0] == i) & (e.path.kind == 1)
                for ring in chains(e.path.seg[on][:, [0, 1, 3, 4]]):
                    b = Block(T("Trou oblong", "Slot"))
                    b.extend(slot(ring, c, thickness + 0.2))
                    made.append(b)
            self.load(made)
            out.append(self.take(N(T(
                f"Trous oblongs, fraise {c['diameter']:g} mm",
                f"Slots, {c['diameter']:g} mm mill")), c, DRILL))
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


def cuts(wide, clear):
    """Cuts side by side needed for a width, each over the one before"""
    return 1 + max(0, math.ceil((clear - wide) / (0.7 * wide) - 0.01))


def left(tracks, wide, clear, board=None):
    """Copper of the tracks, and the rest of it the engraving leaves"""
    from shapely.geometry import box

    from . import fit
    copper = fit.evenOdd(tracks)
    if copper.is_empty:
        return None
    first = copper.buffer(wide / 2)
    gone = first.boundary.buffer(wide / 2)
    far = max(clear, wide)
    if far > wide:
        gone = gone.union(copper.buffer(far).difference(first))
    if board is None or board.is_empty:
        board = box(*copper.buffer(far + 2).bounds)
    return copper, board.difference(gone).difference(copper)


def rings(tracks, wide, clear, board=None):
    """Paths of the cutter that take the copper away around the tracks, up to
    clear mm, beside the first cut. Each one runs at the same distance of all
    the copper to keep: where two tracks are close, it stops instead of
    touching the other one. A list of lists, the nearest first"""
    from shapely.geometry import box
    from shapely.ops import unary_union

    from . import fit
    copper, r = fit.evenOdd(tracks), wide / 2

    def lines(at):
        g = copper.buffer(at, quad_segs=12).simplify(.004).boundary
        if board:
            g = g.intersection(box(0, 0, *board))
        return g

    def paths(g):
        from shapely.ops import linemerge
        g = linemerge(g) if g.geom_type == "MultiLineString" else g
        return [list(q.coords) for q in getattr(g, "geoms", [g])
                if q.geom_type == "LineString" and q.length > .01]
    n = max(1, cuts(wide, clear) - 1)
    step = (clear - wide) / n
    at = [r + 0.005 + k * step for k in range(n + 1)]
    out = [lines(a) for a in at]
    done = unary_union([g.buffer(r) for g in out])
    rows = [paths(g) for g in out[1:]]
    # threads of copper left between two cuts that met: again, halfway
    left = copper.buffer(clear - .01).difference(copper).difference(done)
    left = [p for p in fit.parts(left.buffer(-.002)) if p.area > 1e-4]
    if left:
        zone = unary_union(left).buffer(r)
        rows.append([p for a in at[:-1] for p in paths(
            lines(a + step / 2).intersection(zone))])
    return [row for row in rows if row]


def widen(tracks, wide, clear, depth, c, board):
    """Blocks of the other cuts around the tracks"""
    down, cut = CNC.fmt("f", c["feedz"]), CNC.fmt("f", c["feed"])
    out, here = [], (0.0, 0.0)
    for k, row in enumerate(rings(tracks, wide, clear, board), 1):
        lines, left = [], list(row)
        while left:
            def away(p):
                ends = p if p[0] == p[-1] else (p[0], p[-1])
                return min(math.dist(here, q) for q in ends)
            i = min(range(len(left)), key=lambda i: away(left[i]))
            p = left.pop(i)
            if p[0] == p[-1]:
                j = min(range(len(p) - 1), key=lambda j: math.dist(
                    here, p[j]))
                p = p[j:-1] + p[:j + 1]
            elif math.dist(here, p[-1]) < math.dist(here, p[0]):
                p = p[::-1]
            lines += [CNC.zsafe(), CNC.grapid(x=p[0][0], y=p[0][1]),
                      f"{CNC.gline(z=-depth)} {down}"]
            lines += [CNC.gline(x=x, y=y) + (f" {cut}" if j == 0 else "")
                      for j, (x, y) in enumerate(p[1:])]
            here = p[-1]
        out.append((N(f"{T(*CLEARING)} {k}"), True,
                    [*lines, CNC.zsafe()]))
    return out


def chains(seg):
    """Points of the outlines a list of segments x0 y0 x1 y1 makes"""
    out = []
    for x0, y0, x1, y1 in seg.astype(float):
        if not out or math.hypot(out[-1][-1][0] - x0,
                                 out[-1][-1][1] - y0) > 1e-3:
            out.append([(x0, y0)])
        out[-1].append((x1, y1))
    return [c for c in out if len(c) > 3]


def slot(outline, c, depth):
    """Clears a slot from its outline: rings from the inside out, in passes"""
    from shapely.geometry import LineString, Polygon
    shape, r, rings = Polygon(outline).buffer(0), c["diameter"] / 2, []

    def level(at):
        inner = shape.buffer(-at)
        return [list(g.exterior.simplify(0.003).coords)
                for g in getattr(inner, "geoms", [inner]) if not g.is_empty]
    # 0.02 mm: a cutter as wide as the slot runs along its middle
    at = r - 0.02 if not level(r) else r
    reach = shape.buffer(0.03 - at)  # where the centre of the cutter may go
    while rows := level(at):
        rings.append(rows)
        at += 0.8 * r
    if not rings:
        raise ValueError(T("Trou oblong plus étroit que la fraise.",
                           "Slot narrower than the cutter."))
    down, cut = CNC.fmt("f", c["feedz"]), CNC.fmt("f", c["feed"])
    n = max(1, math.ceil(depth / max(c["stepz"], 0.05) - 1e-6))
    lines, here = [], None
    for i in range(1, n + 1):
        z = -depth * i / n
        for p in [p for rows in reversed(rings) for p in rows]:
            start = p[0]
            if here and reach.covers(LineString([here, start])):
                # at the depth done so far, then down
                lines.append(f"{CNC.gline(x=start[0], y=start[1])} {cut}")
            else:
                lines += [CNC.zsafe(), CNC.grapid(x=start[0], y=start[1]),
                          CNC.grapid(z=0.5)]
            lines.append(f"{CNC.gline(z=z)} {down}")
            lines += [CNC.gline(x=x, y=y) + (f" {cut}" if j == 0 else "")
                      for j, (x, y) in enumerate(p[1:])]
            here = p[-1]
    return [*lines, CNC.zsafe()]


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
    now = [(b.name(), b.enable, list(b)) for b in engine.gcode.blocks]
    p.edited = p.edited or now != p.blocks
    p.blocks = now
