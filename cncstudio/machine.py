# SPDX-License-Identifier: GPL-2.0-only
"""Positions, Set up (jog, zero, probe, relief) and Machine modes."""
import time

import numpy as np
from PySide6.QtCore import QSize, QEvent, Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox,
                               QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QProgressBar,
                               QPushButton, QSizePolicy, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

import Utils
from CNC import CNC

from . import art, library, messages, theme, trial
from .i18n import N, T
from .macros import MacroTab
from .resume import cuts, locate
from .widgets import (Duo, Panel, button, card, clear, expand, label, number,
                      row, rule)


def mark(e, axes):
    """… while the zero waits for the end of a move, ✓ once set"""
    if e.waiting and set(axes) <= set(e.waiting[0]):
        return " …"
    return " ✓" if set(axes) <= e.zeroed else ""


class Positions(QWidget):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(2)
        big = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.work, self.mach, self.zero = {}, {}, []
        for k, a in enumerate("xyz"):
            name = label(a.upper(), h=1, wrap=False)
            w = QLabel("0.000")
            w.setFont(big)
            w.setObjectName("dro")
            w.setAlignment(Qt.AlignmentFlag.AlignRight)
            m = label("", soft=True, wrap=False)
            m.setAlignment(Qt.AlignmentFlag.AlignRight)
            z = button(T("Zéro", "Zero"), lambda a=a: engine.setZero(a),
                       tip=T(f"Mettre {a.upper()} à zéro ici",
                             f"Set {a.upper()} to zero here"))
            grid.addWidget(name, 2 * k, 0, 2, 1)
            grid.addWidget(w, 2 * k, 1)
            grid.addWidget(m, 2 * k + 1, 1)
            grid.addWidget(z, 2 * k, 2, 2, 1)
            grid.setRowMinimumHeight(2 * k + 1, 20)
            self.work[a], self.mach[a] = w, m
            self.zero.append(z)
        grid.setColumnStretch(1, 1)
        engine.sig.state.connect(self.show_)
        engine.sig.zero.connect(self.show_)
        engine.sig.running.connect(lambda _r: self.show_())
        self.show_()

    def show_(self):
        ok = self.engine.connected()
        c = theme.colors
        for a in "xyz":
            w = self.work[a]
            w.setText(f"{CNC.vars['w' + a]:.3f}" if ok else "–")
            w.setStyleSheet(f"font-size: 30px; font-weight: 700; color: "
                            f"{c['text'] if ok else c['soft']};")
            self.mach[a].setText(T("machine ", "machine ")
                                 + f"{CNC.vars['m' + a]:.3f}" if ok else "")
        for a, z in zip("xyz", self.zero):
            z.setText(T("Zéro", "Zero") + mark(self.engine, a))
            z.setEnabled(self.engine.canWait())


class Jog(QWidget):
    """Buttons and keys. Held in continuous mode, short moves follow each
    other: if the window stops responding, the machine stops by itself."""
    SLICE = 0.1  # s of move sent at a time
    KEYS = {Qt.Key.Key_Left: (-1, 0, 0), Qt.Key.Key_Right: (1, 0, 0),
            Qt.Key.Key_Down: (0, -1, 0), Qt.Key.Key_Up: (0, 1, 0),
            Qt.Key.Key_PageUp: (0, 0, 1), Qt.Key.Key_PageDown: (0, 0, -1)}

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.held = None
        self.key = None
        self.target, self.sent = None, 0.0  # end of the moves sent
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self.buttons = []
        for text, r, c, d in (
                ("↖", 0, 0, (-1, 1, 0)), ("Y+", 0, 1, (0, 1, 0)),
                ("↗", 0, 2, (1, 1, 0)), ("X−", 1, 0, (-1, 0, 0)),
                ("X+", 1, 2, (1, 0, 0)), ("↙", 2, 0, (-1, -1, 0)),
                ("Y−", 2, 1, (0, -1, 0)), ("↘", 2, 2, (1, -1, 0)),
                ("Z+", 0, 4, (0, 0, 1)), ("Z−", 2, 4, (0, 0, -1))):
            b = expand(button(text, name="jog"))
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.pressed.connect(lambda d=d: self.press(d))
            b.released.connect(self.release)
            grid.addWidget(b, r, c)
            self.buttons.append(b)
        self.stop = stop = expand(button("■", self.halt, name="jog", tip=T(
            "Arrêter le déplacement", "Stop the move")))
        grid.addWidget(stop, 1, 1)
        grid.setColumnMinimumWidth(3, 14)
        self.step = None
        self.steps = QButtonGroup(self)
        line = []
        for v, text in ((0.01, "0,01"), (0.1, "0,1"), (1.0, "1"),
                        (10.0, "10"), (None, T("Continu", "Hold"))):
            b = expand(button(text if T("fr", "en") == "fr"
                              else text.replace(",", "."), name="jog",
                              checkable=True))
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c, v=v: self.setStep(v))
            self.steps.addButton(b)
            line.append(b)
            if v == 1.0:
                b.setChecked(True)
                self.step = v
        grid.addWidget(row(*line, spacing=6), 3, 0, 1, 5)
        self.feedXY = number(Utils.getFloat("Studio", "jogxy", 1000), 1,
                             20000, 0, 100, " mm/min")
        self.feedZ = number(Utils.getFloat("Studio", "jogz", 300), 1, 10000,
                            0, 50, " mm/min")
        for w, key in ((self.feedXY, "jogxy"), (self.feedZ, "jogz")):
            w.valueChanged.connect(
                lambda v, key=key: Utils.setStr("Studio", key, str(v)))
        grid.addWidget(row(label("X/Y", True, wrap=False), (self.feedXY, 1),
                           label("Z", True, wrap=False), (self.feedZ, 1)),
                       4, 0, 1, 5)
        self.keys = button(T("Clavier : flèches, Page préc./suiv.",
                             "Keyboard: arrows, Page Up/Down"),
                           checkable=True)
        self.keys.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        grid.addWidget(self.keys, 5, 0, 1, 5)
        self.timer = QTimer(self)
        self.timer.setInterval(int(self.SLICE * 1000))
        self.timer.timeout.connect(self.slice)
        engine.sig.state.connect(self.update_)
        engine.sig.running.connect(lambda _r: self.update_())
        app = QApplication.instance()
        app.installEventFilter(self)
        app.applicationStateChanged.connect(
            lambda s: s != Qt.ApplicationState.ApplicationActive
            and self.release(force=True))
        self.update_()

    def setTouch(self, on):
        self.keys.setChecked(False)
        self.keys.setVisible(not on)
        V = QSizePolicy.Policy
        for b in (*self.buttons, self.stop):
            b.setSizePolicy(V.Expanding, V.Expanding if on else V.Fixed)

    def allowed(self):
        e = self.engine
        return e.connected() and e.hwState() in ("Idle", "Jog", "Tool") and (
            not e.running or e._toolChange)

    def update_(self):
        ok = self.allowed()
        for b in self.buttons:
            b.setEnabled(ok)
        self.keys.setEnabled(ok)
        if not ok:
            self.release(force=True)

    def setStep(self, v):
        self.step = v

    # A move is shortened to stay within the reach of the machine, known
    # after homing: its own soft limits are often off
    def clip(self, d, dist):
        e = self.engine
        if not e.homed or not e.spaces:
            return dist
        if self.target is None or (e.hwState() == "Idle" and not e.sline
                                   and e.queue.empty()
                                   and time.time() - self.sent > 0.5):
            self.target = [CNC.vars["m" + a] for a in "xyz"]
        edge = 0.02 if e.softLimits() else 0  # GRBL refuses the exact end
        for k, a in enumerate("xyz"):
            low, high = e.spaces[a][0] + edge, e.spaces[a][1] - edge
            room = (high - self.target[k] if d[k] > 0
                    else self.target[k] - low if d[k] < 0 else dist)
            dist = min(dist, max(room, 0.0))
        self.sent = time.time()
        self.target = [t + v * dist for t, v in zip(self.target, d)]
        return dist

    def move(self, d, dist):
        dist = self.clip(d, dist)
        if dist < 0.001:
            self.engine.setStatus(T("Fin de course atteinte",
                                    "End of the travel"))
            return
        feed = self.feedZ.value() if d[2] else self.feedXY.value()
        Utils.setStr("Control", "jograte", str(feed))
        self.engine.mcontrol.jog("".join(
            f"{a}{v * dist:.4f}" for a, v in zip("XYZ", d) if v))

    def press(self, d):
        if not self.allowed():
            return
        self.engine.dropZero()  # it was meant for the end of the last move
        if self.step is not None:
            self.move(d, self.step)
            return
        if self.engine.mcontrol.jogStop is None:
            self.engine.setStatus(T(
                "Le déplacement continu n'est pas possible avec ce "
                "contrôleur.", "Continuous moves are not possible with this "
                "controller."))
            return
        self.held = d
        self.slice()
        self.slice()
        self.timer.start()

    def slice(self):
        if self.held is None:
            return
        # No more than two moves waiting to be accepted
        if len(self.engine.sline) + self.engine.queue.qsize() > 2:
            return
        d = self.held
        feed = self.feedZ.value() if d[2] else self.feedXY.value()
        n = sum(abs(v) for v in d) ** 0.5
        self.move(d, feed / 60 * self.SLICE * 1.05 / n)

    def release(self, force=False):
        if self.held is None:
            return
        self.held = None
        self.timer.stop()
        self.halt()

    def halt(self):
        self.held = None
        self.timer.stop()
        e = self.engine
        if e.connected() and not e.running and e.mcontrol.jogStop:
            e.emptyQueue()
            e.mcontrol.jogStop()
            self.target = None
            # again once the moves already sent are planned
            for ms in (60, 160):
                QTimer.singleShot(ms, self.again)

    def again(self):
        e = self.engine
        # whatever the state shown, it may be late
        if self.held is None and e.connected() and not e.running:
            e.mcontrol.jogStop()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) \
                or not self.keys.isChecked() or not self.isVisible():
            return False
        if ev.key() not in self.KEYS or not isinstance(obj, QWidget) \
                or QApplication.activeModalWidget():
            return False
        if ev.isAutoRepeat():
            return True
        if t == QEvent.Type.KeyPress:
            if self.key is None:
                self.key = ev.key()
                self.press(self.KEYS[ev.key()])
        elif ev.key() == self.key:
            self.key = None
            self.release()
        return True


class Readout(QWidget):
    """The three positions in a line, for the touch interface"""

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.work = {}
        for a in "xyz":
            v = QLabel("–")
            v.setFont(QFontDatabase.systemFont(
                QFontDatabase.SystemFont.FixedFont))
            v.setAlignment(Qt.AlignmentFlag.AlignRight
                           | Qt.AlignmentFlag.AlignVCenter)
            v.setMinimumWidth(86)
            v.setStyleSheet("font-size: 21px; font-weight: 700")
            name = label(a.upper(), True, 2, wrap=False)
            pair = row(name, (v, 1), spacing=3)
            lay.addWidget(pair)
            self.work[a] = v
        engine.sig.state.connect(self.show_)

    def show_(self):
        for a, v in self.work.items():
            v.setText(N(f"{CNC.vars['w' + a]:.2f}"))


class Setup(QTabWidget):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.addTab(self.movePage(), T("Déplacer", "Move"))
        self.addTab(self.probePage(), T("Palper", "Probe"))
        self.addTab(self.mapPage(), T("Relief", "Relief"))
        self.addTab(self.trialPage(), T("Essais", "Trials"))
        self.addTab(self.placePage(), T("Repères", "Places"))
        self.addTab(self.spindlePage(), T("Broche", "Spindle"))
        self.macros = MacroTab(engine)
        self.addTab(self.macros, T("Boutons", "Buttons"))
        engine.sig.state.connect(self.update_)
        engine.sig.zero.connect(self.update_)
        engine.sig.running.connect(lambda _r: self.update_())
        engine.sig.probe.connect(self.showMap)
        engine.sig.program.connect(self.showMap)
        self.update_()
        self.showMap()

    def movePage(self):
        p = Panel()
        self.jog = Jog(self.engine)
        e = self.engine
        self.zeros = [expand(button(f"{a.upper()} = 0",
                                    lambda a=a: e.setZero(a)))
                      for a in "xyz"]
        self.axes = row(*self.zeros)
        self.axes.hide()
        self.xy = button(T("Zéro X et Y", "Zero X and Y"),
                         lambda: e.setZero("xy"))
        self.goto = button(T("Aller à X0 Y0", "Go to X0 Y0"), self.goZero,
                           tip=T("Monte d'abord à la hauteur de sécurité",
                                 "Goes up to the safe height first"))
        self.home = button(T("Origine machine", "Home"), e.home, icon="home")
        self.outline = button(T("Faire le tour", "Trace the outline"),
                              self.trace, tip=T(
            "Parcourt l'encombrement du programme sans usiner, broche "
            "arrêtée. Forme et hauteur : onglet Essais",
            "Goes around the program without machining, spindle stopped. "
            "Shape and height: Trials tab"))
        self.line = rule()
        self.moves = p.add(Duo([self.jog], [
            self.line, self.axes,
            row((expand(self.xy), 1), (expand(self.goto), 1)),
            row((expand(self.home), 1), (expand(self.outline), 1))],
            fill=True))
        p.end()
        self.movePanel = p
        return p

    def probePage(self):
        p = Panel()
        p.add(label(T("Zéro Z avec un palpeur", "Z zero with a touch plate"),
                    h=1))
        p.add(label(T("Placez le palpeur sous l'outil, à moins de la distance "
                      "indiquée.", "Put the plate under the tool, within the "
                      "distance below."), soft=True))
        self.plate = number(Utils.getFloat("Studio", "plate", 10.0), 0, 100)
        self.dist = number(Utils.getFloat("Studio", "probedist", 20.0), 1,
                           150, 1)
        self.pfeed = number(Utils.getFloat("Studio", "probefeed", 50.0), 1,
                            1000, 0, 10, " mm/min")
        self.back = number(5, 0.5, 50, 1)
        fields = []
        for text, w, key in (
                (T("Épaisseur du palpeur", "Plate thickness"), self.plate,
                 "plate"),
                (T("Descente maximale", "Furthest down"), self.dist,
                 "probedist"),
                (T("Vitesse", "Speed"), self.pfeed, "probefeed"),
                (T("Remontée après contact", "Up after the contact"),
                 self.back, "probeback")):
            w.valueChanged.connect(
                lambda v, key=key: Utils.setStr("Studio", key, str(v)))
            fields.append(row((label(text), 1), w))
        self.contact = label()
        self.tested = False
        test = (card(label(T("Test du palpeur", "Plate test"), h=2),
                   label(T("Touchez l'outil avec le palpeur : le contact doit "
                           "s'afficher ici avant de palper.",
                           "Touch the tool with the plate: the contact must "
                           "show here before probing."), soft=True),
                   self.contact, self.fakeButton()))
        self.probe = button(T("Palper", "Probe"), self.probeZ, primary=True)
        p.add(Duo(fields, [test, self.probe]))
        p.end()
        return p

    def trialPage(self):
        """Around the program in the air, and a touch where it enters"""
        p = Panel()
        p.add(label(T("Essais avant l'usinage", "Trials before machining"),
                    h=1))
        self.way = QComboBox()
        self.way.addItem(T("Rectangle", "Rectangle"), trial.BOX)
        self.way.addItem(T("Au plus près du tracé", "Close to the path"),
                         trial.SHAPE)
        self.way.setCurrentIndex(max(0, self.way.findData(
            Utils.getStr("Studio", "trialway", trial.BOX))))
        self.way.currentIndexChanged.connect(lambda _i: Utils.setStr(
            "Studio", "trialway", self.way.currentData()))
        self.wayZ = number(Utils.getFloat("Studio", "trialz", 5.0), 0.5, 100,
                           1)
        self.wayF = number(Utils.getFloat("Studio", "trialfeed", 1000), 50,
                           5000, 0, 100, " mm/min")
        for w, key in ((self.wayZ, "trialz"), (self.wayF, "trialfeed")):
            w.valueChanged.connect(
                lambda v, key=key: Utils.setStr("Studio", key, str(v)))
        self.wayGo = button(T("Faire le tour", "Trace the outline"),
                            self.trace, primary=True)
        left = [card(
            label(T("Encombrement du tracé", "Size of the path"), h=2),
            label(T("Parcourt le tour du programme sans usiner, broche "
                    "arrêtée, pour vérifier la place et les brides.",
                    "Goes around the program without machining, spindle "
                    "stopped, to check the room and the clamps."),
                  soft=True),
            row((label(T("Parcours", "Way")), 1), (self.way, 2)),
            row((label(T("Hauteur au-dessus de Z0", "Height above Z0")), 1),
                self.wayZ),
            row((label(T("Vitesse", "Speed")), 1), self.wayF), self.wayGo)]
        self.touchGo = button(T("Toucher la pièce", "Touch the work"),
                              self.touchWork, primary=True)
        self.touchText = label("", soft=True)
        self.lower = button(T("Baisser Z0 de 0,02 mm", "Lower Z0 by 0.02 mm"),
                            lambda: self.nudge(-.02), tip=T(
                                "Pour graver plus profond",
                                "To engrave deeper"))
        self.higher = button(T("Remonter Z0 de 0,02 mm",
                               "Raise Z0 by 0.02 mm"),
                             lambda: self.nudge(.02), tip=T(
                                 "Pour graver moins profond",
                                 "To engrave less deep"))
        right = [card(
            label(T("Toucher d'essai", "Trial touch"), h=2),
            label(T("Broche en marche, descend au premier point gravé, "
                    "remonte et revient à X0 Y0. La marque montre si Z0 est "
                    "juste.", "Spindle on, goes down at the first point "
                    "engraved, up again and back to X0 Y0. The mark shows "
                    "whether Z0 is right."), soft=True),
            self.touchText, self.touchGo,
            label(T("Pas de marque : baissez Z0. Marque trop large : "
                    "remontez-le.", "No mark: lower Z0. Mark too wide: raise "
                    "it."), soft=True),
            row((expand(self.lower), 1), (expand(self.higher), 1)))]
        p.add(Duo(left, right))
        p.end()
        return p

    def touchWork(self):
        e = self.engine
        t = trial.Touch(e)
        missing = [a.upper() for a in "xyz" if a not in e.zeroed]
        if not t.problem and e.lostPlace():
            t.problem = T("Position perdue : refaites l'origine machine ou "
                          "les zéros.", "Position lost: home the machine or "
                          "set the zeros again.")
        if not t.problem and e.passCutter and e.zCutter != e.passCutter:
            t.problem = T(f"Montez « {e.passCutter} », puis refaites le zéro "
                          "Z.", f"Fit “{e.passCutter}”, then set the Z zero "
                          "again.")
        if t.problem:
            e.sig.failed.emit(T("Toucher d'essai impossible",
                                "No trial touch"), t.problem)
            return
        text = t.text()
        if missing:
            text += "\n\n" + T(
                "Attention, zéro non réglé depuis la connexion : ",
                "Careful, zero not set since the connection: ") \
                + ", ".join(missing)
        if messages.ask(self, T("Toucher la pièce ?", "Touch the work?"),
                        text, T("Toucher", "Touch")) and e.ready():
            t.run()

    def nudge(self, d):
        trial.nudge(self.engine, d)

    def placePage(self):
        """Centre of the work, position typed in, places kept"""
        p, e = Panel(), self.engine
        self.half = {}
        for a in "xy":
            self.half[a] = expand(button(f"{a.upper()} ÷ 2",
                                         lambda a=a: e.setZero(a, "half")))
        self.type = {}
        fields = []
        for a in "xyz":
            w = number(0, -9999, 9999, 2)
            b = button(T("Appliquer", "Apply"),
                       lambda a=a, w=w: e.setZero(a, w.value()))
            self.type[a] = b
            fields.append(row(label(a.upper(), True, 2, wrap=False), (w, 1),
                              b))
        self.placeName = QLineEdit()
        self.placeName.setPlaceholderText(T("Nom, par exemple Parking",
                                            "Name, for example Parking"))
        self.placeName.textChanged.connect(lambda _t: self.update_())
        self.addPlace = button(T("Mémoriser ici", "Keep here"),
                               self.keepPlace)
        self.placeList = QVBoxLayout()
        self.placeList.setSpacing(6)
        self.placeHint = label(soft=True)
        places = card(
            label(T("Positions mémorisées", "Places kept"), h=2),
            label(T("L'outil monte d'abord tout en haut, puis y va. Il ne "
                    "redescend pas.", "The tool goes right up first, then "
                    "there. It does not come down."), soft=True),
            row((self.placeName, 1), self.addPlace), self.placeHint)
        places.layout().addLayout(self.placeList)
        p.add(Duo([
            card(label(T("Centre de la pièce", "Centre of the work"), h=2),
                 label(T("Touchez un bord et mettez l'axe à zéro. Remontez, "
                         "touchez le bord opposé, puis divisez par deux : le "
                         "zéro passe au centre.",
                         "Touch an edge and zero the axis. Go up, touch the "
                         "opposite edge, then halve: the zero moves to the "
                         "centre."), soft=True),
                 row(*[(b, 1) for b in self.half.values()])),
            card(label(T("L'outil est ici à", "The tool is now at"), h=2),
                 *fields)], [places]))
        p.end()
        self.placed = None
        self.showPlaces()
        return p

    def places(self):
        lib = self.engine.library
        return lib.places.setdefault(lib.machineId or "", [])

    def keepPlace(self):
        e, name = self.engine, self.placeName.text().strip()
        if not name or not e.homed or not e.ready():
            return
        rows = self.places()
        rows[:] = [r for r in rows if r[0] != name]
        rows.append([name, round(CNC.vars["mx"], 3),
                     round(CNC.vars["my"], 3)])
        e.library.save()
        self.placeName.clear()
        self.showPlaces()

    def dropPlace(self, name):
        if messages.ask(self.window(), T("Positions mémorisées",
                                         "Places kept"), T(
                f"Supprimer « {name} » ?", f"Delete “{name}”?"),
                T("Supprimer", "Delete")):
            rows = self.places()
            rows[:] = [r for r in rows if r[0] != name]
            self.engine.library.save()
            self.showPlaces()

    def goPlace(self, x, y):
        if not self.engine.goPlace(x, y):
            self.engine.sig.failed.emit(
                T("Position hors de la course", "Place out of the travel"),
                T("Elle a été mémorisée avec un autre profil de machine.",
                  "It was kept with another machine profile."))

    def showPlaces(self):
        clear(self.placeList)
        self.placeGo = []
        for name, x, y in self.places():
            go = button(name, lambda x=x, y=y: self.goPlace(x, y))
            go.setToolTip(N(f"X {x:.1f}  Y {y:.1f}"))
            self.placeGo.append(go)
            self.placeList.addWidget(row(
                (expand(go), 1), button("", lambda n=name: self.dropPlace(n),
                                        icon="close", flat=True,
                                        tip=T("Supprimer", "Delete"))))
        self.placed = self.engine.library.machineId, len(self.places())
        self.update_() if hasattr(self, "rpm") else None

    def spindlePage(self):
        p = Panel()
        p.add(label(T("Broche à la main", "Spindle by hand"), h=1))
        p.add(label(T("Hors programme. STOP l'arrête aussi.",
                      "Without a program. STOP stops it too."), soft=True))
        self.rpm = number(Utils.getFloat("Studio", "spindle", 5000), 100,
                          60000, 0, 500, T(" tr/min", " rpm"))
        self.rpm.valueChanged.connect(
            lambda v: Utils.setStr("Studio", "spindle", str(v)))
        self.turning = label(h=2)
        self.spinOn = button(T("Lancer la broche", "Start the spindle"),
                             self.startSpindle, primary=True)
        self.spinOff = button(T("Arrêter la broche", "Stop the spindle"),
                              lambda: self.engine.spindle(0))
        p.add(Duo([row((label(T("Vitesse", "Speed")), 1), self.rpm),
                   self.turning],
                  [row((expand(self.spinOn), 1), (expand(self.spinOff), 1))]))
        p.end()
        return p

    def startSpindle(self):
        v = self.rpm.value()
        if messages.ask(self.window(), T("Lancer la broche",
                                         "Start the spindle"), T(
                f"La broche va tourner à {v:.0f} tr/min. L'outil est serré, "
                "le palpeur est retiré et rien ne touche l'outil ?",
                f"The spindle will turn at {v:.0f} rpm. Is the tool tight, "
                "the plate removed and nothing near the tool?"),
                T("Lancer", "Start")):
            self.engine.spindle(v)

    def fakeButton(self):
        def press(on):
            if self.engine.simulator:
                self.engine.simulator.contact = on
        self.fake = QPushButton(T("Maintenir : simuler le contact",
                                  "Hold: simulate the contact"))
        self.fake.pressed.connect(lambda: press(True))
        self.fake.released.connect(lambda: press(False))
        self.fake.hide()
        return self.fake

    def mapPage(self):
        p = Panel()
        p.add(label(T("Relief de la surface", "Surface relief"), h=1))
        p.add(label(T("Mesure la hauteur en plusieurs points. Le programme "
                      "suivra ensuite le relief.",
                      "Measures the height at several points. The program "
                      "then follows the relief."), soft=True))
        self.area = label()
        self.nx, self.ny = QSpinBox(), QSpinBox()
        for w, v in ((self.nx, 5), (self.ny, 5)):
            w.setRange(2, 50)
            w.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            w.setValue(v)
            w.valueChanged.connect(lambda _v: self.showMap())
        self.up = number(1.0, 0.2, 20, 1, 0.5)
        self.down = number(1.0, 0.1, 10, 1, 0.5)
        self.scan = button(T("Mesurer", "Measure"), self.runMap, primary=True)
        self.forget = button(T("Effacer", "Clear"), self.clearMap)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.result = label()
        p.add(Duo([
            self.area,
            row((label(T("Points en X et Y", "Points in X and Y")), 1),
                self.nx, self.ny),
            row((label(T("Hauteur entre les points",
                         "Height between points")), 1), self.up),
            row((label(T("Descente sous le zéro", "Down below zero")), 1),
                self.down)],
            [row(self.scan, self.forget, None), self.bar, self.result]))
        p.end()
        return p

    def setTouch(self, on):
        """Larger pad, no keyboard, a zero for each axis: the positions are
        shown at the bottom of the window"""
        self.movePanel.still = on  # held buttons must not scroll the page
        self.jog.setTouch(on)
        self.axes.setVisible(on)
        self.line.setVisible(not on)
        self.movePanel.fill(on)
        V = QSizePolicy.Policy
        for b in (self.xy, self.goto, self.home, self.outline, *self.zeros):
            b.setSizePolicy(V.Expanding, V.Expanding if on else V.Fixed)

    # --- actions
    def ready(self):
        e = self.engine
        return e.ready()

    def goZero(self):
        e = self.engine
        if CNC.vars["wz"] < e.safeZ():
            e.sendGCode(f"G90G21G0Z{e.safeZ():.3f}")
        e.sendGCode("G90G21G0X0Y0")

    def trace(self):
        trial.trace(self.engine, self.way.currentData(), self.wayZ.value(),
                    self.wayF.value())

    def probeZ(self):
        self.engine.probeZ(self.plate.value(), self.dist.value(),
                           self.pfeed.value(), self.back.value())

    def runMap(self):
        box = self.engine.path.cutBounds()
        g = self.engine.gcode.probe
        g.clear()
        g.xmin, g.xmax = float(box[0][0]), float(box[1][0])
        g.ymin, g.ymax = float(box[0][1]), float(box[1][1])
        g.xn, g.yn = self.nx.value(), self.ny.value()
        g.zmin, g.zmax = -self.down.value(), self.up.value()
        g.xstep()
        g.ystep()
        CNC.vars["prbfeed"] = self.pfeed.value()
        CNC.vars["prbcmd"] = "G38.2"
        self.engine.scanMap()

    def clearMap(self):
        self.engine.gcode.probe.clear()
        self.engine.mapMoved = False
        self.engine.sig.probe.emit()
        self.engine.sig.zero.emit()

    # --- display
    def update_(self):
        ok = self.ready()
        contact = "P" in str(CNC.vars.get("pins", ""))
        for b in (self.goto, self.home):
            b.setEnabled(ok)
        e = self.engine
        for a, b in zip("xyz", self.zeros):
            b.setEnabled(e.canWait())
            b.setText(f"{a.upper()} = 0" + mark(e, a))
        self.xy.setEnabled(e.canWait())
        self.xy.setText(T("Zéro X et Y", "Zero X and Y") + mark(e, "xy"))
        for a, b in self.half.items():
            b.setEnabled(e.canWait() and a in e.zeroed)
        for b in self.type.values():
            b.setEnabled(e.canWait())
        if self.placed != (e.library.machineId, len(self.places())):
            self.showPlaces()
            return
        for b in self.placeGo:
            b.setEnabled(ok and e.homed)
        self.addPlace.setEnabled(ok and e.homed
                                 and bool(self.placeName.text().strip()))
        self.placeHint.setText(T("Faites d'abord « Origine machine ».",
                                 "Use “Home” first."))
        self.placeHint.setVisible(not e.homed)
        spinning = e.spinning()
        m = e.library.machine()
        self.rpm.setMaximum(m and m["rpm"] or 60000)
        self.turning.setText(T("La broche tourne", "The spindle turns")
                             if spinning else
                             T("Broche à l'arrêt", "Spindle stopped"))
        self.spinOn.setEnabled(ok)
        self.spinOff.setEnabled(spinning and not e.running)
        if spinning:  # no plate under a turning tool
            ok = False
        alarm = self.engine.connected() and self.engine.hwState() in (
            "Alarm", "ALARM")
        self.home.setEnabled((ok or alarm) and not e.estop())
        box = self.engine.path.cutBounds()
        for b in (self.outline, self.wayGo, self.touchGo):
            b.setEnabled(ok and box is not None)
        for b in (self.lower, self.higher):
            b.setEnabled(ok and e.still() and "z" in e.zeroed and (
                not e.passCutter or e.zCutter == e.passCutter))
        self.fake.setVisible(self.engine.simulator is not None)
        if contact:
            self.tested = True
        if not self.engine.connected():
            self.tested = False
        c = theme.colors
        self.contact.setText(
            T("Contact détecté", "Contact") if contact else
            T("Palpeur vérifié", "Plate checked") if self.tested else
            T("Aucun contact", "No contact"))
        self.contact.setStyleSheet("font-weight: 700; color: "
                                   + (c["good"] if contact or self.tested
                                      else c["soft"]))
        self.probe.setEnabled(ok and self.tested and not contact)
        self.scan.setEnabled(ok and self.tested and not contact
                             and box is not None)

    def showMap(self):
        g = self.engine.gcode.probe
        box = self.engine.path.cutBounds()
        at = trial.contact(self.engine.path)
        self.touchText.setText(N(T(
            f"Premier contact : X {at[0]:.2f} Y {at[1]:.2f}",
            f"First contact: X {at[0]:.2f} Y {at[1]:.2f}")) if at else "")
        if box:
            d = box[1] - box[0]
            self.area.setText(N(T(
                f"Zone du programme : {d[0]:.1f} × {d[1]:.1f} mm",
                f"Area of the program: {d[0]:.1f} × {d[1]:.1f} mm")))
        else:
            self.area.setText(T("Ouvrez d'abord un programme.",
                                "Open a program first."))
        n, total = len(g.points), self.nx.value() * self.ny.value()
        if g.points:
            total = g.xn * g.yn
        self.bar.setMaximum(total)
        self.bar.setValue(n)
        self.forget.setEnabled(n > 0 and not self.engine.running)
        if n == 0:
            self.result.setText(T(f"{total} points à mesurer. Testez d'abord "
                                  "le palpeur (onglet Palper).",
                                  f"{total} points to measure. Test the plate "
                                  "first (Probe tab)."))
        elif n < total:
            self.result.setText(f"{n} / {total}")
        else:
            z = [p[2] for p in g.points]
            self.result.setText(N(T(
                f"Relief actif : écart de {max(z) - min(z):.2f} mm entre le "
                "point le plus haut et le plus bas. Le programme le suivra.",
                f"Relief in use: {max(z) - min(z):.2f} mm between the highest "
                "and the lowest point. The program will follow it.")))


class Machining(Panel):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.title = label(h=1)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.time = label(soft=True)
        self.line = label(wrap=True)
        self.line.setFont(QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont))
        self.value = {}
        self.line2 = rule()  # not between two columns
        right = [self.line2]
        for kind, text, steps in (
                ("Feed", T("Avance", "Feed"), (-10, -1, 1, 10)),
                ("Spindle", T("Broche", "Spindle"), (-10, -1, 1, 10))):
            v = label("100 %", h=2, wrap=False)
            now = label("", soft=True, wrap=False)
            self.value[kind] = v, now
            bs = [expand(button(f"{s:+d}".replace("-", "−"), name="jog",
                                slot=lambda k=kind, s=s: self.change(k, s)))
                  for s in steps]
            bs.append(expand(button("100", name="jog",
                                    slot=lambda k=kind: self.change(k, 0))))
            right.append(row((label(text, h=2), 1), now, v))
            right.append(row(*bs, spacing=6))
        v = label("100 %", h=2, wrap=False)
        self.value["Rapid"] = v, label()
        right.append(row((label(T("Déplacements rapides", "Rapid moves"),
                                h=2), 1), v))
        right.append(row(*[expand(button(f"{p} %", name="jog", slot=lambda p=p:
                       engine.setOverride("Rapid", p)))
                       for p in (25, 50, 100)], spacing=6))
        self.verify = button(T("Vérifier sur la machine",
                               "Check on the machine"),
                             lambda: self.window().verify(), tip=T(
            "La machine lit tout le programme sans bouger, et dit les lignes "
            "qu'elle refuserait.", "The machine reads the whole program "
            "without moving, and tells the lines it would refuse."))
        self.nextText = label()
        self.nextButton = button(T("Afficher ce passage", "Show this pass"),
                                 self.goNext, primary=True)
        self.nextCutter = art.cutterPicture(library.starters()[0],
                                            QSize(240, 56), True)
        self.nextCard = card(
            label(T("Passage terminé", "Pass done"), h=2), self.nextText,
            row(self.nextCutter, None),
            row(self.nextButton, None))
        self.where = label()
        self.where.setFont(self.line.font())
        steps = [expand(button(f"{s:+d}".replace("-", "−"), name="jog",
                               slot=lambda s=s: self.moveMark(s)))
                 for s in (-10, -1, 1, 10)]
        self.again = button(T("Reprendre à cette ligne",
                              "Start again at this line"), self.runAgain,
                            primary=True)
        self.resumeText = label()
        self.resumeCard = card(
            label(T("Programme interrompu", "Program interrupted"), h=2),
            self.resumeText, self.where, row(*steps, spacing=6),
            row(self.again, button(T("Oublier", "Forget"), self.forget),
                None))
        self.add(Duo([self.title, self.bar, self.time, self.line,
                      row(self.verify, None),
                      self.resumeCard, self.nextCard], right))
        self.nextCard.hide()
        self.resumeCard.hide()
        self.at, self.rows = None, []
        engine.sig.finished.connect(lambda _c: self.offer())
        engine.sig.program.connect(self.offer)
        engine.sig.running.connect(
            lambda r: r and (self.resumeCard.hide(), self.setMark(None)))
        engine.sig.checked.connect(lambda _c: self.offer())
        self.end()
        engine.sig.finished.connect(self.showNext)
        engine.sig.running.connect(
            lambda r: r and engine.job != "check" and self.nextCard.hide())
        engine.sig.state.connect(self.show_)
        engine.sig.program.connect(self.show_)
        engine.sig.progress.connect(lambda *_a: self.show_())
        engine.sig.running.connect(lambda _r: self.show_())
        self.last = ""
        self.show_()

    # --- an interrupted program, started again from a line
    def offer(self):
        e = self.engine
        ok = not e.running and e.memory.matches() \
            and e.previewCount is None
        self.resumeCard.setVisible(ok)
        if not ok:
            self.setMark(None)
            return
        d = e.memory.data
        self.rows, _s = cuts(e.path)
        self.at = locate(e, d["at"], d["position"])
        when = time.strftime(T("%d/%m à %H:%M", "%m/%d at %H:%M"),
                             time.localtime(d["when"]))
        self.resumeText.setText(T(
            f"Arrêté à {d['done'] * 100:.0f} %, le {when}. Le point de "
            "reprise est marqué dans la vue. Reculez de quelques lignes si "
            "la fraise a cassé.",
            f"Stopped at {d['done'] * 100:.0f} %, {when}. The place is "
            "marked in the view. Go back a few lines if the cutter broke."))
        self.moveMark(0)

    def moveMark(self, step):
        if self.at is None or not self.rows:
            return
        self.at = max(0, min(len(self.rows) - 1, self.at + step))
        b, ln = self.rows[self.at]
        e = self.engine
        self.where.setText(T(
            f"Coupe {self.at + 1} sur {len(self.rows)} : ",
            f"Cut {self.at + 1} of {len(self.rows)}: ")
            + str(e.gcode.blocks[b][ln]))
        own = e.path.owner
        k = int(np.flatnonzero((own[:, 0] == b) & (own[:, 1] == ln))[0])
        self.setMark(tuple(float(v) for v in e.path.seg[k][:3]))

    def setMark(self, at):
        view = getattr(self.window(), "view", None)
        if view is not None:
            view.mark = at
            view.update()

    def forget(self):
        self.engine.memory.forget()
        self.offer()

    def runAgain(self):
        self.window().startAt(*self.rows[self.at])

    # The next pass of a printed circuit
    def showNext(self, complete):
        circuit = self.window().prepare.circuit
        p = circuit.next() if circuit.passes and complete else None
        self.nextCard.setVisible(p is not None)
        if p:
            self.nextCutter.set_(art.cutter(p.cutter, 240, 56, True))
            self.nextText.setText(T(
                f"Suivant : {p.title}, avec « {p.cutter['name']} ». Arrêtez "
                "la broche avant de changer l'outil.",
                f"Next: {p.title}, with “{p.cutter['name']}”. Stop the "
                "spindle before changing the tool."))

    def goNext(self):
        circuit = self.window().prepare.circuit
        p = circuit.next()
        self.nextCard.hide()
        if p:
            circuit.load(p)
            self.window().goto("probe")

    def change(self, kind, step):
        now = CNC.vars["_Ov" + kind]
        self.engine.setOverride(kind, 100 if step == 0 else now + step)
        self.show_()

    def show_(self):
        e = self.engine
        from .prepare import minutes
        if e.running and e.job == "program":
            done = e.progress()
            s = int(e.elapsed())
            part = min(e._acked / max(e.total, 1), 1.0)
            left = int(s / part - s) if part > 0.02 else None
            self.title.setText(T(f"{done:.0%} effectué".replace("%", " %"),
                                 f"{done:.0%} done"))
            self.bar.setMaximum(1000)
            self.bar.setValue(int(done * 1000))
            text = T(f"Depuis {clock(s)}", f"For {clock(s)}")
            if left is not None:
                text += T(f", reste environ {clock(left)}",
                          f", about {clock(left)} left")
            self.time.setText(text)
            cur = e.current()
            if cur:
                b, ln = cur
                self.line.setText(T("Ligne ", "Line ") + f"{e._acked} : "
                                  + str(e.gcode.blocks[b][ln]))
        elif e.check:
            done = e.progress() if e.running else 0.0
            self.title.setText(T("La machine lit le programme",
                                 "The machine reads the program"))
            self.bar.setMaximum(1000)
            self.bar.setValue(int(done * 1000))
            self.time.setText(T("Rien ne bouge.", "Nothing moves."))
            self.line.setText("")
        else:
            box = e.path.cutBounds()
            self.title.setText(T("Prêt à usiner", "Ready to machine") if box
                               else T("Aucun programme", "No program"))
            self.bar.setValue(0)
            self.time.setText(T(f"Durée estimée {minutes(e)}",
                                f"Estimated time {minutes(e)}") if box else "")
            self.line.setText("")
        self.verify.setVisible(not e.running and not e.check)
        self.verify.setEnabled(e.ready() and e.path.cutBounds() is not None
                               and e.previewCount is None)
        for kind, (v, now) in self.value.items():
            v.setText(f"{CNC.vars['Ov' + kind]} %")
        self.value["Feed"][1].setText(f"{CNC.vars['curfeed']:.0f} mm/min")
        self.value["Spindle"][1].setText(
            f"{CNC.vars['curspindle']:.0f} " + T("tr/min", "rpm"))


def clock(s):
    return f"{s // 3600} h {s % 3600 // 60:02d}" if s >= 3600 else \
        f"{s // 60} min {s % 60:02d} s"
