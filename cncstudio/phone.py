# SPDX-License-Identifier: GPL-2.0-only
"""Progress of the machining on a phone of the same network. Read only: the
page has no command, and the server knows none."""
import json
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import Utils
from CNC import CNC

from . import APP
from .i18n import T, french

PORT = 8765


def enabled():
    return Utils.getBool("Studio", "phone", False)


def key():
    """In the address, so that others on the network don't find the page"""
    k = Utils.getStr("Studio", "phonekey", "")
    if len(k) < 8:
        k = secrets.token_hex(5)
        Utils.setStr("Studio", "phonekey", k)
    return k


def address():
    """Of this computer on its network. Nothing is sent"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Handler(BaseHTTPRequestHandler):
    timeout = 10
    server_version, sys_version = "CNCStudio", ""

    def do_GET(self):
        s = self.server
        if self.path == f"/{s.key}/":
            self.reply("text/html; charset=utf-8", s.page)
        elif self.path == f"/{s.key}/state":
            self.reply("application/json", json.dumps(s.state).encode())
        else:
            self.send_error(404)

    def reply(self, kind, data):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; "
                         "script-src 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_a):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        pass  # a phone that went away


class Phone:
    def __init__(self, engine):
        self.engine, self.server, self.error = engine, None, ""
        self.kind = "idle"
        for s in (engine.sig.state, engine.sig.program, engine.sig.zero):
            s.connect(self.fill)
        engine.sig.running.connect(lambda _r: self.fill())
        engine.sig.progress.connect(lambda *_a: self.fill())
        engine.sig.finished.connect(self.finished)

    def set_(self, on):
        if on and not self.server:
            self.error = ""
            for port in (PORT, 0):
                try:
                    s = Server(("0.0.0.0", port), Handler)
                    break
                except OSError as e:
                    self.error = str(e)
            else:
                return
            s.key, s.state = key(), {}
            s.page = page().encode()
            self.server = s
            self.fill()
            threading.Thread(target=s.serve_forever, daemon=True).start()
        elif not on and self.server:
            s, self.server = self.server, None
            threading.Thread(target=lambda: (s.shutdown(), s.server_close()),
                             daemon=True).start()

    def url(self):
        return f"http://{address()}:{self.server.server_port}/" \
               f"{self.server.key}/" if self.server else ""

    def finished(self, complete):
        self.kind = "done" if complete else "stopped"
        self.fill()

    def fill(self):
        if not self.server:
            return
        from .engine import display
        from .machine import clock
        from .window import stateText
        e = self.engine
        running = e.running and e.job == "program"
        if running:
            self.kind = "run"
        hw = e.hwState()
        done = e.progress() if running else 1.0 if self.kind == "done" \
            else (e.memory.data or {}).get("done", 0) \
            if self.kind == "stopped" else 0.0
        part = min(e._acked / max(e.total, 1), 1.0) if running else 0
        s = int(e.elapsed()) if running else int(e.duration)
        alarm = hw in ("Alarm", "ALARM")
        self.server.state = dict(
            state=stateText(CNC.vars["state"], e) if e.connected()
            else T("Machine non connectée", "Not connected"),
            kind="alarm" if e.connected() and alarm else
            "wait" if running and (e.waits() or e._pause) else self.kind,
            file=display(e.gcode.filename) or "",
            done=round(done * 100, 1),
            time=clock(s) if self.kind != "idle" else "",
            left=clock(int(s / part - s)) if part > 0.02 else "")


def page():
    text = {
        "run": T("En cours", "Running"), "done": T("Terminé", "Done"),
        "stopped": T("Arrêté", "Stopped"), "alarm": T("Alarme", "Alarm"),
        "wait": T("En attente", "Waiting"), "idle": T("Prêt", "Ready"),
        "lost": T("Liaison perdue", "Connection lost"),
        "since": T("Depuis", "For"), "left": T("reste environ",
                                               "about, left:"),
        "in": T("Durée", "Time"),
        "sound": T("Activer le son sur ce téléphone",
                   "Switch on the sound on this phone")}
    return PAGE.replace("LANG", "fr" if french() else "en").replace(
        "APP", APP).replace("TEXTS", json.dumps(text))


PAGE = """<!DOCTYPE html><html lang="LANG"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>APP</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;flex-direction:column;
justify-content:center;gap:18px;padding:24px;background:#12161d;color:#eef2f5;
font:18px system-ui,sans-serif;text-align:center}
#k{font-size:13vw;font-weight:800;line-height:1.1;color:var(--c,#aab4bd)}
#p{font-size:24vw;font-weight:800;font-variant-numeric:tabular-nums;
line-height:1}
#b{height:16px;border-radius:8px;background:#2b333c;overflow:hidden}
#b i{display:block;height:100%;width:0;background:var(--c,#4cc2ff);
transition:width .5s}
#f{overflow-wrap:anywhere;color:#aab4bd}
button{font:inherit;padding:14px;border-radius:10px;border:1px solid #3a444e;
background:#1d242b;color:inherit}
@media(min-width:600px){#k{font-size:72px}#p{font-size:130px}}
</style></head><body>
<div id="k" role="status"></div><div id="p"></div><div id="b"><i></i></div>
<div id="t"></div><div id="s"></div><div id="f"></div>
<button id="a"></button>
<script>
const X=TEXTS,$=i=>document.getElementById(i),
C={run:'#4cc2ff',done:'#36c275',alarm:'#ff5d5d',wait:'#ffb454',
stopped:'#ffb454',lost:'#ff5d5d'};let was='',au=null;
$('a').textContent=X.sound;
$('a').onclick=()=>{au=new (window.AudioContext||webkitAudioContext)();
beep([660]);$('a').hidden=true};
function beep(n){if(navigator.vibrate)navigator.vibrate([300,150,300]);
if(!au)return;n.forEach((h,i)=>{const o=au.createOscillator(),
g=au.createGain(),t=au.currentTime+i*.25;o.frequency.value=h;g.gain.value=.3;
o.connect(g);g.connect(au.destination);o.start(t);o.stop(t+.22)})}
function show(d){const k=d.kind;$('k').textContent=X[k]||'';
document.body.style.setProperty('--c',C[k]||'#aab4bd');
$('p').textContent=k=='idle'||k=='lost'||!d.done&&k!='run'?'':
Math.round(d.done)+' %';
$('b').firstChild.style.width=(d.done||0)+'%';
$('t').textContent=k=='run'||k=='wait'?X.since+' '+d.time+
(d.left?', '+X.left+' '+d.left:''):d.time&&k!='idle'?X.in+' '+d.time:'';
$('s').textContent=d.state||'';$('f').textContent=d.file||'';
document.title=(k=='run'?Math.round(d.done)+' % ':(X[k]||'')+' ')+'APP';
if(was&&was!=k){if(k=='done')beep([660,780,1050]);
if(k=='alarm'||k=='lost'||k=='wait')beep([990,620,990,620])}was=k}
async function look(){try{const r=await fetch('state',{cache:'no-store',
signal:AbortSignal.timeout?AbortSignal.timeout(5000):undefined});
if(!r.ok)throw 0;show(await r.json())}catch(e){show({kind:'lost'})}
setTimeout(look,2000)}look();
</script></body></html>"""
