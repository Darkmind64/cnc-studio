# SPDX-License-Identifier: GPL-2.0-only
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (QBoxLayout, QDialog, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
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


PRESS = "jog", "go", "pause", "stop"


class Press(QPushButton):
    """A button that follows its own finger: STOP works while another finger
    holds a jog button"""

    def __init__(self, text):
        super().__init__(text)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)

    def event(self, e):
        t, E = e.type(), QEvent.Type
        if t not in (E.TouchBegin, E.TouchUpdate, E.TouchEnd, E.TouchCancel):
            return super().event(e)
        inside = e.points() and self.rect().contains(
            e.points()[0].position().toPoint())
        if t == E.TouchBegin:
            if self.isEnabled():
                self.setDown(True)
                self.pressed.emit()
        elif self.isDown() and (t != E.TouchUpdate or not inside):
            self.setDown(False)
            self.released.emit()
            if t == E.TouchEnd and inside:
                if self.isCheckable():
                    self.setChecked(True)
                self.clicked[bool].emit(self.isChecked())
        e.accept()
        return True


class Dialog(QDialog):
    """Fills the screen in the touch interface"""

    def exec(self):
        from . import touch
        touch.wrap(self)
        return super().exec()


class Row(QPushButton):
    """A wide button made of a picture and texts, as high as they need"""

    def __init__(self, slot, *items):
        super().__init__()
        self.setAutoDefault(False)
        self.setObjectName("row")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 7, 10, 7)
        lay.setSpacing(11)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        lay.addWidget(items[0])
        lay.addLayout(texts, 1)
        texts.addStretch(1)
        for w in items[1:]:
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            texts.addWidget(w)
        texts.addStretch(1)
        self.clicked.connect(lambda *_a: slot())

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        high = self.layout().heightForWidth(self.width())
        if high != self.height():
            self.setFixedHeight(high)


def button(text, slot=None, name="", icon="", primary=False, flat=False,
           checkable=False, tip=""):
    b = (Press if name in PRESS else QPushButton)(text)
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

    def fill(self, on):
        """The first item takes the height left"""
        self.lay.setStretch(0, 1 if on else 0)
        self.lay.setStretch(self.lay.count() - 1, 0 if on else 1)


class Duo(QWidget):
    """Two groups, one above the other or side by side on a wide page"""

    def __init__(self, left, right, fill=False, spacing=10):
        super().__init__()
        self.filled = fill
        self.lay = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(spacing)
        self.sides = []
        for items in (left, right):
            w = QWidget()
            col = QVBoxLayout(w)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(spacing)
            for i in items:
                col.addWidget(*i) if isinstance(i, tuple) \
                    else col.addWidget(i)
            self.lay.addWidget(w)
            self.sides.append(w)

    def setWide(self, wide, stretch=(1, 1)):
        D = QBoxLayout.Direction
        self.lay.setDirection(D.LeftToRight if wide else D.TopToBottom)
        self.lay.setSpacing(18 if wide else 10)
        for w, s in zip(self.sides, stretch):
            self.lay.setStretchFactor(w, s if wide or self.filled else 0)
            self.lay.setAlignment(w, Qt.AlignmentFlag.AlignTop if wide
                                  and not self.filled
                                  else Qt.AlignmentFlag(0))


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
