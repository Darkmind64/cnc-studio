# SPDX-License-Identifier: GPL-2.0-only
"""Pictures of the CAM tools and of the cutters, drawn here: no image file,
sharp at any size, in the colours of the theme."""
import math
import random

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from . import library, theme
from .i18n import N

WOOD, EDGE, DEEP, DARK = "#e2bd87", "#a87c46", "#86602f", "#5f4120"
WAY, TIP, STEEL, INK = "#ffffff", "#ff8a1f", "#aeb9c6", "#3b4653"
RED = "#e5484d"
W, H = 72, 48  # of a picture of a tool


# --- pieces. "@name" is a colour of the theme
def path(d, color="@accent", width=2, fill="none", dash="", more=""):
    return (f'<path d="{d}" fill="{fill}" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" '
            f'stroke-linejoin="round"'
            + (f' stroke-dasharray="{dash}"' if dash else "") + f' {more}/>')


def area(d, fill, more=""):
    return f'<path d="{d}" fill="{fill}" {more}/>'


def rect(x, y, w, h, fill, r=0, edge="none", width=1.2, more=""):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
            f'fill="{fill}" stroke="{edge}" stroke-width="{width}" {more}/>')


def disc(x, y, r, fill, edge="none", width=1.2, more=""):
    return (f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{fill}" '
            f'stroke="{edge}" stroke-width="{width}" {more}/>')


def line(points, close=False):
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in points) \
        + ("Z" if close else "")


def ring(cx, cy, r, n=48, turn=0.0):
    return [(cx + r * math.cos(turn + 2 * math.pi * i / n),
             cy + r * math.sin(turn + 2 * math.pi * i / n))
            for i in range(n)]


def box(x, y, w, h, r=3):
    return (f"M{x + r} {y}H{x + w - r}a{r} {r} 0 0 1 {r} {r}V{y + h - r}"
            f"a{r} {r} 0 0 1 {-r} {r}H{x + r}a{r} {r} 0 0 1 {-r} {-r}"
            f"V{y + r}a{r} {r} 0 0 1 {r} {-r}z")


def plate(fill=WOOD):
    """The stock, from above"""
    return rect(5, 4, 62, 40, fill, 3, EDGE)


def block(y=17):
    """The stock, cut open, from the side"""
    return rect(5, y, 62, 44 - y, WOOD, 2, EDGE)


def bit(x, y, r=3.4):
    """The cutter, from above"""
    return disc(x, y, r, TIP, "#8a3f00", 1)


def mill(x, y, w=8, top=2, drill=False):
    """The cutter, from the side, its tip at x, y"""
    h, tip = w / 2, w * .35 if drill else 0
    out = area(line([(x - h, top), (x + h, top), (x + h, y - tip),
                     (x, y), (x - h, y - tip)]
                    if drill else
                    [(x - h, top), (x + h, top), (x + h, y), (x - h, y)],
                    True), TIP, 'stroke="#8a3f00" stroke-width="1"')
    at = y - tip - 1.5
    while at - w * .7 > top + 3:
        out += path(f"M{x - h} {at}L{x + h} {at - w * .7}", "#8a3f00", 1.1)
        at -= w * .75
    return out


def arrow(x, y, angle, color="@accent", size=4.5):
    a = math.radians(angle)
    pts = [(x + size * math.cos(a + d), y + size * math.sin(a + d))
           for d in (0, 2.45, -2.45)]
    return area(line(pts, True), color)


def loops(points, r, step):
    """Loops along a line: the trochoidal path"""
    out, t = [], 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / .25))
        for i in range(n):
            t += .25 * 2 * math.pi / step
            k = i / n
            out.append((x0 + (x1 - x0) * k + r * math.cos(t),
                        y0 + (y1 - y0) * k + r * math.sin(t)))
    return out


L = "M0 0h9v6h9v8H0z"  # the shape that is moved, turned, copied


def ell(x, y, more="", ghost=False, scale=1.0):
    move = f'transform="translate({x} {y}) {more} scale({scale})"'
    return path(L, "@soft", 1.5 / scale, "none", "2.5 3", move) if ghost \
        else path(L, "@accent", 1.6 / scale, "@accent", "",
                  move + ' fill-opacity=".28"')


# --- one picture for each tool
def profile():
    o = box(23, 14, 26, 20, 5)
    return (plate() + path(o, DEEP, 7) + path(o, WAY, 1.2, "none", "3 3")
            + bit(49, 24))


def pocket():
    return (plate() + area(box(15, 10, 42, 28, 5), DEEP)
            + "".join(path(box(15 + d, 10 + d, 42 - 2 * d, 28 - 2 * d,
                               max(1, 5 - d / 3)), WAY, 1.1, more='opacity='
                           '".85"') for d in (4, 8, 12)) + bit(53, 24))


def cut():
    return (block() + area("M22 17h28v21h-28z", DEEP)
            + "".join(path(f"M23 {y}h26", WAY, 1.1, dash="2.4 2.4")
                      for y in (22, 27, 32, 37)) + mill(43, 32, 11))


def drill():
    hole = "M{0} 17h9v17l-4.5 4 -4.5 -4z"
    return (block() + "".join(area(hole.format(x), DEEP) for x in (11, 52))
            + area("M31.5 17h9v12h-9z", DEEP) + mill(36, 33, 9, 2, True))


def tabs():
    o = box(20, 12, 32, 24, 4)
    gaps = [(33, 9, 6, 7), (33, 32.5, 6, 7), (17, 20.5, 7, 6),
            (48.5, 20.5, 7, 6)]
    return (plate() + path(o, DEEP, 5.5)
            + "".join(rect(*g, WOOD, 1, TIP, 1.5) for g in gaps))


def offset():
    return (plate() + area(box(11, 8, 50, 32, 4), DEEP)
            + path(box(14, 11, 44, 26, 3), WAY, 1.1)
            + disc(26, 24, 7.5, "none", WAY, 1.1)
            + disc(26, 24, 5, WOOD, EDGE)
            + path(box(39, 16.5, 14, 15, 3), WAY, 1.1)
            + rect(41.5, 19, 9, 10, WOOD, 1.5, EDGE) + bit(14, 32, 3))


def island():
    return (plate() + area(box(11, 8, 50, 32, 4), DEEP)
            + rect(26, 15, 20, 18, WOOD, 3, TIP, 2.4)
            + path("M31 24l4 4 7-8", DARK, 2.4))


def flatten():
    out = plate("#c99f66") + area(box(5, 4, 62, 26, 3), "#f1d7ab")
    way = "M11 9H61V16.5H11V24H48"
    return out + path(way, DEEP, 1.4) + bit(50, 24, 6)


def helical():
    pts = [(36 + 8 * math.cos(t / 10), 15 + t * .072 + 2.4
            * math.sin(t / 10)) for t in range(0, 303)]
    return (block() + area("M24 17h24v23h-24z", DEEP)
            + path(line(pts), WAY, 1.5) + mill(44, 13, 8, 2))


def trochoidal():
    pts = loops([(12, 24), (46, 24)], 7, 6.5)
    return (plate() + area("M5.6 13H46a11 11 0 0 1 0 22H5.6z", DEEP)
            + path(line(pts), WAY, 1.1) + bit(*pts[-1]))


def turning():
    shine = ('<linearGradient id="w" x1="0" y1="0" x2="0" y2="1">'
             f'<stop offset="0" stop-color="{EDGE}"/>'
             f'<stop offset=".35" stop-color="#f4dcb2"/>'
             f'<stop offset="1" stop-color="{DEEP}"/></linearGradient>')
    return (shine + rect(3, 16, 8, 28, STEEL, 2, INK)
            + rect(11, 24, 27, 12, "url(#w)") + rect(38, 19, 28, 22,
                                                     "url(#w)", 1)
            + mill(33, 24, 8, 3)
            + path("M59 14a9 4 0 0 0 -13 -2", "@accent", 1.8)
            + arrow(45.5, 13, 140, size=4))


def dots(*pts):
    return "".join(disc(x, y, 3, "@panel", "@accent", 1.8) for x, y in pts)


def straight():
    return path("M14 38L58 10", width=2.6) + dots((14, 38), (58, 10))


def rectangle():
    return path(box(13, 9, 46, 30, 6), width=2.6, fill="@accent",
                more='fill-opacity=".18"') + dots((13, 39), (59, 9))


def arc():
    return (path("M36 38L59 28M36 38L17 21", "@soft", 1.4, dash="2.5 3")
            + path("M17 21A25.5 25.5 0 0 1 59 28", width=2.6)
            + dots((17, 21), (59, 28)) + disc(36, 38, 2, "@text"))


def single():
    return (plate() + disc(36, 24, 8, DEEP, DARK)
            + path("M36 9v30M21 24h30", DARK, 1.1, dash="3 2"))


def text():
    a = "M12 35L20 13L28 35M15 28H25"
    b = "M33 13V35H39a6 6 0 0 0 0-12H33M33 13H38a5 5 0 0 1 0 10"
    c = "M61 17a9 11 0 1 0 0 14"
    return plate() + path(a + b + c, DEEP, 4.2) \
        + path(a + b + c, WAY, .9, more='opacity=".8"')


def fingers():
    # corner of a box: the joints alternate along the edge
    out = (area("M10 13L36 21V45L10 36z", "#d3a869")
           + area("M62 13L36 21V45L62 36z", WOOD)
           + area("M10 13L36 5L62 13L36 21z", DARK)
           + area("M14.5 13L36 6.6L57.5 13L36 19.4z", DEEP))
    for i in range(5):
        y = 21 + 4.8 * i
        out += area(f"M36 {y}l-5 -1.6v4.8l5 1.6z", WOOD) if i % 2 else \
            area(f"M36 {y}l5 -1.6v4.8l-5 1.6z", "#c1935a")
    return out + path("M10 13L36 21L62 13V36L36 45L10 36zM36 21V45", DARK,
                      1)


def bowl():
    out = block(12) + area("M14 12A22 22 0 0 0 58 12z", DEEP)
    for y in (18, 24, 29.5):
        x = math.sqrt(22 ** 2 - (y - 12) ** 2)
        out += path(f"M{36 - x + 1.5:.1f} {y}H{36 + x - 1.5:.1f}", WAY, 1,
                    dash="2.4 2.4")
    return out + path("M14 12A22 22 0 0 0 58 12", DARK, 1.4)


def wheel():
    pts, n = [], 12
    for i in range(n):
        a = 2 * math.pi * i / n
        for d, r in ((-.17, 15), (-.085, 20.5), (.085, 20.5), (.17, 15)):
            pts.append((36 + r * math.cos(a + d), 24 + r * math.sin(a + d)))
    return (area(line(pts, True), WOOD, f'stroke="{EDGE}" stroke-width="1.4"'
                 ' stroke-linejoin="round"')
            + disc(36, 24, 9, "none", EDGE, 1) + disc(36, 24, 4.5, "@bg",
                                                      EDGE, 1.4))


def jigsaw():
    def knob(x0, y0, x1, y1, s):
        # a straight cut with a round head in its middle
        dx, dy = x1 - x0, y1 - y0
        n = math.hypot(dx, dy)
        ux, uy = dx / n, dy / n

        def at(a, b):
            return (f"{x0 + ux * a - uy * b * s:.2f} "
                    f"{y0 + uy * a + ux * b * s:.2f}")
        m = n / 2
        return (f"M{x0} {y0}L{at(m - 2, 0)}C{at(m - 1, 2)} {at(m - 5, 3)} "
                f"{at(m - 3.4, 5.6)}C{at(m - 2, 7.6)} {at(m + 2, 7.6)} "
                f"{at(m + 3.4, 5.6)}C{at(m + 5, 3)} {at(m + 1, 2)} "
                f"{at(m + 2, 0)}L{x1} {y1}")
    d = "".join((knob(25.7, 4, 25.7, 24, 1), knob(46.3, 4, 46.3, 24, -1),
                 knob(25.7, 24, 25.7, 44, -1), knob(46.3, 24, 46.3, 44, 1),
                 knob(5, 24, 25.7, 24, 1), knob(25.7, 24, 46.3, 24, -1),
                 knob(46.3, 24, 67, 24, 1)))
    return plate() + path(d, DEEP, 1.8)


def marks():
    out = plate()
    for x, y in ((18, 14), (54, 14), (18, 34), (54, 34)):
        out += path(f"M{x - 4} {y}h8M{x} {y - 4}v8", RED, 1.8)
    return out + path("M36 4V20", RED, 1.6) + disc(36, 24, 5.5, RED,
                                                   more='opacity=".3"') \
        + disc(36, 24, 2.2, RED)


def move():
    return (ell(9, 27, ghost=True) + ell(43, 8)
            + path("M28 27L38 20", width=2) + arrow(39, 19.2, -35))


def rotate():
    return (ell(9, 25, ghost=True) + ell(47, 9, "rotate(35)")
            + path("M20 19A18 18 0 0 1 40 11", width=2) + arrow(41, 11.2, 5)
            + disc(36, 38, 2.2, "@text"))


def scaling():
    return (ell(12, 28, ghost=True, scale=.85) + ell(12, 5, scale=2.5)
            + path("M54 34L62 42", width=2) + arrow(62.5, 42.5, 45))


def centre():
    return (rect(14, 8, 44, 32, "none", 0, "@soft", 1.4,
                 'stroke-dasharray="3 3"') + ell(14, 8, scale=2.3)
            + path("M36 14V34M26 24H46", TIP, 2.2)
            + disc(36, 24, 3.6, "none", TIP, 2.2))


def tile():
    return "".join(ell(8 + 21 * i, 4.5 + 14.5 * j, scale=.8,
                       ghost=bool(i or j)) for i in range(3)
                   for j in range(3)).replace("@soft", "@accent")


def scatter():
    spots = ((8, 6, 0), (34, 14, 40), (60, 5, 75), (12, 37, -30),
             (36, 32, 10), (57, 42, -75))
    return "".join(ell(x, y, f"rotate({a})", scale=.68)
                   for x, y, a in spots)


def direction():
    return (plate() + rect(5.6, 15, 32, 18, DEEP) + disc(37, 24, 9, DEEP)
            + bit(37, 24, 8.4)
            + path("M32.5 25.500a4.700 4.700 0 1 1 7.500 2.300", WAY, 1.6)
            + arrow(38.8, 29, 135, WAY, 3.2)
            + path("M50 24H59", DARK, 2.4) + arrow(60, 24, 0, DARK, 5))


def reverse():
    way = "M12 33C22 5 48 45 60 14"
    return (path(way, width=2.4) + arrow(60.8, 11.8, -68, size=5)
            .replace("@accent", "@soft") + arrow(11.4, 35, 111, size=6.5)
            + disc(36, 24.7, 2, "@accent"))


def difference():
    return (path("M39.500 11A15 15 0 1 0 39.500 37A15 15 0 0 1 39.500 11z",
                 width=2, fill="@accent", more='fill-opacity=".35"')
            + disc(47, 24, 15, "none", "@soft", 1.5,
                   'stroke-dasharray="3 3"'))


def common():
    return (disc(27, 24, 15, "none", "@soft", 1.5, 'stroke-dasharray="3 3"')
            + disc(45, 24, 15, "none", "@soft", 1.5,
                   'stroke-dasharray="3 3"')
            + path("M36 12A15 15 0 0 1 36 36A15 15 0 0 1 36 12z", width=2,
                   fill="@accent", more='fill-opacity=".35"'))


def relief():
    hills = "V30C14 28 17 14 25 14S35 27 42 26S51 19 56 20S63 26 67 26V44"
    out = area("M5 44" + hills + "z", WOOD)
    for d, tone in ((6, "#cfa569"), (12, "#ba8e52")):
        out += path(f"M5 {30 + d}C14 {28 + d} 17 {14 + d} 25 {14 + d}S35 "
                    f"{27 + d * .9} 42 {26 + d * .9}S51 {19 + d} 56 {20 + d}"
                    f"S63 {26 + d * .9} 67 {26 + d * .9}", tone, 1.3)
    return (out + path("M5 44" + hills + "z", EDGE, 1.2)
            + mill(42, 26, 6, 2))


def halftone():
    out = plate("#f3e2c4")
    for i in range(11):
        for j in range(7):
            x, y = 9.5 + 5.3 * i, 8 + 5.35 * j
            d = math.hypot(x - 28, (y - 20) * 1.1)
            r = max(.45, 2.7 - d * .075)
            out += disc(x, y, r, DARK)
    return out


def burn():
    out = plate("#f0d3a2")
    for j in range(9):
        y = 8 + 4 * j
        for i in range(14):
            x = 9 + 3.9 * i
            d = math.hypot((x - 36) / 1.25, y - 24)
            o = max(.06, min(1, (17.5 - d) / 9))
            out += path(f"M{x:.1f} {y}h3.9", "#4a2508", 2.6,
                        more=f'stroke-opacity="{o:.2f}"')
    return out


def vcarve():
    out = plate()
    for x in (15, 40):  # a letter: two slopes meet at its middle
        out += area(f"M{x} 10H{x + 6}L{x + 10} 28L{x + 14} 10H{x + 17}"
                    f"L{x + 11} 38H{x + 7}z", DEEP)
        out += area(f"M{x + 3} 10H{x + 6}L{x + 10} 28L{x + 9} 34z", DARK)
    return out + path("M18 10L24 33L30.5 10", WAY, 1.1, "none", "3 3") \
        + bit(30.5, 10)


def voronoi():
    out = plate()
    for x, y, r in ((18, 14, 5), (19, 34, 5), (38, 24, 7), (56, 14, 4.5),
                    (56, 35, 4.5)):
        out += disc(x, y, r, DEEP)
    return out + path("M5 24H24L31 12V4M24 24L31 36V44M47 4V44M47 24H67",
                      WAY, 1.4) + bit(24, 24)


def sketch():
    rnd, pts = random.Random(4), []
    for i in range(150):
        a, k = rnd.uniform(0, 6.283), rnd.random() ** .45
        x, y = math.cos(a) * k, math.sin(a) * k
        if x + y < rnd.uniform(-1.1, .7) and rnd.random() < .72:
            x, y = abs(x), abs(y)
        pts.append((36 + 18 * x, 24 + 17 * y))
    return (rect(5, 4, 62, 40, "@panel", 3, "@line")
            + path(line(pts), "@text", .7) + disc(36, 24, 18, "none",
                                                  "@text", 1))


def function():
    pts = [(8 + i * .56, 24 - 15 * math.sin(i * .126)
            * math.exp(-i * .012)) for i in range(100)]
    return (path("M8 5V43M8 24H66", "@soft", 1.4) + arrow(8, 4, -90, "@soft",
                                                          3.6)
            + arrow(67, 24, 0, "@soft", 3.6) + path(line(pts), width=2.4))


def hilbert(n=16, size=38):
    pts = []
    for d in range(n * n):
        x = y = 0
        t, s = d, 1
        while s < n:
            rx = 1 & (t // 2)
            ry = 1 & (t ^ rx)
            if ry == 0:
                if rx == 1:
                    x, y = s - 1 - x, s - 1 - y
                x, y = y, x
            x, y, t, s = x + s * rx, y + s * ry, t // 4, s * 2
        pts.append((36 - size / 2 + x * size / (n - 1),
                    5 + y * size / (n - 1)))
    return path(line(pts), width=1.2)


def spirograph():
    pts = [(36 + 2.35 * (5.7 * math.cos(t / 30) + 2.9 * math.cos(
        5.7 / 1.9 * t / 30 * 1.1)), 24 + 2.35 * (5.7 * math.sin(t / 30)
                                             - 2.9 * math.sin(
        5.7 / 1.9 * t / 30 * 1.1))) for t in range(1886)]
    return path(line(pts), width=.9)


def zigzag():
    d = "M10 8" + "".join(f"L{62 if i % 2 == 0 else 10} {8 + 5.3 * i:.1f}"
                          f"L{62 if i % 2 == 0 else 10} {13.3 + 5.3 * i:.1f}"
                          for i in range(6)) + "L62 39.8"
    return path(d, width=2)


def music():
    return (path("M7 12H65M7 20H65M7 28H65M7 36H65", "@soft", 1)
            + path("M25 34V13L47 9V30", width=2.6)
            + path("M25 18L47 14", width=2.6)
            + '<ellipse cx="20.5" cy="34.500" rx="5" ry="3.800" '
              'fill="@accent"/><ellipse cx="42.500" cy="30.500" rx="5" '
              'ry="3.800" fill="@accent"/>')


BEND = [(12, 38), (15, 26), (23, 16), (36, 11), (49, 14), (58, 23), (61, 36)]


def arcfit():
    return (path(line(BEND), "@soft", 1.4, dash="2.5 3")
            + path("M12 38A24.600 25.500 0 0 1 61 36", width=2.8)
            + "".join(disc(x, y, 2, "@bg", "@soft") for x, y in BEND))


def linearize():
    return (path("M12 38A24.600 25.500 0 0 1 61 36", "@soft", 1.4,
                 dash="2.5 3") + path(line(BEND), width=2.4)
            + "".join(disc(x, y, 2.6, "@panel", "@accent", 1.7)
                      for x, y in BEND))


def closing():
    return (path("M46 12H22L12 26L24 39H52L61 25", width=2.6)
            + path("M46 12L61 25", TIP, 2.6, dash=".1 4.6")
            + "".join(disc(x, y, 3, "@panel", TIP, 1.8)
                      for x, y in ((46, 12), (61, 25))))


def flat():
    return (path("M8 14C16 2 20 26 30 14S44 4 50 14S60 20 64 12", "@soft",
                 1.6, dash="2.5 3")
            + path("M36 20V29", width=2) + arrow(36, 31, 90)
            + path("M8 38H64", width=2.8))


def knife():
    return (path("M10 38H46V9", "@soft", 1.4, dash="2.5 3")
            + path("M10 38H50A7 7 0 0 0 46 30V9", width=2.4)
            + area("M46 9l5.5-5v15z", STEEL,
                   f'stroke="{INK}" stroke-width="1"')
            + arrow(28, 38, 0, size=4.5))


def document():
    return (path("M20 4H43L54 14V44H20z", "@soft", 1.8, "@panel")
            + path("M43 4V14H54", "@soft", 1.8)
            + path("M26 20H42M26 26H36", "@soft", 1.6)
            + path("M32 35l5 5 11-13", width=3.2))


def slices():
    out = ""
    for y in range(-16, 18, 5):
        rx = math.sqrt(19.5 ** 2 - y * y)
        out += (f'<ellipse cx="36" cy="{24 - y}" rx="{rx:.1f}" '
                f'ry="{rx * .27:.1f}" fill="{WOOD}" stroke="{DEEP}" '
                'stroke-width="1.1"/>')
    return out


def solid():
    # staircase of the roughing on the left, finished on the right
    return (area("M5 44V36H11V30H16V24H21V18H27V13H36V44z", "#cfa569")
            + area("M36 13C48 13 52 34 67 36V44H36z", WOOD)
            + path("M5 44V36H11V30H16V24H21V18H27V13H36C48 13 52 34 67 36"
                   "V44z", EDGE, 1.3)
            + '<g transform="translate(54.500 26)">'
            + area("M-3.500 -23h7V-3.500a3.500 3.500 0 0 1 -7 0z", TIP,
                   'stroke="#8a3f00" stroke-width="1"')
            + path("M-3.500 -5L3.500 -10M-3.500 -11L3.500 -16", "#8a3f00",
                   1.1) + "</g>")


def loopway():
    way = [(18, 13), (54, 13), (54, 35), (18, 35), (18, 13)]
    return (plate() + path(line(way, True), DEEP, 10)
            + path(line(loops(way, 3.6, 4.4)), WAY, .9))


def loopdown():
    pts = [(12 + t * .072 + 5 * math.cos(t / 10),
            20 + t * .034 + 3 * math.sin(t / 10)) for t in range(0, 540)]
    return (block(14) + area("M5.6 14.600H60V42L5.6 26z", DEEP)
            + path(line(pts), WAY, 1.2) + mill(54, 38, 7, 2))


def other():
    return plate() + path("M20 34C24 8 44 40 52 14", DEEP, 4) \
        + bit(52, 14)


ART = {
 "Profile": profile, "Pocket": pocket, "Cut": cut, "Drill": drill,
 "V-Carve": vcarve, "Voronoi": voronoi,
 "Tabs": tabs, "Offset": offset, "Island": island, "Flatten": flatten,
 "Helical": helical, "Trochoidal": trochoidal, "Rotary turn": turning,
 "SimpleLine": straight, "SimpleRectangle": rectangle, "SimpleArc": arc,
 "SimpleDrill": single, "Text": text, "Box": fingers, "Bowl": bowl,
 "involuteGear": wheel, "Jigsaw": jigsaw,
 "Marker for manual drilling": marks,
 "SimpleTranslate": move, "SimpleRotate": rotate, "Scaling": scaling,
 "Center": centre, "Tile": tile, "Random": scatter, "Direction": direction,
 "Reverse": reverse, "Difference": difference, "Intersection": common,
 "Heightmap": relief, "Halftone": halftone, "Pyrograph": burn,
 "Sketch": sketch, "Function": function, "Hilbert": hilbert,
 "Spirograph": spirograph, "Zig-Zag": zigzag, "Midi2CNC": music,
 "ArcFit": arcfit, "Linearize": linearize, "ClosePath": closing,
 "FlatPath": flat, "DragKnife": knife, "Inkscape": document,
 "Slice Mesh": slices, "stl3DSlicer": solid, "Trochoid_Path": loopway,
 "Trochoidal 3D": loopdown,
}


# --- cutters, drawn from their own figures
def cutter(c, w, h, sizes=False):
    """Lying, tip on the right. With sizes: diameter and angle written"""
    d, kind = max(.01, float(c["diameter"])), c["kind"]
    shank = 3.175 if d <= 3.175 else 6.0
    room = h * (.5 if sizes else .8)
    k = room / max(shank, d)  # pixels for 1 mm
    S, r, y = shank * k / 2, max(d * k / 2, .7), h / 2
    end = w - (max(h * .62, 52) if sizes else 2)
    edge = max(.8, h / 60)
    tone = ('<linearGradient id="s" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0" stop-color="#8493a3"/>'
            '<stop offset=".3" stop-color="#f2f5f8"/>'
            '<stop offset="1" stop-color="#75838f"/></linearGradient>')
    line_ = f'stroke="{INK}" stroke-width="{edge:.2f}" ' \
            'stroke-linejoin="round"'
    out = [tone]
    if kind == library.VBIT:
        half = math.radians(min(max(c["angle"], 5), 175) / 2)
        r = min(r, S)
        a = max(end - (S - r) / math.tan(half), w * .22)
        out.append(area(line([(2, y - S), (a, y - S), (end, y - r),
                              (end, y + r), (a, y + S), (2, y + S)], True),
                        "url(#s)", line_))
        # the flat ground along half of the bit
        b = max(4, a - (end - a) * .35 - S)
        out.append(area(f"M{b:.2f} {y:.2f}Q{b + S * .3:.2f} {y - S:.2f} "
                        f"{min(a, b + S):.2f} {y - S:.2f}L{a:.2f} "
                        f"{y - S:.2f}L{end:.2f} {y - r:.2f}V{y:.2f}z",
                        "#dfe6ed", line_))
    else:
        tip = {library.DRILL: r * .6, library.BALL: r}.get(kind, 0)
        long = min(max(r * 7, w * .2), (end - 2) * .62)
        a = end - long
        neck = min(abs(S - r) * .9, w * .1)
        out.append(area(line([(2, y - S), (a - neck, y - S), (a, y - r),
                              (a, y + r), (a - neck, y + S), (2, y + S)],
                             True), "url(#s)", line_))
        body = f"M{a:.2f} {y - r:.2f}H{end - tip:.2f}"
        if kind == library.DRILL:
            body += f"L{end:.2f} {y:.2f}L{end - tip:.2f} {y + r:.2f}"
        elif kind == library.BALL:
            body += f"A{r:.2f} {r:.2f} 0 0 1 {end - tip:.2f} {y + r:.2f}"
        else:
            body += f"V{y + r:.2f}"
        gold = "#e8b04a" if kind != library.DRILL else "#c3ccd6"
        out.append(area(body + f"H{a:.2f}z", gold, line_))
        # the flutes: helices seen from the side
        if r > 1.4:
            half = r * (2.6 if kind == library.DRILL else 2.1)
            step = max(2 * half / max(1, int(c["flutes"])), r * .75)
            at = a - half
            while at < end - tip:
                pts = [(at + half * t / 12, y - r * math.cos(
                    math.pi * t / 12)) for t in range(13)]
                pts = [p for p in pts if a <= p[0] <= end - tip]
                if len(pts) > 1:
                    out.append(path(line(pts), INK, max(.9, r * .16)))
                at += step
    if sizes:
        x, small = end + h * .1, f'font-size="{max(h * .15, 12):.1f}" ' \
            'font-family="Segoe UI, DejaVu Sans, sans-serif" fill="@text"'
        text_ = N(f"Ø {d:g}")
        out.append(path(f"M{end + 3} {y - r:.2f}H{x + 5:.2f}M{end + 3} "
                        f"{y + r:.2f}H{x + 5:.2f}", "@accent", 1.4))
        out.append(f'<text x="{x:.1f}" y="{y - max(r, 1) - h * .06:.1f}" '
                   f'{small}>{text_}</text>')
        if kind == library.VBIT:
            angle = N(f"{c['angle']:g}°")
            out.append(f'<text x="{x:.1f}" y="'
                       f'{y + max(r, 1) + max(h * .19, 13):.1f}" {small}>{angle}'
                       '</text>')
    return "".join(out)


# --- on the screen
def render(body, w, h, size, ratio=2.0):
    """A pixmap of the size asked, w and h are those of the drawing"""
    for k, v in theme.colors.items():
        body = body.replace(f'"@{k}"', f'"{v}"')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" '
           f'viewBox="0 0 {w} {h}">{body}</svg>')
    pix = QPixmap(QSize(round(size.width() * ratio),
                        round(size.height() * ratio)))
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(pix.rect()))
    p.end()
    pix.setDevicePixelRatio(ratio)
    return pix


class Picture(QWidget):
    """Drawn again by itself when the theme changes"""

    def __init__(self, body, w, h, size, tile=False):
        super().__init__()
        self.body, self.w, self.h, self.tile = body, w, h, tile
        self.done = None
        self.setFixedSize(size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_(self, body):
        self.body, self.done = body, None
        self.update()

    def paintEvent(self, _ev):
        key = theme.colors["bg"], self.devicePixelRatioF()
        if self.done != key:
            body = self.body
            if self.tile:
                body = rect(.5, .5, self.w - 1, self.h - 1, "@bg", 5,
                            "@line", 1) + body
            self.pix = render(body, self.w, self.h, self.size(), key[1])
            self.done = key
        QPainter(self).drawPixmap(0, 0, self.pix)


def scene(tool):
    """The picture of a tool of the engine, a little inside its tile"""
    return f'<g transform="translate(3 2) scale({66 / W:.4f})">' \
        + ART.get(tool, other)() + "</g>"


def picture(tool, size=QSize(72, 48)):
    return Picture(scene(tool), W, H, size, tile=True)


ICON = QSize(56, 18)
kept = {}


def icons(w):
    """A list or a box that shows cutters"""
    w.setIconSize(ICON)
    return w


def icon(c):
    """A cutter in a list. Same drawing on both themes"""
    key = c["kind"], c["diameter"], c["angle"], c["flutes"]
    if key not in kept:
        kept[key] = QIcon(render(cutter(c, 56, 18), 56, 18, ICON, 3.0))
    return kept[key]


def cutterPicture(c, size=ICON, sizes=False):
    w, h = size.width(), size.height()
    return Picture(cutter(c, w, h, sizes), w, h, size)


class Scheme(Picture):
    """The dimensioned drawing of the open tool"""

    def __init__(self):
        from . import scheme
        super().__init__("", scheme.W, scheme.H, QSize(scheme.W, scheme.H),
                         tile=True)
        self.draw, self.tool, self.active = scheme.draw, None, ""

    def set_(self, tool):
        self.tool, self.active = tool, ""
        self.setVisible(self.draw(tool) is not None)
        self.update()

    def light(self, name):
        self.active = name
        self.update()

    def paintEvent(self, ev):
        body = self.tool and self.draw(self.tool, self.active)
        if body and body != self.body:
            self.body, self.done = body, None
        super().paintEvent(ev)


# --- machines: a bench of the right proportions, not a portrait
BENCH = QSize(60, 44)
SHUT = {"cubiko"}  # in a case


def bench(m, w, h):
    x, y, z = (float(m[a]) for a in "xyz")
    big = max(x, y, z * 1.6)
    X, Y, Z = (max(v / big, .28) for v in (x, y, z * 1.6))
    a, b = math.cos(math.radians(24)), math.sin(math.radians(24))
    lean = b * (X + Y) + .56 + Z * .95
    k = min((w - 6) / (a * (X + Y) + .16), (h - 6) / lean)
    ox = w / 2 + (Y - X) * a * k / 2
    oy = h - 3 - .12 * k

    def at(u, v, t=0.0):
        return (ox + (u - v) * a * k, oy - (u + v) * b * k - t * k)

    def face(color, *pts):
        return area(line([at(*p) for p in pts], True), color,
                    f'stroke="{INK}" stroke-width="{max(.6, k / 90):.2f}" '
                    'stroke-linejoin="round"')

    def bar(u0, v0, t0, u1, v1, t1, tones=("#c9d2dc", "#93a0ae", "#77848f")):
        return (face(tones[0], (u0, v0, t1), (u1, v0, t1), (u1, v1, t1),
                     (u0, v1, t1))
                + face(tones[1], (u0, v0, t0), (u1, v0, t0), (u1, v0, t1),
                       (u0, v0, t1))
                + face(tones[2], (u0, v0, t0), (u0, v1, t0), (u0, v1, t1),
                       (u0, v0, t1)))
    top = .22 + Z * .95
    wood = WOOD, "#c1935a", "#a87c46"
    out = bar(0, 0, -.12, X, Y, 0) + bar(.1 * X, .12 * Y, 0, .9 * X, .7 * Y,
                                         .06, wood)
    g = .56 * Y  # the gantry
    out += bar(X * .93, g, 0, X, g + .12, top)
    out += bar(0, g, top - .2, X, g + .1, top)
    c = .5 * X
    dark = "#6b7785", "#4b5662", "#39434e"
    out += bar(c - .1, g - .1, top - .34, c + .1, g, top + .06)
    out += bar(c - .06, g - .2, top - .42, c + .06, g - .1, top + .12, dark)
    x0, y0 = at(c, g - .15, top - .42)
    out += path(f"M{x0:.1f} {y0:.1f}V{y0 + .16 * k:.1f}", TIP,
                max(1.4, k / 36))
    out += bar(0, g, 0, X * .07, g + .12, top)
    if m.get("id") in SHUT:
        t = top + .16
        edge = f'stroke="@accent" stroke-width="{max(1, k / 60):.1f}" ' \
            'stroke-linejoin="round" fill-opacity=".13"'
        for pts in (((0, 0, 0), (X, 0, 0), (X, 0, t), (0, 0, t)),
                    ((0, 0, 0), (0, Y, 0), (0, Y, t), (0, 0, t)),
                    ((0, 0, t), (X, 0, t), (X, Y, t), (0, Y, t))):
            out += area(line([at(*p) for p in pts], True), "@accent", edge)
    return out


def benchIcon(m):
    w, h = BENCH.width(), BENCH.height()
    return QIcon(render(bench(m, w, h), w, h, BENCH, 3.0))
