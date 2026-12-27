# SPDX-License-Identifier: GPL-2.0-only
"""One CNC Studio for each settings folder: a file opened from Windows goes to
the window already there. Two of them would write the same settings and want
the same machine.

The first one listens on this computer only, and leaves its port and a secret
in the settings folder."""
import hmac
import json
import os
import secrets
import socket
import sys
import threading

from PySide6.QtCore import QObject, Signal

import Utils

from . import store

LIMIT = 8192


def path():
    return os.path.join(Utils.configDir, "running.json")


def receive(conn):
    data = b""
    while not data.endswith(b"\n") and len(data) < LIMIT:
        part = conn.recv(1024)
        if not part:
            break
        data += part
    return data


def handOver(file=""):
    """True if a CNC Studio already open took it"""
    try:
        with open(path(), encoding="utf-8") as f:
            there = json.load(f)
        if sys.platform == "win32":  # else its window stays behind
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(int(there["pid"]))
        with socket.create_connection(("127.0.0.1", int(there["port"])),
                                      2) as s:
            s.settimeout(3)
            s.sendall(json.dumps([there["token"], os.path.abspath(file)
                                  if file else ""]).encode() + b"\n")
            return receive(s) == b"ok\n"
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return False


class Instance(QObject):
    asked = Signal(str)  # a file, or nothing: only show the window

    def __init__(self):
        super().__init__()
        self.token = secrets.token_hex(16)
        self.server = socket.create_server(("127.0.0.1", 0))
        store.writeJson(path(), dict(port=self.server.getsockname()[1],
                                     token=self.token, pid=os.getpid()))
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            try:
                conn, _a = self.server.accept()
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(2)
                    token, file = json.loads(receive(conn))
                    if hmac.compare_digest(str(token), self.token) \
                            and isinstance(file, str):
                        conn.sendall(b"ok\n")
                        self.asked.emit(file)
                except (OSError, ValueError, TypeError):
                    pass

    def close(self):
        self.server.close()
        try:
            os.remove(path())
        except OSError:
            pass
