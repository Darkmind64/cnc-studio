# SPDX-License-Identifier: GPL-2.0-only
"""Loads the engine of bCNC (folder bCNC/, unchanged) without Tk.

The engine imports names of tkinter for its own windows. They are replaced
here by empty shells, except the message boxes, shown by Qt: the engine
stays identical to upstream and its fixes can be merged.
"""
import os
import sys
import types

ROOT = getattr(sys, "_MEIPASS", None) or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "bCNC")


class _Var:
    def __init__(self, master=None, value="", name=None):
        self._v = value

    def get(self):
        return self._v

    def set(self, v):
        self._v = v

    def trace(self, *a, **k):
        pass

    trace_add = trace


class _Shell(types.ModuleType):
    """A module giving an empty class for any name"""
    __path__ = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name.endswith("Var"):
            value = _Var
        elif name == "TclError":
            value = type(name, (Exception,), {})
        elif name.isupper():
            value = name.lower()
        else:
            value = type(name, (), {})
        setattr(self, name, value)
        return value


def _messagebox():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox as B
    m = types.ModuleType("tkinter.messagebox")

    def box(icon, buttons, result):
        def show(title=None, message=None, **_kw):
            from . import messages, touch
            from .i18n import T
            title, message = str(title or ""), str(message or "")
            if touch.main and buttons == S.Ok:
                # Later: a window within the tick would stop the ticks
                QTimer.singleShot(0, lambda: messages.tell(
                    None, title, message))
                return "ok"
            if touch.main and buttons == S.Yes | S.No:
                yes = messages.ask(None, title, message, T("Oui", "Yes"),
                                   T("Non", "No"))
                return result(S.Yes if yes else S.No)
            b = B(icon, str(title or ""), str(message or ""), buttons,
                  QApplication.activeWindow())
            return result(B.StandardButton(b.exec()))
        return show
    S = B.StandardButton
    ok = lambda r: "ok"  # noqa: E731
    m.showinfo = box(B.Icon.Information, S.Ok, ok)
    m.showwarning = box(B.Icon.Warning, S.Ok, ok)
    m.showerror = box(B.Icon.Critical, S.Ok, ok)
    m.askyesno = box(B.Icon.Question, S.Yes | S.No, lambda r: r == S.Yes)
    m.askokcancel = box(B.Icon.Question, S.Ok | S.Cancel, lambda r: r == S.Ok)
    m.askquestion = box(B.Icon.Question, S.Yes | S.No,
                        lambda r: "yes" if r == S.Yes else "no")
    m.WARNING, m.CANCEL, m.YES, m.NO = "warning", "cancel", "yes", "no"
    m.YESNOCANCEL = "yesnocancel"
    return m


def configFolder():
    if getattr(sys, "frozen", False):
        here = os.path.dirname(sys.executable)
        if os.path.exists(os.path.join(here, "portable")):
            return os.path.join(here, "settings")
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    return os.environ.get("CNCSTUDIO_CONFIG") or os.path.join(
        base, "CNC Studio")


def _saver(Utils):
    """The settings of the engine written whole or not at all"""
    import io

    def save():
        from . import store
        out = io.StringIO()
        Utils.config.write(out)
        store.write(Utils.iniUser, out.getvalue())
    return save


def load():
    """Imports the engine, returns its Utils"""
    if "Utils" in sys.modules:
        return sys.modules["Utils"]
    for name in ("tkinter", "tkinter.font", "tkinter.ttk",
                 "tkinter.filedialog", "tkinter.simpledialog",
                 "tkExtra", "tkDialogs", "bFileDialog", "Ribbon",
                 "CNCRibbon", "CNCCanvas"):
        sys.modules[name] = _Shell(name)
    canvas = sys.modules["CNCCanvas"]  # the colors of the Tk canvas
    canvas.customColors, canvas.customSizes = {}, {}
    sys.modules["tkinter.messagebox"] = _messagebox()
    sys.modules["tkinter"].messagebox = sys.modules["tkinter.messagebox"]
    for d in ("", "lib", "plugins", "controllers"):
        path = os.path.join(ENGINE, d) if d else ENGINE
        if path not in sys.path:
            sys.path.insert(0 if not d else 1, path)
    import Utils
    # Settings of its own, never the ones of bCNC
    Utils.prgpath = ENGINE
    Utils.localedir = os.path.join(ENGINE, "locales")
    Utils.iniSystem = os.path.join(ENGINE, "bCNC.ini")
    Utils.configDir = configFolder()
    Utils.iniUser = os.path.join(Utils.configDir, "settings.ini")
    Utils.hisFile = os.path.join(Utils.configDir, "history.txt")
    os.makedirs(Utils.configDir, exist_ok=True)
    Utils.delIcons = lambda: None
    from PySide6.QtCore import QLocale
    lang = "fr" if QLocale.system().name().startswith("fr") else "en"
    from . import store
    Utils.config.read(Utils.iniSystem, encoding="utf-8")
    store.readConfig(Utils.config, Utils.iniUser)
    Utils.saveConfiguration = _saver(Utils)
    lang = Utils.getStr("Studio", "language") or lang
    Utils.addSection("Studio")
    Utils.addSection("bCNC")
    Utils.setStr("bCNC", "language", lang)
    Utils.loadConfiguration()
    import importlib
    for name in ("GCode", "Sender", "fileformats.gcode", "fileformats.svg",
                 "excellon", "gerber", "dxf"):
        importlib.import_module(name).open = store.openText
    if Utils.language.startswith("fr"):
        from . import fr
        fr.install()
    return Utils
