# SPDX-License-Identifier: GPL-2.0-only
"""The Sender of bCNC driven by Qt, with what the CAM tools expect of the
application (gcode, editor, tools, refresh...)."""
import os
import time
from queue import Empty

from PySide6.QtCore import QObject, QTimer, Signal

import Utils
import Interpreter
from CNC import CNC, WCS
from Sender import Sender, NOT_CONNECTED
from ToolsPage import Tools

from .i18n import T
from .library import Library
from .simulator import Simulator
from .toolpath import Toolpath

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
        before = len(self.gcode.undoredo.undoList)
        try:
            tool.execute(self)
        except Exception as e:
            Utils.addException()
            self.sig.failed.emit(T("L'outil a échoué", "The tool failed"),
                                 f"{type(e).__name__}: {e}")
        self.previewCount = before
        self.refresh()
        return len(self.gcode.undoredo.undoList) > before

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
        self.open(address, baud)
        self.sendGCode("$$")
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
        self.sig.state.emit()

    def setZero(self, axes):
        z = self.relief(CNC.vars["wx"], CNC.vars["wy"])
        self.wcsSet(**{a: z if a == "z" else 0.0 for a in axes})
        self.zeroed.update(axes)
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
        self.submit([f"{units}G91", f"G38.2Z-{distance:g}F{feed:g}", "%wait",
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
            if kind in self.KINDS:
                self.sig.log.emit(self.KINDS[kind], str(line).rstrip("\n"))
        try:
            self.feed()
        except Exception:
            Utils.addException()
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
