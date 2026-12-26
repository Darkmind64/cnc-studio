# SPDX-License-Identifier: GPL-2.0-only
"""CNC Studio --selftest [KiCad folder]: checks an installed copy on the
simulated machine, result in the log and as the exit code."""
import os
import time
import traceback

from CNC import CNC

from . import preflight


def extras(w):
    """What depends on the packaging: sounds, QR code, page, start entry"""
    import threading
    import urllib.request

    from . import autostart, sounds
    from .window import qr
    for kind in sounds.NOTES:
        assert os.path.getsize(sounds.make(kind)) > 5000
    from . import art
    for name in art.ART:
        assert not art.picture(name).grab().toImage().allGray(), name
    from . import fit, solid
    e = w.engine
    got = solid.machine(e.path.seg, e.path.kind, e.library.cutter(), 5.0)
    assert got and got[0].min() < 0
    fit.zones(fit.shapes(e, range(len(e.gcode.blocks))), 1.0)
    w.view.setFinished(True)
    end = time.time() + 30
    while w.view.stock is None and time.time() < end:
        w.app.processEvents()
        time.sleep(.01)
    assert w.view.stock.index is not None
    w.view.grab()
    w.view.setFinished(False)
    assert qr("http://192.168.1.20:8765/0123456789/").width() > 150
    w.phone.set_(True)
    got = []
    url = f"http://127.0.0.1:{w.phone.server.server_port}/" \
          f"{w.phone.server.key}/"
    t = threading.Thread(target=lambda: got.append(
        urllib.request.urlopen(url, timeout=10).read()))
    t.start()
    t.join(12)
    w.phone.set_(False)
    assert got and b"<html" in got[0]
    if autostart.possible():
        before = autostart.get()
        for on in (True, False, before):
            autostart.set_(on)
            assert autostart.get() == on


def run(app, w, args):
    e = w.engine
    failures = []
    e.sig.failed.disconnect()
    e.sig.failed.connect(lambda a, b: failures.append(f"{a}: {b}"))

    def wait(what, cond, seconds=60):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            if cond():
                print("ok", what, flush=True)
                return
            time.sleep(0.005)
        raise RuntimeError(f"timeout: {what}")

    def idle():
        return e.free() and e.hwState() == "Idle" and not e.sline \
            and e.queue.empty()
    try:
        names = {t.name for t in e.tools.pluginList()}
        assert len(names) >= 50, sorted(names)
        print("ok", len(names), "tools, language", w.engine.library.path)
        assert _("Corner Radius"), "texts"
        tool = e.tools["SimpleRectangle"]
        assert e.previewTool(tool)
        e.keepPreview()
        if args and os.path.isdir(args[0]):
            c = w.prepare.circuit
            e.gcode.resetModified()
            c.openFolder(args[0])
            c.make()
            assert len(c.passes) > 1, failures
            print("ok", len(c.passes), "passes")
        e.openPort("sim", 115200, "GRBL1")
        wait("connection", lambda: idle() and "grbl_130" in CNC.vars)
        e.home()
        wait("homing", lambda: e.homed and idle())
        e.sendGCode("G53G90G21G0Z-20")
        wait("move", lambda: CNC.vars["mz"] == -20 and idle())
        e.setZero("xyz")
        wait("zero", lambda: idle() and CNC.vars["wz"] == 0)
        result = preflight.run(e)
        print(result)
        assert preflight.worst(result) != preflight.BLOCK, result
        done = []
        e.sig.finished.connect(done.append)
        e.start()
        wait("program", lambda: done)
        assert done == [True]
        assert w.view.program, "no OpenGL"
        extras(w)
        print("ok extras")
        for on in (True, False):
            w.setTouch(on)
            wait(f"touch interface {on}", lambda: w.touch == on)
        assert not failures, failures
        print("SELFTEST OK", flush=True)
        code = 0
    except Exception:
        traceback.print_exc()
        print("SELFTEST FAILED", failures, flush=True)
        code = 1
    e.close()
    e.timer.stop()
    return code
