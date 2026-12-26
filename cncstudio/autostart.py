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


def devices():
    """port: what tells its USB device from another"""
    from serial.tools import list_ports
    return {p.device: identity(p) for p in list_ports.comports()}


def identity(p):
    return "" if p.vid is None else \
        f"{p.vid:04X}:{p.pid:04X}:{p.serial_number or ''}"


def wanted():
    """Connect by itself to the last machine"""
    import Utils
    return Utils.getBool("Studio", "autoconnect", True)


def remember(port, baud, controller):
    """A machine that answered: the one to find again"""
    import Utils
    known = devices().get(port, "")
    for k, v in (("lastport", port), ("lastdevice", known),
                 ("lastbaud", str(baud)), ("lastcontroller", controller)):
        Utils.setStr("Studio", k, v)


def last():
    """Port, device, speed and controller of the last machine, or None"""
    import Utils
    from .engine import SIMULATED
    port = Utils.getStr("Studio", "lastport", "")
    if port:
        return (port, *(Utils.getStr("Studio", k, d) for k, d in (
            ("lastdevice", ""), ("lastbaud", "115200"),
            ("lastcontroller", "GRBL1"))))
    port = Utils.getStr("Connection", "port", "")  # before 0.16.1
    if not port or port == SIMULATED:
        return None
    return (port, "", Utils.getStr("Connection", "baud", "115200"),
            Utils.getStr("Connection", "controller", "GRBL1"))


def find(port, device, present):
    """Where the machine is now. Windows may give it another number, or its
    number to something else: that one is left alone. Without a serial
    number (CH340), another device with the same chip looks the same: it is
    not followed to another port"""
    if port in present and (not device or present[port] == device):
        return port
    if not device or device.endswith(":"):
        return None
    same = [p for p, d in present.items() if d == device]
    return same[0] if len(same) == 1 else None


class Connector:
    """Waits for the last machine and connects to it, once. Stops when the
    user connects or disconnects. No move is started"""
    TRIES = 10  # port held by another program

    def __init__(self, window):
        from PySide6.QtCore import QTimer
        self.window, self.left = window, self.TRIES
        self.timer = QTimer(window)
        self.timer.timeout.connect(self.look)
        self.last = last()
        if self.last:
            self.timer.start(3000)
            self.look()
            if self.timer.isActive():
                from .i18n import T
                window.message(T(
                    f"En attente de la machine ({self.last[0]})",
                    f"Waiting for the machine ({self.last[0]})"))

    def stop(self):
        self.timer.stop()

    def look(self):
        e = self.window.engine
        if e.connected():
            self.stop()
            return
        port, device, baud, controller = self.last
        port = find(port, device, devices())
        if port is None:
            return
        try:
            e.openPort(port, int(baud), controller)
            self.stop()
        except Exception as error:
            e.serial = None
            self.left -= 1
            if self.left <= 0:
                self.stop()
            self.window.message(str(error))
