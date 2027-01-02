# SPDX-License-Identifier: GPL-2.0-only
"""3D view of the program: orthographic, OpenGL 2.1."""
import ctypes
import math

import numpy as np
from OpenGL import GL
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QSurfaceFormat
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

import Utils
from CNC import CNC

from . import passes, solid, touch
from .i18n import N, T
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


def flat(shape, color):
    """Triangles of a shape with holes, at the surface"""
    import shapely
    g = shapely.constrained_delaunay_triangles(shape)
    at = shapely.get_coordinates(g).reshape(-1, 4, 2)[:, :3].reshape(-1, 2)
    out = np.zeros((len(at), 7), np.float32)
    out[:, :2], out[:, 3:] = at, color
    return out


class Overlay(QWidget):
    """Tool, axis names and hint, drawn over the OpenGL view"""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _e):
        self.view.paintOver(self)


class View3D(QOpenGLWidget):
    copperChanged = Signal()
    shown = Signal()  # the finished part is drawn, or left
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
        self.mark = None  # where an interrupted program starts again
        self.fingers = None  # middle and spread of two fingers
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.copper = None   # tracks and other copper of a circuit
        self.showCopper = Utils.getBool("Studio", "showcopper", True)
        self.zones = {}  # name: polygons in red, at the surface
        self.finished = False  # the finished part in place of the paths
        self.stock = None    # what is drawn, None while it is computed
        self.fresh = self.framed = False
        self.fresh_ = False  # the copper has to be sent to the card
        self.work, self.old = None, []
        self.part = 0.0
        self.later = QTimer(self)
        self.later.setSingleShot(True)
        self.later.timeout.connect(self.compute)
        self.over = Overlay(self)
        engine.sig.program.connect(self.reload)
        engine.sig.state.connect(self.moved)
        engine.sig.homed.connect(self.located)
        engine.sig.probe.connect(self.update)
        engine.sig.progress.connect(lambda *_a: self.recolor())
        engine.sig.running.connect(lambda _r: self.recolor())
        engine.sig.program.connect(self.outdated)
        engine.sig.running.connect(self.ran)

    # --- data --------------------------------------------------------------
    def reload(self):
        self.dirty = True
        self.update()

    recolor = reload

    def setZones(self, name, polygons):
        if polygons or self.zones.get(name):
            self.zones[name] = list(polygons)
            self.over.update()

    def setCopper(self, copper):
        """(tracks, other copper left), or None"""
        if copper is not self.copper:
            self.copper = copper
            self.fresh_ = True
            self.copperChanged.emit()
            self.reload()

    def setShowCopper(self, on):
        self.showCopper = on
        Utils.setBool("Studio", "showcopper", on)
        self.update()

    def _copper(self):
        if self.fresh_:
            self.fresh_ = False
            rows = [flat(g, rgba("copper", a)) for g, a in zip(
                self.copper, (.85, .30))]
            self._upload("copper", np.concatenate(rows))
        self._draw("copper", GL.GL_TRIANGLES)

    def key(self):
        """Colours of the view and what they mean, for a circuit"""
        if not self.copper or self.finished:
            return []
        out = []
        blocks = self.engine.gcode.blocks
        if any(passes.added(b.name()) for b in blocks):
            out += [("cut", 1, T("Premier trait", "First cut")),
                    ("extra", 1, T("Traits ajoutés", "Added cuts"))]
        if self.showCopper:
            out += [("copper", .85, T("Pistes", "Tracks")),
                    ("copper", .30, T("Autre cuivre restant",
                                      "Other copper left"))]
        return out

    # --- finished part -----------------------------------------------------
    def setFinished(self, on):
        self.finished, self.framed = on, False
        self.stop()
        self.stock = None
        if on:
            self.compute()
        self.shown.emit()
        self.update()

    def outdated(self):
        """The program, the cutter or the stock changed"""
        if self.finished:
            self.stop()
            self.stock = None
            self.later.start(250)
            self.over.update()

    def ran(self, running):
        """Its computation leaves the machine alone"""
        if running:
            self.stop()
        elif self.finished and self.stock is None:
            self.later.start(250)

    def stop(self):
        self.later.stop()
        if self.work:
            self.work.requestInterruption()
            self.work.made.disconnect()
            self.work.told.disconnect()
            self.old.append(self.work)  # kept until its thread ends
            self.work = None
        self.old = [w for w in self.old if not w.isFinished()]

    def end(self):
        self.stop()
        for w in self.old:
            w.wait(5000)

    def cutter(self):
        """The one the program is made for"""
        e = self.engine
        return e.library.raw(e.inUse())

    def thickness(self):
        circuit = self.engine.passCutter
        if circuit:
            return Utils.getFloat("Studio", "pcbboard", 1.6)
        return max(float(CNC.vars["thickness"]), .05)

    def compute(self):
        self.stop()
        # never beside a program being sent to the machine
        if not self.finished or self.engine.running:
            return
        self.part = 0.0
        self.work = solid.Work(
            self.engine.path, self.cutter(), self.thickness(),
            solid.COPPER if self.engine.passCutter else solid.WOOD)
        self.work.made.connect(self.gotStock)
        self.work.told.connect(self.toldPart)
        self.work.start(self.work.Priority.LowPriority)

    def toldPart(self, part):
        self.part = part
        self.over.update()

    def gotStock(self, stock):
        first = self.stock is None and not self.framed
        self.stock, self.fresh = stock, True
        if first:
            self.framed = True
            self.fit()
        self.shown.emit()
        self.update()

    def _solid(self):
        s = self.stock
        if s is None or s.index is None:
            return
        if self.fresh:
            self.fresh = False
            self._upload("solid", s.vertices)
            if "faces" not in self.vbo:
                self.vbo["faces"] = [GL.glGenBuffers(1), 0]
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, self.vbo["faces"][0])
            GL.glBufferData(GL.GL_ELEMENT_ARRAY_BUFFER, s.index.nbytes,
                            s.index, GL.GL_STATIC_DRAW)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.vbo["solid"][0])
        GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, self.vbo["faces"][0])
        GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, False, 28, None)
        GL.glVertexAttribPointer(1, 4, GL.GL_FLOAT, False, 28,
                                 ctypes.c_void_p(12))
        GL.glDrawElements(GL.GL_TRIANGLES, len(s.index), GL.GL_UNSIGNED_INT,
                          None)
        GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
        GL.glDisable(GL.GL_DEPTH_TEST)

    def legend(self):
        """What the finished part shows, and what is wrong with it"""
        if not self.finished:
            return []
        if self.engine.running and self.stock is None:
            return [T("Pièce finie : calcul après l'usinage",
                      "Finished part: computed after the machining")]
        if self.stock is None:
            return [T(f"Calcul de la pièce… {self.part:.0%}".replace(
                "%", " %"), f"Computing the part… {self.part:.0%}")]
        if self.stock.index is None:
            return [T("Rien n'est usiné sous la surface (Z négatif)",
                      "Nothing is cut below the surface (negative Z)")]
        what = N(T(f"avec « {self.cutter()['name']} », brut de "
                   f"{self.thickness():g} mm",
                   f"with “{self.cutter()['name']}”, stock of "
                   f"{self.thickness():g} mm"))
        out = [T("Pièce finie ", "Finished part ") + what + (
            T(", ce passage seul", ", this pass alone")
            if self.engine.passCutter else "")]
        if len(self.engine.path.tools) > 1:
            out.append(T("Programme à plusieurs outils : tout est montré "
                         "avec cette fraise", "Several tools in the program: "
                         "all is shown with this cutter"))
        if self.stock.gouges:
            out.append(T("En rouge : un déplacement rapide traverse la "
                         "matière", "In red: a rapid move goes through the "
                         "material"))
        return out

    def located(self):
        if not len(self.engine.path.seg):
            self.fit()
        self.moved()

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
        extra = [i for i, b in enumerate(self.engine.gcode.blocks)
                 if passes.added(b.name())]
        if extra:
            col[np.isin(p.owner[:, 0], extra)] = rgba("extra")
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
        if not box:
            a, b = self.area()
            box = np.array([*a, 0.0]), np.array([*b, 0.0])
        if self.finished and self.stock and self.stock.vertices is not None:
            v = self.stock.vertices[:, :3]
            box = v.min(0).astype(float), v.max(0).astype(float)
        lo, hi = box
        self.center = (lo + hi) / 2
        corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        # Top, front and right share one scale: a height or a length looks
        # the same in all of them
        now = self.yaw, self.pitch
        flat = [v for k, v in self.VIEWS.items() if k != "3d"]
        scale = 200.0
        for self.yaw, self.pitch in (flat if now in flat else [now]):
            r, u, _f = self.axes()
            scale = min(scale,
                        (self.width() - 110) / (np.ptp(corners @ r) or 1.0),
                        (self.height() - 130) / (np.ptp(corners @ u) or 1.0))
        self.yaw, self.pitch = now
        self.scale = max(0.05, scale)
        self.update()

    def setView(self, name):
        self.yaw, self.pitch = self.VIEWS[name]
        self.fit()

    def event(self, e):
        """One finger turns the view, two move and zoom it"""
        t, E = e.type(), QEvent.Type
        if t not in (E.TouchBegin, E.TouchUpdate, E.TouchEnd, E.TouchCancel):
            return super().event(e)
        at = [p.position() for p in e.points()
              if p.state() != p.State.Released]
        if t in (E.TouchEnd, E.TouchCancel) or not at:
            self.mouse = self.fingers = None
        elif len(at) == 1:
            if self.mouse is not None and self.fingers is None:
                self.turn(at[0] - self.mouse)
            self.mouse, self.fingers = at[0], None
        else:
            d = at[1] - at[0]
            now = ((at[0] + at[1]) / 2, max(math.hypot(d.x(), d.y()), 1.0))
            if self.fingers:
                self.pan(now[0] - self.fingers[0])
                self.zoom(now[0], now[1] / self.fingers[1])
            self.fingers = now
        e.accept()
        return True

    def turn(self, d):
        self.yaw = (self.yaw - d.x() * 0.5) % 360
        self.pitch = max(-90.0, min(90.0, self.pitch + d.y() * 0.5))
        self.update()

    def pan(self, d):
        r, u, _f = self.axes()
        self.center -= (r * d.x() - u * d.y()) / self.scale
        self.update()

    def zoom(self, p, k):
        r, u, _f = self.axes()
        dx, dy = p.x() - self.width() / 2, self.height() / 2 - p.y()
        new = max(0.02, min(2000.0, self.scale * k))
        self.center += (r * dx + u * dy) * (1 / self.scale - 1 / new)
        self.scale = new
        self.update()

    def mousePressEvent(self, e):
        self.mouse = e.position()

    def mouseMoveEvent(self, e):
        if self.mouse is None:
            return
        d = e.position() - self.mouse
        self.mouse = e.position()
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.turn(d)
        else:
            self.pan(d)

    def mouseReleaseEvent(self, e):
        self.mouse = None

    def wheelEvent(self, e):
        self.zoom(e.position(), 1.0015 ** e.angleDelta().y())

    # --- drawing -----------------------------------------------------------
    def initializeGL(self):
        self.vbo = {}
        self.dirty = self.fresh = self.fresh_ = True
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

    def area(self):
        """What the grid covers: the table once located, else the program,
        else a surface of the size of the machine"""
        table, box = self.engine.table(), self.engine.path.cutBounds()
        if table:
            return table[0][:2], table[1][:2]
        if box:
            step = self.step()
            return ([math.floor((v - step) / step) * step for v in box[0][:2]],
                    [math.ceil((v + step) / step) * step for v in box[1][:2]])
        return [0.0, 0.0], [travel("x"), travel("y")]

    def step(self):
        step = 10.0
        while step * self.scale < 14:
            step *= 5 if str(step)[0] == "1" else 2
        return step

    def _grid(self):
        step = self.step()
        (x0, y0), (x1, y1) = self.area()
        c, out = rgba("grid"), []
        for x in np.arange(math.ceil(x0 / step) * step, x1 + 1e-6, step):
            out += [[x, y0, 0, *c], [x, y1, 0, *c]]
        for y in np.arange(math.ceil(y0 / step) * step, y1 + 1e-6, step):
            out += [[x0, y, 0, *c], [x1, y, 0, *c]]
        if self.engine.table():
            c = rgba("warn", 0.8)
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
            out += [[*p, 0, *c] for a, b in zip(pts, pts[1:])
                    for p in (a, b)]
            c = rgba("panel", 0.9)
            self._upload("table", np.array([[*pts[k], 0, *c]
                                            for k in (0, 1, 2, 0, 2, 3)]))
            self._draw("table", GL.GL_TRIANGLES)
        size = 40 / self.scale
        for d, name in (((1, 0, 0), "#f0575f"), ((0, 1, 0), "#35c27a"),
                        ((0, 0, 1), "#4a8dff")):
            q = QColor(name)
            q = [q.redF(), q.greenF(), q.blueF(), 1.0]
            out += [[0, 0, 0, *q], [*(size * v for v in d), *q]]
        self._upload("grid", np.array(out))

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
        self._map()
        if self.finished and self.stock and self.stock.index is not None:
            self._solid()
        else:
            if self.copper and self.showCopper:
                self._copper()
            self._draw("path", GL.GL_LINES, 1.8 * ratio)
        GL.glDisableVertexAttribArray(0)
        GL.glDisableVertexAttribArray(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glUseProgram(0)
        self.over.update()

    def paintOver(self, widget):
        p = QPainter(widget)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for polygons in self.zones.values():
            p.setPen(QPen(QColor(colors["bad"]), 2))
            fill = QColor(colors["bad"])
            fill.setAlphaF(.45)
            p.setBrush(fill)
            for g in polygons:
                p.drawPolygon(QPolygonF([
                    self.project((x, y, 0))
                    for x, y in list(g.exterior.coords)[:400]]))
        y, rows = 14, self.key()
        if rows:
            q = QColor(colors["bg"])
            q.setAlphaF(.8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(q)
            p.drawRoundedRect(6, 6, 48 + max(
                p.fontMetrics().horizontalAdvance(r[2]) for r in rows),
                10 + 20 * len(rows), 6, 6)
        for color, alpha, text in rows:
            q = QColor(colors[color])
            q.setAlphaF(alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(q)
            p.drawRoundedRect(14, y, 18, 12, 2, 2)
            p.setPen(QColor(colors["text"]))
            p.drawText(QPointF(40, y + 11), text)
            y += 20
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
        if self.mark:
            q = self.project(self.mark)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(colors["accent"]), 3))
            p.drawEllipse(q, 11, 11)
            p.drawText(q + QPointF(16, 5), T("Reprise", "Restart"))
        # its height above the zero of the work
        foot = self.project((w["wx"], w["wy"], 0))
        if self.engine.connected() and self.pitch < 80 \
                and (foot - at).manhattanLength() > 12:
            pen = QPen(QColor(colors["tool"]), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(at, foot)
            p.drawText(at + QPointF(13, -14),
                       N(f"Z {w['wz']:.2f}"))
        size = 46 / self.scale
        for d, name in (((size, 0, 0), "X"), ((0, size, 0), "Y"),
                        ((0, 0, size), "Z")):
            q = self.project(d)
            o = self.project((0, 0, 0))
            if (q - o).manhattanLength() > 12:
                p.setPen(QColor(colors["soft"]))
                p.drawText(q + QPointF(3, 4), name)
        p.setPen(QColor(colors["soft"]))
        text = self.legend()
        if not len(self.engine.path.seg):
            text.append(T("Ouvrez un fichier avec le menu",
                          "Open a file from the menu") if touch.on() else
                        T("Ouvrez ou glissez un fichier ici",
                          "Open or drop a file here"))
        if self.engine.connected() and not self.engine.table() \
                and str(CNC.vars.get("grbl_22", "0"))[:1] not in ("0", ""):
            text.append(T("Faites « Origine machine » pour situer le plateau",
                          "Use “Home” to locate the table"))
        p.drawText(self.rect().adjusted(0, 0, 0, -14),
                   Qt.AlignmentFlag.AlignHCenter
                   | Qt.AlignmentFlag.AlignBottom, "\n".join(text))
        p.end()
