"""tests/fake/fake-grbl.py on a TCP port, with a probe that touches a tilted
plate, the settings of $$, and the probe pin closed by the file named in
$PIN_FILE. Usage: sim.py PORT"""
import os
import socket
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "..", "..", "tests", "fake", "fake-grbl.py")
SETTINGS = {13: 0, 20: 0, 22: 1, 30: 10000, 32: 0, 110: 2000, 111: 2000,
            112: 500, 130: 300, 131: 200, 132: 60}


def child():
    src = open(FAKE, encoding="utf-8").read()
    head = "def execute_line(line):"
    assert src.count(head) == 1
    src = src.replace(head, '''def surface(x, y):
    """Machine Z of the plate"""
    ox, oy, oz = offsets[modes["wcs"]]
    return -20.0 + 0.004 * (x - ox) - 0.006 * (y - oy)


def execute_line(line):
    if line == "$$":
        for k, v in SETTINGS.items():
            say(f"${k}={v}")
        return "ok"
    if line.startswith("$H"):
        r = _execute_line(line)
        pos[:] = [-280.0, -180.0, -1.0]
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
    return _execute_line(line)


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


def _execute_line(line):''')
    src = src.replace("|WCO:{fmt(wco)}>", "|WCO:{fmt(wco)}|Ov:100,100,100"
                      "{'|Pn:P' if os.path.exists(PIN) else ''}>")
    # select() does not read a pipe on Windows: a thread does
    data, more = bytearray(), threading.Event()

    def reader():
        while True:
            d = os.read(0, 256)
            data.extend(d or b"\x00END")
            more.set()
            if not d:
                return
    threading.Thread(target=reader, daemon=True).start()

    class Select:
        @staticmethod
        def select(r, w, x, timeout=0):
            if not data:
                more.wait(timeout)
            more.clear()
            return ([0] if data else []), [], []

    class Os:
        path = os.path

        @staticmethod
        def read(_fd, n):
            d = bytes(data[:n])
            del data[:n]
            return b"" if d.endswith(b"\x00END") else d
    src = src.replace("import select\n", "").replace("import os\n", "")
    exec(compile(src, FAKE, "exec"), {
        "__name__": "__main__", "select": Select, "os": Os,
        "SETTINGS": SETTINGS,
        "PIN": os.environ.get("PIN_FILE", "/nonexistent")})


def serve(port):
    s = socket.create_server(("127.0.0.1", port))
    print("ready", flush=True)
    while True:
        c, _a = s.accept()
        p = subprocess.Popen([sys.executable, "-u", __file__, "child"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             bufsize=0)

        def out(c=c, p=p):
            while True:
                d = os.read(p.stdout.fileno(), 4096)
                if not d:
                    return
                try:
                    c.sendall(d)
                except OSError:
                    return
        threading.Thread(target=out, daemon=True).start()
        try:
            while True:
                d = c.recv(4096)
                if not d:
                    break
                p.stdin.write(d)
        except OSError:
            pass
        p.kill()


if __name__ == "__main__":
    child() if sys.argv[1] == "child" else serve(int(sys.argv[1]))
