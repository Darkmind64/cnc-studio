# SPDX-License-Identifier: GPL-2.0-only
"""A message readable from the other side of the workshop, with its sound.
It covers the page, never the bar with STOP, and goes away with a tap."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout

import Utils

from . import sounds, theme
from .i18n import T
from .widgets import button, label, row


class Notice(QFrame):
    COLORS = {"done": "good", "wait": "warn", "alarm": "bad"}

    def __init__(self, over, lamp):
        super().__init__(over.parentWidget())
        self.over, self.lamp = over, lamp
        self.setObjectName("notice")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 30, 30, 30)
        lay.setSpacing(18)
        self.title, self.text = label(), label()
        for w in (self.title, self.text):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.ok = button("OK", self.hide)
        lay.addStretch(1)
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addWidget(row(None, self.ok, None))
        lay.addStretch(1)
        over.installEventFilter(self)
        self.hide()

    def tell(self, kind, title, text=""):
        sounds.play(kind)
        self.lamp.blink(kind)
        if not Utils.getBool("Studio", "notice", True):
            return
        c = theme.colors
        self.kind = kind
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        size = max(30, min(64, self.over.width() // 16))
        self.setStyleSheet(
            f"QFrame#notice {{ background: {c['panel']}; border: 8px solid "
            f"{c[self.COLORS[kind]]}; }}")
        self.title.setStyleSheet(f"font-size: {size}px; font-weight: 800; "
                                 f"color: {c[self.COLORS[kind]]}")
        self.text.setStyleSheet(f"font-size: {size * 2 // 5}px; "
                                f"color: {c['text']}")
        self.setGeometry(self.over.geometry())
        self.show()
        self.raise_()

    def mousePressEvent(self, _ev):
        self.hide()

    def eventFilter(self, _obj, ev):
        if ev.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self.setGeometry(self.over.geometry())
        return False


class Watcher:
    """Turns what happens to the machine into notices"""

    def __init__(self, engine, notice):
        self.engine, self.notice = engine, notice
        self.before, self.waited = "", False
        self.pressed = False
        engine.sig.state.connect(self.look)
        engine.sig.running.connect(self.running)
        engine.sig.finished.connect(self.finished)
        engine.sig.lost.connect(self.lost)

    def look(self):
        e = self.engine
        now = e.hwState() if e.connected() else ""
        alarm = now in ("Alarm", "ALARM")
        pressed = e.estop()
        if pressed and not self.pressed:
            self.notice.tell("alarm", T("Arrêt d'urgence", "Emergency stop"),
                             T("La machine est arrêtée. Réglez le problème "
                               "avant de déverrouiller le bouton.",
                               "The machine is stopped. Solve the problem "
                               "before releasing the button."))
        # not the alarm a machine starts with
        elif not pressed and alarm and self.before in ("Run", "Jog", "Home", "Hold", "Door"):
            self.notice.tell("alarm", T("Alarme", "Alarm"), T(
                "La machine s'est arrêtée. Regardez ce qui l'a bloquée avant "
                "de la déverrouiller.", "The machine has stopped. See what "
                "blocked it before unlocking it."))
        self.before, self.pressed = now, pressed
        waits = e.waits()
        if waits and not self.waited and now == "Door":
            self.notice.tell("wait", T("Capot ouvert", "Cover open"), T(
                "La machine s'est arrêtée. Refermez le capot, puis appuyez "
                "sur Reprendre.", "The machine has stopped. Close the cover, "
                "then press Resume."))
        elif waits and not self.waited:
            self.notice.tell("wait", T("Changez l'outil", "Change the tool")
                             if e._toolChange else
                             T("Le programme attend", "The program waits"),
                             T("Puis appuyez sur Reprendre.",
                               "Then press Resume."))
        elif self.waited and not waits and self.notice.isVisible():
            self.notice.hide()
        self.waited = waits

    def lost(self, moving):
        there = self.engine.connected()  # it is silent, not unplugged
        if moving:
            self.notice.tell("alarm", T("Liaison perdue", "Link lost"), T(
                "La machine peut encore bouger : utilisez son arrêt "
                "d'urgence ou coupez son alimentation. STOP ne l'atteint "
                "plus.", "The machine may still move: use its emergency stop "
                "or switch it off. STOP no longer reaches it."))
        else:
            self.notice.tell("wait", T("Liaison perdue", "Link lost"), T(
                "La machine ne répond plus.", "The machine does not answer.")
                if there else T("Vérifiez le câble USB et l'alimentation, "
                                "puis reconnectez la machine.",
                                "Check the USB cable and the power, then "
                                "connect the machine again."))
        self.before, self.waited = "", False

    def running(self, on):
        if on:
            self.notice.hide()

    def finished(self, complete):
        from .machine import clock
        e = self.engine
        if complete:
            self.notice.tell("done", T("Terminé", "Done"),
                             T("En ", "In ") + clock(int(e.duration)))
        elif not e.aborted and e.connected() and e.hwState() == "Idle":
            self.notice.tell("alarm", T("Programme arrêté", "Stopped"), T(
                "Une ligne a été refusée par la machine.",
                "The machine refused a line."))
