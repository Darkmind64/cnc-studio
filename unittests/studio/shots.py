"""Pictures of the screens on the simulator. Usage: shots.py FOLDER"""
import os
import sys

import test_studio as t
from cncstudio import preflight
from cncstudio.dialogs import Cutters, Machines
from cncstudio.window import Checks, Connect
from CNC import CNC

out = os.path.abspath(sys.argv[1])
os.makedirs(out, exist_ok=True)
S = t.Studio
S.setUpClass()
w, e = S.w, S.w.engine
w.resize(1360, 820)


def shot(name, what=None):
    t.wait(lambda: False, .5)
    (what or w).grab().save(os.path.join(out, name + ".png"))


def dialog(name, d):
    d.show()
    shot(name, d)
    d.close()


e.library.setMachine("cubiko")
w.openFile(t.SAMPLE)
shot("outils")
dialog("machines", Machines(e, w))
dialog("fraises", Cutters(e, w))
dialog("connexion", Connect(e, w))
w.prepare.tools.open(e.tools["SimpleRectangle"])
shot("formulaire")
w.prepare.tools.form.leave()
c = w.prepare.circuit
w.prepare.setCurrentIndex(2)
c.openFolder(os.path.join(t.HERE, "board"))
shot("circuit")
e.gcode.resetModified()
c.make()
c.verticalScrollBar().setValue(9999)
c.load(c.passes[3])
t.wait(lambda: False, .3)
c.verticalScrollBar().setValue(9999)
shot("passages")
c.load(c.passes[0])
case = S()
case.setUp()
case.connect()
e.home()
t.wait(lambda: CNC.vars["mx"] < -200)
e.sendGCode("G53G90G21G0X-140Y-100Z-20")
t.wait(lambda: CNC.vars["mz"] == -20 and t.idle(w))
dialog("controle", Checks(preflight.run(e), w))
e.setZero("xyz")
t.wait(lambda: t.idle(w) and CNC.vars["wz"] == 0)
w.setMode(2)
e.start()
t.wait(lambda: e._acked > 25)
w.grab().save(os.path.join(out, "usinage.png"))
t.wait(lambda: c.passes[0].done, 60)
t.wait(e.free)
shot("suivant")
w.machining.goNext()
shot("changement")
w.setDark(False)
w.setMode(0)
shot("clair")
print(S.failures)
S.tearDownClass()
os._exit(0)
