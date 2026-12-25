# SPDX-License-Identifier: GPL-2.0-only
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import theme


def label(text="", soft=False, h=0, wrap=True):
    w = QLabel(text)
    w.setWordWrap(wrap)
    if soft:
        w.setProperty("soft", True)
    if h:
        w.setProperty("h", str(h))
    return w


def button(text, slot=None, name="", icon="", primary=False, flat=False,
           checkable=False, tip=""):
    b = QPushButton(text)
    b.setAutoDefault(False)
    if name:
        b.setObjectName(name)
    if icon:
        b.iconName = icon
        b.setIcon(theme.icon(icon))
    if primary:
        b.setProperty("primary", True)
    if flat:
        b.setProperty("flat", True)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    b.setCheckable(checkable)
    if slot:
        b.clicked.connect(lambda *_a: slot())
    return b


def number(value, low, high, decimals=2, step=1.0, suffix=" mm"):
    w = QDoubleSpinBox()
    w.setRange(low, high)
    w.setDecimals(decimals)
    w.setSingleStep(step)
    w.setSuffix(suffix)
    w.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
    w.setValue(value)
    w.setMinimumWidth(96)
    # The wheel over a field while scrolling must not change a value
    w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    w.wheelEvent = lambda e: e.ignore()
    return w


def row(*items, spacing=8):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for i in items:
        if i is None:
            lay.addStretch(1)
        elif isinstance(i, tuple):
            lay.addWidget(i[0], i[1])
        else:
            lay.addWidget(i)
    return w


def rule():
    f = QFrame()
    f.setObjectName("rule")
    return f


def card(*items):
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 10, 12, 12)
    lay.setSpacing(8)
    for i in items:
        lay.addWidget(i)
    return f


class Panel(QScrollArea):
    """A column that scrolls"""

    def __init__(self, margin=16):
        super().__init__()
        self.setObjectName("panel")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("panel")
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(margin, margin, margin, margin)
        self.lay.setSpacing(10)
        self.setWidget(body)

    def add(self, w, stretch=0):
        self.lay.addWidget(w, stretch)
        return w

    def end(self):
        self.lay.addStretch(1)


def expand(w):
    w.setSizePolicy(QSizePolicy.Policy.Expanding,
                    w.sizePolicy().verticalPolicy())
    return w


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
