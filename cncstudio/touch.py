# SPDX-License-Identifier: GPL-2.0-only
"""Touch interface: number pad, keyboard, file chooser, windows that fill a
small screen, scrolling with the finger. Everything is off in the mouse
interface."""
import fnmatch
import os
import re
import sys

from PySide6.QtCore import (QDir, QEvent, QObject, QStandardPaths,
                            QStorageInfo, Qt, QTimer)
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSpinBox,
                               QApplication, QComboBox, QFileDialog,
                               QFormLayout, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QScrollArea,
                               QScroller, QScrollerProperties,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

from . import theme
from .i18n import N, T
from .widgets import Dialog, button, expand, label, row

main = None  # the main window
window = None  # the same while the touch interface is on


def on():
    return window is not None


# --- windows ---------------------------------------------------------------
def stopButton():
    """A window over the main one must not hide the way to stop"""
    b = button("STOP", name="stop")
    if main:
        b.pressed.connect(main.stop)
    if not main or not main.engine.connected():
        b.hide()
    return b


def wrap(dialog, full=True):
    """Makes a window fill the screen: title and STOP above, buttons of the
    last row always visible, the rest scrolls"""
    if getattr(dialog, "wrapped", False):
        return
    if not on():
        if main and main.engine.connected():
            dialog.wrapped = True
            dialog.layout().insertWidget(0, row(None, stopButton()))
        return
    dialog.wrapped = True
    dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    lay = dialog.layout()
    foot = lay.takeAt(lay.count() - 1).widget()
    body = QWidget()
    body.setLayout(lay)  # moves the widgets with it
    lay.setContentsMargins(16, 10, 16, 10)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(
        Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(body)
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(0, 0, 0, 12)
    outer.setSpacing(8)
    bar = QWidget()
    bar.setObjectName("bar")
    b = QHBoxLayout(bar)
    b.setContentsMargins(16, 8, 10, 8)
    b.addWidget(label(dialog.windowTitle(), h=1, wrap=False), 1)
    b.addWidget(stopButton())
    outer.addWidget(bar)
    outer.addWidget(area, 1)
    foot.layout().setContentsMargins(16, 0, 16, 0)
    outer.addWidget(foot)
    dialog.setMinimumSize(0, 0)
    dialog.setGeometry(window.geometry())
    for w in dialog.findChildren(QWidget):
        adopt(w)


# --- input -----------------------------------------------------------------
def caption(w):
    """The text shown beside a field"""
    child = w
    for _i in range(3):
        parent = child.parentWidget()
        if parent is None:
            break
        lay = parent.layout()
        if isinstance(lay, QFormLayout):
            found = lay.labelForField(child)
            if found:
                return found.text()
        elif lay is not None:
            texts = [lay.itemAt(i).widget() for i in range(lay.count())]
            if child in texts:
                before = [t for t in texts[:texts.index(child)]
                          if isinstance(t, QLabel) and t.text()]
                if before:
                    return before[-1].text()
        child = parent
    if isinstance(w, QLineEdit):
        return w.placeholderText()
    return ""


class Pad(Dialog):
    """Common part: title, text, keys, Cancel and OK"""

    def __init__(self, title, text, width):
        super().__init__(window)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setObjectName("pad")
        self.wrapped = True
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)
        lay.addWidget(row((label(title, h=1), 1), stopButton()))
        self.text = QLineEdit(text)
        self.text.setObjectName("entry")
        self.text.setProperty("pad", True)
        self.text.selectAll()
        self.fresh = True  # the first key replaces the value
        self.text.textChanged.connect(self.changed)
        self.text.cursorPositionChanged.connect(self.moved)
        self.text.returnPressed.connect(self.ok)
        lay.addWidget(self.text)
        self.hint = label("", soft=True)
        lay.addWidget(self.hint)
        self.keys = QGridLayout()
        self.keys.setSpacing(6)
        lay.addLayout(self.keys, 1)
        self.bOk = button("OK", self.ok, primary=True)
        lay.addWidget(row((expand(button(T("Annuler", "Cancel"),
                                         self.reject)), 1),
                          (expand(self.bOk), 1)))
        g = window.geometry()
        self.setFixedWidth(min(width, g.width() - 16))
        self.adjustSize()
        self.move(g.center() - self.rect().center())

    def key(self, text, slot, r, c, span=1):
        b = expand(button(text, slot, name="key"))
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.keys.addWidget(b, r, c, 1, span)
        return b

    def insert(self, text):
        """Does not rely on the selection: a late focus change drops it and
        5 typed over 10 would give 105"""
        if self.fresh:
            self.text.clear()
        self.text.insert(text)

    def back(self):
        if self.fresh:
            self.text.clear()
        self.text.backspace()

    def changed(self, _text):
        self.fresh = False
        self.check()

    def moved(self, _old, _new):
        self.fresh = False  # a tap in the text: it is being corrected

    def check(self):
        pass

    def ok(self):
        if self.bOk.isEnabled():
            self.accept()


class NumberPad(Pad):
    def __init__(self, title, text, low=None, high=None, decimals=3,
                 unit="", empty=False):
        self.low, self.high = low, high
        self.decimals, self.empty = decimals, empty
        super().__init__(title or T("Valeur", "Value"), text, 380)
        point = N("0.0")[1]
        for i, k in enumerate("789456123"):
            self.key(k, lambda k=k: self.insert(k), i // 3, i % 3)
        self.key("0", lambda: self.insert("0"), 3, 0)
        self.key(point, lambda: self.insert(point), 3, 1).setEnabled(
            decimals > 0)
        self.key("±", self.sign, 3, 2).setEnabled(low is None or low < 0)
        self.key("⌫", self.back, 0, 3)
        self.key("C", self.text.clear, 1, 3)
        if low is not None:
            self.hint.setText(N(T(f"De {low:g} à {high:g}{unit}",
                                  f"From {low:g} to {high:g}{unit}")))
        self.check()
        self.adjustSize()
        self.move(window.geometry().center() - self.rect().center())

    def sign(self):
        t = self.text.text()
        self.text.setText(t[1:] if t.startswith("-") else "-" + t)

    def value(self):
        t = self.text.text().strip().replace(",", ".")
        if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", t):
            return None
        return float(t)

    def check(self):
        v = self.value()
        good = v is not None and (self.low is None
                                  or self.low <= v <= self.high)
        self.bOk.setEnabled(good or (self.empty and not self.text.text()))


class Keyboard(Pad):
    LETTERS = {"fr": ("azertyuiop", "qsdfghjklm", "wxcvbn'-éè"),
               "en": ("qwertyuiop", "asdfghjkl-", "zxcvbnm'./")}
    SIGNS = ("1234567890", "$#=?*+-/.,", "()[]{}:;_%")

    def __init__(self, title, text):
        super().__init__(title or T("Texte", "Text"), text, 780)
        self.shift = self.signs = False
        self.letters = []
        for r in range(4):
            for c in range(10):
                b = self.key("", None, r, c)
                b.clicked.connect(lambda _x=False, b=b: self.put(b))
                self.letters.append(b)
        self.key("⇧", self.toShift, 4, 0)
        self.bSigns = self.key("", self.toSigns, 4, 1)
        self.key(T("Espace", "Space"), lambda: self.insert(" "), 4, 2,
                 4)
        self.key("‹", lambda: self.step(-1), 4, 6)
        self.key("›", lambda: self.step(1), 4, 7)
        self.key("⌫", self.back, 4, 8, 2)
        self.hint.hide()
        self.fill()
        self.adjustSize()
        self.move(window.geometry().center() - self.rect().center())

    def fill(self):
        rows = self.SIGNS if self.signs else self.LETTERS[T("fr", "en")]
        rows = ("àçùêôâîû&@",) + rows if self.signs else \
            ("1234567890",) + rows
        for b, ch in zip(self.letters, "".join(rows)):
            b.setText((ch.upper() if self.shift else ch).replace("&", "&&"))
        self.bSigns.setText("abc" if self.signs else "$#+")

    def put(self, b):
        self.insert(b.text().replace("&&", "&"))
        if self.shift:
            self.toShift()

    def step(self, n):
        self.fresh = False
        self.text.setCursorPosition(self.text.cursorPosition() + n)

    def toShift(self):
        self.shift = not self.shift
        self.fill()

    def toSigns(self):
        self.signs = not self.signs
        self.fill()


def edit(w):
    """Opens the pad that suits a field"""
    if not on() or not w.isEnabled() or not w.isVisible():
        return
    if isinstance(w, QAbstractSpinBox):
        decimals = w.decimals() if hasattr(w, "decimals") else 0
        text = f"{w.value():.{decimals}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        d = NumberPad(caption(w), N(text), w.minimum(), w.maximum(),
                      decimals, w.suffix())
        if d.exec():
            v = d.value()
            w.setValue(v if decimals else int(round(v)))
    elif isinstance(w, QPlainTextEdit):
        # one line at a time
        cursor = w.textCursor()
        cursor.select(cursor.SelectionType.LineUnderCursor)
        d = Keyboard(T("Ligne", "Line"), cursor.selectedText())
        if d.exec():
            cursor.insertText(d.text.text())
    elif w.property("numeric"):
        d = NumberPad(caption(w), N(w.text()), empty=True)
        if d.exec():
            w.setText(d.text.text())
    else:
        d = Keyboard(caption(w), w.text())
        if d.exec():
            w.setText(d.text.text())


# --- files -----------------------------------------------------------------
class Files(Dialog):
    """Open a file, choose a folder or name a file to save"""

    def __init__(self, title, start, patterns=("*",), mode="open"):
        super().__init__(window)
        self.setWindowTitle(title)
        self.patterns, self.mode = patterns, mode
        self.chosen = ""
        lay = QVBoxLayout(self)
        self.path = label("", soft=True)
        up = button(T("Dossier parent", "Parent folder"), self.up, icon="up")
        lay.addWidget(row(up, (self.path, 1)))
        self.places = QListWidget()
        self.places.setFixedWidth(210)
        S = QStandardPaths.StandardLocation
        for text, loc in ((T("Bureau", "Desktop"), S.DesktopLocation),
                          ("Documents", S.DocumentsLocation),
                          (T("Téléchargements", "Downloads"),
                           S.DownloadLocation)):
            self.place(text, QStandardPaths.writableLocation(loc))
        for v in QStorageInfo.mountedVolumes():
            root = v.rootPath()
            if v.isValid() and v.isReady() and (
                    os.name == "nt" or root.startswith(("/media", "/run/media",
                                                        "/mnt"))
                    or root == "/"):
                self.place(f"{v.name()} ({root.rstrip('/') or root})".strip(),
                           root)
        self.list = QListWidget()
        for w in (self.places, self.list):
            w.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self.places)
        body.addWidget(self.list, 1)
        lay.addLayout(body, 1)
        self.name = QLineEdit()
        self.bName = row(label(T("Nom", "Name"), wrap=False), (self.name, 1))
        self.bName.setVisible(mode == "save")
        lay.addWidget(self.bName)
        self.bOk = button({"open": T("Ouvrir", "Open"),
                           "folder": T("Choisir ce dossier",
                                       "Choose this folder"),
                           "save": T("Enregistrer", "Save")}[mode], self.ok,
                          primary=True)
        lay.addWidget(row((expand(button(T("Annuler", "Cancel"),
                                         self.reject)), 1),
                          (expand(self.bOk), 1)))
        self.places.itemClicked.connect(
            lambda i: self.show_(i.data(Qt.ItemDataRole.UserRole)))
        self.list.itemClicked.connect(self.tapped)
        self.name.textChanged.connect(lambda _t: self.check())
        self.show_(start if os.path.isdir(start or "") else
                   os.path.dirname(start or ""))

    def place(self, text, path):
        if path and os.path.isdir(path):
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, path)
            self.places.addItem(it)

    def show_(self, folder):
        if not folder or not os.path.isdir(folder):
            folder = QDir.homePath()
        try:
            with os.scandir(folder) as found:
                items = [(not f.is_dir(), f.name.lower(), f.name)
                         for f in found if not f.name.startswith((".", "$"))]
        except OSError as e:
            self.path.setText(str(e))
            return
        self.folder, self.chosen = os.path.abspath(folder), ""
        self.path.setText(self.folder)
        self.list.clear()
        for isFile, low, name in sorted(items):
            if isFile and (self.mode == "folder" or not any(
                    fnmatch.fnmatch(low, p.lower()) for p in self.patterns)):
                continue
            it = QListWidgetItem(name if isFile else name + "  ›")
            it.setIcon(theme.icon("file" if isFile else "open"))
            it.setData(Qt.ItemDataRole.UserRole, (isFile, name))
            self.list.addItem(it)
        if not self.list.count() and self.mode != "folder":
            it = QListWidgetItem(T("Aucun fichier utilisable ici",
                                   "No usable file here"))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
        self.list.scrollToTop()
        self.check()

    def up(self):
        self.show_(os.path.dirname(self.folder))

    def tapped(self, item):
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        isFile, name = data
        if not isFile:
            self.show_(os.path.join(self.folder, name))
            return
        self.chosen = name
        self.name.setText(name)
        self.check()

    def check(self):
        self.bOk.setEnabled(
            self.mode == "folder" or bool(
                self.chosen if self.mode == "open" else
                re.fullmatch(r'[^\\/:*?"<>|]+', self.name.text().strip())))

    def result_(self):
        if self.mode == "folder":
            return self.folder
        return os.path.join(self.folder, self.chosen if self.mode == "open"
                            else self.name.text().strip())

    def ok(self):
        if self.mode == "save":
            if not os.path.splitext(self.name.text())[1]:
                self.name.setText(self.name.text().strip() + ".ngc")
            from .messages import ask
            if os.path.exists(self.result_()) and not ask(
                    self, self.windowTitle(), T(
                        "Ce fichier existe déjà. Le remplacer ?",
                        "This file exists. Replace it?"),
                    T("Remplacer", "Replace")):
                return
        self.accept()


def patterns(filters):
    found = re.findall(r"\*\.?[\w*]*", filters or "")
    return tuple(dict.fromkeys(found)) or ("*",)


def openFile(parent, title, start="", filters=""):
    if not on():
        return QFileDialog.getOpenFileName(parent, title, start, filters)[0]
    d = Files(title or T("Ouvrir", "Open"), start, patterns(filters))
    return d.result_() if d.exec() else ""


def saveFile(parent, title, start="", filters=""):
    if not on():
        return QFileDialog.getSaveFileName(parent, title, start, filters)[0]
    d = Files(title, start, patterns(filters), "save")
    return d.result_() if d.exec() else ""


def openFolder(parent, title, start=""):
    if not on():
        return QFileDialog.getExistingDirectory(parent, title, start)
    d = Files(title, start, mode="folder")
    return d.result_() if d.exec() else ""


# --- fingers ---------------------------------------------------------------
def adopt(w):
    """Lists and pages follow the finger, except the ones marked still"""
    if isinstance(w, QComboBox):
        w.setItemDelegate(QStyledItemDelegate(w))  # tall rows of the style
        if w.isEditable() and w.lineEdit():
            w.lineEdit().setReadOnly(on())
    elif isinstance(w, QAbstractScrollArea) \
            and not isinstance(w, QPlainTextEdit):
        v = w.viewport()
        if not on() or getattr(w, "still", False):
            if QScroller.hasScroller(v):
                QScroller.ungrabGesture(v)
            return
        if isinstance(w, QListWidget):
            w.setVerticalScrollMode(w.ScrollMode.ScrollPerPixel)
        # The mouse gesture also covers the screens seen as a mouse
        QScroller.grabGesture(v, QScroller.ScrollerGestureType
                              .LeftMouseButtonGesture)
        s = QScroller.scroller(v)
        p = s.scrollerProperties()
        M = QScrollerProperties.ScrollMetric
        off = QScrollerProperties.OvershootPolicy.OvershootAlwaysOff
        p.setScrollMetric(M.VerticalOvershootPolicy, off)
        p.setScrollMetric(M.HorizontalOvershootPolicy, off)
        s.setScrollerProperties(p)


class Fingers(QObject):
    """A tap on a field opens its pad"""
    FAR = 12  # px: beyond, it is a move of the page

    def __init__(self):
        super().__init__()
        self.down = None
        self.busy = False

    def field(self, w):
        while isinstance(w, QWidget):
            if isinstance(w, QAbstractSpinBox):
                return w
            if isinstance(w, QPlainTextEdit):
                return None if w.isReadOnly() else w
            if isinstance(w, QLineEdit):
                if w.property("pad"):
                    return None
                up = w.parentWidget()
                if isinstance(up, (QAbstractSpinBox, QComboBox)):
                    return up
                return None if w.isReadOnly() else w
            if w.isWindow() or isinstance(w, QAbstractScrollArea):
                return None
            w = w.parentWidget() if not w.layout() else None
        return None

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.Polish:
            if isinstance(obj, (QComboBox, QAbstractScrollArea)):
                adopt(obj)
        elif t == QEvent.Type.MouseButtonPress:
            up = obj.parentWidget() if isinstance(obj, QWidget) else None
            w = self.field(up if isinstance(up, QPlainTextEdit) else obj)
            self.down = (w, ev.globalPosition()) if w else None
        elif t == QEvent.Type.MouseButtonRelease and self.down:
            (w, at), self.down = self.down, None
            if (ev.globalPosition() - at).manhattanLength() < self.FAR:
                QTimer.singleShot(0, lambda: self.tap(w))
        return False

    def tap(self, w):
        if self.busy or not on():
            return
        self.busy = True
        try:
            if isinstance(w, QComboBox):
                w.showPopup()
            else:
                edit(w)
        except RuntimeError:
            pass  # the field was removed meanwhile
        finally:
            self.busy = False


fingers = None


def set_(main, enable):
    global window, fingers
    app = QApplication.instance()
    window = main if enable else None
    if fingers is None:
        fingers = Fingers()
    app.removeEventFilter(fingers)
    if enable:
        app.installEventFilter(fingers)
    for w in main.findChildren(QWidget):
        if isinstance(w, (QComboBox, QAbstractScrollArea)):
            adopt(w)


def border(w):
    """Windows hides the lists and windows over a full screen OpenGL view
    unless the window has a border (Qt, "Fullscreen OpenGL Based Windows")"""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        u.GetWindowLongPtrW.argtypes = wintypes.HWND, ctypes.c_int
        u.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int,
                                        ctypes.c_ssize_t)
        h = int(w.winId())
        u.SetWindowLongPtrW(h, -16, u.GetWindowLongPtrW(h, -16) | 0x800000)
