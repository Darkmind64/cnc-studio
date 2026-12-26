# SPDX-License-Identifier: GPL-2.0-only
"""The last programs opened, with their drawing"""
import hashlib
import json
import os
import time

import numpy as np
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QToolButton, QVBoxLayout

import Utils

from . import theme
from .i18n import N, T
from .toolpath import CUT
from .widgets import Dialog, button, label, row

MAX = 12
W, H = 220, 150


def folder():
    d = os.path.join(Utils.configDir, "recent")
    os.makedirs(d, exist_ok=True)
    return d


def listFile():
    return os.path.join(folder(), "list.json")


def read():
    try:
        with open(listFile(), encoding="utf-8") as f:
            rows = json.load(f)
        return [r for r in rows if isinstance(r, dict) and r.get("file")]
    except (OSError, ValueError):
        return []


def write(rows):
    tmp = listFile() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    os.replace(tmp, listFile())


def picture(path):
    return os.path.join(folder(), hashlib.sha1(
        os.path.normcase(path).encode("utf-8", "replace")).hexdigest()[:16]
        + ".png")


def draw(engine, path):
    """The cuts seen from above, lines only: it suits both themes"""
    p = engine.path
    s = p.seg[p.enabled & (p.kind == CUT)].astype(float)
    im = QImage(W * 2, H * 2, QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(Qt.GlobalColor.transparent)
    if len(s):
        if len(s) > 20000:
            s = s[::len(s) // 20000 + 1]
        lo = np.minimum(s[:, :2].min(0), s[:, 3:5].min(0))
        hi = np.maximum(s[:, :2].max(0), s[:, 3:5].max(0))
        k = min((2 * W - 30) / max(hi[0] - lo[0], 1e-3),
                (2 * H - 30) / max(hi[1] - lo[1], 1e-3))
        mid = (lo + hi) / 2
        q = QPainter(im)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(QPen(QColor(theme.colors["accent"]), 2.4))
        for x0, y0, _z0, x1, y1, _z1 in s:
            q.drawLine(QPointF(W + (x0 - mid[0]) * k, H - (y0 - mid[1]) * k),
                       QPointF(W + (x1 - mid[0]) * k, H - (y1 - mid[1]) * k))
        q.end()
    im.save(picture(path))


def remember(engine, path):
    from .prepare import minutes
    path = os.path.abspath(path)
    box = engine.path.cutBounds()
    if box is None:
        return
    d = box[1] - box[0]
    draw(engine, path)
    same = os.path.normcase(path)
    rows = [r for r in read() if os.path.normcase(r["file"]) != same]
    rows.insert(0, dict(file=path, size=f"{d[0]:.0f} × {d[1]:.0f} mm",
                        time=minutes(engine), when=int(time.time())))
    for r in rows[MAX:]:
        if os.path.exists(picture(r["file"])):
            os.remove(picture(r["file"]))
    write(rows[:MAX])


def existing():
    return [r for r in read() if os.path.isfile(r["file"])]


class Recent(Dialog):
    """Files opened lately, or browse"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(T("Ouvrir", "Open"))
        self.chosen = None  # "" to browse
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(row((label(T("Fichiers récents", "Recent files"), h=1),
                           1), button(T("Parcourir les fichiers",
                                        "Browse the files"),
                                      lambda: self.pick(""), icon="open",
                                      primary=True)))
        grid = QGridLayout()
        grid.setSpacing(10)
        self.tiles = []
        cols = max(2, min(4, (parent.width() - 60) // (W + 30)))
        for i, r in enumerate(existing()):
            b = QToolButton()
            b.setObjectName("recent")
            b.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            pic = QPixmap(picture(r["file"]))
            pic.setDevicePixelRatio(2)
            b.setIcon(QIcon(pic))
            b.setIconSize(QSize(W, H))
            name = os.path.basename(r["file"])
            b.setText(b.fontMetrics().elidedText(
                name, Qt.TextElideMode.ElideMiddle, W - 10)
                + N(f"\n{r['size']}, {r['time']}"))
            b.setToolTip(r["file"])
            b.setAccessibleName(name)
            b.clicked.connect(lambda _c=False, f=r["file"]: self.pick(f))
            grid.addWidget(b, i // cols, i % cols)
            self.tiles.append(b)
        lay.addLayout(grid)
        lay.addStretch(1)
        lay.addWidget(row(button(T("Vider la liste", "Clear the list"),
                                 self.clear), None,
                          button(T("Annuler", "Cancel"), self.reject)))

    def pick(self, f):
        self.chosen = f
        self.accept()

    def clear(self):
        for r in read():
            if os.path.exists(picture(r["file"])):
                os.remove(picture(r["file"]))
        write([])
        self.pick("")
