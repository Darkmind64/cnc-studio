"""CNC Studio on a simulated GRBL. Needs PySide6 and a display (xvfb)."""
import os
import socket
import subprocess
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
from cncstudio.window import Window  # noqa: E402

SAMPLE = os.path.join(REPO, "unittests", "screenshot", "sample.gcode")
PIN = os.path.join(os.environ["CNCSTUDIO_CONFIG"], "pin")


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
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        cls.sim = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "sim.py"), str(cls.port)],
            stdout=subprocess.PIPE, env=dict(os.environ, PIN_FILE=PIN))
        cls.sim.stdout.readline()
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
        cls.sim.kill()
        cls.sim.wait()
        cls.sim.stdout.close()

    def setUp(self):
        self.e = self.w.engine
        self.failures.clear()

    def connect(self):
        if not self.e.connected():
            self.e.openPort(f"socket://127.0.0.1:{self.port}", 115200,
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
        wait(lambda: CNC.vars["mx"] < -200)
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
        open(PIN, "w").close()
        self.assertTrue(wait(lambda: s.tested))
        self.assertFalse(s.probe.isEnabled())  # still touching
        os.unlink(PIN)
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
        folder = os.environ["CNCSTUDIO_CONFIG"]
        head = "%FSLAX46Y46*%\n%MOMM*%\n"

        def write(name, text):
            path = os.path.join(folder, name)
            with open(path, "w") as f:
                f.write(text)
            return path
        cu = write("c-F_Cu.gbr", "%TF.FileFunction,Copper,L1,Top*%\n" + head
                   + "%ADD10C,2.0*%\n%ADD11C,0.5*%\nD10*\nX5000000Y5000000"
                   "D03*\nX25000000Y5000000D03*\nX25000000Y15000000D03*\n"
                   "D11*\nX5000000Y5000000D02*\nX25000000Y5000000D01*\n"
                   "M02*\n")
        edge = write("c-Edge_Cuts.gbr", "%TF.FileFunction,Profile,NP*%\n"
                     + head + "%ADD10C,0.1*%\nD10*\nX0Y0D02*\n"
                     "X30000000Y0D01*\nX30000000Y20000000D01*\n"
                     "X0Y20000000D01*\nX0Y0D01*\nM02*\n")
        drl = write("c.drl", "M48\nMETRIC\nT1C0.800\n%\nG90\nG05\nT1\n"
                    "X5.0Y5.0\nX25.0Y5.0\nX25.0Y15.0\nM30\n")
        e, c = self.e, self.w.prepare.circuit
        e.gcode.init()
        e.refresh()
        form = self.w.prepare.tools.form
        c.copper(cu)
        self.assertTrue(c.isolation)
        c.engrave()
        form.run()
        form.accept()
        self.assertAlmostEqual(e.path.cutBounds()[0][2], -0.1, 3)
        c.drill(drl)
        form.run()
        form.accept()
        self.assertAlmostEqual(e.path.cutBounds()[0][2], -1.8, 3)
        c.outline(edge)
        form.run()
        form.accept()
        self.assertGreater(e.path.cutBounds()[1][0], 30)
        self.assertEqual(self.failures, [])
        self.assertEqual(e.path.errors, [])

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
        self.assertIn("F" if not french else "avance", program(
            "G21G90", "G0Z1", "G1Z-1", "X10"))
        self.assertIn("rapide" if french else "Rapid", program(
            "G21G90", "M3S1000", "G1Z-1F100", "G0X10", "G1X20"))
        self.assertIn("grand" if french else "larger", program(
            "G21G90", "M3S1000", "G1X900F100"))
        self.assertIn("inconnues" if french else "unknown", program(
            "G21G90", "M3S1000", "G1X9F100", "M150"))


if __name__ == "__main__":
    unittest.main()
