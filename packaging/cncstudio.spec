# -*- mode: python -*-
# SPDX-License-Identifier: GPL-2.0-only
# The engine is loaded from its folder at run time: it goes in as files, and
# what it imports from outside is found here.
import ast
import os
from importlib.util import find_spec

ROOT = os.path.dirname(SPECPATH)
ENGINE = os.path.join(ROOT, "bCNC")
OUT = {"tkinter", "tkinter_gl", "cv2", "pyglm", "AppKit", "Foundation",
       "winreg_", "RPi", "evdev", "pyttsx3"}
datas, names, own = [], set(), set()
SKIP = {"__pycache__", "opengl", "pendant", "scripts", "icons"}
for folder, dirs, files in os.walk(ENGINE):
    dirs[:] = [d for d in dirs if d not in SKIP]
    own.update(dirs)
    for f in files:
        path = os.path.join(folder, f)
        if f.endswith((".py", ".ini", ".mo")) or "font" in folder:
            datas.append((path, os.path.relpath(folder, ROOT)))
        if f.endswith(".py"):
            own.add(f[:-3])
            with open(path, encoding="utf-8") as src:
                tree = ast.parse(src.read())
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    names.update(a.name for a in n.names)
                elif isinstance(n, ast.ImportFrom) and n.module \
                        and not n.level:
                    names.add(n.module)
hidden = sorted(n for n in names
                if n.split(".")[0] not in own | OUT
                and find_spec(n.split(".")[0]))
hidden += ["serial.tools.list_ports", "serial.urlhandler.protocol_socket",
           "OpenGL.platform.win32", "OpenGL.arrays.numpymodule",
           "OpenGL.arrays.ctypesarrays", "OpenGL.arrays.ctypesparameters",
           "OpenGL.arrays.ctypespointers", "OpenGL.arrays.lists",
           "OpenGL.arrays.nones", "OpenGL.arrays.numbers",
           "OpenGL.arrays.strings"]
datas += [
    (os.path.join(ROOT, "tests", "fake", "fake-grbl.py"), "tests/fake"),
    (os.path.join(ROOT, "cncstudio", "cncstudio.ico"), "cncstudio"),
    (os.path.join(ROOT, "cncstudio", "cncstudio.png"), "cncstudio"),
    (os.path.join(ROOT, "LICENSE.md"), "."),
]
a = Analysis([os.path.join(SPECPATH, "launch.py")], pathex=[ROOT],
             datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "_tkinter", "cv2", "pyglm", "matplotlib",
                       "PySide6.QtNetwork", "PySide6.QtQml",
                       "PySide6.QtQuick", "PySide6.QtPdf"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="CNC Studio",
          console=False, icon=os.path.join(ROOT, "cncstudio",
                                           "cncstudio.ico"),
          version=os.path.join(SPECPATH, "version.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="CNC Studio")
