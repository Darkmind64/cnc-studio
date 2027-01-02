# SPDX-License-Identifier: GPL-2.0-only
import os
import sys

from . import APP, __version__
from .bootstrap import load


def ready():
    """Loads the libraries: a file missing or blocked shows here"""
    import numpy  # noqa: F401
    import PySide6.QtOpenGLWidgets  # noqa: F401
    import PySide6.QtWidgets  # noqa: F401
    import shapely  # noqa: F401


def output():
    """Without a console, messages and errors go to a file"""
    if sys.stdout is None or sys.stderr is None:
        from .bootstrap import configFolder
        os.makedirs(configFolder(), exist_ok=True)
        path = os.path.join(configFolder(), "log.txt")
        sys.stdout = sys.stderr = open(path, "w", encoding="utf-8",
                                       buffering=1)


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if "--replace" in argv:
        load()
        from .updater import replaceMain
        sys.exit(replaceMain(argv[argv.index("--replace") + 1:]))
    output()
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    app = QApplication(argv)
    app.setApplicationName(APP)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "cncstudio.ico")))
    Utils = load()
    here = None
    if "--selftest" not in argv:
        from .instance import Instance, handOver
        file = argv[1] if len(argv) > 1 and os.path.isfile(argv[1]) else ""
        if handOver(file):
            return
        try:
            here = Instance()
        except OSError:
            Utils.addException()  # the program works without it
    from .window import Window
    w = Window(app)
    if here:
        here.asked.connect(w.asked)
        app.aboutToQuit.connect(here.close)
    w.show()
    size = app.primaryScreen().size()
    small = size.width() <= 1024 or size.height() <= 768
    startup = "--startup" in argv
    if startup:
        w.setTouch(True)
    elif "--selftest" not in argv and Utils.getBool("Studio", "touch", small):
        w.setTouch(True)
    if "--selftest" in argv:
        from .selftest import run
        sys.exit(run(app, w, argv[argv.index("--selftest") + 1:]))
    from . import store
    if store.damaged:
        QTimer.singleShot(200, w.tellDamaged)
    w.sure = True
    w.updater.start()
    if "--update-failed" in argv:
        from .i18n import T
        from .updater import reason
        QTimer.singleShot(500, lambda: w.tell(T(
            "La mise à jour n'a pas pu remplacer les fichiers. La version "
            f"{__version__} est restée en place.",
            "The update could not replace the files. Version "
            f"{__version__} is still there.") + " " + reason()))
    from . import autostart
    if startup or autostart.wanted():
        w.connector = autostart.Connector(w)
    if w.engine.library.machine() is None:
        QTimer.singleShot(300, w.chooseMachine)
    if len(argv) > 1 and os.path.isfile(argv[1]):
        w.openFile(argv[1])
    elif w.engine.memory.data:
        QTimer.singleShot(600, w.offerResume)
    code = app.exec()
    # Everything is saved and the machine is released. A thread stuck in the
    # driver of its port would keep the program, unseen, and its files: the
    # next update could not replace them
    for out in sys.stdout, sys.stderr:
        try:
            out.flush()
        except (AttributeError, OSError, ValueError):
            pass
    os._exit(code)
