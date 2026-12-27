# SPDX-License-Identifier: GPL-2.0-only
"""The Sender of bCNC driven by Qt, with what the CAM tools expect of the
application (gcode, editor, tools, refresh...)."""
import copy
import io
import math
import os
import re
import threading
import time
from collections import deque
from queue import Empty

from PySide6.QtCore import QObject, QTimer, Signal

import Utils
import Interpreter
from CNC import CNC, WCS
from Sender import Sender, NOT_CONNECTED
from ToolsPage import Tools

from . import autostart, catalog, library, store
from .check import Check
from .i18n import T
from .library import Library
from .resume import Memory, job
from .simulator import Simulator
from .toolpath import Toolpath, reported, travel

SIMULATED = "sim"  # port of the simulated machine
SPINDLE = b"\x9e"   # stops or starts the spindle during a hold
HOME_MODES = "G21G90G17G94"  # mm, absolute, XY plane, feed by minute


class Signals(QObject):
    state = Signal()                # state, positions, feed
    log = Signal(str, str)          # kind (send, receive, ok, error, end)
    program = Signal()              # the program changed
    running = Signal(bool)
    progress = Signal(int, int)     # acknowledged, total
    probe = Signal()
    message = Signal(str)
    failed = Signal(str, str)       # title, text
    finished = Signal(bool)         # a program ended, True when complete
    zero = Signal()                 # work zero or relief changed
    homed = Signal()                # the table is now located
    checked = Signal(object)        # the Check the machine has done
    lost = Signal(bool)             # link gone, True while it may move


class Selection:
    """What the CAM tools call app.editor: the selected blocks"""

    def __init__(self, engine):
        self.engine = engine
        self.blocks = []

    def fill(self):
        n = len(self.engine.gcode.blocks)
        self.blocks = [b for b in self.blocks if b < n]

    def getSelectedBlocks(self):
        return list(self.blocks)

    def getCleanSelection(self):
        return [(b, None) for b in self.blocks]

    def getActive(self):
        return (self.blocks[0], None) if self.blocks else (0, None)

    def activeBlock(self):
        return self.blocks[-1] if self.blocks else 0

    def selectAll(self):
        self.blocks = [i for i, b in enumerate(self.engine.gcode.blocks)
                       if b.name() not in ("Header", "Footer")]

    def selectClear(self):
        self.blocks = []

    def selectBlock(self, b):
        self.blocks = [b]

    def selectBlocks(self, blocks):
        self.blocks = list(blocks)

    def select(self, items, *a, **k):
        self.blocks = sorted({i[0] if isinstance(i, tuple) else i
                              for i in items})

    def deleteBlock(self):
        g = self.engine.gcode
        with g.undoGroup("Delete"):
            for b in sorted(self.blocks, reverse=True):
                g.addUndo(g.delBlockUndo(b))
        self.blocks = []


class Canvas:
    """What the V-carving asks of the simulator of bCNC, CNCCanvas"""

    def __init__(self, engine):
        self.tools = engine.tools

    def millParams(self, key):
        """Shape, radius, slope and radius of the tip of a cutter"""
        em = self.tools["EndMill"]
        shape, r = em.get(key, "shape"), float(em.get(key, "diameter")) / 2
        if shape != "V-cutting":
            return shape, r, 0.0, 0.0
        half = math.radians(max(1.0, min(float(em.get(key, "angle") or 90),
                                         179.0)) / 2)
        return (shape, max(r, float(em.get(key, "axis")) / 2),
                1 / math.tan(half), r)


class Engine(Sender):
    TICK = 50  # ms

    def __init__(self):
        super().__init__()
        self.simulator = None
        self.sig = Signals()
        self.editor = Selection(self)
        self.tools = Tools(self.gcode)
        self.canvas = Canvas(self)
        for name in catalog.SHAPES:
            self.tools[name].variables.append(
                ("depth", "mm", 0, T("Profondeur (0 : en surface)",
                                     "Depth (0: on the surface)"),
                 T("Atteinte en plusieurs passes, selon la fraise choisie",
                   "Reached in several passes, from the chosen cutter")))
        self.tools.loadConfig()
        # A program without G21 or G17 would run in the modes the one before
        # left: a file in mm after one in inches came out 25 times too large
        self.gcode.cnc.startup = HOME_MODES
        self.path = Toolpath()
        self.zeroed = set()  # axes given a zero since the connection
        self.waiting = None  # zero asked during a move: [axes, reports]
        self.manual = False  # spindle started by hand
        self._turned = False  # and seen turning since
        self._ticking = False
        self.previewCount = None
        self._wasRunning = self._wasFree = False
        self._t0 = 0.0
        self._last = time.time()
        self.total = 0
        self.job = ""  # "program", "probe", "map": what runs
        self.cancellable = False
        self.loadConfig()
        CNC.vars["safe"] = Utils.getFloat("Studio", "safe", 3.0)
        CNC.vars["thickness"] = Utils.getFloat("Studio", "thickness", 5.0)
        self.passCutter = None  # cutter the shown pass of a circuit needs
        self.zCutter = None     # cutter in place when Z was last zeroed
        self.mapMoved = False   # X or Y zero changed since the relief
        self.aborted = False
        self.homed = False      # homing done since the connection
        self.spaces = {}        # axis: lowest and highest machine position
        self.version = ""
        self.soft = None        # a gentle resume, see resume()
        self.guard = None       # cover opened: the overrides before
        self.closed = False     # closed again, waiting for the user
        self.halt = None        # spindle stopped by a pause
        self.check = None       # the machine reads the program
        self.struck = False     # emergency stop used, not homed since
        self.astray = False     # stopped at once: steps may be missing
        self.gone = None        # link lost, from its thread
        self.silent = False     # no answer any more
        self._low = {}          # axis: the zero is at the switch
        self._modes = None      # to give back after a program
        self._kept = ""         # settings as last written
        self._keptAt = time.time()
        self._pressed = False
        self.options = ""       # build options GRBL reports with $I
        self._homing = None     # [start, status reports to wait for]
        self._reports = 0
        self.unknown = None     # connection without an answer so far
        self.recent = deque(maxlen=80)
        self.library = Library(self)
        self.memory = Memory(self)
        self.shift = None       # of a program resumed: block, shift, line
        self.done0 = 0.0        # part done before it was resumed
        self.asked = False      # the pause comes from the user
        self.duration = 0.0
        self.cutting = 0.0      # seconds of this program, pauses left out
        CNC.vars["state"] = NOT_CONNECTED
        self.lastProcessedPath = 0
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(self.TICK)

    # --- what the engine calls ---------------------------------------------
    def disable(self):
        pass

    def enable(self):
        pass

    def busy(self):
        pass

    def notBusy(self):
        pass

    def event_generate(self, name, data="", **_kw):
        if name == "<<Status>>":
            self.setStatus(data)

    def setStatus(self, msg, force_update=False):
        self.sig.message.emit(re.sub(r"\.\.done$", T(" : terminé", ": done"),
                                     str(msg)))

    def refused(self, errors):
        super().refused(errors)
        self.sig.failed.emit(T("Refusé", "Refused"), "\n".join(errors[:12]))

    # --- what the CAM tools call -------------------------------------------
    def activeBlock(self):
        return self.editor.activeBlock()

    def addUndo(self, info, msg=None):
        self.gcode.addUndo(info, msg)

    def draw(self):
        self.refresh()

    drawAfter = draw

    def refresh(self, event=None):
        self.editor.fill()
        self.path.build(self.gcode)
        self.sig.program.emit()

    def setCancellable(self, on):
        self.cancellable = on

    def cancelled(self):
        return not self.cancellable

    def executeOnSelection(self, blocksonly, fn, *args):
        items = (self.editor.getSelectedBlocks() if blocksonly
                 else self.editor.getCleanSelection())
        if not items:
            self.sig.failed.emit(
                T("Rien de sélectionné", "Nothing selected"),
                T("Sélectionnez d'abord un ou plusieurs blocs du programme.",
                  "Select one or more blocks of the program first."))
            return
        error = fn(items, *args)
        if isinstance(error, str) and error:
            self.sig.failed.emit(T("Opération impossible", "Not possible"),
                                 error)
        self.refresh()

    # --- program -----------------------------------------------------------
    def openFile(self, filename):
        note = self.load(filename)
        self.previewCount = None
        self.gcode.undoredo.reset()
        self.editor.selectAll()
        self.refresh()
        return note

    def undo(self, event=None):
        if not self.running and self.gcode.canUndo():
            self.gcode.undo()
            self.refresh()

    def redo(self, event=None):
        if not self.running and self.gcode.canRedo():
            self.gcode.redo()
            self.refresh()

    # A tool runs for real, the result is kept or undone
    def previewTool(self, tool):
        self.cancelPreview()
        self.defaults(tool)
        empty = [v[3] for v in tool.variables
                 if v[0] in catalog.REQUIRED.get(tool.name, ())
                 and not tool[v[0]]]
        if tool.name in catalog.TWO and len(self.editor.blocks) < 2:
            self.sig.failed.emit(T("Il faut deux blocs", "Two blocks needed"),
                                 T("Sélectionnez deux formes dans l'onglet "
                                   "Programme.", "Select two shapes in the "
                                   "Program tab."))
            return False
        if empty:
            self.sig.failed.emit(T("Valeurs à remplir", "Values to fill in"),
                                 "\n".join(empty))
            return False
        before = len(self.gcode.undoredo.undoList)
        old = {id(b) for b in self.gcode.blocks}
        kept = [copy.copy(b) for b in self.gcode.blocks]
        said, failed = [], False
        self.sig.message.connect(said.append)
        try:
            tool.execute(self)
            for b in self.gcode.blocks:
                if id(b) not in old and b.name() not in ("Header", "Footer"):
                    self.complete(b)
                    if tool.name in catalog.SHAPES:
                        self.deepen(b, abs(float(tool["depth"] or 0)))
        except Exception as e:
            Utils.addException()
            failed = True
            self.sig.failed.emit(T("L'outil a échoué", "The tool failed"),
                                 f"{type(e).__name__}: {e}")
        finally:
            self.sig.message.disconnect(said.append)
        blocks = self.gcode.blocks
        if len(self.gcode.undoredo.undoList) == before and (
                len(blocks) != len(kept) or any(
                    list(a) != list(b) for a, b in zip(blocks, kept))):
            # a tool that forgets the undo: its change is made again with it
            new = list(blocks)
            self.gcode.blocks = kept
            self.gcode.addUndo(self.setBlocks(new))
        self.previewCount = before
        self.refresh()
        made = len(self.gcode.undoredo.undoList) > before
        if not made and not failed:
            self.sig.failed.emit(T("L'outil n'a rien produit",
                                   "The tool made nothing"),
                                 said[-1] if said else T(
                "Vérifiez ses valeurs et les blocs sélectionnés.",
                "Check its values and the selected blocks."))
        return made

    def setBlocks(self, blocks):
        """Undoable, unlike setAllBlocksUndo whose result is a list"""
        old, self.gcode.blocks = self.gcode.blocks, blocks
        return self.setBlocks, old

    @staticmethod
    def defaults(tool):
        """A number left empty takes its default, as the form shows"""
        for v in tool.variables:
            name, kind, default = v[:3]
            if kind in ("float", "mm", "int") \
                    and isinstance(tool[name] or "", str):
                try:  # some defaults of bCNC are texts
                    tool[name] = (int if kind == "int" else float)(
                        tool[name] or default)
                except (TypeError, ValueError):
                    pass
            if name == "FontFile" and not tool[name]:
                for f in catalog.FONTS:
                    if os.path.isfile(f):
                        tool[name] = f
                        break

    @staticmethod
    def complete(block):
        """The simple shapes give no feed and move to their start without
        going up first: GRBL refuses the first, the tool may drag"""
        code = [re.sub(r"\(.*?\)|;.*", "", s).lower() for s in block]
        cut = next((i for i, s in enumerate(code)
                    if re.search(r"g0*[123](?!\d)", s)), None)
        if cut is None:
            return
        if not any("f" in s for s in code[:cut + 1]):
            block[cut] += " " + CNC.fmt("f", CNC.vars["cutfeed"])
        move = next((i for i, s in enumerate(code[:cut])
                     if re.search(r"g0+(?!\d)", s)), None)
        if move is not None and "z" not in code[move]:
            block.insert(move, CNC.zsafe())

    @staticmethod
    def deepen(block, depth):
        """Repeats the path of a simple shape down to the depth"""
        step = abs(float(CNC.vars["stepz"])) or depth
        if depth < 1e-4 or "(entered)" not in block:
            return
        first, last = block.index("(entered)"), block.index("(exiting)")
        path = [str(s) for s in block[first + 1:last]]
        start = next(str(s) for s in block[:first]
                     if re.search("x", str(s), re.I))

        def at(line):
            return [float(re.search(a + r"\s*([-+]?[\d.]+)", line, re.I)[1])
                    for a in "xy"]
        closed = max(abs(a - b) for a, b in zip(at(start), at(path[-1]))) \
            < 1e-3
        down = CNC.fmt("f", CNC.vars["cutfeedz"])
        n = max(1, math.ceil(depth / step - 1e-6))
        out = []
        for i in range(1, n + 1):
            if i > 1 and not closed:
                out += [CNC.zsafe(), start]
            out += [f"{CNC.gline(z=-depth * i / n)} {down}", *path]
        block[first + 1:last] = out

    def keepPreview(self):
        self.previewCount = None
        self.sig.program.emit()

    def cancelPreview(self):
        if self.previewCount is None:
            return
        count, self.previewCount = self.previewCount, None
        while (len(self.gcode.undoredo.undoList) > count
               and self.gcode.canUndo()):
            self.gcode.undo()
        self.refresh()

    # --- machine -----------------------------------------------------------
    def connected(self):
        return self.serial is not None

    def free(self):
        """Connected, and nothing runs or ends"""
        return (self.connected() and not self.running and not self._purge
                and not self.programs and not self.cleanAfter
                and not self.check
                and self.inbox.empty())

    def hwState(self):
        return (CNC.vars.get("state") or "").split(":")[0]

    def openPort(self, device, baud, controller):
        self.controllerSet(controller)
        self.zeroed.clear()
        for k in [k for k in CNC.vars if k.startswith("grbl_")]:
            del CNC.vars[k]  # of the machine before
        for k in WCS:
            CNC.vars.pop(k, None)
        address = device
        if device == SIMULATED:
            self.simulator = Simulator()
            self.simulator.like(self.library.machine())
            address = self.simulator.url
        self.homed, self.spaces, self.options = False, {}, ""
        self.version, self.soft = "", None
        self.struck = self._pressed = False
        self._homing = None
        self.unknown = None
        # left by a link lost during a program: the questions below would be
        # dropped, and the machine never known
        self._stop = self._abort = False
        self.emptyQueue()
        self.open(address, baud)
        if not self.simulator:
            self.unknown = self._reports, (device, baud, controller)
        self.sendGCode("$$")
        self.mcontrol.viewParameters()
        self.mcontrol.viewBuild()
        Utils.addSection("Connection")
        Utils.setStr("Connection", "port", device)
        Utils.setStr("Connection", "baud", str(baud))
        Utils.setStr("Connection", "controller", controller)
        self.sig.state.emit()

    def close(self):
        # By its own thread: the cable was unplugged, or the machine is off
        alone = threading.current_thread() is not threading.main_thread()
        moving = self.running or self.hwState() in (
            "Run", "Jog", "Home", "Hold", "Door")
        if alone:
            self.aborted = self.aborted or self.running
        super().close()
        if self.simulator:
            self.simulator.close()
            self.simulator = None
        self.zeroed.clear()
        self.waiting, self.manual = None, False
        self.zCutter = None
        self.endSoft()
        self.guard = self.halt = self.check = None
        self.closed = self.struck = self._pressed = False
        self.homed, self.spaces, self._homing = False, {}, None
        self._modes, self.silent = None, False
        if alone:  # the next tick tells it, on the thread of the window
            self.astray = self.astray or moving
            self.gone = moving
        else:
            self.sig.state.emit()

    # --- machine space -----------------------------------------------------
    # After homing, GRBL counts from -travel to 0 whatever the corner, or
    # (built with HOMING_FORCE_SET_ORIGIN, as on the Genmitsu machines) from
    # 0 at the switches. $23 tells the axes that home toward their low end.
    def home(self, event=None):
        self.homed, self.spaces = False, {}
        self._homing = [time.time(), None]
        super().home()

    def status(self, state):
        self._reports += 1
        super().status(state)

    def error(self, line, failed=None, alarm=False):
        # The refresh of the offsets, sent when a move ends, is refused if
        # the next one has started: it is asked again after that one
        if not alarm and str(failed or "").strip() == "$#" \
                and line.strip().endswith(":8"):
            self.log.put((Sender.MSG_RECEIVE, line))
            return
        if self.check and self.check.refused(line, failed, alarm):
            self.log.put((Sender.MSG_ERROR, line))
            return
        if alarm and line.strip().split(":")[-1] not in ("2", "4", "5"):
            self.stray()
        super().error(line, failed, alarm)

    def stray(self):
        """Stopped at once: where the tool is is no longer known. Homing
        finds it, the zeros of the work are then right again. Without it
        they have to be set again"""
        self.homed, self.spaces = False, {}
        self.astray = True
        if not library.grbl("22"):
            self.zeroed.clear()

    def lostPlace(self):
        """What has to be done before a program: "home", "zero" or ''"""
        if not self.astray or not self.connected():
            return ""
        if library.grbl("22"):
            return "home"
        return "" if self.zeroed >= set("xyz") else "zero"

    def respace(self):
        """Another machine profile: its travel counts at once"""
        if self.homed and self._low:
            spaces = self._findSpaces()
            if spaces != self.spaces:
                self.spaces = spaces
                self.sig.homed.emit()
                self.sig.zero.emit()

    def _checkHoming(self, now):
        start, reports = self._homing
        if now - start < 0.3 or self.sline or not self.queue.empty():
            return
        if reports is None:  # done: wait for its position
            self._homing[1] = self._reports + 2
        elif self._reports >= reports:
            self._homing = None
            if self.hwState() == "Idle":
                self.homed = True
                self.struck = self.astray = False
                # the zero of an axis is where it stands, or at the far end
                self._low = {a: CNC.vars["m" + a] > -(
                    reported(a) or travel(a)) / 2 for a in "xyz"}
                self.spaces = self._findSpaces()
                self.sig.homed.emit()
                self.sig.state.emit()

    def _findSpaces(self):
        try:
            mask = int(float(CNC.vars.get("grbl_23") or 0))
        except ValueError:
            mask = 0
        out = {}
        for i, a in enumerate("xyz"):
            size = travel(a)
            if not mask >> i & 1:
                out[a] = -size, 0.0
                continue
            full = reported(a) or size
            if self._low[a]:  # zero at the switch
                out[a] = 0.0, size
            else:
                out[a] = -full, size - full
        return out

    def table(self):
        """Reach of the machine in work coordinates: low, high, or None"""
        if not self.homed or not self.spaces:
            return None
        return ([self.spaces[a][0] - CNC.vars["wco" + a] for a in "xyz"],
                [self.spaces[a][1] - CNC.vars["wco" + a] for a in "xyz"])

    def outside(self, low, high, axes="xyz"):
        """How far a box goes beyond the reach, as texts"""
        t, out = self.table(), []
        if t is None:
            return out
        for k, a in enumerate("xyz"):
            if a not in axes:
                continue
            if low[k] < t[0][k] - 0.01:
                out.append(f"{a.upper()}-: {t[0][k] - low[k]:.1f} mm")
            if high[k] > t[1][k] + 0.01:
                out.append(f"{a.upper()}+: {high[k] - t[1][k]:.1f} mm")
        return out

    def reach(self):
        """Lowest and highest place the program asks for, from the active
        work zero, and the zeros it names that are not known"""
        used, p = self.path.zeros(), WCS.index(CNC.vars["WCS"])
        here, shifts, missing = CNC.vars.get(WCS[p]), {}, []
        for n in used:
            if n == p + 1:
                continue
            other = CNC.vars.get(WCS[n - 1])
            if here is None or other is None:
                missing.append(WCS[n - 1])
            else:
                shifts[n] = [float(b) - float(a)
                             for a, b in zip(here[:3], other[:3])]
        return (self.path.reach(shifts) if shifts else
                self.path.allBounds()), missing

    def diagnostic(self):
        """Text to join to a problem report"""
        from . import __version__
        m = self.library.machine()
        v = CNC.vars
        rows = [f"CNC Studio {__version__}, bCNC {Utils.__version__}",
                f"Machine: {m and m['brand'] + ' ' + m['name']}",
                f"Controller: {self.controller} {v.get('version')} "
                f"[{self.options}] {v['state']}",
                f"Homed: {self.homed} {self.spaces}",
                *(f"{n}: " + " ".join(f"{v[p + a]:.3f}" for a in "xyz")
                  for n, p in (("Machine", "m"), ("Work", "w"),
                               ("Offset", "wco"))),
                " ".join(f"${k[5:]}={v[k]}" for k in sorted(
                    (k for k in v if k.startswith("grbl_")),
                    key=lambda k: (len(k), k))), "", *self.recent]
        return "\n".join(rows)

    # G92 is an offset added to the one of G54, forgotten by GRBL at each
    # reset or power off: the work zero would then jump. It is moved into
    # G54, the work zero stays where it is.
    def g92(self):
        return any(abs(float(v)) > 5e-4
                   for v in (CNC.vars.get("G92") or ())[:3])

    def foldG92(self):
        """Lines that do it, none without a G92"""
        if not self.g92() or self.controller not in ("GRBL0", "GRBL1"):
            return []
        p = WCS.index(CNC.vars["WCS"]) + 1
        tlo = float(CNC.vars["TLO"] or 0)
        x, y, z = (CNC.vars["wco" + a] for a in "xyz")
        CNC.vars["G92"] = [0.0, 0.0, 0.0]
        return ["G92.1", f"G21G10L2P{p}X{x:.4f}Y{y:.4f}Z{z - tlo:.4f}"]

    def ready(self):
        return self.free() and self.hwState() == "Idle" \
            and not self.estop()

    def still(self):
        """Ready, with nothing on its way"""
        return self.ready() and not self.sline \
            and self.queue.empty()

    def setZero(self, axes, value=0.0):
        """Gives the position a value, or halves it. During a move, it is
        done where it ends"""
        if not self.still():
            if self.canWait():
                old = self.waiting[0] if self.waiting else {}
                self.waiting = [{**old, **dict.fromkeys(axes, value)}, None]
                self.sig.message.emit(T("Zéro réglé dès l'arrêt",
                                        "Zero set once stopped"))
                self.sig.zero.emit()
            return
        for line in self.foldG92():
            self.sendGCode(line)
        z = self.relief(CNC.vars["wx"], CNC.vars["wy"])
        half = value == "half"
        at = {a: CNC.vars["w" + a] / 2 if half else value for a in axes}
        if "z" in at:
            at["z"] += z
        self.wcsSet(**at)
        self.zeroed.update(axes)
        if self.zeroed >= set("xyz") and not library.grbl("22"):
            self.astray = False
        names = ", ".join(a.upper() for a in axes)
        self.sig.message.emit(
            T(f"Zéro au centre : {names}", f"Zero at the centre: {names}")
            if half else
            T(f"Zéro réglé : {names}", f"Zero set: {names}") if not value
            else ", ".join(f"{a.upper()} = {v:g}" for a, v in at.items()))
        if "z" in axes:
            self.zCutter = self.passCutter
        if set(axes) & {"x", "y"} and self.mapDone():
            self.mapMoved = True
        self.sig.zero.emit()

    def canWait(self):
        return self.connected() and not self.running \
            and self.hwState() in ("Idle", "Jog", "Run")

    def dropZero(self):
        if self.waiting:
            self.waiting = None
            self.sig.message.emit(T("Zéro annulé", "Zero cancelled"))
            self.sig.zero.emit()

    def _checkWaiting(self):
        if not self.canWait():
            self.dropZero()
        elif not self.still():
            self.waiting[1] = None
        elif self.waiting[1] is None:  # wait for the final position
            self.waiting[1] = self._reports + 2
        elif self._reports >= self.waiting[1]:
            asked, self.waiting = self.waiting[0], None
            for value in dict.fromkeys(asked.values()):
                self.setZero("".join(a for a in asked if asked[a] == value),
                             value)

    # --- places of the machine, reached with the tool up
    def goPlace(self, x, y):
        """Machine coordinates. False if the machine can't go there"""
        if not self.homed or not self.ready() or not (
                self.spaces["x"][0] - 0.01 <= x <= self.spaces["x"][1] + 0.01
                and self.spaces["y"][0] - 0.01 <= y
                <= self.spaces["y"][1] + 0.01):
            return False
        top = self.spaces["z"][1] - 0.02
        if CNC.vars["mz"] < top - 0.01:
            self.sendGCode(f"G90G21G53G0Z{top:.3f}")
        self.sendGCode(f"G90G21G53G0X{x:.3f}Y{y:.3f}")
        return True

    # --- spindle by hand
    def spinning(self):
        return self.connected() and (
            self.manual or float(CNC.vars.get("curspindle") or 0) > 0)

    def spindle(self, rpm):
        """0 stops it, whatever the machine does outside a program"""
        if not self.connected() or self.running or rpm and not self.ready():
            return
        self.manual, self._turned = rpm > 0, False
        self.sendGCode(f"M3S{rpm:.0f}" if rpm else "M5")
        self.sig.state.emit()

    # --- soft limits of GRBL
    def softLimits(self):
        """On, off, or None if this machine can't have them"""
        if not self.connected() or library.grbl("20") is None \
                or not library.grbl("22"):
            return None
        return bool(library.grbl("20"))

    def setSoftLimits(self, on):
        if self.ready() and self.softLimits() is not None:
            self.sendGCode(f"$20={int(on)}")
            self.sendGCode("$$")

    def safeZ(self):
        """The safe height, or the top of the travel if it is lower"""
        t = self.table()
        safe = float(CNC.vars["safe"])
        return min(safe, t[1][2] - 0.02) if t else safe

    def ceiling(self):
        """Top of the travel in work coordinates, if known"""
        t = self.table()
        return t[1][2] - 0.02 if t else math.inf

    def mapDone(self):
        p = self.gcode.probe
        return bool(p.points) and len(p.points) >= p.xn * p.yn

    def relief(self, x, y):
        """Height of the measured surface: a Z zero taken anywhere on the
        relief, after a change of cutter, agrees with it"""
        return self.gcode.probe.interpolate(x, y) if self.mapDone() else 0.0

    # Z of the work from a touch plate: from the machine position of the
    # contact, so the overshoot after it does not count
    def probeZ(self, thickness, distance, feed, retract):
        units = "G21"
        CNC.vars["prbz"] = None
        above = self.relief(CNC.vars["wx"], CNC.vars["wy"])
        cutter = self.passCutter

        def setOffset():
            z = CNC.vars["prbz"]
            if z is None:
                raise RuntimeError(T("aucun contact", "no contact"))
            p = WCS.index(CNC.vars["WCS"]) + 1
            tlo = float(CNC.vars["TLO"] or 0)
            self.zeroed.add("z")
            self.zCutter = cutter
            g92 = float((CNC.vars.get("G92") or (0, 0, 0))[2])
            return f"{units}G10L2P{p}Z{z - thickness - above - tlo - g92:.4f}"
        self.job = "probe"
        fold = self.foldG92()
        self.submit([*fold, *(["%wait"] if fold else []), f"{units}G91",
                     f"G38.2Z-{distance:g}F{feed:g}", "%wait",
                     setOffset, "%wait", f"G91G0Z{retract:g}", "G90",
                     "%wait"], job=True)

    def start(self):
        if self._pause and not self._purge:
            self.resume()
            return
        self.job = "program"
        self.manual = False
        self.aborted = False
        self.shift, self.done0 = None, 0.0
        self.total = sum(len(b) for b in self.gcode.blocks if b.enable)
        self.memory.begin()
        self.keepModes()
        self.submit(self.gcode.compile(), sandbox=True,
                    python=self.pythonAllowed, job=True)

    def startAt(self, block, line):
        """The program again from a line. Raises ValueError if it can't"""
        g, shift = job(self, block, line)
        lines = [len(b) for b in self.gcode.blocks]
        on = [b.enable for b in self.gcode.blocks]
        before = sum(n for n, o in zip(lines[:block], on) if o) + line
        self.job, self.manual, self.aborted = "program", False, False
        self.memory.begin()
        self.keepModes()
        self.shift = block, shift, line
        self.done0 = before / max(1, sum(n for n, o in zip(lines, on) if o))
        self.total = sum(len(b) for b in g.blocks if b.enable)
        self.submit(g.compile(), sandbox=True, python=False, job=True)

    def keepModes(self):
        """The ones to give back once a program ends or is stopped: the
        zeros, the moves and the positions shown rely on them"""
        self._modes = HOME_MODES + CNC.vars["WCS"]

    def complete_(self):
        return not self.aborted and self.connected() \
            and not CNC.vars.get("errline") \
            and self.hwState() not in ("Alarm", "ALARM")

    def progress(self):
        """Part of the program done, 0 to 1"""
        part = min(self._acked / max(self.total, 1), 1.0)
        return self.done0 + (1 - self.done0) * part

    def feedHold(self, event=None):
        self.asked = True
        super().feedHold()

    # The cover was opened: the machine stopped, spindle included. The one of
    # the Cubiko moves again before the spindle is back to its speed, and the
    # cutter breaks. So the feed is brought to its lowest first, and given
    # back once the spindle turns.
    SPINUP = 4.0  # seconds
    SLOW = dict(Feed=10, Rapid=25)

    def cubiko(self):
        """The firmware of the Genmitsu Cubiko, read in December 2026"""
        return self.connected() and "grbl_43" in CNC.vars \
            and "grbl_103" in CNC.vars \
            and bool(re.match(r"V\d+\.\d+\.20\d{6}", self.version))

    def ajar(self):
        """The cover is still open. The Cubiko says Door:0 for stopped, GRBL
        for closed"""
        return CNC.vars["state"] in ("Door:1", "Door:2", "Door") \
            or self.hwState() == "Door" and self.cubiko()

    # The Cubiko starts again by itself when its cover closes, even in a pause
    # of the user, with a spindle that doesn't turn yet. It can't be told not
    # to: so it is slowed down as soon as the cover opens, and asked to hold
    # without a break until it stands with the cover closed.
    def _stepCover(self, now):
        state = self.hwState()
        if self.closed and state != "Hold":
            self.closed = False
        if not self.running or self._purge:
            self.endGuard()
        elif state == "Door" and self.cubiko():
            if self.guard is None:
                self.endSoft()
                self.guard = {k: CNC.vars["_Ov" + k] for k in self.SLOW}
                for k, v in self.SLOW.items():
                    self.setOverride(k, min(v, CNC.vars["_Ov" + k]))
            self.mcontrol.feedHold()
        elif self.guard and state == "Hold":
            self.endGuard()
            self.closed = self.asked = True
        elif self.guard:
            self.mcontrol.feedHold()

    def endGuard(self):
        guard, self.guard = self.guard, None
        for k, v in (guard or {}).items():
            if CNC.vars["_Ov" + k] == min(self.SLOW[k], v):
                self.setOverride(k, v)

    # A pause also stops the spindle: 0x9E, only read by GRBL 1.1 when it
    # holds, stops it then starts it again. GRBL would move at once after
    # that, so CNC Studio starts it, waits, then resumes.
    @staticmethod
    def stops():
        return Utils.getBool("Studio", "holdspindle", True)

    def turning(self):
        return float(CNC.vars.get("curspindle") or 0) > 0

    def _stepHalt(self, now):
        if self.hwState() != "Hold" or not self.running or self._purge:
            self.halt = None
        elif self.halt is None:
            if self.turning() and not self.soft and not self.guard \
                    and CNC.vars["state"] != "Hold:1" and self.stops() \
                    and self.controller == "GRBL1" and not library.grbl("32"):
                self.halt = "asked"
                self.serial_write(SPINDLE)
        elif self.halt == "asked" and not self.turning():
            self.halt = "off"

    def estop(self):
        """Pressed. This input of the Cubiko is read as three buttons"""
        return set("RHS") <= set(CNC.vars.get("pins") or "") \
            and self.cubiko()

    def _checkStop(self):
        pressed = self.estop()
        if pressed and not self._pressed:
            self.struck = self.aborted = True
            self.stray()
        if pressed != self._pressed:
            self._pressed = pressed
            self.sig.state.emit()

    def verify(self):
        """The machine reads the program, nothing moves"""
        if self.still() and not self.check:
            self.check = Check(self)
            self.sig.state.emit()

    def resume(self, event=None):
        if self.soft or self.ajar() or self.guard:
            return
        if self.hwState() == "Hold" and self.halt:
            self.soft = dict(step="spin", until=time.time() + 2, before={})
            self.sig.message.emit(T(
                "La broche reprend sa vitesse, puis l'usinage repart",
                "The spindle gets back to its speed, then the program goes "
                "on"))
            self.sig.state.emit()
            return
        if self.hwState() == "Door" and self.running \
                and self.mcontrol.has_override:
            self.soft = dict(step="slow", until=time.time() + 2, before={
                k: CNC.vars["_Ov" + k] for k in self.SLOW})
            for k, v in self.SLOW.items():
                self.setOverride(k, min(v, CNC.vars["_Ov" + k]))
            self.sig.message.emit(T(
                "Reprise en douceur, le temps que la broche reprenne sa "
                "vitesse", "Gentle start, while the spindle gets back to its "
                "speed"))
            return
        self.go()

    def go(self):
        self.asked = False
        super().resume()

    def endSoft(self):
        """Feed and rapids as before, unless the user changed them"""
        soft, self.soft = self.soft, None
        if soft:
            for k, v in soft["before"].items():
                if CNC.vars["_Ov" + k] == min(self.SLOW[k], v):
                    self.setOverride(k, v)

    def _stepSoft(self, now):
        s = self.soft
        if not self.running or self._purge:
            self.endSoft()
        elif s["step"] in ("spin", "turn") and self.hwState() != "Hold":
            self.endSoft()  # the cover, or an alarm
        elif s["step"] == "spin":
            if s.get("sent") and self.turning():
                s.update(step="turn", until=now + self.SPINUP)
            elif not s.get("sent") and not self.turning():
                s.update(sent=True, until=now + 2)
                self.serial_write(SPINDLE)
            elif now > s["until"]:
                if s.get("sent"):
                    self.endSoft()
                    self.sig.message.emit(T(
                        "La broche n'a pas redémarré : reprise annulée. "
                        "Appuyez de nouveau sur Reprendre.",
                        "The spindle did not start: not resumed. Press "
                        "Resume again."))
                    self.sig.state.emit()
                else:  # it never stopped
                    s.update(step="go", until=now + 5)
                    self.go()
        elif s["step"] == "turn":
            if now > s["until"]:
                s.update(step="go", until=now + 5)
                self.go()
        elif s["step"] == "slow":
            if CNC.vars["OvFeed"] <= CNC.vars["_OvFeed"] \
                    and CNC.vars["OvRapid"] <= CNC.vars["_OvRapid"]:
                s.update(step="go", until=now + 5)
                self.go()
            elif self.ajar() or now > s["until"]:
                self.endSoft()  # opened again, or no answer: still stopped
                self.sig.message.emit(T(
                    "La machine n'a pas ralenti : reprise annulée. Appuyez "
                    "de nouveau sur Reprendre.",
                    "The machine did not slow down: not started. Press "
                    "Resume again."))
        elif s["step"] == "go":
            if not s["before"] and self.hwState() != "Hold":
                self.endSoft()
            elif self.hwState() == "Run":
                s.update(step="wait", until=now + self.SPINUP)
            elif now > s["until"]:
                self.endSoft()
        elif self.hwState() == "Door":
            self.endSoft()
        elif now > s["until"]:
            self.endSoft()

    def waits(self):
        """The program itself waits for the user: tool change, M0"""
        return self.running and self.job == "program" and (
            self._toolChange or self.guard or self.hwState() == "Door"
            or self.hwState() == "Hold" and not self.asked
            and not self._purge)

    def scanMap(self):
        self.job = "map"
        self.mapMoved = False
        lines = self.gcode.probe.scan()
        self.total = len(lines)
        self.submit(["G21G90", *lines], job=True)

    def stopRun(self, event=None):
        self.aborted = True
        self.manual = False
        self.dropZero()
        super().stopRun(event)

    def checkLines(self):
        lines = [x for b in self.gcode.blocks if b.enable for x in b]
        return Interpreter.check(lines, self, sandbox=True, python=False)

    def setOverride(self, kind, value):
        low, high = (10, 200) if kind != "Rapid" else (25, 100)
        CNC.vars["_Ov" + kind] = max(low, min(high, int(value)))
        CNC.vars["_OvChanged"] = True

    def elapsed(self):
        return time.time() - self._t0 if self.running else 0.0

    # --- the tick, as Application._monitorSerial ----------------------------
    KINDS = {Sender.MSG_BUFFER: "send", Sender.MSG_SEND: "send",
             Sender.MSG_RECEIVE: "receive", Sender.MSG_OK: "ok",
             Sender.MSG_ERROR: "error", Sender.MSG_RUNEND: "end"}

    def keep(self):
        """The settings on disk as soon as they change, not only when the
        program ends: it may end by a power cut"""
        self.tools.saveConfig()
        Utils.setStr("Studio", "safe", str(CNC.vars["safe"]))
        Utils.config.set("bCNC", "version", Utils.__version__)
        out = io.StringIO()
        Utils.config.write(out)
        if out.getvalue() != self._kept:
            store.write(Utils.iniUser, out.getvalue())
            self._kept = out.getvalue()

    def tick(self):
        self._ticking = True
        try:
            self._tick()
        finally:
            self._ticking = False

    def _tick(self):
        now = time.time()
        if self.gone is not None:
            moving, self.gone = self.gone, None
            self.sig.lost.emit(moving)
            self.sig.state.emit()
        # GRBL answers nothing during its homing
        silent = self._noReply and self.connected() and not self._homing \
            and not self.unknown and self.hwState() != "Home"
        if silent != self.silent:
            self.silent = silent
            if silent:
                self.sig.lost.emit(self.running or self.hwState() in (
                    "Run", "Jog", "Home"))
        if now - self._keptAt > 5 and not self.running:
            self._keptAt = now
            try:
                self.keep()
            except OSError:
                pass  # held by another program: again in 5 s
        while time.time() - now < 0.03:
            try:
                kind, line = self.log.get_nowait()
            except Empty:
                break
            text = str(line).strip()
            if text.startswith("[OPT:"):
                self.options = text[5:-1]
            elif text.startswith("[VER:"):
                self.version = text[5:-1]
            if kind in self.KINDS:
                self.recent.append(f"{self.KINDS[kind]}: {text}")
                self.sig.log.emit(self.KINDS[kind], str(line).rstrip("\n"))
        try:
            self.feed()
        except Exception:
            Utils.addException()
        if self.unknown and self.connected() \
                and self._reports > self.unknown[0]:
            autostart.remember(*self.unknown[1])  # it answers
            self.unknown = None
        if self._homing:
            self._checkHoming(now)
        if self.waiting:
            self._checkWaiting()
        self._stepCover(now)
        if self.soft:
            self._stepSoft(now)
        self._stepHalt(now)
        self._checkStop()
        if self.check:
            self.check.step(now)
        if self.manual:
            # The reports tell when something else stopped it. GRBL built
            # without a variable speed always reports 0: then it is not seen
            turns = float(CNC.vars.get("curspindle") or 0) > 0
            if self.hwState() in ("Alarm", "ALARM") \
                    or self._turned and not turns:
                self.manual = False
                self.sig.state.emit()
            self._turned = self._turned or turns
        if self._posUpdate:
            self._posUpdate = False
            self._pause = self.hwState() in ("Hold", "Door") \
                or bool(self._toolChange or self.guard)
            self.sig.state.emit()
        if self._gUpdate:
            self._gUpdate = False
            self.sig.state.emit()
        if self._probeUpdate:
            self._probeUpdate = False
            self.sig.probe.emit()
        self._cycleStartRun = False  # Start only after the checks, on screen
        if self._purge:
            if self.serial is not None:
                next(self._purge, None)
            else:  # unplugged: nothing left to purge
                self._purge, self.cleanAfter = None, False
                self._held.clear()
                self.runEnded()
                self.stopProbe()
        if self._modes and self.still() and CNC.vars["G"]:
            modes, self._modes = self._modes, None
            self.sendGCode(modes)
        if self.free() != self._wasFree:
            self._wasFree = not self._wasFree
            self.sig.state.emit()
        if self.running != self._wasRunning:
            self._wasRunning = self.running
            self.duration = now - self._t0
            self._t0 = now
            if self.running:
                self.asked = False
                self.cutting = 0.0
            elif self.job == "program":
                if not self.simulator:
                    self.library.wear(self.inUse(), self.cutting)
                if self.complete_():
                    self.memory.forget()
                else:
                    self.memory.note()
            self.sig.running.emit(self.running)
            if not self.running:
                if self.job == "program":
                    self.sig.finished.emit(self.complete_())
                self.sig.zero.emit()
        if self.running:
            if self.job == "program" and self.hwState() == "Run":
                self.cutting += now - self._last
            if self._pause:
                self._t0 += now - self._last
            elif self.job == "program" and now - self.memory.saved > 2:
                self.memory.note()
            self.sig.progress.emit(self._acked, max(self.total, 1))
        self._last = now

    def inUse(self):
        """Name of the cutter the program needs"""
        return self.passCutter or self.library.cutterName

    # Block and line of the program being machined
    def current(self):
        i = min(self._acked, len(self._paths)) - 1
        while i >= 0:
            if self._paths[i]:
                b, j = self._paths[i]
                if self.shift and b == self.shift[0]:
                    j = max(j + self.shift[1], self.shift[2])
                return b, j
            i -= 1
        return None

    def shutdown(self):
        self.timer.stop()
        self.close()
        try:
            self.saveConfig()
            self.keep()
        except OSError:
            Utils.addException()


def ports():
    from serial.tools import list_ports
    found = sorted(list_ports.comports(),
                   key=lambda p: (p.vid is None, p.device))  # USB first
    return [(p.device, p.description or "") for p in found]


def fileFilter(mode):
    import fileformats
    rows = [(n, p if isinstance(p, tuple) else (p,))
            for n, p in fileformats.filetypes(mode)]
    return ";;".join(f"{n} ({' '.join(p)})" for n, p in rows)


def display(filename):
    return os.path.basename(filename or "")
