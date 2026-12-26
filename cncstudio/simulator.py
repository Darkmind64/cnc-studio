# SPDX-License-Identifier: GPL-2.0-only
"""A simulated GRBL, to try CNC Studio with no machine and for its tests.

tests/fake/fake-grbl.py of bCNC, run in a thread behind a local TCP port,
with in addition: the settings of $$, homing, the pin of the probe, and a
probe that touches a tilted plate. Moves are 10 times faster than real.
"""
import os
import re
import socket
import sys
import threading

from .bootstrap import ROOT

FAKE = os.path.join(ROOT, "tests", "fake", "fake-grbl.py")
SETTINGS = {13: 0, 20: 0, 22: 1, 23: 3, 30: 10000, 32: 0, 110: 2000, 111: 2000,
            112: 500, 130: 300, 131: 200, 132: 60}
EXTRA = r'''
g92 = [0.0, 0.0, 0.0]


def offset():
    return [a + b for a, b in zip(offsets[modes["wcs"]], g92)]


def surface(x, y):
    """Machine Z of the plate"""
    ox, oy, _oz = offset()
    return -20.0 + 0.004 * (x - ox) - 0.006 * (y - oy)


def finish():
    global current
    if current is not None:
        if current[0] is not None:
            pos[:] = current[0]
        current = None
    elif planner:
        move, _t = planner.popleft()
        if move is not None:
            pos[:] = move


def execute_line(line):
    if line == "$$":
        for k, v in SIM.settings.items():
            say(f"${k}={v:g}")
        return "ok"
    if line == "G92.1" or "G92" in line:
        base, at = offsets[modes["wcs"]], end_of_planner()
        words = dict((a, float(v)) for a, v in WORDPAT.findall(
            line.replace("G92.1", "").replace("G92", "")))
        for i, a in enumerate("XYZ"):
            if line == "G92.1":
                g92[i] = 0.0
            elif a in words:
                g92[i] = at[i] - base[i] - words[a]
        return "ok"
    if line.startswith("$") and line[1:].split("=")[0].isdigit():
        key, value = line[1:].split("=")
        SIM.settings[int(key)] = float(value)
        return "ok"
    if line == "$I":
        say("[VER:1.1h.20190830:]" if SIM.light is None else
            "[VER:V44.2.20250822:]")
        say("[OPT:V" + ("Z" if SIM.positive else "") + ",15,128]")
        return "ok"
    if line.startswith("$H"):
        r = _execute_line(line)
        pos[:] = ([0.0, 0.0, 0.0] if SIM.positive else
                  [1 - SIM.settings[130], 1 - SIM.settings[131], -1.0])
        return r
    if "G38" in line and not alarm:
        while planner or current:  # after the moves before
            finish()
        if "G91" in line:
            modes["distance"] = 91
        words = dict((a, float(v)) for a, v in WORDPAT.findall(
            line.replace("G38.2", "")))
        end = target(words, modes["distance"] == 91)
        z = surface(pos[0], pos[1])
        if end[2] > z:
            return _execute_line(line)  # no contact: alarm
        pos[2] = z
        say(f"[PRB:{fmt(pos)}:1]")
        return "ok"
    if state == "Check" and SIM.settings[20] and "G10" not in line:
        words = dict((a, float(v)) for a, v in WORDPAT.findall(line))
        if beyond_travel(target(words, modes["distance"] == 91)):
            soft_limit()
            return None
    return _execute_line(line)


def shown():
    return "Door:0" if SIM.light is not None and SIM.door \
        and state.startswith("Hold") else state


def realtime(c):
    global state
    ov = SIM.ov
    if c == b"?" and SIM.pins == "RHS" and not SIM.struck:
        SIM.struck = True
        c = b"\x18"
    elif c == b"?" and SIM.pins != "RHS":
        SIM.struck = False
    if c == b"\x9e":
        if state.startswith("Hold") and modes["spindle"] != 5:
            SIM.halted = not SIM.halted
            SIM.turned.append(not SIM.halted)
        return True
    if c == b"~" and state.startswith("Hold"):
        SIM.hasty |= SIM.halted  # GRBL starts the spindle and moves at once
        SIM.halted = False
        SIM.started = tuple(ov)
    if SIM.light is not None and c == b"?":  # the cover of the Cubiko
        if SIM.door:
            SIM.open = True
            if state == "Run" and modes["spindle"] != 5:
                state = "Hold:0"
        elif SIM.open:
            SIM.open = False
            if state.startswith("Hold"):  # it starts again by itself
                SIM.halted = False
                SIM.alone.append(tuple(ov))
                state = "Run" if planner or current else "Idle"
        return _realtime(c)
    if c in b"\x90\x91\x92\x93\x94":
        ov[0] = max(10, min(200, 100 if c == b"\x90" else ov[0] + {
            0x91: 10, 0x92: -10, 0x93: 1, 0x94: -1}[c[0]]))
    elif c in b"\x95\x96\x97":
        ov[1] = {0x95: 100, 0x96: 50, 0x97: 25}[c[0]]
    elif c in b"\xa2\xa3" and SIM.light is not None:
        SIM.light.append(c == b"\xa3")
    elif c == b"~" and state == "Door:0":
        SIM.started = tuple(ov)
        state = "Run" if planner or current else "Idle"
    else:
        if c == b"\x18":
            ov[:] = [100, 100, 100]
            SIM.halted = False
        elif c == b"?" and SIM.door and state in ("Run", "Hold:0", "Idle"):
            state = "Door:1"
        elif c == b"?" and not SIM.door and state == "Door:1":
            state = "Door:0"
        return _realtime(c)
    return True


def _execute_line(line):'''


class _Link:
    """What the script uses of os, select and sys, on a socket"""
    path = os.path

    def __init__(self, conn):
        self.conn = conn
        self.stdout = self
        self.data, self.closed = bytearray(), False
        self.more = threading.Event()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while not self.closed:
            try:
                d = self.conn.recv(4096)
            except OSError:
                d = b""
            self.data.extend(d)
            self.closed = self.closed or not d
            self.more.set()

    def select(self, _r, _w, _x, timeout=0):
        if not self.data and not self.closed:
            self.more.wait(timeout)
        self.more.clear()
        return ([0] if self.data or self.closed else []), [], []

    def read(self, _fd, n):
        d = bytes(self.data[:n])
        del self.data[:n]
        return d

    def write(self, text):
        try:
            self.conn.sendall(text.encode())
        except OSError:
            self.closed = True

    def flush(self):
        pass


class Simulator:
    def __init__(self, port=0):
        self.settings = dict(SETTINGS)
        self.positive = False  # zero of X and Y at the switches
        self.ov = [100, 100, 100]
        self.door = False   # the cover is open
        self.light = None   # changes of the light, for a machine with one
        self.contact = False  # the plate touches the tool
        self.pins = ""      # other inputs active, as in Pn:
        self.struck = self.open = False
        self.halted = False  # spindle stopped by 0x9E
        self.hasty = False   # moved before the spindle turned
        self.turned = []     # what 0x9E did
        self.alone = []      # overrides when the cover started it again
        with open(FAKE, encoding="utf-8") as f:
            src = f.read()
        head = "\ndef execute_line(line):"
        status = "|WCO:{fmt(wco)}>"
        if src.count(head) != 1 or status not in src:
            raise RuntimeError("fake-grbl.py changed")
        src = src.replace("\ndef realtime(c):", "\ndef _realtime(c):")
        src = src.replace(head, EXTRA).replace(
            status, "|WCO:{fmt(wco)}"
            "|Ov:{','.join(map(str, SIM.ov))}"
            "{'|Pn:' if SIM.contact or SIM.pins else ''}"
            "{'P' if SIM.contact else ''}{SIM.pins}>")
        for old, new in (
                ('    wco = offsets[modes["wcs"]]\n', "    wco = offset()\n"),
                ("if machine else offsets[modes[\"wcs\"]]",
                 "if machine else offset()"),
                ("= end_of_planner()[i] - v", "= end_of_planner()[i] - v "
                 "- g92[i]"),
                ('say(f"[{name}:0.000,0.000,0.000]")',
                 'say(f"[{name}:{fmt(g92 if name == \'G92\' else [0] * 3)},'
                 '0.000]")'),
                ("{modes['s']:.0f}\"", "{modes['s'] * (modes['spindle'] != "
                 "5 and not SIM.halted):.0f}\""),
                ('say(f"<{state}|', 'say(f"<{shown()}|'),
                ("        planner.clear()\n        current = None\n"
                 "        critical = False\n",
                 "        planner.clear()\n        g92[:] = [0.0] * 3\n"
                 "        current = None\n        critical = False\n")):
            if src.count(old) != 1:
                raise RuntimeError(f"fake-grbl.py changed: {old}")
            src = src.replace(old, new)
        self.code = compile(re.sub(r"(?m)^import (os|select|sys)\n", "", src),
                            FAKE, "exec")
        self.server = socket.create_server(("127.0.0.1", port))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    @property
    def url(self):
        return f"socket://127.0.0.1:{self.port}"

    def like(self, machine):
        """Same travel, spindle and switches as a machine of the library"""
        self.settings = dict(SETTINGS)
        self.positive = True  # as the Genmitsu machines
        if machine and machine["id"] == "cubiko":
            self.light = []
            self.settings.update({43: 147.3, 44: 108.4, 103: 177.777})
        if machine:
            self.settings.update({
                22: int(machine["homing"] is not False),
                30: machine["rpm"] or 10000, 130: machine["x"],
                131: machine["y"], 132: machine["z"]})

    def _serve(self):
        while True:
            try:
                conn, _a = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._run, args=(conn,),
                             daemon=True).start()

    def _run(self, conn):
        link = _Link(conn)
        try:
            exec(self.code, {"__name__": "__main__", "SIM": self, "os": link,
                             "select": link, "sys": link})
        finally:
            conn.close()

    def close(self):
        self.server.close()


if __name__ == "__main__":
    sim = Simulator(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    print(sim.url, flush=True)
    threading.Event().wait()
