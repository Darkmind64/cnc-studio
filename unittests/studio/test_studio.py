"""CNC Studio on a simulated GRBL. Needs PySide6 and a display (xvfb)."""
import math
import os
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
os.environ["CNCSTUDIO_CONFIG"] = tempfile.mkdtemp()

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtGui import QFocusEvent  # noqa: E402
from PySide6.QtWidgets import (QApplication, QLabel, QPushButton,  # noqa: E402
                               QWidget)

qt = QApplication.instance() or QApplication([])
from cncstudio.bootstrap import load  # noqa: E402

Utils = load()
import numpy as np  # noqa: E402
from CNC import CNC  # noqa: E402
from GCode import Block  # noqa: E402
from cncstudio import awake, catalog, messages, preflight, touch  # noqa: E402
from cncstudio import autostart, macros, passes, recent  # noqa: E402
from cncstudio import resume, sounds, updater  # noqa: E402
from cncstudio.dialogs import Cutters  # noqa: E402
from cncstudio.i18n import N, T  # noqa: E402
from cncstudio.simulator import Simulator  # noqa: E402
from cncstudio.toolpath import Toolpath  # noqa: E402
from cncstudio.window import Settings, Window, qr  # noqa: E402

SAMPLE = os.path.join(REPO, "unittests", "screenshot", "sample.gcode")


def wait(cond, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        qt.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return False


def idle(w):
    e = w.engine
    return (e.hwState() == "Idle" and not e.running and not e._purge
            and not e.programs and not e.sline and e.queue.empty())


class Studio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim = Simulator()
        cls.w = Window(qt)
        cls.failures = []
        cls.w.failed = lambda a, b: cls.failures.append((a, b))
        cls.w.engine.sig.failed.disconnect()
        cls.w.engine.sig.failed.connect(
            lambda a, b: cls.failures.append((a, b)))
        cls.w.show()

    @classmethod
    def tearDownClass(cls):
        cls.w.engine.shutdown()
        cls.sim.close()

    def setUp(self):
        self.e = self.w.engine
        self.failures.clear()

    def connect(self):
        if not self.e.connected():
            self.e.openPort(self.sim.url, 115200,
                            "GRBL1")
        self.assertTrue(wait(lambda: idle(self.w)
                             and "grbl_132" in CNC.vars))

    def levels(self):
        return {t: lv for lv, t, _d in preflight.run(self.e)}

    def test_1_every_tool_has_a_plain_name(self):
        names = {t.name for t in self.e.tools.pluginList()}
        self.assertGreater(len(names), 45)
        self.assertEqual(names - set(catalog.TOOLS), set())

    def test_2_open_and_checks_offline(self):
        self.w.openFile(SAMPLE)
        lo, hi = self.e.path.cutBounds()
        self.assertAlmostEqual(lo[2], -0.1, 3)
        self.assertAlmostEqual(hi[0], 33.25, 1)
        self.assertEqual(preflight.worst(preflight.run(self.e)), "block")

    def test_3_preview_is_undone_or_kept(self):
        e = self.e
        self.w.openFile(SAMPLE)
        n = len(e.gcode.blocks)
        tool = e.tools["SimpleRectangle"]
        self.assertTrue(e.previewTool(tool))
        self.assertGreater(len(e.gcode.blocks), n)
        e.cancelPreview()
        self.assertEqual(len(e.gcode.blocks), n)
        e.previewTool(tool)
        e.keepPreview()
        self.assertGreater(len(e.gcode.blocks), n)
        e.undo()
        self.assertEqual(len(e.gcode.blocks), n)
        self.assertEqual(self.failures, [])

    def test_4_run_a_program(self):
        e = self.e
        self.connect()
        e.home()
        self.assertTrue(wait(lambda: e.homed and idle(self.w)))
        self.w.openFile(SAMPLE)
        e.setZero("xyz")
        self.assertTrue(wait(lambda: idle(self.w)
                             and abs(CNC.vars["wx"]) < 1e-6))
        # Z0 is 1 mm under the top of the travel, the program goes to 2
        self.assertIn("block", self.levels().values())
        e.sendGCode("G90G21G0Z-10")
        wait(lambda: CNC.vars["wz"] == -10 and idle(self.w))
        e.setZero("z")
        wait(lambda: idle(self.w) and CNC.vars["wz"] == 0)
        self.assertNotIn("block", self.levels().values())
        e.start()
        self.assertTrue(wait(lambda: e.running, 5))
        self.assertTrue(wait(lambda: idle(self.w), 90))
        self.assertEqual(self.failures, [])
        self.assertAlmostEqual(CNC.vars["wz"], 2.0, 2)

    def test_5_pause_and_stop(self):
        e = self.e
        self.connect()
        e.start()
        self.assertTrue(wait(lambda: e.hwState() == "Run" and e._acked > 5))
        e.pause()
        self.assertTrue(wait(lambda: e.hwState() == "Hold"
                             and self.w.bGo.isEnabled()))
        e.pause()
        self.assertTrue(wait(lambda: e.hwState() == "Run"))
        self.w.stop()
        self.assertTrue(wait(lambda: not e.running and not e._purge, 20))
        self.assertTrue(wait(lambda: idle(self.w)
                             or e.hwState() in ("Alarm", "ALARM")))
        if e.hwState() != "Idle":
            e.unlock()
        self.assertTrue(wait(lambda: idle(self.w)))

    def test_6_jog_stops_on_release(self):
        e = self.e
        self.connect()
        jog = self.w.setup.jog
        jog.setStep(1.0)
        x = CNC.vars["mx"]
        jog.press((1, 0, 0))
        jog.release()
        self.assertTrue(wait(lambda: abs(CNC.vars["mx"] - x - 1) < 1e-3
                             and idle(self.w)))
        jog.setStep(None)
        jog.press((1, 0, 0))
        wait(lambda: False, 0.6)
        jog.release()
        wait(lambda: False, 0.5)  # the position shown is late
        self.assertTrue(idle(self.w))
        x = CNC.vars["mx"]
        wait(lambda: False, 0.5)
        self.assertEqual(CNC.vars["mx"], x)
        # frozen window: nothing more is sent, the move ends by itself
        jog.press((-1, 0, 0))
        jog.timer.stop()
        self.assertTrue(wait(lambda: idle(self.w), 3))
        jog.release()

    def test_7_probe_z_and_relief(self):
        e = self.e
        self.connect()
        s = self.w.setup
        self.assertFalse(s.probe.isEnabled())  # plate not tested yet
        self.sim.contact = True
        self.assertTrue(wait(lambda: s.tested))
        self.assertFalse(s.probe.isEnabled())  # still touching
        self.sim.contact = False
        self.assertTrue(wait(s.probe.isEnabled))
        s.plate.setValue(12.0)
        s.dist.setValue(60)
        s.probeZ()
        self.assertTrue(wait(lambda: "z" in e.zeroed and idle(self.w)
                             and CNC.vars["wz"] > 0))
        # 12 mm plate, raised by 5 after the contact
        self.assertAlmostEqual(CNC.vars["wz"], 17.0, 2)
        # now without a plate: the surface is 12 mm above this zero
        s.plate.setValue(0)
        s.probeZ()
        self.assertTrue(wait(lambda: abs(CNC.vars["wz"] - 5) < 0.01
                             and idle(self.w)))
        s.nx.setValue(3)
        s.ny.setValue(3)
        s.runMap()
        probe = e.gcode.probe
        self.assertTrue(wait(lambda: len(probe.points) == 9
                             and idle(self.w), 30))
        z = [p[2] for p in probe.points]
        self.assertAlmostEqual(max(z) - min(z), 0.004 * 32.93 + 0.006 * 25.65,
                               2)
        self.assertEqual(self.failures, [])
        lines = [str(x) for x in e.gcode.compile()]
        self.assertGreater(len(lines), sum(map(len, e.gcode.blocks)))
        s.clearMap()

    def test_9_printed_circuit(self):
        e, w = self.e, self.w
        self.connect()
        c = w.prepare.circuit
        c.openFolder(os.path.join(HERE, "board"))
        self.assertEqual(sorted(os.path.basename(f)
                                for v in c.files.values() for f in
                                (v if isinstance(v, list) else [v])),
                         ["demo-Edge_Cuts.gbr", "demo-F_Cu.gbr", "demo.drl"])
        c.make()
        self.assertEqual(self.failures, [])
        kinds = [p.kind for p in c.passes]
        self.assertEqual(kinds, ["copper", "drill", "drill", "outline"])
        depth = []
        for p in c.passes:
            c.load(p)
            lo, hi = e.path.cutBounds()
            depth.append(round(lo[2], 3))
            self.assertEqual(e.path.errors, [])
            # the board is 30 x 20 mm, its corner at zero
            r = 0.51 if p.kind == "outline" else 0.01
            self.assertGreater(lo[0], -r)
            self.assertLess(hi[0], 30 + r)
            self.assertGreater(lo[1], -r)
            self.assertLess(hi[1], 20 + r)
        self.assertEqual(depth, [-0.1, -1.8, -1.8, -1.7])
        # the opening 6 x 4 mm is cut inside its line, before the outside
        e.editor.selectAll()
        boxes = [e.gcode.blocks[i] for i in e.editor.blocks
                 if e.gcode.blocks[i].enable]
        self.assertLess(boxes[0].xmax - boxes[0].xmin, 5.2)
        self.assertGreater(boxes[-1].xmax - boxes[-1].xmin, 30.5)
        # tabs: a part of the outline stays above the bottom
        zs = e.path.seg[(e.path.kind == 1) & e.path.enabled][:, 5]
        self.assertTrue(((zs > -1.2) & (zs < -1.0)).any())

    def test_9b_back_side_is_turned_over(self):
        e, c = self.e, self.w.prepare.circuit
        front = {}
        from cncstudio import passes, library
        files = passes.findFiles(os.path.join(HERE, "board"))
        lib = e.library
        for back in (False, True):
            b = passes.Builder(e, back)
            made = b.build(files, lib.cutters[0], 0.1, lib.cutters[1], 1.6, 4)
            passes.show(e, made[2])  # the 3 mm hole, at 15 of 30 mm
            passes.show(e, made[1])
            front[back] = sorted(round(float(x), 2) for x in set(
                e.path.seg[e.path.kind == 1][:, 0]))
        self.assertEqual(front[False], [5.0, 8.0, 25.0])
        self.assertEqual(front[True], [5.0, 22.0, 25.0])
        c.closed()

    def test_9c_z_zero_again_after_each_cutter(self):
        e, w = self.e, self.w
        self.connect()
        c = w.prepare.circuit
        c.openFolder(os.path.join(HERE, "board"))
        c.make()
        text = T("Zéro Z à refaire", "Z zero to be set again")
        self.assertEqual(self.levels().get(text), "block")
        e.sendGCode("G53G90G21G0Z-20")
        self.assertTrue(wait(lambda: CNC.vars["mz"] == -20 and idle(w)))
        e.setZero("xyz")
        self.assertTrue(wait(lambda: idle(w) and CNC.vars["wz"] == 0))
        self.assertNotIn("block", self.levels().values())
        e.start()
        self.assertTrue(wait(lambda: e.running, 5))
        self.assertTrue(wait(lambda: c.passes[0].done, 60))
        self.assertTrue(wait(e.free))
        self.assertFalse(w.machining.nextCard.isHidden())
        w.machining.goNext()
        self.assertIs(c.active, c.passes[1])
        self.assertEqual(self.levels().get(text), "block")
        # stopped: the pass is not done
        e.setZero("z")
        self.assertTrue(wait(lambda: idle(w)))
        e.start()
        self.assertTrue(wait(lambda: e._acked > 3))
        w.stop()
        self.assertTrue(wait(lambda: not e.running and not e._purge))
        wait(lambda: False, 0.3)
        self.assertFalse(c.passes[1].done)
        if e.hwState() != "Idle":
            e.unlock()
        self.assertTrue(wait(lambda: idle(w)))
        c.closed()

    def test_9d_zero_on_the_relief(self):
        """Z zeroed elsewhere on the plate agrees with the relief"""
        e = self.e
        self.connect()
        p = e.gcode.probe
        p.clear()
        p.xmin, p.xmax, p.ymin, p.ymax, p.xn, p.yn = 0, 20, 0, 20, 2, 2
        p.xstep()
        p.ystep()
        p.makeMatrix()
        p.matrix[:] = [[0.0, 0.4], [0.0, 0.4]]
        p.points[:] = [[0, 0, 0], [20, 0, .4], [0, 20, 0], [20, 20, .4]]
        e.setZero("xy")
        self.assertTrue(wait(lambda: idle(self.w)))
        e.sendGCode("G90G21G0X10Y0")
        self.assertTrue(wait(lambda: abs(CNC.vars["wx"] - 10) < 1e-3
                             and idle(self.w)))
        e.setZero("z")
        self.assertTrue(wait(lambda: abs(CNC.vars["wz"] - 0.2) < 1e-3))
        e.mapMoved = False
        p.clear()

    def test_9e_machine_library(self):
        e = self.e
        self.connect()
        lib = e.library
        lib.setMachine("cubiko")
        self.assertEqual((CNC.travel_x, CNC.travel_y, CNC.travel_z),
                         (145, 110, 39))
        from cncstudio.toolpath import travel
        self.assertEqual(travel("x"), 145)  # GRBL says 300: the shorter
        self.assertTrue(any("300" in d for d in lib.differences()))
        self.assertIn("S9000", e.gcode.header)
        lib.setMachine("3018prover")
        self.assertEqual(travel("y"), 155)
        from cncstudio.dialogs import Cutters, Machines
        d = Machines(e, self.w)
        n = d.list.count()
        d.read()
        self.assertEqual(d.list.count(), n + 1)
        self.assertEqual(d.current()["x"], 300)
        d.name.setText("Atelier")
        d.use()
        self.assertEqual(lib.machine()["name"], "Atelier")
        self.assertEqual(lib.differences(), [])
        from cncstudio.library import Library
        self.assertEqual(Library(e).machine()["name"], "Atelier")
        d = Cutters(e, self.w)
        d.add()
        d.name.setText("Essai")
        d.w["diameter"].setValue(1.5)
        d.use()
        self.assertEqual(CNC.vars["diameter"], 1.5)
        self.assertEqual(e.tools["EndMill"].label().split()[1], "Essai")

    def test_9g_simulator_of_the_application(self):
        e = self.e
        e.close()
        e.library.setMachine("cubiko")
        e.openPort("sim", 115200, "GRBL1")
        self.assertTrue(e.simulator)
        self.assertTrue(wait(lambda: idle(self.w)
                             and CNC.vars.get("grbl_130") == "145"))
        self.assertEqual(e.library.differences(), [])
        self.w.setup.update_()
        self.assertFalse(self.w.setup.fake.isHidden())
        e.close()
        self.assertIsNone(e.simulator)

    def test_9h_the_table_is_where_the_machine_is(self):
        e = self.e
        old = self.sim.positive
        for positive in (False, True):
            e.close()
            e.library.machineId = ""
            e.library.apply()
            self.sim.positive = positive
            self.connect()
            self.assertIsNone(e.table())  # not homed yet
            e.home()
            self.assertTrue(wait(lambda: e.homed and idle(self.w)))
            self.assertEqual("Z" in e.options, positive)
            e.setZero("xyz")
            self.assertTrue(wait(lambda: idle(self.w) and not any(
                CNC.vars["w" + a] for a in "xyz")))
            low, high = e.table()
            # home is front left: the table is on the positive side
            margin = 0 if positive else 1
            for got, want in zip(low[:2] + high[:2], [
                    -margin, -margin, 300 - margin, 200 - margin]):
                self.assertAlmostEqual(got, want, 3)
            self.assertAlmostEqual(high[2], margin, 3)
            self.assertAlmostEqual(low[2], margin - 60, 3)
            self.assertEqual(e.outside([0, 0, -1], [100, 50, 0]), [])
            self.assertTrue(e.outside([-50, 0, -1], [0, 50, 0]))
            self.assertIn("Homed: True", e.diagnostic())
            # the shorter travel of the profile starts at the switches
            e.library.setMachine("cubiko")
            e.home()
            self.assertTrue(wait(lambda: e.homed and idle(self.w)))
            low, high = e.table()
            self.assertAlmostEqual(low[0], -margin, 3)
            self.assertAlmostEqual(high[0], 145 - margin, 3)
        self.sim.positive = old
        e.close()

    def test_9i_late_refresh_is_not_an_error(self):
        self.connect()
        self.e.clearError()
        self.e.error("error:8", "$#\n")
        self.assertFalse(CNC.vars.get("errcode"))
        self.e.error("error:9", "G0X1\n")
        self.assertTrue(CNC.vars.get("errcode"))
        self.e.clearError()

    def test_9j_same_scale_in_the_flat_views(self):
        v = self.w.view
        self.w.openFile(SAMPLE)
        scales = []
        for name in ("top", "front", "right"):
            v.setView(name)
            scales.append(v.scale)
        self.assertEqual(len(set(scales)), 1)
        a, b = v.project((0, 0, 0)), v.project((0, 0, 15))
        self.assertAlmostEqual(a.y() - b.y(), 15 * v.scale, 3)
        v.setView("3d")

    def test_9k_g92_is_moved_into_g54(self):
        e = self.e
        e.close()
        self.connect()
        e.home()
        self.assertTrue(wait(lambda: e.homed and idle(self.w)))
        # as found on a real Cubiko
        for line in ("G21G10L2P1X-148Y9.984Z10", "G21G92X40Y-20Z3", "$#"):
            e.sendGCode(line)
        self.assertTrue(wait(lambda: idle(self.w) and e.g92()
                             and CNC.vars["wx"] == 40))
        self.w.openFile(SAMPLE)
        title = T("Zéro pièce temporaire (G92)", "Temporary work zero (G92)")
        self.assertEqual(self.levels().get(title), "block")
        e.setZero("z")
        self.assertTrue(wait(lambda: idle(self.w) and CNC.vars["wz"] == 0
                             and not e.g92()))
        self.assertEqual((CNC.vars["wx"], CNC.vars["wy"]), (40, -20))
        self.assertNotIn(title, self.levels())
        # the same when the zero comes from the probe
        e.sendGCode("G21G92X40Y-20Z3")
        e.sendGCode("$#")
        self.assertTrue(wait(lambda: idle(self.w) and e.g92()))
        e.probeZ(12.0, 60, 100, 5)
        self.assertTrue(wait(lambda: abs(CNC.vars["wz"] - 17) < 0.01
                             and idle(self.w) and not e.g92()))
        e.setZero("z")
        self.assertTrue(wait(lambda: idle(self.w) and CNC.vars["wz"] == 0))
        e.mcontrol.softReset()  # the reset of a STOP or a power off
        wait(lambda: False, 0.5)
        e.sendGCode("$X")
        self.assertTrue(wait(lambda: idle(self.w)))
        self.assertEqual((CNC.vars["wx"], CNC.vars["wy"], CNC.vars["wz"]),
                         (40, -20, 0))

    def test_9l_jog_stays_within_the_travel(self):
        e = self.e
        e.close()
        self.sim.positive = True
        e.library.setMachine("cubiko")
        self.connect()
        e.home()
        self.assertTrue(wait(lambda: e.homed and idle(self.w)))
        jog = self.w.setup.jog
        jog.setStep(10.0)
        for d in ((-1, 0, 0), (0, 0, 1)):  # already at the end
            jog.press(d)
            jog.release()
        for _i in range(6):  # 6 x 10 mm down, for 39
            jog.press((0, 0, -1))
            jog.release()
        self.assertTrue(wait(lambda: abs(CNC.vars["mz"] + 39) < 0.01
                             and idle(self.w)))
        self.assertEqual((CNC.vars["mx"], CNC.vars["my"]), (0, 0))
        jog.setStep(None)
        jog.feedXY.setValue(20000)
        jog.press((1, 0, 0))
        wait(lambda: CNC.vars["mx"] > 144.9, 5)
        wait(lambda: False, 0.4)
        jog.release()
        wait(lambda: False, 0.5)
        self.assertAlmostEqual(CNC.vars["mx"], 145, 1)
        jog.feedXY.setValue(1000)
        jog.setStep(1.0)
        self.sim.positive = False
        e.library.machineId = ""
        e.library.apply()
        e.close()

    def test_9m_the_real_cubiko_matches_its_profile(self):
        e = self.e
        e.close()
        old = self.sim.settings
        self.sim.settings = dict(old, **{}) | {130: 152, 131: 113, 132: 39}
        e.library.setMachine("cubiko")
        self.connect()
        self.assertEqual(e.library.differences(), [])
        self.sim.settings = old
        e.library.machineId = ""
        e.library.apply()
        e.close()

    def touchScreen(self, width, height):
        Utils.setBool("Studio", "touchfull", False)
        self.w.setTouch(True)
        self.w.resize(width, height)
        self.assertTrue(wait(lambda: self.w.width() == width
                             and self.w.height() == height))
        wait(lambda: False, 0.1)

    def modal(self, act, answer):
        """Runs act, which opens a window, and answer in that window"""
        seen = []

        def look():
            d = qt.activeModalWidget()
            if d is None:
                return QTimer.singleShot(20, look)
            seen.append(d)
            try:
                answer(d)
            finally:
                d.close()
        QTimer.singleShot(20, look)
        act()
        self.assertTrue(wait(lambda: seen))
        return seen[0]

    def test_9n_touch_fits_small_screens(self):
        w = self.w
        w.openFile(SAMPLE)
        self.e.gcode.resetModified()
        self.connect()
        for size in ((800, 600), (1024, 768)):
            self.touchScreen(*size)
            self.assertEqual(w.compact, size[0] < 1000)
            w.setMode(1)
            w.setup.setCurrentIndex(0)
            wait(lambda: False, 0.1)
            self.assertEqual(
                w.setup.movePanel.verticalScrollBar().maximum(), 0)
            for b in (*w.setup.jog.buttons, *w.setup.zeros, w.bGo, w.bPause,
                      w.bStop, w.tmodes.button(0)):
                self.assertGreaterEqual(min(b.width(), b.height()), 48,
                                        b.text())
                at = b.mapTo(w, b.rect().bottomRight())
                self.assertTrue(w.rect().contains(at), b.text())
        w.setTouch(False)
        self.assertTrue(w.mouseBar.isVisible())
        self.assertTrue(w.view.isVisible() and w.stack.isVisible())

    def test_9o_switch_while_a_program_runs(self):
        w, e = self.w, self.e
        w.openFile(SAMPLE)
        e.gcode.resetModified()
        self.connect()
        done = []
        e.sig.finished.connect(done.append)
        e.start()
        self.assertTrue(wait(lambda: e._acked > 10))
        Utils.setBool("Studio", "touchfull", False)
        seen = []
        w.activateWindow()
        self.assertTrue(wait(w.isActiveWindow, 5))
        for on in (True, False, True, False):
            QTest.keyClick(w, Qt.Key.Key_F11)
            self.assertTrue(wait(lambda: w.touch == on, 3))
            seen.append(e.running)
        self.assertTrue(wait(lambda: done, 90))
        self.assertTrue(seen[0], seen)  # the program outlives a switch
        self.assertEqual((done, self.failures), ([True], []))

    def test_9p_pads(self):
        w = self.w
        self.touchScreen(800, 600)
        w.setMode(1)
        w.setup.setCurrentIndex(1)
        wait(lambda: False, 0.1)
        field = w.setup.plate
        field.setValue(10)

        def tap():
            QTest.mouseClick(field.lineEdit(), Qt.MouseButton.LeftButton)

        def type_(d):
            keys = {b.text(): b for b in d.findChildren(QPushButton)}
            d.text.deselect()  # as a late focus change does
            for k in "5" + T(",", ".") + "25":
                keys[k].click()
            self.assertEqual(d.value(), 5.25)
            keys["C"].click()
            self.assertFalse(d.bOk.isEnabled())
            keys["9"].click(), keys["9"].click(), keys["9"].click()
            self.assertFalse(d.bOk.isEnabled())  # above the range
            keys["C"].click(), keys["7"].click()
            d.bOk.click()
        self.modal(tap, type_)
        self.assertTrue(wait(lambda: field.value() == 7))
        field.setValue(10)

        def files(d):
            names = [d.list.item(i).text() for i in range(d.list.count())]
            self.assertIn("sample.gcode", names)
            self.assertFalse(d.bOk.isEnabled())
            d.tapped(d.list.item(names.index("sample.gcode")))
            d.bOk.click()
        found = []
        self.modal(lambda: found.append(touch.openFile(
            w, "", os.path.dirname(SAMPLE), "G-code (*.ngc *.gcode)")), files)
        self.assertEqual(found, [SAMPLE])
        w.setTouch(False)
        tap()  # the mouse interface opens nothing
        wait(lambda: False, 0.2)
        self.assertIsNone(qt.activeModalWidget())

    def test_9q_stop_with_another_finger(self):
        w, jog = self.w, self.w.setup.jog
        self.connect()
        self.touchScreen(800, 600)
        w.setMode(1)
        w.setup.setCurrentIndex(0)
        wait(lambda: False, 0.1)
        jog.setStep(None)
        plus = next(b for b in jog.buttons if b.text() == "X+")
        dev = QTest.createTouchDevice()
        start = CNC.vars["mx"]
        d = -1 if start > -20 else 1
        plus = plus if d > 0 else next(b for b in jog.buttons
                                       if b.text() == "X−")
        QTest.touchEvent(w, dev).press(0, plus.rect().center(),
                                       plus).commit()
        self.assertTrue(wait(lambda: abs(CNC.vars["mx"] - start) > 1, 5))
        stops = []
        w.engine.stopRun = lambda: stops.append(1)
        try:
            QTest.touchEvent(w, dev).stationary(0).press(
                1, w.bStop.rect().center(), w.bStop).commit()
        finally:
            del w.engine.stopRun
        self.assertEqual(stops, [1])
        self.assertIsNone(jog.held)
        QTest.touchEvent(w, dev).release(0, plus.rect().center(),
                                         plus).release(
            1, w.bStop.rect().center(), w.bStop).commit()
        self.assertTrue(wait(lambda: idle(w)))
        # sliding off a button stops too
        QTest.touchEvent(w, dev).press(0, plus.rect().center(),
                                       plus).commit()
        self.assertIsNotNone(jog.held)
        QTest.touchEvent(w, dev).move(0, plus.rect().bottomRight()
                                      + QPoint(90, 90), plus).commit()
        self.assertIsNone(jog.held)
        QTest.touchEvent(w, dev).release(0, plus.rect().bottomRight()
                                         + QPoint(90, 90), plus).commit()
        self.assertTrue(wait(lambda: idle(w)))
        # two fingers zoom the view
        w.setMode(3)
        wait(lambda: False, 0.2)
        v, before = w.view, w.view.scale
        c = v.rect().center()
        QTest.touchEvent(v, dev).press(0, c - QPoint(40, 0), v).press(
            1, c + QPoint(40, 0), v).commit()
        QTest.touchEvent(v, dev).move(0, c - QPoint(80, 0), v).move(
            1, c + QPoint(80, 0), v).commit()
        self.assertAlmostEqual(v.scale / before, 2, 1)
        QTest.touchEvent(v, dev).release(0, c, v).release(1, c, v).commit()
        jog.setStep(1.0)
        w.setTouch(False)

    def test_9r_shape_runs_in_the_air(self):
        """The trial of the sheet: a shape, three zeros, pause, STOP"""
        w, e = self.w, self.e
        e.library.setMachine("cubiko")
        self.connect()
        for name in ("SimpleRectangle", "SimpleLine", "SimpleArc"):
            e.gcode.init()
            e.previewTool(e.tools[name])
            e.keepPreview()
            self.assertTrue(e.path.feedFirst, name)
            e.undo()
            e.redo()
            self.assertTrue(e.path.feedFirst, name)
        e.gcode.init()
        e.previewTool(e.tools["SimpleRectangle"])
        e.keepPreview()
        code = [str(s).lower() for b in e.gcode.blocks for s in b]
        moves = [s for s in code if s.startswith("g0 ")]
        self.assertIn("z", moves[0])  # up before the first move
        self.assertEqual(sum("f" in s for s in code
                             if s.startswith("g1")), 1)
        feed = CNC.vars["cutfeed"]
        self.assertGreater(feed, 0)
        e.zeroed.clear()
        for k, b in enumerate(w.setup.zeros):
            w.setup.update_()
            self.assertTrue(wait(b.isEnabled))
            b.click()
            self.assertTrue(b.text().endswith("✓"))
            self.assertTrue(wait(lambda: idle(w) and abs(
                CNC.vars["w" + "xyz"[k]]) < 0.01))
        self.assertEqual(e.zeroed, set("xyz"))
        found = [r for r in preflight.run(e) if r[0] == "block"
                 and "G92" not in r[1]]
        self.assertEqual([r for r in found if "course" not in r[1]
                          and "travel" not in r[1]], [])
        done = []
        e.sig.finished.connect(done.append)
        e.start()
        self.assertTrue(wait(lambda: done, 60))
        self.assertEqual((done, self.failures), ([True], []))

    def test_9s_drill_asks_for_its_values(self):
        e = self.e
        tool = e.tools["SimpleDrill"]
        for k in ("depth", "peck", "drillFeed"):
            tool[k] = ""
        self.assertFalse(e.previewTool(tool))
        self.assertEqual(len(self.failures), 1)
        self.failures.clear()
        tool["depth"], tool["peck"], tool["drillFeed"] = -2.0, 1.0, 100.0
        self.assertTrue(e.previewTool(tool))
        self.assertTrue(e.path.feedFirst)
        self.assertEqual(self.failures, [])
        e.cancelPreview()

    def release(self, tag, trial=True, digest="sha256:" + "0" * 64,
                url=None, body="- Nouveau\n\nSHA-256\nabc"):
        name = f"CNC-Studio-{tag[8:]}-setup.exe"
        return dict(tag_name=tag, prerelease=trial, draft=False, body=body,
                    assets=[dict(name=name, size=5_000_000, digest=digest,
                                 browser_download_url=url or updater.FILES
                                 + f"{tag}/{name}")])

    def test_9t_versions_to_offer(self):
        R = self.release
        found = updater.newer([
            R("studio-v0.9.9"), R("studio-v0.11.0"), R("studio-v0.12.0"),
            R("v0.20.0"), R("1.0.4"), R("studio-v0.10.10"),
            R("studio-v0.30.0", digest=None),
            R("studio-v0.31.0", url="https://example.com/x-setup.exe")],
            "0.11.0")
        self.assertEqual([v for v, _b, _a in found], [(0, 12, 0)])
        self.assertNotIn("SHA", updater.notes(found))
        self.assertEqual(len(updater.newer([R("studio-v1.2.0")], "1.1.0")), 0)
        self.assertEqual(len(updater.newer([R("studio-v1.2.0", False)],
                                           "1.1.0")), 1)

    def test_9u_download_is_checked(self):
        import hashlib
        import http.server
        data = os.urandom(900_000)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_a):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        asset = dict(name="a-setup.exe", size=len(data), browser_download_url=
                     f"http://127.0.0.1:{server.server_port}/",
                     digest="sha256:" + hashlib.sha256(data).hexdigest())
        seen = []
        path = updater.download(asset, lambda *a: seen.append(a),
                                lambda: False)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(seen[-1], (len(data), len(data)))
        self.assertIsNone(updater.download(asset, lambda *a: None,
                                           lambda: True))
        with self.assertRaises(OSError):
            updater.download({**asset, "digest": "sha256:" + "0" * 64},
                             lambda *a: None, lambda: False)
        server.shutdown()
        server.server_close()

    def test_9v_portable_replaced_or_untouched(self):
        def make(name, text):
            d = tempfile.mkdtemp()
            os.mkdir(os.path.join(d, "_internal"))
            for f in (updater.EXE, "_internal/" + name):
                with open(os.path.join(d, f), "w") as out:
                    out.write(text)
            return d

        def names(d):
            return sorted(os.listdir(d) + os.listdir(d + "/_internal"))
        new, old = make("new.dll", "2"), make("old.dll", "1")
        os.mkdir(os.path.join(old, "settings"))
        before = names(old)
        real, shutil_ = updater.shutil.copytree, updater.shutil

        def fails(*_a):
            raise OSError("disk full")
        shutil_.copytree = fails
        try:
            with self.assertRaises(OSError):
                updater.replace(new, old)
        finally:
            shutil_.copytree = real
        self.assertEqual(names(old), before)
        with open(os.path.join(old, updater.EXE)) as f:
            self.assertEqual(f.read(), "1")
        updater.replace(new, old)
        self.assertEqual(names(old), sorted(
            [updater.EXE, "_internal", "new.dll", "settings"]))

    def test_9w_update_offered(self):
        w, u = self.w, self.w.updater
        self.connect()
        self.touchScreen(800, 600)
        u.received([self.release("studio-v99.0.0")], "", False)
        self.assertTrue(u.strip.isVisible())
        w.setMode(1)
        w.setup.setCurrentIndex(0)
        wait(lambda: False, 0.1)
        self.assertEqual(w.setup.movePanel.verticalScrollBar().maximum(), 0)
        self.e.running = True
        u.refresh()
        self.assertFalse(u.strip.isVisible())  # not while machining
        self.assertFalse(u.allowed() and self.e.connected())
        self.e.running = False
        u.refresh()
        d = self.modal(u.show_, lambda d: d.ignore())
        self.assertIn("99.0.0", d.windowTitle() + "".join(
            x.text() for x in d.findChildren(QLabel)))
        self.assertFalse(u.strip.isVisible())
        u.received([self.release("studio-v99.0.0")], "", False)
        self.assertFalse(u.strip.isVisible())  # skipped
        u.received([self.release("studio-v99.0.1")], "", False)
        self.assertTrue(u.strip.isVisible())
        u.later()
        w.setTouch(False)

    def test_a1_stop_in_every_message(self):
        w, e = self.w, self.e
        w.openFile(SAMPLE)
        e.gcode.resetModified()
        self.connect()
        for on in (False, True):
            Utils.setBool("Studio", "touchfull", False)
            w.setTouch(on)
            done = []
            e.sig.finished.connect(done.append)
            e.start()
            self.assertTrue(wait(lambda: e._acked > 10))

            def stop(d):
                acked = e._acked  # the program goes on under the message
                self.assertTrue(wait(lambda: e._acked > acked or done, 5))
                b = next(b for b in d.findChildren(QPushButton)
                         if b.objectName() == "stop")
                self.assertTrue(b.isVisible())
                b.click()
                self.assertTrue(wait(lambda: not e.running, 10))
            self.modal(lambda: messages.tell(w, "Test", "Message"), stop)
            self.assertEqual(done, [False])
            e.sig.finished.disconnect(done.append)
            self.assertTrue(wait(lambda: e.free()))
            if e.hwState() != "Idle":
                e.unlock()
            self.assertTrue(wait(lambda: idle(w)))
        w.setTouch(False)
        # the windows of the mouse interface too
        d = self.modal(lambda: Settings(w).exec(), lambda d: None)
        self.assertTrue(any(b.objectName() == "stop"
                            for b in d.findChildren(QPushButton)))

    def test_a2_enter_does_not_accept(self):
        got = []

        def enter(d):
            QTest.keyClick(d, Qt.Key.Key_Return)
        self.modal(lambda: got.append(messages.ask(
            self.w, "Test", "?", "Go")), enter)
        self.assertEqual(got, [False])

    def test_a3_awake_while_it_works(self):
        w, e = self.w, self.e
        w.openFile(SAMPLE)
        e.gcode.resetModified()
        self.connect()
        self.assertFalse(awake.state)
        done = []
        e.sig.finished.connect(done.append)
        e.start()
        self.assertTrue(wait(lambda: awake.state, 5))
        self.assertTrue(wait(lambda: done, 60))
        self.assertTrue(wait(lambda: not awake.state, 5))

    def test_a4_spindle_by_hand(self):
        w, e = self.w, self.e
        self.connect()
        self.assertTrue(wait(lambda: e.free() and idle(w)))
        w.setup.update_()
        self.assertTrue(w.setup.spinOn.isEnabled())
        e.spindle(4000)
        self.assertTrue(e.spinning())
        self.assertTrue(wait(lambda: CNC.vars["curspindle"] == 4000))
        w.setup.tested = True
        w.setup.update_()
        self.assertFalse(w.setup.probe.isEnabled())
        self.assertTrue(e.spinning() and awake.state)
        w.setup.spinOff.click()
        self.assertTrue(wait(lambda: not e.spinning() and idle(w)))
        e.spindle(4000)
        self.assertTrue(wait(lambda: CNC.vars["curspindle"] == 4000))
        w.stop()
        self.assertTrue(wait(lambda: not e.spinning() and e.free()))
        self.assertTrue(wait(lambda: not awake.state))
        w.setup.tested = False
        if e.hwState() != "Idle":
            e.unlock()
        self.assertTrue(wait(lambda: idle(w)))

    def test_a5_soft_limits(self):
        e = self.e
        e.close()
        self.sim.settings[20] = 0
        self.connect()
        self.assertIs(e.softLimits(), False)
        self.assertTrue(wait(e.ready))
        e.setSoftLimits(True)
        self.assertTrue(wait(lambda: e.softLimits() is True))
        self.assertEqual(self.sim.settings[20], 1)
        self.assertTrue(wait(e.ready))
        e.setSoftLimits(False)
        self.assertTrue(wait(lambda: e.softLimits() is False))
        e.close()
        self.assertIsNone(e.softLimits())

    def test_a6_zero_asked_during_a_move(self):
        w, e = self.w, self.e
        self.connect()
        e.zeroed.clear()
        for b in w.setup.zeros:
            w.setup.update_()
        x = CNC.vars["mx"]
        e.sendGCode("G21G91G1X-30F300")
        e.sendGCode("G90")
        self.assertTrue(wait(lambda: e.hwState() == "Run", 5))
        self.assertTrue(w.setup.zeros[0].isEnabled())
        w.setup.zeros[0].click()
        self.assertEqual(e.waiting[0], {"x": 0.0})
        self.assertNotIn("x", e.zeroed)
        self.assertTrue(w.setup.zeros[0].text().endswith("…"))
        self.assertTrue(wait(lambda: "x" in e.zeroed, 10))
        self.assertTrue(wait(lambda: idle(w) and CNC.vars["wx"] == 0))
        self.assertAlmostEqual(CNC.vars["mx"], x - 30, 2)
        # a new move cancels it
        e.zeroed.clear()
        e.sendGCode("G21G91G1X30F300")
        e.sendGCode("G90")
        self.assertTrue(wait(lambda: e.hwState() == "Run", 5))
        e.setZero("x")
        e.dropZero()
        self.assertTrue(wait(lambda: idle(w)))
        wait(lambda: False, 0.6)
        self.assertNotIn("x", e.zeroed)

    def test_a7_depth_of_the_shapes(self):
        e = self.e
        e.library.setMachine("cubiko")
        step = CNC.vars["stepz"]
        for name, closed in (("SimpleRectangle", True), ("SimpleArc", True),
                             ("SimpleLine", False)):
            tool = e.tools[name]
            if name == "SimpleArc":
                tool["radius"] = 5
            tool["depth"] = 2.5 * step  # three passes, any sign
            e.gcode.init()
            e.previewTool(tool)
            low, _high = e.path.cutBounds()
            self.assertAlmostEqual(low[2], -2.5 * step, 4)
            code = [str(s).lower() for b in e.gcode.blocks for s in b]
            self.assertEqual(sum("g1 z-" in s for s in code), 3, code)
            self.assertEqual(e.path.sinkingRapids, 0)
            ups = sum(s.startswith("g0 z3") for s in code)
            self.assertEqual(ups, 2 if closed else 4)
            tool["depth"] = 0
            e.cancelPreview()
        self.assertEqual(self.failures, [])

    def test_b1_every_tool_works_or_explains(self):
        """With its default values, on a rectangle or two"""
        e = self.e
        e.library.setMachine("cubiko")
        bad, said = [], []
        real, messages.tell = messages.tell, lambda _p, a, b: said.append(
            (tool.name, a, b))
        self.addCleanup(setattr, messages, "tell", real)
        for tool in e.tools.pluginList():
            if tool.name in catalog.HIDDEN or tool.name in (
                    "Spirograph", "Trochoidal", "Trochoidal 3D"):
                continue
            saved = dict(tool.values)
            e.gcode.init()
            e.gcode.headerFooter()
            for x in (0, 10):
                r = e.tools["SimpleRectangle"]
                r["xstart"], r["xend"] = x, x + 20
                e.previewTool(r)
                e.keepPreview()
            r["xstart"], r["xend"] = 0, 20
            e.editor.selectAll()
            self.failures.clear()
            made = e.previewTool(tool)
            if any("Error" in b for _a, b in self.failures) \
                    or not made and not self.failures:
                bad.append((tool.name, self.failures[:1]))
            e.cancelPreview()
            tool.values.clear()
            tool.values.update(saved)
            wait(lambda: False, 0.02)
        self.failures.clear()
        # a warning of bCNC about its own limits
        said = [s for s in said if s[0] not in ("Trochoid_Path", "V-Carve")]
        self.assertEqual((bad, said), ([], []))

    def test_b2_centre_and_typed_position(self):
        w, e = self.w, self.e
        e.library.setMachine("")
        self.connect()
        self.assertTrue(wait(e.still))
        e.setZero("xyz")
        self.assertTrue(wait(lambda: e.still() and CNC.vars["wx"] == 0))
        self.assertTrue(w.setup.half["x"].isEnabled())
        e.sendGCode("G90G21G0X-24")
        self.assertTrue(wait(lambda: CNC.vars["wx"] == -24 and e.still()))
        w.setup.half["x"].click()
        self.assertTrue(wait(lambda: CNC.vars["wx"] == -12))
        self.assertTrue(wait(e.still))
        e.setZero("x", 5.5)
        self.assertTrue(wait(lambda: CNC.vars["wx"] == 5.5))
        self.assertEqual(self.failures, [])

    def test_b3_places(self):
        w, e, s = self.w, self.e, self.w.setup
        e.close()
        self.connect()
        e.home()
        self.assertTrue(wait(lambda: e.homed and e.still()))
        s.placeName.setText("Parking")
        e.sendGCode("G90G21G53G0X-40Y-30")
        e.sendGCode("G90G21G53G0Z-15")
        self.assertTrue(wait(lambda: CNC.vars["mz"] == -15 and e.still()))
        s.update_()
        s.addPlace.click()
        self.assertEqual(s.places(), [["Parking", -40.0, -30.0]])
        e.sendGCode("G90G21G53G0X-80")
        self.assertTrue(wait(lambda: CNC.vars["mx"] == -80 and e.still()))
        s.update_()
        s.placeGo[0].click()
        self.assertTrue(wait(lambda: CNC.vars["mx"] == -40 and e.still()))
        self.assertGreater(CNC.vars["mz"], -0.1)  # went up, stays there
        self.assertFalse(e.goPlace(50, 0))
        s.places().clear()
        e.library.save()
        s.showPlaces()

    def resumable(self):
        e = self.e
        e.library.setMachine("")
        e.close()
        self.connect()
        e.home()
        self.assertTrue(wait(lambda: e.homed and e.still()))
        e.sendGCode("G90G21G53G0Z-20")
        self.assertTrue(wait(lambda: CNC.vars["mz"] == -20 and e.still()))
        e.setZero("xyz")
        self.assertTrue(wait(lambda: CNC.vars["wz"] == 0 and e.still()))
        e.gcode.init()
        r = e.tools["SimpleRectangle"]
        r["xend"], r["yend"], r["depth"] = -60, -50, 1.0
        old = CNC.vars["cutfeed"]
        CNC.vars["cutfeed"] = 1500
        e.previewTool(r)
        e.keepPreview()
        CNC.vars["cutfeed"] = old
        r["xend"], r["yend"], r["depth"] = 20, 40, 0

    def test_b4_start_again_after_a_stop(self):
        w, e = self.w, self.e
        self.resumable()
        done = []
        e.sig.finished.connect(done.append)
        e.start()
        self.assertTrue(wait(lambda: CNC.vars["wz"] < -0.35
                             and CNC.vars["wy"] < -10, 60))
        w.stop()
        self.assertTrue(wait(lambda: done and e.free(), 10))
        self.assertEqual(done, [False])
        at = [CNC.vars["w" + a] for a in "xyz"]
        self.assertTrue(e.memory.matches())
        m = w.machining
        self.assertFalse(m.resumeCard.isHidden())
        # the line found holds the place where the machine stands
        rows, segs = resume.cuts(e.path)
        s = e.path.seg[segs[m.at][0]]
        for k in range(3):
            self.assertLessEqual(min(s[k], s[k + 3]) - 0.3, at[k])
            self.assertGreaterEqual(max(s[k], s[k + 3]) + 0.3, at[k])
        self.assertEqual(tuple(w.view.mark), tuple(map(float, s[:3])))
        if e.hwState() != "Idle":
            e.unlock()
        self.assertTrue(wait(lambda: e.still()))
        # what is sent: up, spindle, over the place, down at the slow feed
        job, _shift = resume.job(e, *rows[m.at])
        sent = [str(x) for x in job.compile()]
        up = next(i for i, x in enumerate(sent) if x.startswith("G0Z"))
        over = next(i for i, x in enumerate(sent) if x.startswith("G0X"))
        spin = next(i for i, x in enumerate(sent) if x.startswith("M3"))
        down = next(i for i, x in enumerate(sent) if x.startswith("G1Z"))
        self.assertTrue(up < spin < over < down, sent)
        self.assertIn("F" + f"{CNC.vars['cutfeedz']:g}", sent[down])
        low = min(e.path.seg[:, 5])
        done.clear()
        e.startAt(*rows[m.at])
        self.assertGreater(e.progress(), 0.2)
        self.assertTrue(wait(lambda: done, 90))
        self.assertEqual((done, self.failures), ([True], []))
        self.assertFalse(e.memory.matches())
        self.assertLess(low, -0.9)
        self.assertTrue(m.resumeCard.isHidden())

    def test_b5_restart_restores_the_modes(self):
        e = self.e
        e.gcode.init()
        b = Block("t")
        b.extend(["G20 G90", "M4 S7000", "M8", "G0 Z0.2", "G0 X1 Y1",
                  "G1 Z-0.1 F5", "G91", "X0.5 F20", "G2 X0.2 I0.1",
                  "X0.2 I0.1", "G1 Y0.5"])
        e.gcode.blocks.append(b)
        e.refresh()
        job, shift = resume.job(e, 0, 9)
        text = [str(x) for x in job.blocks[0]]
        self.assertEqual(text[-2:], ["G2 X0.2 I0.1", "G1 Y0.5"])
        self.assertIn("G0X43.18Y25.4", text)
        self.assertIn("M4S7000", text)
        self.assertIn("M8", text)
        self.assertEqual(text[-4:-2], ["G20", "G91"])
        self.assertIn("G1F508", text)
        p = Toolpath()
        p.build(job)
        self.assertFalse(p.errors)
        np.testing.assert_allclose(p.seg[-1][3:], e.path.seg[-1][3:],
                                   atol=1e-3)
        b.insert(0, "G92 X0")
        e.refresh()
        with self.assertRaises(ValueError):
            resume.job(e, 0, 10)
        e.gcode.init()
        e.refresh()

    def test_b6_restart_needs_homing_after_a_power_cut(self):
        w, e = self.w, self.e
        self.resumable()
        e.start()
        self.assertTrue(wait(lambda: CNC.vars["wz"] < -0.35, 60))
        self.assertTrue(wait(lambda: os.path.exists(e.memory.path), 10))
        again = resume.Memory(e)  # as read by the next start
        self.assertEqual(again.data["key"], e.memory.key)
        e.close()
        self.assertTrue(wait(lambda: not e.running))
        self.assertFalse(w.machining.resumeCard.isHidden())
        self.connect()
        e.homed = False
        found = {t: lv for lv, t, _d in preflight.run(
            e, w.machining.rows[w.machining.at])}
        self.assertEqual(found.get(T("Origine machine à refaire",
                                     "Homing needed")), "block")
        w.machining.forget()
        self.assertFalse(os.path.exists(e.memory.path))

    def test_b7_notices(self):
        w, e = self.w, self.e
        self.connect()
        self.assertTrue(wait(e.still))
        e.gcode.init()
        b = Block("t")
        b.extend(["G21 G90 G1 F2000 X1", "M0", "X0"])
        e.gcode.blocks.append(b)
        e.refresh()
        w.notice.hide()
        sounds.last = None
        w.watcher.finished(True)
        self.assertEqual(sounds.last, "done")
        self.assertTrue(w.notice.isVisible())
        # STOP stays free
        at = w.notice.geometry()
        bar = w.bStop.mapTo(w.centralWidget(), QPoint(0, 0))
        self.assertFalse(at.contains(bar))
        QTest.mouseClick(w.notice, Qt.MouseButton.LeftButton)
        self.assertFalse(w.notice.isVisible())
        for kind in sounds.NOTES:
            self.assertGreater(os.path.getsize(sounds.make(kind)), 5000)
        w.watcher.before = "Run"
        old = CNC.vars["state"]
        CNC.vars["state"] = "Alarm"
        w.watcher.look()
        self.assertEqual(sounds.last, "alarm")
        CNC.vars["state"] = old
        w.notice.hide()

    def test_b8_slots(self):
        def outline(size, length):
            from shapely.geometry import LineString
            return list(LineString([(5, 5), (5 + length, 5)]).buffer(
                size / 2).exterior.coords)
        e = self.e
        lib = e.library
        for size, name, d in ((2.0, "2", 2.0), (3.0, "2", 2.0)):
            c = next(c for c in lib.cutters if c["kind"] == "mill"
                     and c["diameter"] == d)
            lib.apply(c)
            e.gcode.init()
            b = Block("slot")
            b.extend(passes.slot(outline(size, 6), c, 1.8))
            e.gcode.blocks.append(b)
            e.refresh()
            lo, hi = e.path.cutBounds()
            self.assertAlmostEqual(lo[2], -1.8, 3)
            # the cutter reaches the edge and never goes beyond
            for k, edge in ((0, 5 - size / 2), (1, 5 - size / 2)):
                self.assertAlmostEqual(lo[k] - d / 2, edge, 1)
                self.assertGreaterEqual(lo[k] - d / 2, edge - 0.03)
            self.assertEqual(e.path.sinkingRapids, 0)
            self.assertTrue(e.path.feedFirst)
        lib.apply()
        e.gcode.init()
        e.refresh()

    def test_b9_slots_of_a_board(self):
        folder = tempfile.mkdtemp()
        board = os.path.join(HERE, "board")
        for f in os.listdir(board):
            with open(os.path.join(board, f)) as a, \
                    open(os.path.join(folder, f), "w") as b:
                text = a.read()
                if f.endswith(".drl"):
                    text = text.replace("T2C3.000", "T2C3.000\nT3C1.000"
                                        "\nT4C0.500").replace("M30", (
                                            "T3\nX110.0Y-70.0G85X113.0"
                                            "Y-70.0\nT4\nX118.0Y-70.0G85"
                                            "X120.0Y-70.0\nM30"))
                b.write(text)
        c = self.w.prepare.circuit
        c.openFolder(folder)
        self.e.gcode.resetModified()
        c.make()
        self.assertEqual(self.failures, [])
        titles = [p.title for p in c.passes]
        slots = [t for t in titles if t.startswith(T("Trous oblongs",
                                                     "Slots"))]
        self.assertEqual(len(slots), 1, titles)
        self.assertEqual(titles.index(slots[0]), len(titles) - 2)
        self.assertEqual(len(c.notes), 1)  # 0.5 mm: no cutter fits
        p = c.passes[-2]
        c.load(p)
        lo, hi = self.e.path.cutBounds()
        self.assertAlmostEqual(hi[0] - lo[0], 3.0, 1)
        self.assertAlmostEqual(hi[1] - lo[1], 0.0, 1)
        c.closed()
        self.e.gcode.init()
        self.e.refresh()

    def test_c1_phone_page_is_read_only(self):
        import http.client
        import json
        w = self.w
        w.phone.set_(True)
        s = w.phone.server
        self.addCleanup(w.phone.set_, False)

        def ask(method, path):
            out = []

            def go():
                c = http.client.HTTPConnection("127.0.0.1", s.server_port,
                                               timeout=5)
                c.request(method, path)
                r = c.getresponse()
                out.append((r.status, r.read().decode()))
                c.close()
            threading.Thread(target=go).start()
            self.assertTrue(wait(lambda: out, 6))
            return out[0]
        self.assertEqual(ask("GET", "/")[0], 404)
        self.assertEqual(ask("GET", "/state")[0], 404)
        code, text = ask("GET", f"/{s.key}/")
        self.assertEqual(code, 200)
        self.assertNotIn("TEXTS", text)
        for m in ("POST", "PUT", "DELETE"):
            self.assertEqual(ask(m, f"/{s.key}/state")[0], 501)
        w.openFile(SAMPLE)
        self.e.gcode.resetModified()
        self.connect()
        self.assertTrue(wait(self.e.ready))
        self.e.start()
        self.assertTrue(wait(lambda: s.state["done"] > 1))
        d = json.loads(ask("GET", f"/{s.key}/state")[1])
        self.assertEqual((d["kind"], d["file"]), ("run", "sample.gcode"))
        self.assertGreater(d["done"], 0)
        self.assertTrue(wait(lambda: s.state["kind"] == "done", 60))
        self.assertIn(s.key, w.phone.url())
        w.notice.hide()

    def test_c2_recent_files(self):
        w = self.w
        recent.write([])
        w.openFile(SAMPLE)
        rows = recent.existing()
        self.assertEqual([r["file"] for r in rows], [SAMPLE])
        self.assertGreater(os.path.getsize(recent.picture(SAMPLE)), 1000)
        w.openFile(SAMPLE)
        self.assertEqual(len(recent.existing()), 1)
        gone = dict(rows[0], file=os.path.join(HERE, "gone.nc"))
        recent.write([gone, *rows])
        self.e.gcode.init()
        self.e.gcode.resetModified()

        def pick(d):
            self.assertEqual(len(d.tiles), 1)
            d.tiles[0].click()
        self.modal(w.open, pick)
        self.assertTrue(wait(lambda: self.e.gcode.filename == SAMPLE))

    def test_c3_buttons(self):
        w, e, tab = self.w, self.e, self.w.setup.macros
        R = macros.risk
        self.assertEqual(R(["$$", "G4 P1", "M8", "G90 G21", "G17 G54"]), [])
        for line in ("G0 X1", "g91 x5", "$H", "$J=G91X1F100", "G01Z-1",
                     "G53 G0 Z0", "M3 S5000", "$20=1", "G10 L20 P1 X0",
                     "G38.2 Z-5 F50", "Y[wx+1]", "%x=1"):
            self.assertEqual(len(R([line])) > 0, True, line)
        self.connect()
        self.assertTrue(wait(e.still))
        x = CNC.vars["mx"]
        tab.rows = [dict(name="Test", lines=["G91", "G0 X-7"])]
        tab.fill()
        asked = []
        real, messages.ask = messages.ask, lambda *a: asked.append(a) or False
        self.addCleanup(setattr, messages, "ask", real)
        self.assertTrue(wait(tab.go[0].isEnabled))
        tab.go[0].click()
        wait(lambda: False, 0.5)
        self.assertEqual((len(asked), CNC.vars["mx"]), (1, x))
        messages.ask = lambda *a: True
        tab.go[0].click()
        self.assertTrue(wait(lambda: abs(CNC.vars["mx"] - x + 7) < 0.01
                             and e.still()))
        e.sendGCode("$G")
        self.assertTrue(wait(lambda: "G90" in CNC.vars["G"] and e.still()))
        macros.write(tab.rows)
        self.assertEqual(macros.read(), tab.rows)
        os.remove(macros.path())
        tab.rows = []
        tab.fill()

    def test_c4_settings_and_start_with_windows(self):
        w = self.w
        d = self.modal(lambda: Settings(w).exec(),
                       lambda d: self.assertLess(d.height(), 640))
        self.assertFalse(d.startup.isChecked())
        self.assertGreater(qr("http://192.168.1.20:8765/ab/").width(), 150)
        self.e.close()
        # it answered: remembered, the simulated machine never is
        self.assertEqual(autostart.last()[0], self.sim.url)
        find, ch = autostart.find, "1A86:7523:"
        self.assertEqual(find("COM5", ch, {"COM5": ch, "COM6": ch}), "COM5")
        self.assertIsNone(find("COM5", ch, {"COM7": ch}))
        own = "2341:0043:7583"
        self.assertEqual(find("COM5", own, {"COM5": ch, "COM7": own}),
                         "COM7")
        self.assertEqual(find("COM5", "", {"COM5": ch}), "COM5")
        self.assertIsNone(find("COM5", ch, {"COM5": "0483:5740:12"}))
        self.assertIsNone(find("COM5", ch, {"COM6": ch, "COM7": ch}))
        self.assertIsNone(find("COM5", own, {"COM6": own, "COM7": own}))
        self.assertIsNone(find("COM5", "", {"COM6": ""}))
        real = autostart.devices
        self.addCleanup(setattr, autostart, "devices", real)
        autostart.devices = lambda: {}
        c = w.connector = autostart.Connector(w)
        self.addCleanup(setattr, w, "connector", None)
        self.assertTrue(c.timer.isActive())  # waits for the machine
        self.assertFalse(self.e.connected())
        autostart.devices = lambda: {self.sim.url: ""}
        c.look()
        self.assertTrue(self.e.connected())
        self.assertFalse(c.timer.isActive())
        self.assertTrue(wait(lambda: idle(w)))
        w.connect_()  # disconnected by the user: left so
        self.assertFalse(self.e.connected())
        self.assertFalse(c.timer.isActive())
        # held by another program: a few tries, then it gives up
        old = self.e.openPort

        def held(*_a):
            raise OSError("busy")
        self.e.openPort = held
        try:
            c = autostart.Connector(w)
            for _i in range(c.TRIES):
                c.look()
        finally:
            del self.e.openPort
        self.assertEqual(self.e.openPort, old)
        self.assertFalse(c.timer.isActive())

    def test_9f_width_of_a_pointed_bit(self):
        from cncstudio import cutters, library
        c = library.starters()[0]
        self.assertAlmostEqual(cutters.width(c, 0.1), 0.135, 3)

    def test_8_checks_find_problems(self):
        e = self.e
        self.connect()

        def program(*lines):
            f = os.path.join(os.environ["CNCSTUDIO_CONFIG"], "t.nc")
            with open(f, "w") as out:
                out.write("\n".join(lines))
            self.w.openFile(f)
            return " / ".join(t for lv, t, _d in preflight.run(e)
                              if lv != "ok")
        french = Utils.language == "fr"
        self.assertIn("feed" if not french else "avance", program(
            "G21G90", "G0Z1", "G1Z-1", "X10"))
        self.assertIn("rapide" if french else "Rapid", program(
            "G21G90", "M3S1000", "G1Z-1F100", "G0X10", "G1X20"))
        self.assertIn("grand" if french else "larger", program(
            "G21G90", "M3S1000", "G1X900F100"))
        self.assertIn("inconnues" if french else "unknown", program(
            "G21G90", "M3S1000", "G1X9F100", "M150"))

    def testPictures(self):
        """Each tool and each cutter has its picture, valid and not empty"""
        from PySide6.QtCore import QByteArray, QSize
        from PySide6.QtSvg import QSvgRenderer
        from cncstudio import art, library
        self.assertEqual(set(catalog.TOOLS) - catalog.HIDDEN, set(art.ART))
        for name in art.ART:
            self.assertNotIn("nan", art.scene(name))
            pic = art.render(art.scene(name), art.W, art.H, QSize(72, 48))
            self.assertFalse(pic.toImage().allGray(), name)
        for kind in library.kinds():
            for d in 0.01, 0.1, 1, 3.175, 6, 100:
                for angle in 0, 5, 20, 90, 179:
                    for flutes in 1, 12:
                        c = library.cutter("", kind, d, angle, flutes)
                        body = art.cutter(c, 330, 76, True)
                        self.assertLess(len(body), 30000)
                        self.assertTrue(QSvgRenderer(QByteArray((
                            '<svg xmlns="http://www.w3.org/2000/svg">'
                            f"{body}</svg>").encode())).isValid())
        from cncstudio import cutters
        for m in cutters.MODELS:
            self.assertTrue(art.cutter(cutters.sample(m, library), 56, 18))
            for d in 0.01, 0.1, 1, 3.175, 6, 100:
                for more in ({}, dict(shank=6.0), dict(shank=.5, length=90.0),
                             dict(length=.1, corner=50.0, wide=90.0, neck=.1),
                             dict(wide=.01, neck=99.0, corner=.01)):
                    for angle in 0, 90, 179:
                        c = library.cutter("", cutters.MODELS[m][0], d, angle,
                                           4, model=m, **more)
                        for body in (art.cutter(c, 350, 104, True),
                                     art.cutter(c, 56, 18)):
                            self.assertNotIn("nan", body)
                            self.assertNotIn("inf", body)
                            self.assertLess(len(body), 60000)
                            self.assertTrue(QSvgRenderer(QByteArray((
                                '<svg xmlns="http://www.w3.org/2000/svg">'
                                f"{body}</svg>").encode())).isValid())
        d = Cutters(self.w.engine, self.w)
        d.show()
        before = d.picture.grab().toImage()
        d.w["diameter"].setValue(2.5)
        self.assertNotEqual(before, d.picture.grab().toImage())
        d.close()

    def testCatalogue(self):
        """Names of their own, a sound profile, a file that keeps all"""
        from cncstudio import cutters, library, materials, transfer
        rows = cutters.catalogue(self.w.engine.library.machine("cubiko"))
        self.assertGreater(len(rows), 500)
        # enough to choose from with the collet of a small machine
        small = [c for c in rows if c["shank"] == 3.175]
        for m in "vbit", "pyramid", "vflute", "vspiral":
            self.assertGreaterEqual(len({
                c["angle"] for c in small if cutters.model(c) == m}), 6)
        self.assertEqual(len({c["name"] for c in rows}), len(rows))
        shown = [m for f in cutters.FAMILIES for m in f[2]]
        self.assertEqual(sorted(shown), sorted(cutters.MODELS))
        self.assertEqual({cutters.model(c) for c in rows},
                         set(cutters.MODELS))
        for c in rows:
            p = cutters.profile(c)
            self.assertEqual(p, sorted(p), c["name"])
            self.assertEqual([h for _r, h in p], sorted(h for _r, h in p))
            self.assertAlmostEqual(2 * p[-1][0], cutters.wide(c), 3)
            self.assertLessEqual(p[-1][1], cutters.length(c) + .25,
                                 c["name"])
            self.assertLessEqual(c["feedz"], c["feed"])
            self.assertLessEqual(c["feed"], 1000)
            self.assertLessEqual(c["rpm"], 10000)
            self.assertEqual(cutters.clean(c), c)
            self.assertEqual(transfer.readCutter(c), c)
            self.assertEqual(library.sound(dict(cutters=[c]))["cutters"],
                             [c])
            self.assertTrue(materials.suggest(c, "alu"))
        # a file changed by hand: the plain model, no odd figure
        odd = cutters.clean({**rows[0], "model": "pcb", "shank": "x",
                             "neck": -1, "wide": float("nan")})
        self.assertEqual(cutters.model(odd), "mill")
        self.assertFalse({"model", "shank", "neck", "wide"} & set(odd))

    def testProfilesInFinishedPart(self):
        from cncstudio import cutters, library, solid

        def cut(m, x, d, z=-3.0, **more):
            """Height at a distance from a straight groove"""
            c = library.cutter("", cutters.MODELS[m][0], d, more.pop(
                "angle", 0.0), 2, model=m, **more)
            H, _G, _xs, ys = solid.machine(
                np.array([(0, 0, z, 30, 0, z)], np.float32),
                np.array([1], np.uint8), c, 20.0, 400000)
            return float(H[abs(ys - x).argmin(), H.shape[1] // 2])
        self.assertAlmostEqual(cut("bull", 0, 6, corner=1.0), -3, 2)
        self.assertAlmostEqual(cut("bull", 2.9, 6, corner=1.0),
                               -3 + 1 - math.sqrt(1 - .81), delta=.3)
        # rounds an edge: highest at the end of its radius
        self.assertAlmostEqual(cut("round", 1.9, 4, corner=3.0), -3, 1)
        self.assertAlmostEqual(cut("round", 3.5, 4, corner=3.0),
                               -3 + math.sqrt(9 - 1.5 ** 2), delta=.3)
        c = library.cutter("", "ball", 1.0, 20.0, 2, model="tapered",
                           wide=6.0)
        t = math.tan(math.radians(10))
        self.assertAlmostEqual(
            float(solid.shapeOf(c)[1](1.0)),
            .5 * (1 - math.sin(math.radians(10)))
            + (1 - .5 * math.cos(math.radians(10))) / t, 3)
        # wider below its neck: the surface stays above the head
        t = dict(length=1.0, neck=4.0)
        self.assertAlmostEqual(cut("tslot", 1, 10, **t), -3, 2)
        self.assertEqual(cut("tslot", 4, 10, **t), 0)
        self.assertAlmostEqual(cut("tslot", 4, 10, z=-.5, **t), -.5, 2)
        tail = dict(length=6.0, angle=14.0)
        self.assertEqual(cut("dovetail", 4.8, 10, **tail), 0)
        self.assertAlmostEqual(cut("dovetail", 4.1, 10, **tail), -3, 1)
        ball = dict(neck=4.0)
        self.assertEqual(cut("lollipop", 3, 10, z=-9.9, **ball), 0)
        self.assertAlmostEqual(cut("lollipop", 1, 10, z=-9.9, **ball), -9.8,
                               delta=.2)
        self.assertEqual(cut("keyhole", 4, 10, z=-5, **t), 0)
        self.assertAlmostEqual(cut("cove", 2, 4, corner=3.0), -3, 1)
        c = library.cutter("", "mill", 4.0, model="cove", corner=3.0)
        self.assertAlmostEqual(float(solid.shapeOf(c)[1](4.0)),
                               3 - math.sqrt(9 - 4), 2)
        # the special ones are never chosen without asking
        lib = self.w.engine.library
        keep = list(lib.cutters)
        lib.cutters.insert(0, library.cutter("x", "drill", .8, 90, 2,
                                             model="spot"))
        try:
            self.assertNotEqual(lib.drillFor(.8)["name"], "x")
        finally:
            lib.cutters[:] = keep

    def testCatalogueWindow(self):
        from cncstudio import cutters
        from cncstudio.dialogs import Catalogue
        e = self.w.engine
        lib = e.library
        keep, old = list(lib.cutters), lib.cutterName
        machine = lib.machineId
        lib.machineId = "cubiko"
        try:
            c = Catalogue(e, self.w)

            def seen():
                return [r for i, r in enumerate(c.rows)
                        if not c.list.item(i).isHidden()]
            self.assertEqual({r["shank"] for r in seen()}, {3.175})
            self.assertIn(str(len(c.rows) - len(seen())), c.shown.text())
            c.all.click()
            self.assertEqual(len(seen()), len(c.rows))
            self.assertFalse(c.all.isEnabled())
            c.model.setCurrentIndex(c.model.findData("ball"))
            self.assertEqual({r["kind"] for r in seen()}, {"ball"})
            c.find.setText("2")
            self.assertTrue(all(r["diameter"] == 2 or r.get("length") == 2
                                for r in seen()))
            self.assertTrue(seen())
            c.find.setText("zzz")
            self.assertFalse(seen())
            c.find.setText("")
            c.model.setCurrentIndex(0)
            self.assertFalse(c.ok.isEnabled())
            want = [next(i for i, r in enumerate(c.rows)
                         if cutters.model(r) == m)
                    for m in ("bull", "pcb", "tapered")]
            for i in want:
                c.list.item(i).setSelected(True)
            c.take()
            self.assertEqual(len(c.chosen), 3)
            d = Cutters(e, self.w)
            for r in c.chosen:
                lib.cutters.append(r)
            for r in c.chosen:  # shown and kept as they are
                d.fill(r["name"])
                before = dict(r)
                before.pop("limit", None)
                d.store()
                after = dict(d.current())
                self.assertEqual(after.pop("limit"), 0)
                self.assertEqual(after, before)
            d.fill(c.chosen[0]["name"])
            self.assertTrue(d.form.isRowVisible(d.w["corner"]))
            self.assertFalse(d.form.isRowVisible(d.w["neck"]))
            d.kind.setCurrentIndex(d.kind.findData("vflute"))
            self.assertFalse(d.form.isRowVisible(d.w["corner"]))
            d.store()
            self.assertEqual((d.current()["kind"], d.current()["model"]),
                             ("vbit", "vflute"))
            self.assertNotIn("corner", d.current())
        finally:
            lib.cutters[:] = keep
            lib.machineId, lib.cutterName = machine, old
            lib.apply()
            lib.save()

    # --- 0.16.0
    def shapesOf(self, *boxes):
        """A program of rectangles: x0, y0, x1, y1, radius"""
        e = self.w.engine
        e.cancelPreview()
        e.gcode.init()
        e.gcode.headerFooter()
        e.refresh()
        for x0, y0, x1, y1, r in boxes:
            self.assertTrue(e.previewTool(self.with_(
                "SimpleRectangle", xstart=x0, ystart=y0, xend=x1, yend=y1,
                radius=r, depth=0)))
            e.keepPreview()

    def with_(self, name, **values):
        tool = self.w.engine.tools[name]
        for k, v in values.items():
            tool[k] = v
        return tool

    def testFinishedPart(self):
        """The heights are those of the cut, a rapid through is seen"""
        from cncstudio import library, solid
        C, R = 1, 0

        def cut(rows, c, thick=5.0, cells=60000):
            seg = np.array([r[:6] for r in rows], np.float32)
            kind = np.array([r[6] for r in rows], np.uint8)
            return solid.machine(seg, kind, c, thick, cells)

        def at(got, x, y):
            H, G, xs, ys = got
            i, j = abs(xs - x).argmin(), abs(ys - y).argmin()
            return float(H[j, i]), bool(G[j, i])
        flat = library.cutter("", "mill", 4)
        slot_ = [(0, 0, 3, 0, 0, -2, C), (0, 0, -2, 40, 30, -2, C)]
        got = cut(slot_, flat)
        self.assertAlmostEqual(at(got, 20, 15)[0], -2, 4)
        self.assertEqual(at(got, 5, 25), (0.0, False))
        # width of the slot, measured on its surface
        H, _G, xs, _ys = got
        wide = (H < 0).sum() * (xs[1] - xs[0]) ** 2
        self.assertAlmostEqual(wide, 50 * 4 + 3.1416 * 4, delta=6)
        ball = cut(slot_, library.cutter("", "ball", 4))
        self.assertAlmostEqual(at(ball, 20, 15)[0], -2, 1)
        self.assertGreater(at(ball, 20 - 1.5 * .6, 15 + 1.5 * .8)[0], -1.75)
        v = library.cutter("", "vbit", 0.2, 90, 1)
        vee = cut([(0, 0, -1, 30, 0, -1, C)], v)
        self.assertAlmostEqual(at(vee, 15, 0)[0], -1, delta=.05)
        self.assertAlmostEqual(at(vee, 15, .6)[0], -.5, delta=.12)
        self.assertEqual(at(vee, 15, 1.4)[0], 0)
        ramp = cut([(0, 0, 0, 40, 0, -4, C)], flat)
        self.assertAlmostEqual(at(ramp, 20, 0)[0], -2, delta=.1)
        # a rapid in the open slot is fine, one across the material is not
        self.assertFalse(cut([*slot_, (40, 30, -2, 0, 0, -2, R)],
                             flat)[1].any())
        bad = cut([*slot_, (40, 30, -2, 40, 0, -2, R)], flat)
        self.assertTrue(at(bad, 40, 10)[1])
        self.assertIsNone(cut([(0, 0, 1, 9, 0, 1, C)], flat))
        deep = cut([(0, 0, -6, 30, 0, -6, C)], flat)
        m = solid.mesh(*deep, 5.0, solid.TONES["wood"])
        self.assertGreater(m.through, 0)
        self.assertLess(int(m.index.max()), len(m.vertices))
        self.assertAlmostEqual(float(m.vertices[:, 2].min()), -5, 4)
        # tiny moves joined: same result
        many = [(i * .01, 0, -1, (i + 1) * .01, 0, -1, C)
                for i in range(3000)]
        self.assertAlmostEqual(at(cut(many, flat), 15, 1.5)[0], -1, 3)

        w, e = self.w, self.w.engine
        self.shapesOf((0, 0, 40, 30, 0))
        e.editor.blocks = [1]
        e.previewTool(self.with_("Cut", depth=-2, surface=0, stepz=1))
        e.keepPreview()
        w.bPart.click()
        self.assertTrue(wait(lambda: w.view.stock is not None))
        self.assertIsNotNone(w.view.stock.index)
        w.view.grab()
        before = w.view.stock
        e.undo()
        self.assertTrue(wait(lambda: w.view.stock not in (None, before)))
        self.assertIsNone(w.view.stock.index)
        self.assertTrue(w.view.legend())
        w.bPart.click()
        self.assertFalse(w.view.finished)

    def testPartWaitsForMachine(self):
        """Nothing is computed while a program is sent"""
        w, e = self.w, self.w.engine
        w.view.finished = True
        real, e.running = e.running, True
        try:
            w.view.outdated()
            w.view.compute()
            self.assertIsNone(w.view.work)
            self.assertTrue(w.view.legend())
        finally:
            e.running = real
            w.view.setFinished(False)

    def testCutterTooLarge(self):
        from shapely.geometry import Polygon, box
        from cncstudio import fit
        self.assertEqual(fit.missed(box(0, 0, 20, 10), 3), [])
        self.assertEqual(len(fit.missed(box(0, 0, 20, 2), 3)), 1)
        self.assertEqual(fit.missed(box(0, 0, 20, 3), 3), [])
        dog = box(0, 0, 10, 10).union(box(9, 4, 21, 6)).union(
            box(20, 0, 30, 10))
        self.assertEqual(len(fit.missed(dog, 3)), 1)
        self.assertEqual(fit.missed(dog, 1.9), [])
        self.assertEqual(fit.missed(dog, 12, "outside")[0].is_empty, False)
        self.assertEqual(fit.missed(box(0, 0, 9, 9), 5, "outside"), [])
        star = Polygon([(0, 0), (10, 1), (0, 2)])
        self.assertTrue(fit.missed(star, 1))
        # islands: 2 mm left beside one
        self.assertTrue(fit.zones([box(0, 0, 20, 20), box(2, 5, 12, 15)], 3,
                                  "inside", True))
        self.assertFalse(fit.zones([box(0, 0, 20, 20), box(5, 5, 12, 15)], 3,
                                   "inside", True))
        # tracks: a pad in the hole of a plane
        plane, hole, pad = box(0, 0, 20, 20), box(5, 5, 11, 11), \
            box(5.2, 5.2, 10.8, 10.8)
        close, least = fit.tooClose([plane, hole, pad], .3)
        self.assertTrue(close)
        self.assertAlmostEqual(least, .2, 3)
        self.assertEqual(fit.tooClose([plane, hole, pad], .15), ([], None))

        w, e = self.w, self.w.engine
        w.setMode(0)
        w.prepare.setCurrentIndex(0)
        lib = e.library
        old = lib.cutterName
        mill = next(c for c in lib.cutters if c["diameter"] == 3.175)
        lib.setCutter(mill["name"])
        self.shapesOf((0, 0, 2.2, 30, 0))
        e.editor.blocks = [1]
        form = w.prepare.tools.form
        w.prepare.tools.open(e.tools["Pocket"])
        self.assertTrue(w.view.zones["fit"])
        self.assertIn(mill["name"], form.large.text())
        self.assertIn(N("2"), form.large.text())
        w.prepare.tools.setCutter(next(
            c["name"] for c in lib.cutters if c["diameter"] == 1.0))
        self.assertFalse(w.view.zones["fit"])
        form.leave()
        self.assertFalse(w.view.zones["fit"])
        lib.setCutter(old)

    def testMaterials(self):
        from cncstudio import library, materials
        cubiko = self.w.engine.library.machine("cubiko")
        for c in library.starters() + [library.cutter("", "ball", 6),
                                       library.cutter("", "mill", 25)]:
            for key in materials.ROWS:
                for m in (cubiko, None, dict(rpm=None, feed=None)):
                    v = materials.suggest(c, key, m)
                    self.assertLessEqual(v["feedz"], v["feed"])
                    self.assertLessEqual(v["feed"], 1000)
                    self.assertGreaterEqual(v["feedz"], 10)
                    self.assertLessEqual(v["rpm"], 12000)
                    self.assertLessEqual(v["stepz"], max(
                        3, c["diameter"]))
        m = library.cutter("", "mill", 3.175)
        soft, alu = (materials.suggest(m, k, cubiko) for k in ("soft", "alu"))
        self.assertTrue(600 <= soft["feed"] <= 1200)
        self.assertTrue(.1 <= alu["stepz"] <= .5)
        w, lib = self.w, self.w.engine.library
        tab, old = w.prepare.tools, lib.cutterName
        c = lib.raw(lib.cutters[1]["name"])
        general = {k: c[k] for k in materials.KEYS}
        tab.setCutter(c["name"])
        tab.setMaterial("mdf")
        self.assertEqual(CNC.vars["cutfeed"], general["feed"])
        ask, messages.ask = messages.ask, lambda *a: True
        try:
            tab.suggest()
        finally:
            messages.ask = ask
        v = materials.suggest(c, "mdf", lib.machine())
        self.assertEqual(CNC.vars["cutfeed"], v["feed"])
        self.assertEqual({k: c[k] for k in general}, general)
        self.assertEqual(lib.cutter(c["name"], "fr4")["feed"],
                         general["feed"])
        # the dialog changes the speeds of the material shown only
        d = Cutters(w.engine, w)
        self.assertEqual(d.material.currentData(), "mdf")
        self.assertEqual(d.w["feed"].value(), v["feed"])
        d.w["feed"].setValue(333)
        d.store()
        self.assertEqual(lib.suited(c, "mdf")["feed"], 333)
        self.assertEqual(c["feed"], general["feed"])
        d.material.setCurrentIndex(0)
        self.assertEqual(d.w["feed"].value(), general["feed"])
        d.close()
        self.assertEqual(w.engine.tools["EndMill"].n, len(lib.cutters))
        c.pop("by")
        tab.setMaterial("")
        lib.setCutter(old)

    def testWear(self):
        self.connect()
        e, lib = self.w.engine, self.w.engine.library
        c = lib.raw()
        c.pop("used", None)
        try:
            for count in (False, True):
                e.simulator = None if count else self.sim
                e.gcode.init()
                e.gcode.headerFooter()
                e.gcode.addBlockFromString(
                    "a", "G21G90\nG1X0F600\nG1X12\nG1X0")
                e.refresh()
                e.start()
                self.assertTrue(wait(lambda: e.running))
                self.assertTrue(wait(e.free, 30))
                wait(lambda: False, .2)
                self.assertEqual("used" in c, count)
            self.assertTrue(.1 < c["used"] < 12, c["used"])
            c["limit"] = 3600
            self.assertIsNone(lib.worn())
            c["used"] = 4000
            self.assertIs(lib.worn(), c)
            self.assertTrue(any(c["name"] in r[1] and r[0] == "warn"
                                for r in preflight.run(e)))
            d = Cutters(e, self.w)
            self.assertEqual(d.used.text(), "1 h 06")
            d.reset()
            self.assertNotIn("used", c)
            d.close()
        finally:
            e.simulator = None
            c.pop("used", None)
            c.pop("limit", None)
            e.close()

    def testTransfer(self):
        import copy
        import json
        from cncstudio import library, transfer
        lib = self.w.engine.library
        keep = copy.deepcopy((lib.own, lib.cutters, lib.places, lib.machineId,
                              lib.cutterName, lib.material, macros.read()))
        d = tempfile.mkdtemp()
        f = os.path.join(d, "a.cncstudio")
        try:
            m = lib.addMachine(dict(lib.machine("cubiko"), brand="",
                                    name="À moi", x=99))
            lib.places[m["id"]] = [["Bride", -10.0, -20.0]]
            lib.keepSpeeds(lib.cutters[0], "pom", dict(
                feed=111.0, feedz=22.0, stepz=.1, rpm=9000))
            lib.cutters[0]["used"] = 60.0
            macros.write([dict(name="Haut", lines=["G53G0Z0"])])
            lib.setMachine(m["id"])
            transfer.save(lib, f)
            got = transfer.read(f)
            mine = copy.deepcopy(lib.cutters)
            # on another computer, nothing here is lost
            lib.own, lib.places = [], {}
            lib.addMachine(dict(m, name="Autre"))
            lib.cutters = [library.cutter(mine[0]["name"], "mill", 9)]
            macros.write([dict(name="Bas", lines=["M5"])])
            got["places"]["cubiko"] = [["Coin", -1.0, -2.0]]
            got["machines"][0]["homing"] = None
            n = transfer.add(lib, copy.deepcopy(got))
            self.assertEqual(n, [1, len(mine) - 1, 1, 2])
            self.assertEqual(lib.places["cubiko"][0][0], "Coin")
            self.assertIsNone(transfer.readMachine(dict(
                m, homing=None))["homing"])
            self.assertEqual(lib.cutters[0]["diameter"], 9)
            new = next(x for x in lib.own if x["name"] == "À moi")
            self.assertEqual(lib.places[new["id"]][0][0], "Bride")
            self.assertEqual([b["name"] for b in macros.read()],
                             ["Bas", "Haut"])
            self.assertEqual(transfer.add(lib, copy.deepcopy(got)),
                             [0, 0, 0, 0])
            transfer.replace(lib, copy.deepcopy(got))
            self.assertEqual(lib.machine()["name"], "À moi")
            self.assertEqual(lib.suited(lib.cutters[0], "pom")["feed"], 111)
            self.assertEqual([c["name"] for c in lib.cutters],
                             [c["name"] for c in mine])
            back = os.path.join(Utils.configDir, "backup")
            self.assertTrue(1 <= len(os.listdir(back)) <= 5)
            # a wrong file changes nothing
            whole = json.load(open(f, encoding="utf-8"))
            for change in (dict(format="x"), dict(version=2),
                           dict(cutters=[]), dict(cutters=[{}]),
                           dict(machines=[dict(m, x="a")]),
                           dict(machines=[dict(m, x=float("nan"))]),
                           dict(cutters=[dict(mine[0], feed=-4)]),
                           dict(buttons=[dict(name="", lines=[])])):
                with open(f, "w", encoding="utf-8") as out:
                    json.dump({**whole, **change}, out)
                self.assertRaises(ValueError, transfer.read, f)
            for raw in (b"", b"[]", b"\xff\xfe", b"{"):
                with open(f, "wb") as out:
                    out.write(raw)
                self.assertRaises(ValueError, transfer.read, f)
        finally:
            (lib.own, lib.cutters, lib.places, lib.machineId, lib.cutterName,
             lib.material, rows) = keep
            macros.write(rows)
            lib.apply()
            lib.save()
            self.w.libraryChanged()

    def testSchemes(self):
        """Every value a drawing shows is one of the tool, and lights up"""
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer
        from cncstudio import art, library, scheme
        e = self.w.engine
        for name in scheme.ART:
            tool = e.tools[name]
            d = scheme.Dims(tool, "")
            plain = scheme.ART[name](d)
            known = {v[0] for v in tool.variables}
            self.assertLessEqual(d.names, known, name)
            for n in d.names:
                body = scheme.draw(tool, n)
                self.assertNotEqual(body, plain)
                self.assertTrue(QSvgRenderer(QByteArray((
                    '<svg xmlns="http://www.w3.org/2000/svg">'
                    f"{body}</svg>").encode())).isValid(), name)
        w = self.w
        w.prepare.tools.open(e.tools["Cut"])
        form = w.prepare.tools.form
        field = next(x for x in form.box.findChildren(QWidget)
                     if x.property("variable") == "stepz")
        form.eventFilter(field, QFocusEvent(QEvent.Type.FocusIn))
        self.assertEqual(form.scheme.active, "stepz")
        form.leave()
        for m in library.builtinMachines():
            self.assertNotIn("nan", art.bench(m, 168, 112))
        art.bench(dict(id="own1", x=1, y=5000, z=1), 60, 44)

    # --- 0.17.0
    def testLamp(self):
        from cncstudio import lamp
        w, e = self.w, self.w.engine
        e.close()
        self.assertFalse(w.lamp.known)
        self.connect()
        wait(lambda: False, .3)
        self.assertFalse(w.lamp.known)  # a plain GRBL never gets the bytes
        sent, real = [], e.serial_write
        e.serial_write = lambda d: (sent.append(d), real(d))[1]
        try:
            w.lamp.set_(True)
            w.lamp.blink("alarm")
            self.assertFalse([d for d in sent if d in (lamp.ON, lamp.OFF)])
        finally:
            del e.serial_write
        e.close()
        old = e.library.machineId
        e.library.setMachine("cubiko")
        try:
            e.openPort("sim", 115200, "GRBL1")
            self.assertTrue(wait(lambda: w.lamp.known))
            seen = e.simulator.light
            self.assertTrue(wait(lambda: seen == [True]))
            self.assertTrue(w.bLamp.isChecked())
            w.lamp.toggle()
            self.assertTrue(wait(lambda: seen == [True, False]))
            w.lamp.blink("wait")
            self.assertTrue(wait(lambda: not w.lamp.timer.isActive()))
            self.assertTrue(wait(lambda: len(seen) == 7))
            self.assertEqual(seen[2:], [True, False, True, False, False])
            Utils.setBool("Studio", "lamp", False)
            w.lamp.blink("done")
            self.assertFalse(w.lamp.timer.isActive())
        finally:
            Utils.setBool("Studio", "lamp", True)
            e.close()
            e.library.setMachine(old)
        self.assertFalse(w.lamp.known)

    def testCover(self):
        """Stopped by the cover: resumed only once closed, and gently"""
        self.connect()
        w, e, sim = self.w, self.w.engine, self.sim
        self.addCleanup(e.close)
        self.addCleanup(setattr, sim, "door", False)
        self.assertTrue(wait(lambda: idle(w)))

        def cut():
            e.gcode.init()
            e.gcode.headerFooter()
            e.gcode.addBlockFromString("a", "G21G90\nG1X0F60\n" + "\n".join(
                f"G1X{60 * (i % 2)}" for i in range(1, 12)))
            e.refresh()
            e.start()
            self.assertTrue(wait(lambda: e.hwState() == "Run"))
        cut()
        e.setOverride("Feed", 120)
        self.assertTrue(wait(lambda: CNC.vars["OvFeed"] == 120))
        sim.door = True
        self.assertTrue(wait(lambda: e.ajar()))
        self.assertTrue(wait(lambda: e._pause))
        self.assertFalse(w.bGo.isEnabled())
        e.resume()
        self.assertIsNone(e.soft)
        sim.door = False
        self.assertTrue(wait(lambda: CNC.vars["state"] == "Door:0"))
        self.assertTrue(wait(w.bGo.isEnabled))
        w.bGo.click()
        self.assertTrue(e.soft)
        self.assertTrue(wait(lambda: e.hwState() == "Run"))
        # already slow when it moved again, then as the user had it
        self.assertEqual(sim.started, (10, 25, 100))
        self.assertTrue(wait(lambda: CNC.vars["OvFeed"] == 120, 12))
        self.assertTrue(wait(lambda: CNC.vars["OvRapid"] == 100))
        self.assertIsNone(e.soft)
        # opened again while slow, then stopped: nothing stays at 10 %
        sim.door = True
        self.assertTrue(wait(lambda: e.ajar()))
        sim.door = False
        self.assertTrue(wait(lambda: CNC.vars["state"] == "Door:0"))
        e.resume()
        self.assertTrue(wait(lambda: e.hwState() == "Run"))
        e.stopRun()
        self.assertTrue(wait(lambda: e.soft is None and not e.running))
        self.assertEqual(CNC.vars["_OvFeed"], 120)
        e.setOverride("Feed", 100)
        self.assertTrue(wait(lambda: CNC.vars["OvFeed"] == 100))


    def machining(self, spindle="M3S8000\n"):
        e = self.w.engine
        e.gcode.init()
        e.gcode.headerFooter()
        e.gcode.addBlockFromString("a", f"G21G90\n{spindle}G1X0F60\n"
                                   + "\n".join(f"G1X{60 * (i % 2)}"
                                               for i in range(1, 12)))
        e.refresh()
        e.start()
        self.assertTrue(wait(lambda: e.hwState() == "Run"))

    def asCubiko(self):
        """The simulated machine with the firmware of the Cubiko"""
        e = self.w.engine
        e.close()
        old = e.library.machineId
        e.library.setMachine("cubiko")
        self.addCleanup(e.library.setMachine, old)
        self.addCleanup(e.close)
        e.openPort("sim", 115200, "GRBL1")
        self.assertTrue(wait(lambda: idle(self.w) and e.cubiko()))
        return e, e.simulator

    def testPauseStopsTheSpindle(self):
        self.connect()
        w, e, sim = self.w, self.w.engine, self.sim
        self.addCleanup(e.close)
        self.assertTrue(wait(lambda: idle(w)))
        sim.turned.clear()
        sim.hasty = False
        e.SPINUP = 1.0
        self.addCleanup(delattr, e, "SPINUP")
        self.machining()
        e.pause()
        self.assertTrue(wait(lambda: e.halt == "off"))
        self.assertEqual(sim.turned, [False])
        self.assertTrue(w.bGo.isEnabled())
        w.bGo.click()
        self.assertFalse(w.bGo.isEnabled())
        self.assertTrue(wait(lambda: sim.turned == [False, True]))
        self.assertEqual(e.hwState(), "Hold")
        t = time.time()
        self.assertTrue(wait(lambda: e.hwState() == "Run"))
        self.assertGreater(time.time() - t, 0.8)
        self.assertFalse(sim.hasty)
        self.assertTrue(wait(lambda: not e._pause and e.soft is None))
        # resumed at once after the pause: the same care
        e.pause()
        self.assertTrue(wait(lambda: e.halt))
        e.resume()
        self.assertTrue(wait(lambda: e.hwState() == "Run"))
        self.assertEqual(len(sim.turned), 4)
        self.assertFalse(sim.hasty)
        self.assertTrue(wait(lambda: not e._pause and e.soft is None))
        # stopped while the spindle gets back to its speed
        e.pause()
        self.assertTrue(wait(lambda: e.halt == "off"))
        e.resume()
        self.assertTrue(e.soft)
        e.stopRun()
        self.assertTrue(wait(lambda: not e.running and not e._purge))
        self.assertTrue(wait(lambda: e.soft is None and e.halt is None))
        self.assertTrue(wait(lambda: idle(w)))
        # not when switched off, nor with a spindle that doesn't turn
        for on, spindle in ((False, "M3S8000\n"), (True, "")):
            Utils.setBool("Studio", "holdspindle", on)
            sim.turned.clear()
            self.machining(spindle)
            e.pause()
            self.assertTrue(wait(lambda: e.hwState() == "Hold"))
            wait(lambda: False, 0.6)
            self.assertEqual(sim.turned, [])
            e.resume()
            self.assertTrue(wait(lambda: e.hwState() == "Run", 1))
            e.stopRun()
            self.assertTrue(wait(lambda: idle(w)))

    def testCoverOfTheCubiko(self):
        """It starts again by itself when closed: held until Resume"""
        e, sim = self.asCubiko()
        w = self.w
        e.SPINUP = 0.5
        self.addCleanup(delattr, e, "SPINUP")
        for paused in (False, True):  # opened while cutting, or in a pause
            sim.alone.clear()
            sim.hasty = False
            self.machining()
            if paused:
                e.pause()
                self.assertTrue(wait(lambda: e.halt == "off"))
            sim.door = True
            self.assertTrue(wait(lambda: CNC.vars["state"] == "Door:0"))
            self.assertTrue(wait(lambda: sim.ov[0] == 10))
            self.assertTrue(e.ajar())  # stopped, not closed
            self.assertFalse(w.bGo.isEnabled())
            self.assertIn("ouvert" if Utils.language == "fr" else "open",
                          w.bannerText.text())
            e.resume()
            self.assertIsNone(e.soft)
            sim.door = False
            self.assertTrue(wait(lambda: sim.alone))
            self.assertEqual(sim.alone[0][:2], (10, 25))
            self.assertTrue(wait(lambda: e.closed))
            wait(lambda: False, 1.0)
            self.assertEqual(e.hwState(), "Hold")
            self.assertTrue(e.running)
            self.assertTrue(w.bGo.isEnabled())
            self.assertFalse(w.notice.isVisible())
            self.assertTrue(wait(lambda: CNC.vars["OvFeed"] == 100
                                 and CNC.vars["OvRapid"] == 100))
            w.bGo.click()
            self.assertTrue(wait(lambda: e.hwState() == "Run"))
            self.assertFalse(sim.hasty)
            self.assertTrue(wait(lambda: not e.closed))
            # stopped with the cover open: nothing stays at 10 %
            sim.door = True
            self.assertTrue(wait(lambda: e.guard))
            e.stopRun()
            sim.door = False
            self.assertTrue(wait(lambda: not e.running and not e._purge
                                 and e.guard is None))
            self.assertEqual(CNC.vars["_OvFeed"], 100)
            self.assertTrue(wait(lambda: idle(w)))

    def testEmergencyStop(self):
        from cncstudio import sensors
        e, sim = self.asCubiko()
        w = self.w
        e.home()
        self.assertTrue(wait(lambda: e.homed and idle(w)))
        d = sensors.Sensors(e)
        d.show()
        self.assertEqual(list(d.rows), ["X", "Y", "Z", "P", "RHS"])
        sim.pins = "X"
        self.assertTrue(wait(lambda: "X" in d.seen))
        self.assertEqual(d.seen, {"X"})
        ended = []
        e.sig.finished.connect(ended.append)
        self.addCleanup(e.sig.finished.disconnect, ended.append)
        sim.pins = ""
        self.machining()
        sim.pins = "RHS"
        self.assertTrue(wait(e.estop))
        self.assertTrue(wait(lambda: "RHS" in d.seen))
        d.accept()
        self.assertTrue(wait(lambda: not e.running and not e._purge))
        self.assertNotIn(True, ended)
        self.assertTrue(wait(lambda: e.struck and not e.homed))
        self.assertTrue(w.banner.isVisible())
        self.assertFalse(w.bannerButton.isVisible())
        self.assertFalse(e.ready())
        self.assertFalse(w.setup.home.isEnabled())
        self.assertEqual(preflight.worst(preflight.run(e)), "block")
        sim.pins = ""
        self.assertTrue(wait(lambda: not e.estop()))
        self.assertTrue(wait(w.bannerButton.isVisible))
        self.assertTrue(e.struck)
        w.bannerButton.click()
        self.assertTrue(wait(lambda: e.homed and not e.struck))
        self.assertTrue(wait(lambda: not w.banner.isVisible()))
        w.notice.hide()

    def testCheckedByTheMachine(self):
        self.connect()
        w, e, sim = self.w, self.w.engine, self.sim
        self.addCleanup(e.close)
        self.assertTrue(wait(lambda: idle(w)))
        done = []
        e.sig.checked.connect(done.append)
        self.addCleanup(e.sig.checked.disconnect, done.append)

        def check(text):
            done.clear()
            self.failures.clear()
            e.gcode.init()
            e.gcode.headerFooter()
            e.gcode.addBlockFromString("part", text)
            e.refresh()
            wait(lambda: False, 0.1)
            self.assertTrue(w.machining.verify.isEnabled())
            w.machining.verify.click()
        self.w.setMode(2)
        before = [CNC.vars["m" + a] for a in "xyz"]
        wait(lambda: False, 0.5)  # after the answers of the connection
        e.sendGCode("G55")
        e.sendGCode("$G")
        self.assertTrue(wait(lambda: CNC.vars["WCS"] == "G55" and idle(w)))
        check("G21G90G54\nM3S5000\nG1X10F100\nG1Y5")
        self.assertTrue(e.check)
        self.assertFalse(e.ready())
        self.assertTrue(wait(lambda: done))
        self.assertEqual(done[0].errors, [])
        self.assertTrue(wait(lambda: idle(w)))
        self.assertEqual([CNC.vars["m" + a] for a in "xyz"], before)
        self.assertEqual(CNC.vars["WCS"], "G55")  # as before it
        self.assertFalse(e.spinning())
        self.assertEqual(len(self.failures), 1)
        check("G21G90\nG1X10F100\nM100\nG1Y5\nG77\nG1Y0")
        self.assertTrue(wait(lambda: done))
        self.assertEqual([x[1] for x in done[0].errors], ["M100", "G77"])
        self.assertEqual(done[0].errors[0][0][1], 2)
        self.assertIn("M100", self.failures[0][1])
        self.assertFalse(CNC.vars.get("errcode"))
        # beyond the travel: an alarm ends it, and it is unlocked
        sim.settings[20] = 1
        self.addCleanup(sim.settings.update, {20: 0})
        check("G21G90\nG1X10F100\nG1Y5000\nG1Y0")
        self.assertTrue(wait(lambda: done))
        self.assertEqual(done[0].errors[-1][1:], ("G1Y5000", "ALARM:2"))
        self.assertTrue(wait(lambda: idle(w)))
        self.assertTrue(e.ready())
        # STOP leaves the mode, says nothing
        check("G21G90\n" + "\n".join(f"G1X{i % 9}F100" for i in range(4000)))
        self.assertTrue(wait(lambda: e.running and e._acked > 20))
        w.stop()
        self.assertTrue(wait(lambda: e.check is None and idle(w)))
        self.assertEqual(done, [])
        # what would be written for good is not sent
        check("G21G90\nG10L2P1X5\nG1X10F100")
        self.assertIsNone(e.check)
        self.assertEqual(len(self.failures), 1)
        e.sendGCode("G54")
        self.assertTrue(wait(lambda: idle(w)))

    # --- fixes of the audit of 0.18.0
    def openText(self, text, name="audit.nc", encoding="utf-8"):
        f = os.path.join(tempfile.mkdtemp(), name)
        with open(f, "w", encoding=encoding) as out:
            out.write(text)
        self.w.openFile(f)
        return f

    def at(self, x, y, z):
        """Homed, the work zero there in machine coordinates"""
        e = self.e
        self.connect()
        self.assertTrue(wait(e.still))
        e.home()
        self.assertTrue(wait(lambda: e.homed and e.still()))
        e.sendGCode(f"G90G21G53G0X{x}Y{y}Z{z}")
        self.assertTrue(wait(lambda: CNC.vars["mz"] == z and e.still()))
        e.setZero("xyz")
        self.assertTrue(wait(lambda: CNC.vars["wz"] == 0 and e.still()))

    def testCopperClearedAround(self):
        """More copper goes, the tracks beside stay whole, spindle on"""
        from shapely.geometry import LineString, box
        from shapely.ops import unary_union
        from cncstudio import cutters, fit, passes
        e = self.e
        bit, mill = e.library.cutters[0], e.library.cutters[1]
        files = passes.findFiles(os.path.join(HERE, "board"))
        wide = cutters.width(bit, 0.1)
        lengths = []
        for clear in (0, 0.05, 0.5):
            b = passes.Builder(e)
            p = b.build(files, bit, 0.1, mill, 1.6, 4, clear)[0]
            self.assertEqual(p.blocks[-1][0], "Footer")
            b.load([x for x in passes.blocksOf(files["copper"], wide)
                    if "copper" in x.name()])
            b.place()
            e.refresh()
            copper = fit.evenOdd(fit.shapes(e, e.editor.blocks))
            passes.show(e, p)
            self.assertEqual(e.path.errors, [])
            s = e.path.seg[(e.path.kind == 1) & e.path.enabled].astype(float)
            s = s[(s[:, 0] != s[:, 3]) | (s[:, 1] != s[:, 4])]
            self.assertAlmostEqual(s[:, [2, 5]].min(), -0.1, 4)
            cut = unary_union([LineString([r[:2], r[3:5]]) for r in s]
                              ).buffer(wide / 2 - 0.002)
            self.assertLess(
                copper.buffer(-0.01).intersection(cut).area, 1e-4)
            left = copper.buffer(max(clear, wide) - 0.03).intersection(
                box(0, 0, 30, 20)).difference(copper.buffer(0.01))
            self.assertLess(left.difference(cut).area, 0.01)
            lengths.append(len(p.blocks))
        self.assertEqual(lengths[0], lengths[1])  # already wider than asked
        self.assertGreater(lengths[2], lengths[0] + 2)

    def testCircuitFollowsItsSettings(self):
        """Drawing, colours and copper follow a change, without a click"""
        from cncstudio import passes
        e, c, v = self.e, self.w.prepare.circuit, self.w.view
        c.clearing.setValue(0)
        c.openFolder(os.path.join(HERE, "board"))
        self.assertEqual(c.passes, [])
        c.make()
        try:
            def extra():
                return [b.name() for b in e.gcode.blocks
                        if passes.added(b.name())]
            self.assertEqual(extra(), [])
            self.assertTrue(v.copper)
            self.assertFalse(self.w.bCopper.isHidden())
            track, other = v.copper
            self.assertLess(track.intersection(other).area, 1e-6)
            # one cut, 0.14 mm wide, all around each track
            gone = 30 * 20 - 6 * 4 - track.area - other.area
            self.assertAlmostEqual(gone / track.length, .135, delta=.01)
            self.assertEqual([k[0] for k in v.key()], ["copper", "copper"])
            # wider: only the engraving is made again, the rest stays done
            c.passes[1].done = True
            rest = c.passes[1:]
            c.clearing.setValue(.5)
            self.assertTrue(wait(extra, 10))
            self.assertEqual(c.passes[1:], rest)
            # the time a cutter was used is not a setting
            e.library.raw(c.engraver.currentText())["used"] = 12.5
            self.assertEqual(c.settings(), c.made)
            self.assertLess(v.copper[1].area, other.area - 5)
            self.assertEqual([k[0] for k in v.key()],
                             ["cut", "extra", "copper", "copper"])
            v.grabFramebuffer()
            self.assertGreater(v.vbo["copper"][1], 50)
            v._buffers()
            self.assertFalse(e.gcode.isModified())
            # the option, kept for the next time
            self.w.bCopper.click()
            self.assertFalse(v.showCopper)
            self.assertFalse(Utils.getBool("Studio", "showcopper", True))
            self.assertEqual(len(v.key()), 2)
            self.w.bCopper.click()
            # the other passes: the engraving is kept
            first = c.passes[0]
            c.tabs.setValue(2)
            self.assertTrue(wait(lambda: c.made[1][-1] == 2, 10))
            self.assertIs(c.passes[0], first)
            self.assertTrue(c.passes[1].done)
            self.assertIs(c.active, first)
            # back to one cut: the added ones go
            c.clearing.setValue(0)
            self.assertTrue(wait(lambda: not extra(), 10))
            # changed by hand: nothing is replaced without asking
            e.editor.blocks = [1]
            e.gcode.addUndo(e.gcode.setBlockLinesUndo(1, ["G1X1F100"]))
            e.refresh()
            c.clearing.setValue(.4)
            self.assertTrue(wait(lambda: c.stale, 10))
            self.assertEqual(list(e.gcode.blocks[1]), ["G1X1F100"])
            # settings that can't be used: what was there stays
            c.load(c.passes[1], keep=False)
            c.passes[0].edited = False
            old, c.files[passes.COPPER] = c.files[passes.COPPER], "none.gbr"
            c.changed()
            self.assertTrue(wait(lambda: "none.gbr" in c.stale
                                 or c.stale.startswith(T(
                                     "Réglages impossibles",
                                     "These settings")), 10))
            self.assertGreater(len(c.passes), 2)
            self.assertGreater(len(e.path.seg), 0)
            c.files[passes.COPPER] = old
        finally:
            c.later.stop()
            e.gcode.resetModified()
            c.clearing.setValue(0)
            c.tabs.setValue(4)
            c.closed()
        self.assertIsNone(v.copper)
        self.assertTrue(self.w.bCopper.isHidden())
        self.assertEqual(v.key(), [])

    def testClearingStopsBetweenCloseTracks(self):
        from shapely.geometry import LineString, box
        from cncstudio import passes
        tracks = [box(0, 0, 10, 1), box(0, 1.3, 10, 2.3)]
        rows = passes.rings(tracks, 0.14, 0.8)
        cut = [LineString(p).buffer(0.0695) for r in rows for p in r]
        for t in tracks:
            self.assertLess(sum(t.intersection(c).area for c in cut), 1e-6)

    def testTrialsBeforeMachining(self):
        from cncstudio import trial
        e, w = self.e, self.w
        s = w.setup
        self.connect()
        e.home()
        self.assertTrue(wait(lambda: e.homed and e.still()))
        e.sendGCode("G90G21G53G0X-200Y-150Z-20")
        self.assertTrue(wait(lambda: CNC.vars["mz"] == -20 and e.still()))
        e.setZero("xyz")
        self.assertTrue(wait(lambda: e.still() and CNC.vars["wz"] == 0))
        self.openText("M3S7000\nG0Z3\nG0X10Y5\nG1Z-0.12F60\nG1X30Y5F200\n"
                      "G1X20Y25\nG1X10Y5\nG0Z3\nG0X12Y9\nG1Z-2F60\nG0Z3\n"
                      "M5\n")
        # the rectangle has four corners, the shape three
        self.assertEqual(len(trial.around(e.path)), 5)
        self.assertEqual(sorted(trial.around(e.path, trial.SHAPE)[:-1]),
                         [(10, 5), (20, 25), (30, 5)])
        sent, real = [], e.submit

        def spy(lines, **kw):
            sent.append(list(lines))
            real(lines, **kw)
        e.submit = spy
        low, turned = [], []

        def look():
            low.append((CNC.vars["wz"], CNC.vars["wx"], CNC.vars["wy"]))
            turned.append(float(CNC.vars.get("curspindle") or 0))
            return not e.running and e.still()
        try:
            for way in (0, 1):
                low.clear()
                turned.clear()
                s.way.setCurrentIndex(way)
                s.wayZ.setValue(2)
                s.trace()
                self.assertTrue(wait(lambda: e.running, 5))
                self.assertTrue(wait(look, 40))
                self.assertGreaterEqual(min(v[0] for v in low), 0)
                self.assertEqual(max(turned), 0)
                self.assertFalse([x for x in sent[-1] if x.startswith("M3")])
            # the touch: as deep as the program, then home to X0 Y0
            t = trial.Touch(e)
            self.assertEqual(t.problem, "")
            self.assertEqual((round(t.x, 3), round(t.y, 3),
                              round(t.z, 3)), (10, 5, -0.12))
            low.clear()
            turned.clear()
            t.run()
            self.assertEqual(e.job, "touch")
            self.assertTrue(wait(lambda: e.running, 5))
            self.assertTrue(wait(look, 40))
            # the lowest is too short to be seen here: the lines tell it
            self.assertIn((10, 5), [v[1:] for v in low])
            job = [x for job in sent for x in job if isinstance(x, str)
                   and x[:2] in ("M3", "M5", "G0", "G1")]
            self.assertEqual(job[-7:], [
                "M3S7000", "G0X10.000Y5.000", "G0Z0.880", "G1Z-0.120F60",
                "G0Z3.000", "M5", "G0X0Y0"])
            self.assertTrue(wait(lambda: not e.spinning()))
            self.assertEqual((CNC.vars["wx"], CNC.vars["wy"]), (0, 0))
            self.assertGreater(CNC.vars["wz"], 1)
        finally:
            del e.submit
        # Z0 a little lower: the same place reads higher
        z = CNC.vars["wz"]
        s.nudge(-0.02)
        self.assertTrue(wait(lambda: e.still()
                             and abs(CNC.vars["wz"] - z - 0.02) < 1e-3))
        # a deep program only leaves a mark
        self.openText("M3S7000\nG1X3Y3Z-4F60\nG1X9\nG0Z3\nM5\n")
        self.assertAlmostEqual(trial.Touch(e).deep, -0.2)
        self.openText("M3S7000\nG1X3Y3Z4F60\nG1X9\nM5\n")
        self.assertNotEqual(trial.Touch(e).problem, "")
        # out of the travel
        self.openText("M3S7000\nG0Z3\nG0X900Y3\nG1Z-1F60\nG1X9\nG0Z3\nM5\n")
        self.assertIn("X+", trial.Touch(e).problem)
        s.trace()
        self.assertTrue(self.failures)
        self.failures.clear()

    def testUnitsAfterInches(self):
        e = self.e
        self.at(-200, -150, -20)
        done = []
        e.sig.finished.connect(done.append)
        # ends in inches, incremental, in another work zero
        self.openText("G20G90\nM3S900\nG0Z0.1\nG1X0.1F100\nG55\nG91\nM5\n")
        e.start()
        self.assertTrue(wait(lambda: done and e.still(), 60))
        self.assertTrue(wait(lambda: {"G21", "G90", "G54"}
                             <= set(CNC.vars["G"]) and e.still()))
        # and the next one, without a unit, is in mm
        e.sendGCode("G20G91")
        self.assertTrue(wait(lambda: "G20" in CNC.vars["G"] and e.still()))
        self.openText("M3S900\nG1X3Y1F500\nM5\n")
        self.assertAlmostEqual(e.path.allBounds()[1][0], 3)
        done.clear()
        e.start()
        self.assertTrue(wait(lambda: done and e.still(), 60))
        self.assertAlmostEqual(CNC.vars["wx"], 3, 2)
        # stopped while in inches
        self.openText("G20\nM3S900\nG1X3F20\nX0\nM5\n")
        done.clear()
        e.start()
        self.assertTrue(wait(lambda: CNC.vars["wx"] > 5, 30))
        self.w.stop()
        self.assertTrue(wait(lambda: done and e.still(), 30))
        self.assertTrue(wait(lambda: "G21" in CNC.vars["G"] and e.still()))
        self.assertEqual(self.failures, [])

    def testCableUnplugged(self):
        w, e = self.w, self.e
        self.at(-200, -150, -20)
        self.openText("M3S900\nG1X60F300\nX0\nM5\n")
        done, said = [], []
        e.sig.finished.connect(done.append)
        e.sig.log.connect(lambda k, t: said.append(t))
        w.notice.hide()
        w.message("")
        sounds.last = None
        e.start()
        self.assertTrue(wait(lambda: CNC.vars["wx"] > 2, 30))

        def broken(*_a):
            raise OSError("unplugged")
        port = e.serial
        e.serial.readline = e.serial.write = broken
        self.assertTrue(wait(lambda: done and sounds.last, 10))
        self.assertEqual((done, sounds.last), ([False], "alarm"))
        self.assertTrue(w.notice.isVisible())
        self.assertIn(T("Liaison perdue", "Link lost"),
                      w.notice.title.text())
        self.assertFalse(e.connected())
        self.assertNotIn("Travail terminé", w.tInfo.text())
        self.assertNotIn("Run ended", w.tInfo.text())
        del port.readline, port.write
        port.close()
        w.notice.hide()
        # the machine may have gone on: not before a homing
        self.connect()
        self.assertEqual(e.lostPlace(), "home")
        self.assertIn("block", self.levels().values())
        e.home()
        self.assertTrue(wait(lambda: e.homed and e.still()))
        self.assertEqual(e.lostPlace(), "")

    def testPositionLost(self):
        e = self.e
        self.at(-200, -150, -20)
        title = T("Position perdue : origine machine à refaire",
                  "Position lost: homing needed")
        self.assertNotIn(title, self.levels())
        e.error("ALARM:2", None, True)  # its soft limits stop it gently
        self.assertEqual(e.lostPlace(), "")
        e.error("ALARM:1", None, True)
        self.assertEqual(self.levels().get(title), "block")
        # a machine without homing: the zeros again
        old = CNC.vars["grbl_22"]
        try:
            CNC.vars["grbl_22"] = "0"
            e.error("ALARM:3", None, True)
            self.assertEqual(e.lostPlace(), "zero")
            e.clearError()
            self.assertTrue(wait(e.still))
            e.setZero("xy")
            self.assertEqual(e.lostPlace(), "zero")
            self.assertTrue(wait(e.still))
            e.setZero("z")
            self.assertEqual(e.lostPlace(), "")
        finally:
            CNC.vars["grbl_22"] = old
        self.assertTrue(wait(e.still))
        self.failures.clear()

    def testOtherWorkZeros(self):
        e = self.e
        self.at(-200, -150, -20)
        e.sendGCode("G21G10L2P2X-20Y-150Z-20")
        e.sendGCode("$#")
        self.assertTrue(wait(lambda: e.still() and float(CNC.vars.get(
            "G55", [0])[0]) == -20))
        out = T("Le programme sort de la course",
                "The program leaves the travel")
        text = "G21G90\nM3S900\nG0Z2\n{}\nG1X50F300\nG53G0Z-1\nG54\nX0\nM5\n"
        self.openText(text.format("G54"))
        self.assertNotIn(out, self.levels())
        self.openText(text.format("G55"))
        self.assertEqual(self.levels().get(out), "block")
        self.assertEqual(e.path.zeros(), [1, 2])
        # not known: said, not taken as right
        kept = CNC.vars.pop("G55")
        self.assertEqual(self.levels().get(N(T(
            "Zéro pièce inconnu : ", "Work zero not known: ")) + "G55"),
            "warn")
        CNC.vars["G55"] = kept
        self.openText("G21G90\nM3S900\nG1X5F300\nG28\nG10L2P1X0\nM5\n")
        found = " / ".join(self.levels())
        self.assertIn(": G28", found.replace("\u00a0", " "))
        self.assertIn(": G10", found.replace("\u00a0", " "))

    def testCyclesAreCuts(self):
        e = self.e
        self.openText("G21G90\nG0Z2\nG81X5Y5Z-1R1\nG80\nM3S900\nG1X9F100\n")
        self.assertFalse(e.path.spindleFirst)
        self.assertFalse(e.path.feedFirst)

    def testDamagedFiles(self):
        from cncstudio import library, store
        import configparser
        d = tempfile.mkdtemp()
        f = os.path.join(d, "settings.ini")
        store.damaged.clear()
        for raw in (b"\0" * 400, b"garbage", b"[a\nb", b"\xff\xfe\x01",
                    b"[a]\nb=1\n[a]\n"):
            with open(f, "wb") as out:
                out.write(raw)
            c = configparser.ConfigParser(interpolation=None)
            store.readConfig(c, f)
            self.assertFalse(os.path.exists(f), raw)
            with open(f + ".bad", "rb") as kept:
                self.assertEqual(kept.read(), raw)
        self.assertEqual(store.damaged, ["settings.ini"] * 5)
        with open(f, "w", encoding="utf-8") as out:
            out.write("[Studio]\nname = é 100%\n")
        store.readConfig(c, f)
        self.assertEqual(c.get("Studio", "name"), "é 100%")
        # libraries: what is readable is kept, the rest is set aside
        lib = self.e.library
        lib.save()
        with open(lib.path, encoding="utf-8") as src:
            whole = src.read()
        try:
            good = library.cutter("Bonne", "mill", 2)
            for text, names in (
                    ("[]", None), ("", None), ("\0\0", None), ("5", None),
                    ('{"machines": 5, "cutters": {"a": 1}}', None),
                    (__import__("json").dumps(dict(
                        machines=[{"id": "x"}, 3], cutters=[good, {}, 4],
                        places=[], machine=8)), ["Bonne"])):
                store.damaged.clear()
                with open(lib.path, "w", encoding="utf-8") as out:
                    out.write(text)
                new = library.Library(self.e)
                self.assertEqual(store.damaged, ["library.json"], text)
                self.assertEqual([c["name"] for c in new.cutters], names or [
                    c["name"] for c in library.starters()])
                self.assertEqual((new.own, new.places), ([], {}))
                new.save()
            for text in ("{}", "[1, null]", "\0", '[{"name": 5}]'):
                with open(macros.path(), "w", encoding="utf-8") as out:
                    out.write(text)
                self.assertEqual(macros.read(), [])
                with open(recent.listFile(), "w", encoding="utf-8") as out:
                    out.write(text)
                self.assertEqual(recent.read(), [])
        finally:
            store.damaged.clear()
            store.write(lib.path, whole)
            macros.write([])
            recent.write([])
            lib.apply()
        said = []
        self.w.tell, old = said.append, self.w.tell
        store.damaged.append("settings.ini")
        self.w.tellDamaged()
        self.w.tell = old
        self.assertIn("settings.ini", said[0])
        self.assertEqual(store.damaged, [])

    def testSettingsKeptAtOnce(self):
        e = self.e
        self.assertTrue(wait(lambda: not e.running))
        Utils.setStr("Studio", "trial", "42")
        e._keptAt = 0

        def there():
            try:
                with open(Utils.iniUser, encoding="utf-8") as f:
                    return "trial = 42" in f.read()
            except FileNotFoundError:
                return False
        self.assertTrue(wait(there, 5))
        Utils.config.remove_option("Studio", "trial")

    def testOneWindow(self):
        from cncstudio import instance
        self.assertFalse(instance.handOver(SAMPLE))
        one = instance.Instance()
        got = []
        one.asked.connect(got.append)
        one.asked.connect(self.w.asked)
        self.e.gcode.filename = ""
        self.e.gcode.resetModified()
        took = []
        t = threading.Thread(target=lambda: took.append(
            instance.handOver(SAMPLE)))
        t.start()
        self.assertTrue(wait(lambda: took and got))
        self.assertEqual((took, got), ([True], [SAMPLE]))
        self.assertEqual(self.e.gcode.filename, SAMPLE)
        # another program behind that port, or a wrong secret: not taken
        kept, one.token = one.token, "x"
        self.assertFalse(instance.handOver(SAMPLE))
        one.token = kept
        one.close()
        self.assertFalse(os.path.exists(instance.path()))
        self.assertFalse(instance.handOver())

    def testTextNotApplied(self):
        w, e = self.w, self.e
        e.gcode.init()
        for name in "ab":
            b = Block(name)
            b.extend(["G1X1F100"])
            e.gcode.blocks.append(b)
        e.editor.blocks = [0]
        e.refresh()
        tab = w.prepare.program
        tab.edit.setPlainText("G1X2F100")
        self.assertTrue(tab.pending())
        e.refresh()  # another change of the program does not lose it
        self.assertEqual((tab.edit.toPlainText(), tab.pending()),
                         ("G1X2F100", True))

        def click(i):
            def act(d):
                d.buttons[i].click()
            return act
        self.modal(w.start, click(0))  # back: nothing starts
        self.assertTrue(tab.pending())
        # another block
        for i, row, text in ((0, [0], "G1X2F100"), (2, [1], "G1X1F100")):
            def leave():
                tab.list.clearSelection()
                tab.list.item(1).setSelected(True)
                wait(lambda: False, .2)
            self.modal(leave, click(i))
            self.assertEqual((e.editor.blocks, tab.edit.toPlainText()),
                             (row, text))
        self.assertEqual(list(e.gcode.blocks[0]), ["G1X2F100"])
        tab.edit.setPlainText("M5")
        self.modal(lambda: self.assertTrue(tab.settle()), click(1))
        self.assertFalse(tab.pending())
        self.assertEqual(tab.edit.toPlainText(), "G1X1F100")
        e.gcode.init()
        e.refresh()
        e.gcode.resetModified()

    def testOldEncodings(self):
        self.failures.clear()
        for enc in ("cp1252", "utf-8", "utf-8-sig", "utf-16"):
            self.openText("(pièce Á)\nG21G90\nG1X5F100\n", encoding=enc)
            self.assertEqual(self.failures, [], enc)
            self.assertIn("pièce Á", str(self.e.gcode.blocks[0][0]))
            self.assertEqual(self.e.path.cutBounds()[1][0], 5)

    def testDrillFilesOfKicad(self):
        d = tempfile.mkdtemp()

        def files(*names):
            for n in os.listdir(d):
                os.remove(os.path.join(d, n))
            for n in names:
                open(os.path.join(d, n), "w").close()
            return [os.path.basename(f) for f in passes.drills(d)]
        self.assertEqual(files(), [])
        self.assertEqual(files("a.drl"), ["a.drl"])
        self.assertEqual(files("a-NPTH.drl", "a-PTH.drl", "a.drl"),
                         ["a-PTH.drl", "a-NPTH.drl"])
        self.assertEqual(files("a.drl", "a-NPTH.drl", "b-NPTH.drl"),
                         ["a.drl", "a-NPTH.drl"])
        self.assertEqual(files("a-NPTH.drl"), ["a-NPTH.drl"])
        self.assertEqual(files("a-PTH.drl", "b-PTH.drl", "b-NPTH.drl"),
                         ["a-PTH.drl"])
        self.assertEqual([os.path.basename(f) for f in passes.drills(
            d, "b-NPTH.drl")], ["b-NPTH.drl", "b-PTH.drl"])
        # the same size in both files: one pass
        board = os.path.join(HERE, "board")
        got = passes.findFiles(board)
        extra = os.path.join(d, "demo-NPTH.drl")
        with open(extra, "w") as f:
            f.write("M48\nMETRIC\nT1C0.800\n%\nG90\nG05\nT1\n"
                    "X3.0Y-3.0\nT0\nM30\n")
        lib = self.e.library

        def holes(*more):
            out = passes.Builder(self.e).build(
                {**got, passes.DRILL: [*got[passes.DRILL], *more]},
                lib.cutters[0], .1, lib.cutters[1], 1.6, 0)
            rows = [p for p in out if p.kind == passes.DRILL]
            return len(rows), sum(
                sum("x" in s and "y" in s for s in lines)
                for p in rows for _n, on, lines in p.blocks if on)
        n, before = holes()
        self.assertEqual(holes(extra), (n, before + 1))
        self.e.gcode.init()
        self.e.refresh()
        self.e.gcode.resetModified()

    def testConsoleDuringProgram(self):
        w, e = self.w, self.e
        self.at(-200, -150, -20)
        # the simulated machine tells its position at the end of a move
        self.openText("M3S900\nG1F300\n" + "\n".join(
            f"X{x}" for x in range(2, 80, 2)) + "\nM5\n")
        e.start()
        self.assertTrue(wait(lambda: CNC.vars["wx"] > 1, 30))
        w.entry.setText("$$")
        w.sendCommand()
        self.assertEqual(w.entry.text(), "$$")
        self.assertIn(T("Non envoyé", "Not sent"), w.tInfo.text())
        self.assertTrue(wait(lambda: idle(w) and e.still(), 60))
        w.sendCommand()
        self.assertEqual(w.entry.text(), "")
        self.assertTrue(wait(e.still))

    def testProfileChangedAfterHoming(self):
        e = self.e
        self.at(-20, -20, -5)
        old = e.library.machineId
        keep = [getattr(CNC, "travel_" + a) for a in "xyz"]
        try:
            before = dict(e.spaces)
            e.library.setMachine("cubiko")
            self.assertNotEqual(e.spaces, before)
            self.assertAlmostEqual(
                e.spaces["x"][1] - e.spaces["x"][0], 145)
        finally:
            e.library.setMachine(old)
            for a, v in zip("xyz", keep):
                setattr(CNC, "travel_" + a, v)
            e.library.apply()
        self.assertTrue(e.homed)

    def testLongNamesStayInTheirColumn(self):
        """A long name of the catalogue pushed the page out of sight"""
        from cncstudio import cutters
        from cncstudio.circuit import CircuitTab
        from cncstudio.prepare import ToolsTab
        from cncstudio.widgets import Panel
        lib = self.e.library
        keep = list(lib.cutters)
        try:
            lib.cutters.append(library_cutter := dict(
                keep[0], name="Fraise en V à plaquette 110° " * 3))
            for kind in ToolsTab, CircuitTab:  # as when the program starts
                page = kind(self.e) if kind is ToolsTab \
                    else kind(self.e, lambda _p: None)
                page.show()
                QApplication.processEvents()
                for p in [page, *page.findChildren(Panel)]:
                    if isinstance(p, Panel):
                        self.assertLessEqual(
                            p.widget().minimumSizeHint().width(), 430,
                            kind.__name__)
                page.hide()
                page.deleteLater()
            self.assertEqual(cutters.model(library_cutter), "vbit")
        finally:
            lib.cutters[:] = keep

    def testStuckThreadDoesNotKeepTheProgram(self):
        """The port may never answer: the program ends anyway"""
        import subprocess
        code = (
            "import sys, threading, time; sys.path.insert(0, %r)\n"
            "sys.path.insert(0, %r)\n"
            "import cncstudio.app as a\n"
            "from PySide6.QtCore import QTimer\n"
            "def stuck():\n"
            "    threading.Thread(target=time.sleep, args=(99,)).start()\n"
            "real = a.load\n"
            "def load():\n"
            "    utils = real()\n"
            "    from cncstudio.window import Window\n"
            "    show = Window.show\n"
            "    def once(w):\n"
            "        show(w); stuck()\n"
            "        w.chooseMachine = lambda: None\n"
            "        QTimer.singleShot(1500, w.leave)\n"
            "    Window.show = once\n"
            "    return utils\n"
            "a.load = load\n"
            "a.main(['x'])\n") % (REPO, os.path.join(REPO, "bCNC"))
        where = tempfile.mkdtemp()
        t = time.time()
        r = subprocess.run([sys.executable, "-c", code], timeout=60, env={
            **os.environ, "CNCSTUDIO_CONFIG": where})
        self.assertEqual(r.returncode, 0)
        self.assertLess(time.time() - t, 40)
        self.assertTrue(os.path.exists(os.path.join(where, "settings.ini")))
        self.assertFalse(os.path.exists(os.path.join(where, "running.json")))

    def testWhyAnUpdateFailed(self):
        self.assertTrue(updater.reason())
        old = getattr(updater, "holders")
        updater.holders = lambda _p: ["Explorateur"]
        try:
            self.assertIn("Explorateur", updater.reason())
        finally:
            updater.holders = old

    def testLanguagesOffered(self):
        s = Settings(self.w)
        self.assertEqual([s.lang.itemData(i) for i in range(s.lang.count())],
                         ["fr", "en"])
        self.assertEqual(s.lang.currentData(), Utils.language[:2])
        s.deleteLater()

    def testNotesWithoutChecksums(self):
        for mark in ("SHA-256", "### SHA-256", "## SHA-256"):
            self.assertEqual(updater.notes([(
                (0, 9), f"Du neuf\r\n\r\n{mark}\r\nabc", {})]),
                "## 0.9\n\nDu neuf")


if __name__ == "__main__":
    unittest.main()
