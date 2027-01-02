# SPDX-License-Identifier: GPL-2.0-only
"""Updates from the GitHub releases: checked once a day, installed on a click.

The installed program starts the new installer, silent. The portable one is
replaced by the new version itself (--replace), with its settings kept."""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QProgressBar,
                               QTextBrowser, QVBoxLayout)

import Utils

from . import APP, __version__, theme
from .i18n import T
from .widgets import Dialog, button, label, row

REPO = "Darkmind64/cnc-studio"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
PAGE = f"https://github.com/{REPO}/releases"
FILES = PAGE + "/download/"
AGENT = {"User-Agent": f"CNC-Studio/{__version__}"}
PREFIX = "cncstudio-update-"
EXE = APP + ".exe"
DAY = 86400
LOG = "update-log.txt"  # of the setup


def number(text):
    """(0, 11, 0) for studio-v0.11.0, None for anything else"""
    m = re.fullmatch(r"(?:studio-v)?(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(map(int, m.groups())) if m else None


def folder():
    return os.path.dirname(os.path.abspath(sys.executable))


def frozen():
    return bool(getattr(sys, "frozen", False)) and os.name == "nt"


def portable():
    return os.path.exists(os.path.join(folder(), "portable"))


def newer(releases, current=__version__, end="-setup.exe"):
    """The versions above this one, the last first. Trial versions count as
    long as this one is before 1.0."""
    mine, found = number(current), []
    for r in releases:
        tag = r.get("tag_name") or ""
        v = number(tag)
        if not v or not tag.startswith("studio-v") or v <= mine or r.get("draft") \
                or (r.get("prerelease") and mine[0] > 0):
            continue
        for a in r.get("assets", ()):
            if a.get("name", "").endswith(end) \
                    and a.get("browser_download_url", "").startswith(FILES) \
                    and re.fullmatch("sha256:[0-9a-f]{64}",
                                     a.get("digest") or ""):
                found.append((v, r.get("body") or "", a))
                break
    return sorted(found, key=lambda f: f[0], reverse=True)


def notes(found):
    """What changed since this version, without the checksums"""
    return "\n\n".join(
        "## " + ".".join(map(str, v)) + "\n\n"
        + re.split(r"\n#* *SHA-256", body.replace("\r", ""))[0].strip()
        for v, body, _a in found)


def fetch():
    with urllib.request.urlopen(urllib.request.Request(
            API, headers=AGENT), timeout=10) as r:
        return json.load(r)


def download(asset, progress, stopped):
    """The file, checked against the checksum GitHub gives. None if stopped"""
    here = tempfile.mkdtemp(prefix=PREFIX)
    path = os.path.join(here, os.path.basename(asset["name"]))
    total, got, sha = asset["size"], 0, hashlib.sha256()
    try:
        with urllib.request.urlopen(urllib.request.Request(
                asset["browser_download_url"], headers=AGENT),
                timeout=30) as r, open(path, "wb") as f:
            while chunk := r.read(1 << 18):
                if stopped():
                    raise InterruptedError
                f.write(chunk)
                sha.update(chunk)
                got += len(chunk)
                progress(got, total)
        if "sha256:" + sha.hexdigest() != asset["digest"]:
            raise OSError(T("le fichier reçu n'est pas celui attendu",
                            "the file received is not the one expected"))
        return path
    except BaseException as e:
        shutil.rmtree(here, ignore_errors=True)
        if isinstance(e, InterruptedError):
            return None
        raise


def launch(command):
    """An independent program: PyInstaller must not lend it this folder"""
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    subprocess.Popen(command, close_fds=True, cwd=tempfile.gettempdir(),
                     env=env,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def install(path):
    """Starts what replaces the program once it is closed"""
    if not portable():
        launch([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                "/CLOSEAPPLICATIONS", f"/DIR={folder()}",
                f"/LOG={os.path.join(Utils.configDir, LOG)}"])
        return
    probe = os.path.join(folder(), "update.tmp")
    with open(probe, "w"):  # fails here rather than half way
        pass
    os.remove(probe)
    here = os.path.dirname(path)
    with zipfile.ZipFile(path) as z:
        z.extractall(here)
    launch([os.path.join(here, APP, EXE), "--replace", str(os.getpid()),
            folder()])


def ended(pid, seconds):
    """Waits for the end of a program of Windows"""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = wintypes.HANDLE, wintypes.DWORD
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
    if not h:
        return True
    try:
        return k.WaitForSingleObject(h, int(seconds * 1000)) == 0
    finally:
        k.CloseHandle(h)


def holders(paths):
    """Names of the other programs that use files, as Windows knows them"""
    import ctypes
    from ctypes import wintypes as t

    class Process(ctypes.Structure):
        _fields_ = [("pid", t.DWORD), ("start", t.FILETIME),
                    ("name", t.WCHAR * 256), ("service", t.WCHAR * 64),
                    ("kind", t.DWORD), ("status", t.DWORD),
                    ("session", t.DWORD), ("restartable", t.BOOL)]
    rm = ctypes.WinDLL("rstrtmgr")
    h, key = t.DWORD(), ctypes.create_unicode_buffer(33)
    if rm.RmStartSession(ctypes.byref(h), 0, key):
        return []
    try:
        files = (t.LPCWSTR * len(paths))(*paths)
        if rm.RmRegisterResources(h, len(paths), files, 0, None, 0, None):
            return []
        need, n, why = t.UINT(), t.UINT(32), t.DWORD()
        rows = (Process * 32)()
        if rm.RmGetList(h, ctypes.byref(need), ctypes.byref(n), rows,
                        ctypes.byref(why)):
            return []
        return sorted({r.name for r in rows[:n.value]
                       if r.pid != os.getpid() and r.name})
    finally:
        rm.RmEndSession(h)


def reason():
    """Why an update could not replace the files, and what to do"""
    found = []
    try:
        found = holders([os.path.join(d, f) for d, _s, names in os.walk(
            folder()) for f in names])
    except (OSError, AttributeError):
        pass
    who = ", ".join(found)
    return (T(f"Ses fichiers sont utilisés par : {who}. Fermez-le, puis "
              "recommencez.", f"Its files are used by: {who}. Close it, then "
              "try again.") if found else
            T("Un fichier était encore utilisé. Recommencez, ou redémarrez "
              "le PC puis installez la nouvelle version depuis la page de "
              "téléchargement.", "A file was still in use. Try again, or "
              "restart the computer and install the new version from the "
              "download page."))


def patiently(act):
    """An antivirus may hold the files for a moment"""
    for left in range(20, -1, -1):
        try:
            return act()
        except OSError:
            if not left:
                raise
            time.sleep(0.5)


def replace(source, target):
    """Puts the new program in place, or leaves the old one as it was"""
    names = EXE, "_internal"
    done = []
    try:
        for n in names:
            new, old = os.path.join(target, n), os.path.join(target,
                                                             n + ".old")
            if os.path.isdir(old):
                shutil.rmtree(old)
            elif os.path.exists(old):
                os.remove(old)
            if os.path.exists(new):
                patiently(lambda: os.rename(new, old))
            done.append((new, old))
            copy = shutil.copytree if os.path.isdir(
                os.path.join(source, n)) else shutil.copy2
            copy(os.path.join(source, n), new)
    except OSError:
        for new, old in done:
            if os.path.isdir(new):
                shutil.rmtree(new, ignore_errors=True)
            elif os.path.exists(new):
                os.remove(new)
            if os.path.exists(old):
                os.rename(old, new)
        raise
    for _new, old in done:
        if os.path.isdir(old):
            shutil.rmtree(old, ignore_errors=True)
        elif os.path.exists(old):
            os.remove(old)


def replaceMain(argv):
    """--replace <process> <folder>, run by the new version"""
    pid, target = int(argv[0]), argv[1]
    if not os.path.exists(os.path.join(target, "portable")):
        return 2
    try:
        if not ended(pid, 60):
            raise OSError(f"{APP} is still running")
        replace(folder(), target)
    except OSError as e:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, f"La mise à jour a échoué, la version précédente reste en "
            f"place.\nThe update failed, the previous version stays.\n\n{e}",
            APP, 0x10)
    launch([os.path.join(target, EXE)])
    return 0


def clean():
    """Removes what the last updates left"""
    for d in glob.glob(os.path.join(glob.escape(tempfile.gettempdir()),
                                    PREFIX + "*")):
        try:
            if time.time() - os.path.getmtime(d) > 600:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


class Updater(QObject):
    """Looks for a version in the background and offers it in a strip that
    never covers the machine controls"""
    answer = Signal(object, str, bool)  # releases, error, asked by the user
    progress = Signal(int, int)
    loaded = Signal(object, str)        # path, error

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.found = []
        self.busy = self.stop = False
        self.strip = QFrame()
        self.strip.setObjectName("update")
        lay = QHBoxLayout(self.strip)
        lay.setContentsMargins(16, 6, 16, 6)
        self.text = label()
        lay.addWidget(self.text, 1)
        lay.addWidget(button(T("Voir", "See"), self.show_))
        lay.addWidget(button(T("Plus tard", "Later"), self.later))
        self.strip.hide()
        self.answer.connect(self.received)
        window.engine.sig.running.connect(lambda _r: self.refresh())

    def start(self):
        """Once a day, unless switched off"""
        threading.Thread(target=clean, daemon=True).start()
        last = Utils.getInt("Studio", "updatelast", 0)
        if frozen() and Utils.getBool("Studio", "update", True) \
                and not 0 <= time.time() - last < DAY:
            QTimer.singleShot(3000, self.check)

    def check(self, asked=False):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                found, error = fetch(), ""
            except Exception as e:
                found, error = [], str(e) or type(e).__name__
            self.answer.emit(found, error, asked)
        threading.Thread(target=work, daemon=True).start()

    def received(self, releases, error, asked):
        self.busy = False
        if error:
            if asked:
                self.window.tell(T(
                    f"Impossible de chercher une mise à jour : {error}",
                    f"Can't look for an update: {error}"))
            return
        Utils.setInt("Studio", "updatelast", int(time.time()))
        self.found = newer(releases, __version__, "-portable.zip"
                           if frozen() and portable() else "-setup.exe")
        if not asked and self.found and Utils.getStr(
                "Studio", "updateskip", "") == self.version():
            self.found = []
        self.refresh()
        if asked and self.found:
            self.show_()
        elif asked:
            self.window.tell(T(f"{APP} {__version__} est à jour.",
                               f"{APP} {__version__} is up to date."))

    def version(self):
        return ".".join(map(str, self.found[0][0]))

    def refresh(self):
        if self.found:
            self.text.setText(T(
                f"{APP} {self.version()} est disponible.",
                f"{APP} {self.version()} is available."))
            self.strip.setStyleSheet(
                f"QFrame#update {{ background: {theme.colors['raised']}; "
                f"border-left: 5px solid {theme.colors['accent']}; }}")
        self.strip.setVisible(bool(self.found)
                              and not self.window.engine.running)

    def later(self):
        self.found = []
        self.refresh()

    def allowed(self):
        """Never while the machine moves or a program runs"""
        e = self.window.engine
        return not e.connected() or (e.free() and e.hwState() not in (
            "Run", "Jog", "Home", "Hold"))

    def show_(self):
        if self.found and self.allowed():
            Update(self).exec()
        elif self.found:
            self.window.message(T("Attendez l'arrêt de la machine.",
                                  "Wait for the machine to stop."))

    def load(self, asset):
        self.stop = False

        def work():
            try:
                path, error = download(asset, self.progress.emit,
                                       lambda: self.stop), ""
            except Exception as e:
                path, error = None, str(e) or type(e).__name__
            self.loaded.emit(path, error)
        threading.Thread(target=work, daemon=True).start()


class Update(Dialog):
    def __init__(self, updater):
        super().__init__(updater.window)
        self.updater = u = updater
        self.setWindowTitle(T("Mise à jour", "Update"))
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        size = u.found[0][2]["size"] / 1e6
        lay.addWidget(label(f"{APP} {u.version()}", h=1))
        lay.addWidget(label(T(
            f"Vous avez la {__version__}. Téléchargement de {size:.0f} Mo. "
            "Vos réglages sont conservés.",
            f"You have {__version__}. {size:.0f} MB to download. Your "
            "settings are kept."), soft=True))
        text = QTextBrowser()
        text.setOpenLinks(False)
        text.setMarkdown(notes(u.found))
        text.setMinimumHeight(230)
        lay.addWidget(text, 1)
        if u.window.engine.connected():
            lay.addWidget(label(T(
                "La machine sera déconnectée. Refaites « Origine machine » "
                "ensuite, et vérifiez les zéros avant d'usiner.",
                "The machine will be disconnected. Use “Home” afterwards and "
                "check the zeros before machining.")))
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.state = label(soft=True)
        self.state.hide()
        lay.addWidget(self.state)
        self.skip = button(T("Ignorer cette version", "Skip this version"),
                           self.ignore)
        self.go = button(T("Installer", "Install") if frozen() else
                         T("Ouvrir la page", "Open the page"), self.run,
                         primary=True)
        lay.addWidget(row(self.skip, None, button(
            T("Plus tard", "Later"), self.reject), self.go))
        u.progress.connect(self.advance)
        u.loaded.connect(self.done_)

    def ignore(self):
        Utils.setStr("Studio", "updateskip", self.updater.version())
        self.updater.later()
        self.reject()

    def run(self):
        if not frozen():
            QDesktopServices.openUrl(QUrl(PAGE))
            return self.reject()
        self.go.setEnabled(False)
        self.skip.setEnabled(False)
        self.bar.show()
        self.state.show()
        self.say(T("Téléchargement…", "Downloading…"))
        self.updater.load(self.updater.found[0][2])

    def say(self, text):
        self.state.setText(text)

    def advance(self, got, total):
        self.bar.setMaximum(max(total, 1) // 1024)
        self.bar.setValue(got // 1024)

    def done_(self, path, error):
        if not self.isVisible():
            return
        if path and self.updater.allowed() and self.updater.window.saved():
            self.say(T("Installation…", "Installing…"))
            try:
                install(path)
            except (OSError, zipfile.BadZipFile) as e:
                error = str(e)
            else:
                self.accept()
                self.updater.window.leave()
                return
        self.bar.hide()
        self.go.setEnabled(True)
        self.skip.setEnabled(True)
        self.say(T(f"Mise à jour impossible : {error}",
                   f"Can't update: {error}") if error else
                 T("Mise à jour non installée.", "Update not installed."))

    def reject(self):
        self.updater.stop = True
        super().reject()

    def done(self, result):
        for signal, slot in ((self.updater.progress, self.advance),
                             (self.updater.loaded, self.done_)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        super().done(result)
