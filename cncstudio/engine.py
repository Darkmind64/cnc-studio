# SPDX-License-Identifier: GPL-2.0-only
"""The Sender of bCNC driven by Qt, with what the CAM tools expect of the
application (gcode, editor, tools, refresh...)."""
import re
import os
import time
from collections import deque
from queue import Empty

from PySide6.QtCore import QObject, QTimer, Signal

import Utils
import Interpreter
from CNC import CNC, WCS
from Sender import Sender, NOT_CONNECTED
from ToolsPage import Tools

from . import catalog
from .i18n import T
from .library import Library
from .simulator import Simulator
from .toolpath import Toolpath, reported, travel

SIMULATED = "sim"  # port of the simulated machine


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


class Engine(Sender):
    TICK = 50  # ms

    def __init__(self):
        super().__init__()
        self.simulator = None
        self.sig = Signals()
        self.editor = Selection(self)
        self.tools = Tools(self.gcode)
        self.tools.loadConfig()
        self.path = Toolpath()
        self.zeroed = set()  # axes given a zero since the connection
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
        self.options = ""       # build options GRBL reports with $I
        self._homing = None     # [start, status reports to wait for]
        self._reports = 0
        self.recent = deque(maxlen=80)
        self.library = Library(self)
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
        self.sig.message.emit(str(msg))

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
        empty = [v[3] for v in tool.variables
                 if v[0] in catalog.REQUIRED.get(tool.name, ())
                 and not tool[v[0]]]
        if empty:
            self.sig.failed.emit(T("Valeurs à remplir", "Values to fill in"),
                                 "\n".join(empty))
            return False
        before = len(self.gcode.undoredo.undoList)
        old = {id(b) for b in self.gcode.blocks}
        try:
            tool.execute(self)
            for b in self.gcode.blocks:
                if id(b) not in old and b.name() not in ("Header", "Footer"):
                    self.complete(b)
        except Exception as e:
            Utils.addException()
            self.sig.failed.emit(T("L'outil a échoué", "The tool failed"),
                                 f"{type(e).__name__}: {e}")
        self.previewCount = before
        self.refresh()
        return len(self.gcode.undoredo.undoList) > before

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
                and not self.programs and not self.cleanAfter)

    def hwState(self):
        return (CNC.vars.get("state") or "").split(":")[0]

    def openPort(self, device, baud, controller):
        self.controllerSet(controller)
        self.zeroed.clear()
        for k in [k for k in CNC.vars if k.startswith("grbl_")]:
            del CNC.vars[k]  # of the machine before
        address = device
        if device == SIMULATED:
            self.simulator = Simulator()
            self.simulator.like(self.library.machine())
            address = self.simulator.url
        self.homed, self.spaces, self.options = False, {}, ""
        self._homing = None
        self.open(address, baud)
        self.sendGCode("$$")
        self.mcontrol.viewBuild()
        Utils.addSection("Connection")
        Utils.setStr("Connection", "port", device)
        Utils.setStr("Connection", "baud", str(baud))
        Utils.setStr("Connection", "controller", controller)
        self.sig.state.emit()

    def close(self):
        super().close()
        if self.simulator:
            self.simulator.close()
            self.simulator = None
        self.zeroed.clear()
        self.zCutter = None
        self.homed, self.spaces, self._homing = False, {}, None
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
        if alarm and line.strip().split(":")[-1] not in ("2", "4", "5"):
            self.homed, self.spaces = False, {}  # the position is lost
        super().error(line, failed, alarm)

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
            if CNC.vars["m" + a] > -full / 2:  # zero at the switch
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

    def setZero(self, axes):
        for line in self.foldG92():
            self.sendGCode(line)
        z = self.relief(CNC.vars["wx"], CNC.vars["wy"])
        self.wcsSet(**{a: z if a == "z" else 0.0 for a in axes})
        self.zeroed.update(axes)
        names = ", ".join(a.upper() for a in axes)
        self.sig.message.emit(T(f"Zéro réglé : {names}", f"Zero set: {names}"))
        if "z" in axes:
            self.zCutter = self.passCutter
        if set(axes) & {"x", "y"} and self.mapDone():
            self.mapMoved = True
        self.sig.zero.emit()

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
        self.submit([*fold, *(["%wait"] if fold else []), f"{units}G91", f"G38.2Z-{distance:g}F{feed:g}", "%wait",
                     setOffset, "%wait", f"G91G0Z{retract:g}", "G90",
                     "%wait"], job=True)

    def start(self):
        if self._pause and not self._purge:
            self.resume()
            return
        self.job = "program"
        self.aborted = False
        self.total = sum(len(b) for b in self.gcode.blocks if b.enable)
        self.submit(self.gcode.compile(), sandbox=True,
                    python=self.pythonAllowed, job=True)

    def scanMap(self):
        self.job = "map"
        self.mapMoved = False
        lines = self.gcode.probe.scan()
        self.total = len(lines)
        self.submit(["G21G90", *lines], job=True)

    def stopRun(self, event=None):
        self.aborted = True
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

    def tick(self):
        now = time.time()
        while time.time() - now < 0.03:
            try:
                kind, line = self.log.get_nowait()
            except Empty:
                break
            text = str(line).strip()
            if text.startswith("[OPT:"):
                self.options = text[5:-1]
            if kind in self.KINDS:
                self.recent.append(f"{self.KINDS[kind]}: {text}")
                self.sig.log.emit(self.KINDS[kind], str(line).rstrip("\n"))
        try:
            self.feed()
        except Exception:
            Utils.addException()
        if self._homing:
            self._checkHoming(now)
        if self._posUpdate:
            self._posUpdate = False
            self._pause = "Hold" in CNC.vars["state"] or self._toolChange
            self.sig.state.emit()
        if self._gUpdate:
            self._gUpdate = False
            self.sig.state.emit()
        if self._probeUpdate:
            self._probeUpdate = False
            self.sig.probe.emit()
        self._cycleStartRun = False  # Start only after the checks, on screen
        if self._purge:
            next(self._purge, None)
        if self.free() != self._wasFree:
            self._wasFree = not self._wasFree
            self.sig.state.emit()
        if self.running != self._wasRunning:
            self._wasRunning = self.running
            self._t0 = now
            self.sig.running.emit(self.running)
            if not self.running:
                if self.job == "program":
                    self.sig.finished.emit(
                        not self.aborted and self.connected()
                        and self.hwState() not in ("Alarm", "ALARM"))
                self.sig.zero.emit()
        if self.running:
            if self._pause:
                self._t0 += now - self._last
            self.sig.progress.emit(self._acked, max(self.total, 1))
        self._last = now

    # Block and line of the program being machined
    def current(self):
        i = min(self._acked, len(self._paths)) - 1
        while i >= 0:
            if self._paths[i]:
                return self._paths[i]
            i -= 1
        return None

    def shutdown(self):
        self.timer.stop()
        self.close()
        self.tools.saveConfig()
        self.saveConfig()
        Utils.setStr("Studio", "safe", str(CNC.vars["safe"]))
        Utils.config.set("bCNC", "version", Utils.__version__)
        with open(Utils.iniUser, "w", encoding="utf-8") as f:
            Utils.config.write(f)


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
