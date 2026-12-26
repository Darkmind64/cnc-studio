# SPDX-License-Identifier: GPL-2.0-only
"""Messages and questions. Unlike the ones of Qt they hold a STOP button:
a window over the main one hides the way to stop the machine."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout

from . import touch
from .i18n import T
from .widgets import Dialog, button, label, row


class Box(Dialog):
    def __init__(self, parent, title, text, buttons):
        super().__init__(parent or touch.main)
        self.wrapped = True  # small, even on a touch screen
        self.answer = None
        self.setWindowTitle(title)
        self.setObjectName("pad" if touch.on() else "")
        if touch.on():
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(14)
        lay.addWidget(row((label(title, h=1), 1), touch.stopButton()))
        body = label(text)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setMinimumWidth(440)
        lay.addWidget(body)
        self.buttons = [button(name, lambda k=key: self.choose(k),
                               primary=primary)
                        for key, name, primary in buttons]
        lay.addWidget(row(None, *self.buttons))
        self.buttons[0].setDefault(True)
        self.buttons[0].setFocus()

    def choose(self, key):
        self.answer = key
        self.accept()


def tell(parent, title, text):
    Box(parent, title, text, [("ok", "OK", True)]).exec()


def ask(parent, title, text, yes, no=None):
    """True for yes. Enter and Escape answer no"""
    b = Box(parent, title, text, [
        ("no", no or T("Annuler", "Cancel"), False), ("yes", yes, True)])
    b.exec()
    return b.answer == "yes"


def choose(parent, title, text, buttons):
    b = Box(parent, title, text, buttons)
    b.exec()
    return b.answer
