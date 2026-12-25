# SPDX-License-Identifier: GPL-2.0-only
"""3D view of the program: orthographic, OpenGL 2.1."""
import ctypes
import math

import numpy as np
from OpenGL import GL
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPolygonF, QSurfaceFormat
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

from CNC import CNC

from .i18n import T
from .theme import colors
from .toolpath import CUT, RAPID, travel

VERT = """#version 120
attribute vec3 pos; attribute vec4 col; uniform mat4 mvp; varying vec4 c;
void main() { gl_Position = mvp * vec4(pos, 1.0); c = col; }"""
FRAG = """#version 120
varying vec4 c; void main() { gl_FragColor = c; }"""


def rgba(name, alpha=1.0):
    q = QColor(colors[name])
    return [q.redF(), q.greenF(), q.blueF(), alpha]


class Overlay(QWidget):
    """Tool, axis names and hint, drawn over the OpenGL view"""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _e):
        self.view.paintOver(self)


class View3D(QOpenGLWidget):
    VIEWS = {"3d": (-45.0, 35.0), "top": (0.0, 90.0), "front": (0.0, 0.0),
             "right": (90.0, 0.0)}

    def __init__(self, engine):
        super().__init__()
        fmt = QSurfaceFormat()
        fmt.setSamples(4)
        fmt.setDepthBufferSize(24)
        self.setFormat(fmt)
        self.setMinimumSize(320, 260)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.engine = engine
        self.yaw, self.pitch = self.VIEWS["3d"]
        self.center = np.array([50.0, 50.0, 0.0])
        self.scale = 4.0  # pixels per mm
        self.program = None
        self.vbo = {}
        self.dirty = True
        self.showMap = True
        self.mouse = None
        self._fitted = False
        self.over = Overlay(self)
        engine.sig.program.connect(self.reload)
        engine.sig.state.connect(self.moved)
        engine.sig.probe.connect(self.update)
        engine.sig.progress.connect(lambda *_a: self.recolor())
        engine.sig.running.connect(lambda _r: self.recolor())

    # --- data --------------------------------------------------------------
    def reload(self):
        self.dirty = True
        self.update()

    recolor = reload

    def moved(self):
        self.update()
        self.over.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.over.setGeometry(self.rect())

    def _buffers(self):
        p = self.engine.path
        n = len(p.seg)
        col = np.empty((n, 4), np.float32)
        col[:] = rgba("cut")
        col[p.kind == RAPID] = rgba("rapid", 0.55)
        sel = np.isin(p.owner[:, 0], self.engine.editor.blocks)
        if len(self.engine.gcode.blocks) > 3 and sel.any() and not sel.all():
            col[~sel & (p.kind == CUT), 3] = 0.45
        col[~p.enabled] = rgba("soft", 0.18)
        cur = (self.engine.current()
               if self.engine.running and self.engine.job == "program"
               else None)
        if cur:
            b, ln = p.owner[:, 0], p.owner[:, 1]
            done = ((b < cur[0]) | ((b == cur[0]) & (ln <= cur[1])))
            col[done & (p.kind == CUT) & p.enabled] = rgba("done")
        data = np.empty((n * 2, 7), np.float32)
        data[0::2, :3], data[1::2, :3] = p.seg[:, :3], p.seg[:, 3:]
        data[0::2, 3:] = data[1::2, 3:] = col
        # the first rapid starts from an arbitrary place
        if n and p.kind[0] == RAPID:
            data = data[2:]
        order = np.argsort(np.repeat(
            (p.kind == CUT) & p.enabled, 2)[len(p.kind) * 2 - len(data):],
            kind="stable")
        self._upload("path", data[order])
        self.dirty = False

    def _upload(self, name, data):
        data = np.ascontiguousarray(data, np.float32)
        if name not in self.vbo:
            self.vbo[name] = [GL.glGenBuffers(1), 0]
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.vbo[name][0])
        GL.glBufferData(GL.GL_ARRAY_BUFFER, data.nbytes, data,
                        GL.GL_DYNAMIC_DRAW)
        self.vbo[name][1] = len(data)

    # --- camera ------------------------------------------------------------
    def axes(self):
        a, e = math.radians(self.yaw), math.radians(self.pitch)
        right = np.array([math.cos(a), math.sin(a), 0.0])
        fwd = np.array([-math.sin(a) * math.cos(e), math.cos(a) * math.cos(e),
                        -math.sin(e)])
        return right, np.cross(right, fwd), fwd

    def matrix(self):
        r, u, f = self.axes()
        w, h = max(self.width(), 1), max(self.height(), 1)
        sx, sy, sz = 2 * self.scale / w, 2 * self.scale / h, 1 / 5000.0
        m = np.eye(4)
        m[0, :3], m[1, :3], m[2, :3] = r * sx, u * sy, f * sz
        m[:3, 3] = -m[:3, :3] @ self.center
        return m

    def project(self, p):
        r, u, _f = self.axes()
        d = np.asarray(p, float) - self.center
        return QPointF(self.width() / 2 + d @ r * self.scale,
                       self.height() / 2 - d @ u * self.scale)

    def fit(self):
        box = self.engine.path.cutBounds()
        lo, hi = box if box else (np.zeros(3), np.array(
            [min(CNC.travel_x, 200), min(CNC.travel_y, 200), 0.0]))
        self.center = (lo + hi) / 2
        r, u, _f = self.axes()
        corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        w = np.ptp(corners @ r) or 1.0
        h = np.ptp(corners @ u) or 1.0
        self.scale = max(0.05, min((self.width() - 110) / w,
                                   (self.height() - 130) / h, 200.0))
        self.update()

    def setView(self, name):
        self.yaw, self.pitch = self.VIEWS[name]
        self.fit()

    def mousePressEvent(self, e):
        self.mouse = e.position()

    def mouseMoveEvent(self, e):
        if self.mouse is None:
            return
        d = e.position() - self.mouse
        self.mouse = e.position()
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.yaw = (self.yaw - d.x() * 0.5) % 360
            self.pitch = max(-90.0, min(90.0, self.pitch + d.y() * 0.5))
        else:
            r, u, _f = self.axes()
            self.center -= (r * d.x() - u * d.y()) / self.scale
        self.update()

    def mouseReleaseEvent(self, e):
        self.mouse = None

    def wheelEvent(self, e):
        k = 1.0015 ** e.angleDelta().y()
        r, u, _f = self.axes()
        p = e.position()
        dx, dy = p.x() - self.width() / 2, self.height() / 2 - p.y()
        new = max(0.02, min(2000.0, self.scale * k))
        self.center += (r * dx + u * dy) * (1 / self.scale - 1 / new)
        self.scale = new
        self.update()

    # --- drawing -----------------------------------------------------------
    def initializeGL(self):
        self.vbo = {}
        self.dirty = True
        prog = GL.glCreateProgram()
        for kind, src in ((GL.GL_VERTEX_SHADER, VERT),
                          (GL.GL_FRAGMENT_SHADER, FRAG)):
            s = GL.glCreateShader(kind)
            GL.glShaderSource(s, src)
            GL.glCompileShader(s)
            if not GL.glGetShaderiv(s, GL.GL_COMPILE_STATUS):
                raise RuntimeError(GL.glGetShaderInfoLog(s))
            GL.glAttachShader(prog, s)
        GL.glBindAttribLocation(prog, 0, "pos")
        GL.glBindAttribLocation(prog, 1, "col")
        GL.glLinkProgram(prog)
        self.program = prog
        self.mvp = GL.glGetUniformLocation(prog, "mvp")

    def _draw(self, name, mode, width=1.0):
        vbo, n = self.vbo.get(name, (0, 0))
        if not n:
            return
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)
        GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, False, 28, None)
        GL.glVertexAttribPointer(1, 4, GL.GL_FLOAT, False, 28,
                                 ctypes.c_void_p(12))
        GL.glLineWidth(width)
        GL.glDrawArrays(mode, 0, n)

    def _grid(self):
        step = 10.0
        while step * self.scale < 14:
            step *= 5 if str(step)[0] == "1" else 2
        box = self.engine.path.cutBounds()
        lo, hi = box if box else (np.zeros(3), np.array([100.0, 100.0, 0]))
        x0, y0 = (math.floor((v - step) / step) * step for v in lo[:2])
        x1, y1 = (math.ceil((v + step) / step) * step for v in hi[:2])
        c, out = rgba("grid"), []
        for x in np.arange(x0, x1 + step / 2, step):
            out += [[x, y0, 0, *c], [x, y1, 0, *c]]
        for y in np.arange(y0, y1 + step / 2, step):
            out += [[x0, y, 0, *c], [x1, y, 0, *c]]
        size = 40 / self.scale
        for d, name in (((1, 0, 0), "#f0575f"), ((0, 1, 0), "#35c27a"),
                        ((0, 0, 1), "#4a8dff")):
            q = QColor(name)
            q = [q.redF(), q.greenF(), q.blueF(), 1.0]
            out += [[0, 0, 0, *q], [*(size * v for v in d), *q]]
        self._upload("grid", np.array(out))

    # Machine limits around the work, known once connected and homed
    def _limits(self):
        if not self.engine.connected() or \
                str(CNC.vars.get("grbl_22", "0"))[:1] in ("0", ""):
            return
        c, z = rgba("warn", 0.6), 0.0
        x1, y1 = -CNC.vars["wcox"], -CNC.vars["wcoy"]
        x0, y0 = x1 - travel("x"), y1 - travel("y")
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        self._upload("limits", np.array(
            [[*p, z, *c] for a, b in zip(pts, pts[1:]) for p in (a, b)]))
        self._draw("limits", GL.GL_LINES, 1.5)

    def _map(self):
        probe = self.engine.gcode.probe
        if not self.showMap or not probe.points or not probe.matrix:
            return
        m = np.array(probe.matrix)
        z = [p[2] for p in probe.points]
        lo, span = min(z), max(max(z) - min(z), 1e-6)
        gain = min(20.0, 2.0 / span)  # heights enlarged to be seen
        xs = np.linspace(probe.xmin, probe.xmax, probe.xn)
        ys = np.linspace(probe.ymin, probe.ymax, probe.yn)
        known = {(round(p[0], 2), round(p[1], 2)) for p in probe.points}
        a, b = np.array([0.30, 0.45, 1.0]), np.array([1.0, 0.45, 0.25])

        def vertex(i, j):
            t = (m[j][i] - lo) / span
            return [xs[i], ys[j], m[j][i] * gain, *(a + (b - a) * t),
                    0.55]
        out = []
        for j in range(probe.yn - 1):
            for i in range(probe.xn - 1):
                q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                if all((round(xs[k], 2), round(ys[n], 2)) in known
                       for k, n in q):
                    v = [vertex(*k) for k in q]
                    out += [v[0], v[1], v[2], v[0], v[2], v[3]]
        if out:
            self._upload("map", np.array(out))
            self._draw("map", GL.GL_TRIANGLES)

    def paintGL(self):
        if not self._fitted and self.width() > 100:
            self._fitted = True
            self.fit()
        bg = rgba("bg")
        ratio = self.devicePixelRatioF()
        GL.glViewport(0, 0, int(self.width() * ratio),
                      int(self.height() * ratio))
        GL.glClearColor(*bg)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glDepthMask(True)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_BLEND)
        # the alpha of the window itself stays opaque
        GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA,
                               GL.GL_ZERO, GL.GL_ONE)
        GL.glUseProgram(self.program)
        GL.glUniformMatrix4fv(self.mvp, 1, True,
                              self.matrix().astype(np.float32))
        GL.glEnableVertexAttribArray(0)
        GL.glEnableVertexAttribArray(1)
        if self.dirty:
            self._buffers()
        self._grid()
        self._draw("grid", GL.GL_LINES, 1.0 * ratio)
        self._limits()
        self._map()
        self._draw("path", GL.GL_LINES, 1.8 * ratio)
        GL.glDisableVertexAttribArray(0)
        GL.glDisableVertexAttribArray(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glUseProgram(0)
        self.over.update()

    def paintOver(self, widget):
        p = QPainter(widget)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # tool, constant size on screen
        w = CNC.vars
        at = self.project((w["wx"], w["wy"], w["wz"]))
        lean = max(0.25, math.cos(math.radians(self.pitch)))
        x, y = at.x(), at.y()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colors["tool"]))
        if self.pitch > 80:
            p.drawEllipse(at, 6, 6)
        else:
            t, h = 14 * lean, 48 * lean
            p.drawPolygon(QPolygonF([
                QPointF(x, y), QPointF(x + 7, y - t), QPointF(x + 7, y - h),
                QPointF(x - 7, y - h), QPointF(x - 7, y - t)]))
        size = 46 / self.scale
        for d, name in (((size, 0, 0), "X"), ((0, size, 0), "Y"),
                        ((0, 0, size), "Z")):
            q = self.project(d)
            o = self.project((0, 0, 0))
            if (q - o).manhattanLength() > 12:
                p.setPen(QColor(colors["soft"]))
                p.drawText(q + QPointF(3, 4), name)
        if not len(self.engine.path.seg):
            p.setPen(QColor(colors["soft"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       T("Ouvrez ou glissez un fichier ici",
                         "Open or drop a file here"))
        p.end()
