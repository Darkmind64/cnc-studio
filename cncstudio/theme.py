# SPDX-License-Identifier: GPL-2.0-only
"""Colours, style sheet and icons, for the dark and the light theme."""
import os

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

DARK = dict(bg="#12161c", panel="#1a2028", raised="#242c36", hover="#2e3844",
            line="#333d4a", text="#eef2f6", soft="#a3afbd", accent="#4cc2ff",
            onaccent="#04202f", go="#1f8a4c", stop="#d5202f", warn="#ffb454",
            bad="#ff6b74", good="#35c27a", grid="#27303b", cut="#4cc2ff",
            done="#35c27a", rapid="#5a6778", tool="#ffb454", select="#ffffff",
            extra="#e07bff", copper="#c8793f")
LIGHT = dict(bg="#eef1f4", panel="#ffffff", raised="#e7ebf0", hover="#d9e0e7",
             line="#c5ced8", text="#17202a", soft="#52606e", accent="#0069a8",
             onaccent="#ffffff", go="#1c7a44", stop="#c81e2c", warn="#9a5200",
             bad="#c01f2b", good="#1b7f4a", grid="#d3dae1", cut="#0069a8",
             done="#1b7f4a", rapid="#a5b0bc", tool="#d97706",
             select="#111111", extra="#9a2fc0", copper="#c98a58")
colors = dict(DARK)

ICONS = {
    "check": "M4 12l6 6L20 6",
    "download": "M12 3v12M7 10l5 5 5-5M4 20h16",
    "file": "M6 3h8l4 4v14H6zM14 3v4h4",
    "chevron": "M4 8l8 8 8-8",
    "open": "M3 6h6l2 2h10v11H3zM3 10h18",
    "save": "M4 4h13l3 3v13H4zM8 4v5h8V4M8 20v-6h8v6",
    "undo": "M9 5L4 10l5 5M4 10h10a6 6 0 0 1 0 12h-3",
    "redo": "M15 5l5 5-5 5M20 10H10a6 6 0 0 0 0 12h3",
    "gear": "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 2v4M12 18v4M2 12h4M18 12h4"
            "M5 5l3 3M16 16l3 3M19 5l-3 3M8 16l-3 3",
    "theme": "M12 3a9 9 0 1 0 9 9 7 7 0 0 1-9-9z",
    "console": "M3 4h18v16H3zM7 9l3 3-3 3M12 15h5",
    "play": "M7 4l13 8-13 8z",
    "pause": "M8 4v16M16 4v16",
    "plug": "M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4",
    "home": "M3 11l9-8 9 8M6 9v11h12V9",
    "unlock": "M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0",
    "fit": "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
    "import": "M12 3v12M7 10l5 5 5-5M4 20h16",
    "up": "M12 20V5M6 11l6-6 6 6", "down": "M12 4v15M6 13l6 6 6-6",
    "touch": "M9 12V5a2 2 0 0 1 4 0v6l5 1a2 2 0 0 1 2 2c0 5-2 8-6 8h-2"
             "c-3 0-4-2-7-7a2 2 0 0 1 3-2l1 1z",
    "mouse": "M12 2a6 6 0 0 1 6 6v8a6 6 0 0 1-12 0V8a6 6 0 0 1 6-6zM12 6v4",
    "lamp": "M9 18h6M10 21h4M12 3a6 6 0 0 0-3 11v1h6v-1a6 6 0 0 0-3-11z",
    "menu": "M4 6h16M4 12h16M4 18h16",
    "window": "M4 5h16v14H4zM4 9h16",
    "minus": "M5 18h14", "close": "M5 5l14 14M19 5L5 19",
    "left": "M20 12H5M11 6l-6 6 6 6", "right": "M4 12h15M13 6l6 6-6 6",
}


def icon(name, color=None, size=20):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{ICONS[name]}" fill="none" stroke="'
           f'{color or colors["text"]}" stroke-width="2" '
           f'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pix = QPixmap(QSize(size * 3, size * 3))
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pix.setDevicePixelRatio(3)
    return QIcon(pix)


def picture(name, color, size):
    """A style sheet wants a file"""
    import Utils
    path = os.path.join(Utils.configDir, f"{name}.png")
    icon(name, colors[color], size).pixmap(3 * size, 3 * size).save(path)
    return path.replace("\\", "/")


TOUCH = """
* { font-size: 15px; }
QLabel[h="1"] { font-size: 18px; } QLabel[h="2"] { font-size: 16px; }
QPushButton { min-height: 34px; padding: 6px 14px; }
QPushButton[flat="true"] { min-width: 34px; min-height: 34px;
  padding: 6px 9px; }
QPushButton#go, QPushButton#pause, QPushButton#stop { font-size: 18px;
  min-height: 48px; padding: 6px 14px; }
QPushButton#stop { padding: 6px 26px; }
QPushButton#jog { font-size: 20px; min-height: 40px; min-width: 40px; }
QPushButton#mode { font-size: 16px; min-height: 40px; padding: 5px 8px; }
QPushButton#key { font-size: 22px; min-height: 44px; min-width: 44px;
  padding: 2px; }
QPushButton#tile { font-size: 16px; min-height: 64px; text-align: left;
  padding: 6px 14px; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { min-height: 32px; }
QLineEdit#entry { font-size: 24px; min-height: 42px; }
QDoubleSpinBox { min-width: 104px; }
QComboBox::drop-down { width: 36px; }
QComboBox QAbstractItemView::item { min-height: 44px; }
QListWidget::item { padding: 11px 8px; }
QTabBar::tab { font-size: 16px; padding: 12px 11px; }
QCheckBox { spacing: 10px; min-height: 40px; }
QCheckBox::indicator, QListWidget::indicator { width: 26px; height: 26px; }
QScrollBar:vertical { width: 14px; }
QDialog#pad { border: 2px solid %(accent)s; }
"""


def apply(app, window, dark, touch=False):
    """The style sheet goes on the window: on the application, Qt takes ten
    times longer to change it"""
    colors.clear()
    colors.update(DARK if dark else LIGHT)
    c = colors
    # Each of these goes through every widget again: only when it changes
    if app.property("cncstudio") is None:
        app.setStyle("Fusion")
    pal = QPalette()
    R = QPalette.ColorRole
    for role, key in ((R.Window, "bg"), (R.Base, "bg"),
                      (R.AlternateBase, "panel"), (R.Button, "raised"),
                      (R.WindowText, "text"), (R.Text, "text"),
                      (R.ButtonText, "text"), (R.Highlight, "accent"),
                      (R.HighlightedText, "onaccent"),
                      (R.PlaceholderText, "soft"), (R.ToolTipBase, "panel"),
                      (R.ToolTipText, "text")):
        pal.setColor(role, QColor(c[key]))
    if app.property("cncstudio") != dark:
        app.setPalette(pal)
    app.setProperty("cncstudio", bool(dark))
    window.setStyleSheet("""
* { font-size: 13px; }
QWidget#panel, QWidget#bar, QScrollArea#panel { background: %(panel)s; }
QScrollArea { border: 0; }
QToolTip { background: %(panel)s; color: %(text)s; border: 1px solid %(line)s;
  padding: 4px; }
QLabel[soft="true"] { color: %(soft)s; }
QLabel[h="1"] { font-size: 17px; font-weight: 700; }
QLabel[h="2"] { font-size: 14px; font-weight: 700; }
QPushButton { background: %(raised)s; border: 1px solid %(line)s;
  border-radius: 7px; padding: 6px 12px; min-height: 22px; }
QPushButton:hover { background: %(hover)s; }
QPushButton:focus { border-color: %(accent)s; }
QPushButton:disabled { color: %(soft)s; background: %(panel)s; }
QPushButton:checked, QPushButton[primary="true"] { background: %(accent)s;
  color: %(onaccent)s; border-color: %(accent)s; font-weight: 700; }
QPushButton[primary="true"]:disabled { background: %(raised)s;
  color: %(soft)s; border-color: %(line)s; }
QPushButton[flat="true"] { background: transparent; border-color: transparent;
  padding: 6px 8px; }
QPushButton[flat="true"]:hover { background: %(hover)s; }
QPushButton[flat="true"]:checked { background: %(accent)s; }
QPushButton#go, QPushButton#pause, QPushButton#stop { font-size: 15px;
  font-weight: 700; min-height: 32px; padding: 6px 20px; }
QPushButton#go { background: %(go)s; border-color: %(go)s; color: white; }
QPushButton#go:disabled { background: %(raised)s; color: %(soft)s;
  border-color: %(line)s; }
QPushButton#stop { background: %(stop)s; border-color: %(stop)s;
  color: white; padding: 6px 30px; }
QPushButton#stop:disabled { background: %(raised)s; color: %(soft)s;
  border-color: %(line)s; }
QPushButton#jog { min-width: 44px; min-height: 36px; padding: 4px; }
QToolButton#recent { background: %(raised)s; border: 1px solid %(line)s;
  border-radius: 9px; padding: 8px; }
QToolButton#recent:hover, QToolButton#recent:pressed {
  border-color: %(accent)s; background: %(hover)s; }
QPushButton#row { text-align: left; padding: 8px 10px; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit,
QTextBrowser {
  background: %(bg)s; border: 1px solid %(line)s; border-radius: 6px;
  padding: 5px 7px; min-height: 20px; selection-background-color: %(accent)s;
  selection-color: %(onaccent)s; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QPlainTextEdit:focus { border-color: %(accent)s; }
QComboBox::drop-down { border: 0; width: 24px; }
QComboBox::down-arrow { image: url("%(arrow)s"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: %(panel)s; border: 1px solid
  %(line)s; }
QListWidget, QTreeWidget { background: %(bg)s; border: 1px solid %(line)s;
  border-radius: 7px; outline: 0; }
QCheckBox::indicator, QListWidget::indicator { width: 16px; height: 16px;
  border: 1px solid %(soft)s; border-radius: 4px; background: %(bg)s; }
QCheckBox::indicator:checked, QListWidget::indicator:checked {
  background: %(accent)s; image: url("%(check)s"); }
QListWidget::item { padding: 6px; border-radius: 5px; }
QListWidget::item:selected { background: %(accent)s; color: %(onaccent)s; }
QTabWidget::pane { border: 0; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab { padding: 9px 10px; color: %(soft)s; border-bottom: 2px solid
  %(line)s; }
QTabBar::tab:selected { color: %(text)s; font-weight: 700;
  border-bottom-color: %(accent)s; }
QProgressBar { background: %(raised)s; border: 0; border-radius: 5px;
  max-height: 10px; min-height: 10px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 5px; }
QFrame#card { background: %(raised)s; border: 1px solid %(line)s;
  border-radius: 9px; }
QFrame#rule { background: %(line)s; max-height: 1px; min-height: 1px; }
QSplitter::handle { background: %(line)s; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: %(line)s; border-radius: 5px;
  min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
""" % dict(
        c, arrow=picture("chevron", "soft", 12),
        check=picture("check", "onaccent", 14)) + (TOUCH % c if touch else ""))
