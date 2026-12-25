"""CNC Studio on a simulated GRBL. Needs PySide6 and a display (xvfb)."""
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
os.environ["CNCSTUDIO_CONFIG"] = tempfile.mkdtemp()

from PySide6.QtWidgets import QApplication  # noqa: E402

qt = QApplication.instance() or QApplication([])
from cncstudio.bootstrap import load  # noqa: E402

Utils = load()
from CNC import CNC  # noqa: E402
from cncstudio import catalog, preflight  # noqa: E402
from cncstudio.i18n import T  # noqa: E402
from cncstudio.simulator import Simulator  # noqa: E402
from cncstudio.window import Window  # noqa: E402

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
                                for f in c.files.values()),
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

    def test_9f_width_of_a_pointed_bit(self):
        from cncstudio import library
        c = library.starters()[0]
        self.assertAlmostEqual(library.width(c, 0.1), 0.135, 3)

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


if __name__ == "__main__":
    unittest.main()
