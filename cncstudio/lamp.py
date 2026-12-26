# SPDX-License-Identifier: GPL-2.0-only
"""The light of the machines whose firmware has two real-time commands for
it: 0xA2 off, 0xA3 on. Read in the firmware of the Genmitsu Cubiko (V44.2,
December 2026), not in its manual. Never sent to another firmware: grblHAL
takes 0xA3 for the end of a tool change."""
from PySide6.QtCore import QObject, QTimer, Signal

import Utils

OFF, ON = b"\xa2", b"\xa3"
# changes of the light, milliseconds between two
BLINK = {"done": (6, 600), "wait": (4, 400), "alarm": (16, 220)}


def signals():
    """Turned on by itself, and blinks"""
    return Utils.getBool("Studio", "lamp", True)


class Lamp(QObject):
    changed = Signal()

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.on = False     # asked by the user, or at the connection
        self.known = False  # this machine has a light
        self.left = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        engine.sig.state.connect(self.look)

    def available(self):
        return self.engine.cubiko()

    def look(self):
        known = self.available()
        if known != self.known:
            self.known = known
            self.timer.stop()
            self.on = False
            if known and signals():
                self.set_(True)
            self.changed.emit()

    def set_(self, on):
        self.timer.stop()
        self.on = on
        self.send(on)
        self.changed.emit()

    def toggle(self):
        self.set_(not self.on)

    def send(self, on):
        if self.known:
            try:
                self.engine.serial_write(ON if on else OFF)
            except OSError:
                pass  # unplugged: the sender tells it

    def blink(self, kind):
        if self.known and signals():
            self.left, pause = BLINK[kind]
            self.lit = self.on
            self.timer.start(pause)
            self.step()

    def step(self):
        if self.left <= 0:
            self.timer.stop()
            self.send(self.on)
            return
        self.left -= 1
        self.lit = not self.lit
        self.send(self.lit)
