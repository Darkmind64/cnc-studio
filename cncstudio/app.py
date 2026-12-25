# SPDX-License-Identifier: GPL-2.0-only
import os
import sys

from . import APP, __version__
from .bootstrap import load


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    from PySide6.QtWidgets import QApplication
    app = QApplication(argv)
    app.setApplicationName(APP)
    app.setApplicationVersion(__version__)
    load()
    from .window import Window
    w = Window(app)
    w.show()
    if len(argv) > 1 and os.path.isfile(argv[1]):
        w.openFile(argv[1])
    sys.exit(app.exec())
