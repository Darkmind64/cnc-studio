# SPDX-License-Identifier: GPL-2.0-only
"""Opens with the Windows session, touch interface, machine connected. No
move is ever started."""
import os
import sys

from . import APP

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
FLAG = "--startup"


def possible():
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def command():
    return f'"{os.path.abspath(sys.executable)}" {FLAG}'


def get():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return winreg.QueryValueEx(k, APP)[0] == command()
    except OSError:
        return False


def set_(on):
    if not possible() or on == get():
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0,
                        winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, command())
        else:
            winreg.DeleteValue(k, APP)


class Connector:
    """The last port, tried for a minute: USB comes up slowly"""
    TRIES = 20

    def __init__(self, window):
        from PySide6.QtCore import QTimer
        self.window, self.left = window, self.TRIES
        self.timer = QTimer(window)
        self.timer.timeout.connect(self.look)
        self.timer.start(3000)
        self.look()

    def look(self):
        import Utils
        from .engine import SIMULATED, ports
        e = self.window.engine
        port = Utils.getStr("Connection", "port", "")
        self.left -= 1
        if e.connected() or not port or port == SIMULATED or self.left < 0:
            self.timer.stop()
            return
        if port not in [p for p, _d in ports()]:
            return
        self.timer.stop()
        try:
            e.openPort(port, int(Utils.getStr("Connection", "baud",
                                              "115200")),
                       Utils.getStr("Connection", "controller", "GRBL1"))
        except Exception as error:
            e.serial = None
            self.window.message(str(error))
