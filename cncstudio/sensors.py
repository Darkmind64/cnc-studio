# SPDX-License-Identifier: GPL-2.0-only
"""The inputs of the machine, live: what a switch, the clip or the emergency
stop gives, to find which one fails. Nothing is sent to the machine."""
from PySide6.QtWidgets import QGridLayout, QVBoxLayout

from CNC import CNC

from . import library, theme, touch
from .i18n import T
from .widgets import Dialog, button, label, row


def inputs(engine):
    """(key, name, how to try it) of this machine"""
    how = T("Appuyez dessus avec le doigt.", "Press it with a finger.")
    out = [(a.upper(), T(f"Fin de course {a.upper()}",
                         f"Limit switch {a.upper()}"), how) for a in "xyz"]
    out.append(("P", T("Pince du palpeur", "Probe clip"), T(
        "Touchez la plaque avec la pince.", "Touch the plate with the clip.")))
    if engine.cubiko():
        out.append(("RHS", T("Arrêt d'urgence", "Emergency stop"), T(
            "Enfoncez-le, puis déverrouillez-le. L'origine sera à refaire.",
            "Press it, then release it. Homing will be needed again.")))
    else:
        out += [("R", T("Bouton Reset", "Reset button"), ""),
                ("H", T("Bouton Pause", "Hold button"), ""),
                ("S", T("Bouton Départ", "Start button"), "")]
        out.append(("D", T("Capot", "Cover"), ""))
    return out


def active(key, pins, state=""):
    return set(key) <= set(pins) or key == "D" and state.startswith("Door")


class Sensors(Dialog):
    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle(T("Test des capteurs", "Test of the sensors"))
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)
        lay.addWidget(row((label(self.windowTitle(), h=1), 1),
                          touch.stopButton()))
        self.told = label("", soft=True)
        lay.addWidget(self.told)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.rows, self.seen = {}, set()
        for k, (key, name, how) in enumerate(inputs(engine)):
            dot, said = label("●", wrap=False), label("", wrap=False)
            grid.addWidget(dot, 2 * k, 0)
            grid.addWidget(label(name, h=2, wrap=False), 2 * k, 1)
            grid.addWidget(said, 2 * k, 2)
            if how:
                grid.addWidget(label(how, soft=True), 2 * k + 1, 1, 1, 2)
            self.rows[key] = dot, said
        lay.addLayout(grid)
        lay.addWidget(row(None, button(T("Fermer", "Close"), self.accept,
                                       primary=True)))
        engine.sig.state.connect(self.show_)
        self.show_()

    def show_(self):
        e = self.engine
        ok = e.connected()
        pins = str(CNC.vars.get("pins") or "") if ok else ""
        c = theme.colors
        for key, (dot, said) in self.rows.items():
            on = ok and active(key, pins, CNC.vars["state"])
            if on:
                self.seen.add(key)
            dot.setStyleSheet("font-size: 18px; color: " + (
                c["warn"] if on else c["good"] if key in self.seen
                else c["soft"]))
            said.setText(T("Actif", "On") if on else
                         T("Fonctionne", "Works") if key in self.seen else
                         T("Au repos", "Off") if ok else "–")
        text = T("Machine à l'arrêt, broche arrêtée. Gardez l'appui une "
                 "seconde. Un capteur qui reste « Actif » sans être touché "
                 "est bloqué ou mal branché.",
                 "Machine still, spindle stopped. Press for one second. A "
                 "sensor that stays “On” untouched is stuck or badly wired.")
        if not ok:
            text = T("Connectez d'abord la machine.",
                     "Connect the machine first.")
        elif library.grbl("21"):
            text += T(" Un fin de course met cette machine en alarme : c'est "
                      "normal, déverrouillez-la ensuite.",
                      " A limit switch puts this machine in alarm: this is "
                      "normal, unlock it afterwards.")
        self.told.setText(text)

    def done(self, result):
        self.engine.sig.state.disconnect(self.show_)
        super().done(result)
