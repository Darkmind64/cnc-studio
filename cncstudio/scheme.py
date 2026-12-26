# SPDX-License-Identifier: GPL-2.0-only
"""Dimensioned drawings: what each value of a CAM tool measures. The one
being filled is lit. Not to scale, the values are those typed in."""
import html
import math

from . import art
from .art import (DEEP, WAY, area, arrow, bit, disc, line, loops, mill, path,
                  rect)
from .i18n import N

W, H = 372, 140


class Dims:
    """Draws the dimensions, with the values of the tool"""

    def __init__(self, tool, active):
        self.tool, self.active, self.names = tool, active, set()

    def text(self, name):
        v = self.tool[name]
        if v in ("", None):
            return "auto"
        try:
            return N(f"{float(v):g}")
        except (TypeError, ValueError):
            return html.escape(str(v)[:14])

    def color(self, name):
        self.names.add(name)
        return art.TIP if name == self.active else "@text"

    def label(self, name, x, y, anchor="middle", before="", after=""):
        on = name == self.active
        size = 7.6 * len(before + self.text(name) + after) + 6
        left = x - size * dict(start=0, middle=.5, end=1)[anchor] \
            + dict(start=-3, middle=0, end=3)[anchor]
        # readable over the wood too
        return (rect(round(left, 1), y - 12, round(size, 1), 16, "@bg", 4,
                     more='fill-opacity=".82"') + f'<text x="{x}" y="{y}" font-size="13" text-anchor="{anchor}"'
                f' font-family="Segoe UI, DejaVu Sans, sans-serif" '
                f'font-weight="{700 if on else 400}" '
                f'fill="{self.color(name)}">{before}{self.text(name)}{after}'
                "</text>")

    def __call__(self, name, x0, y0, x1, y1, at=None, anchor="middle",
                 before="", after=""):
        """A line with an arrow at each end, and the value"""
        c = self.color(name)
        w = 2.4 if name == self.active else 1.3
        a = math.degrees(math.atan2(y1 - y0, x1 - x0))
        out = path(f"M{x0} {y0}L{x1} {y1}", "@bg", w + 3) \
            + path(f"M{x0} {y0}L{x1} {y1}", c, w)
        if math.hypot(x1 - x0, y1 - y0) > 13:
            k = math.radians(a)
            u, v = 5 * math.cos(k), 5 * math.sin(k)
            out += arrow(x1 - u, y1 - v, a, c, 5) \
                + arrow(x0 + u, y0 + v, a + 180, c, 5)
        if at is None:
            at = ((x0 + x1) / 2, (y0 + y1) / 2 - 6) if abs(y1 - y0) < 8 \
                else (max(x0, x1) + 7, (y0 + y1) / 2 + 5)
            if abs(y1 - y0) >= 8:
                anchor = "start"
        return out + self.label(name, *at, anchor, before, after)

    def point(self, nx, ny, x, y, tx, ty, anchor="start"):
        """A place given by its X and its Y"""
        on = self.active in (nx, ny)
        return (disc(x, y, 4.5, art.TIP if on else "@accent")
                + self.label(nx, tx, ty, anchor, "X ")
                + self.label(ny, tx, ty + 16, anchor, "Y "))


def ground(y=44, x0=20, x1=352):
    return rect(x0, y, x1 - x0, H - y - 6, art.WOOD, 3, art.EDGE)


def rule(x0, y0, x1, y1):
    return path(f"M{x0} {y0}L{x1} {y1}", "@soft", 1, dash="3 3")


def cut(d):
    out = ground() + area("M120 44h84v72h-84z", DEEP)
    for y in (68, 92, 116):
        out += path(f"M121 {y}h82", WAY, 1.1, dash="3 3")
    return (out + mill(180, 92, 26, 4)
            + d("stepz", 104, 44, 104, 68, (96, 61), "end")
            + d("depth", 222, 44, 222, 116, (230, 85), "start", "Z ")
            + path("M222 44h60", "@soft", 1)
            + d.label("surface", 288, 38, "start", "Z ")
            + d.label("feed", 212, 22, "start", "→ ", " mm/min")
            + d.label("feedz", 160, 22, "end", "↓ ", " mm/min"))


def drill(d):
    hole = "M{0} 44h20v58l-10 9 -10 -9z"
    out = ground() + "".join(area(hole.format(x), DEEP)
                             for x in (70, 160, 250))
    out += mill(170, 88, 20, 4, True)
    if d.tool["mode"] in ("spacing", "spacing centered"):
        out += d("distance", 80, 30, 260, 30, (120, 24))
    elif d.tool["mode"] == "count":
        out += d.label("number", 80, 30, "middle", "× ")
    return (out + d("peck", 56, 44, 56, 66, (48, 60), "end")
            + d("depth", 284, 44, 284, 111, None, "start", "Z "))


def axes(x=40, y=116):
    return (path(f"M{x} {y}H340M{x} {y}V14", "@soft", 1.2)
            + arrow(340, y, 0, "@soft", 4) + arrow(x, 14, -90, "@soft", 4)
            + f'<text x="348" y="{y + 5}" font-size="12" fill="@soft">X'
              f'</text><text x="{x - 14}" y="20" font-size="12" '
              'fill="@soft">Y</text>')


def segment(d):
    return (axes() + path("M100 82L250 40", width=3)
            + d.point("xstart", "ystart", 100, 82, 110, 86)
            + d.point("xend", "yend", 250, 40, 262, 38) + depth(d))


def depth(d):
    """Small cut on the side, for the shapes drawn from above"""
    return "" if "depth" not in d.tool.values else \
        d.label("depth", 330, 106, "end", "↧ ")


def rectangle(d):
    r = 18
    return (axes() + path(art.box(100, 34, 150, 62, r), width=3)
            + rule(100, 96, 100, 80) + rule(100, 96, 118, 96)
            + d.point("xstart", "ystart", 100, 96, 92, 88, "end")
            + d.point("xend", "yend", 250, 34, 262, 30)
            + path("M232 52L245 39", d.color("radius"), 1.6)
            + disc(232, 52, 2, d.color("radius"))
            + d.label("radius", 226, 64, "end", "R ") + depth(d))


def arc(d):
    cx, cy, r = 170, 92, 66

    def on(a, k=1.0):
        t = math.radians(a)
        return cx + k * r * math.cos(t), cy - k * r * math.sin(t)
    pts = [on(a) for a in range(20, 151, 5)]
    x0, y0 = on(20)
    x1, y1 = on(150)
    return (axes() + rule(cx, cy, cx + 90, cy) + rule(cx, cy, x1, y1)
            + rule(cx, cy, x0, y0) + path(line(pts), width=3)
            + d("radius", cx, cy, *(round(v, 1) for v in on(85)),
                (cx + 12, cy - 36), "start", "R ")
            + d.point("xcenter", "ycenter", cx, cy, cx - 12, cy + 2, "end")
            + d.label("startangle", x0 + 10, y0 + 2, "start", "", "°")
            + d.label("endangle", x1 - 10, y1, "end", "", "°") + depth(d))


def hole(d):
    out = ground(56) + area("M160 56h24v44l-12 10 -12 -10z", DEEP) \
        + mill(172, 84, 24, 4, True)
    return (out + d("safeZforG0", 214, 22, 214, 56, None, "start", "Z ")
            + d("depth", 214, 56, 214, 110, None, "start", "Z ")
            + d("peck", 144, 56, 144, 78, (136, 72), "end")
            + d.label("x", 40, 28, "start", "X ")
            + d.label("y", 40, 46, "start", "Y ")
            + d.label("drillFeed", 154, 22, "end", "↓ ", " mm/min"))


def tabs(d):
    out = ground() + area("M60 44h250v72h-250z", DEEP) \
        + rect(150, 88, 70, 28, art.WOOD, 0, art.TIP, 1.6)
    return (out + d("dx", 150, 78, 220, 78)
            + d("thick", 236, 88, 236, 116)
            + d.label("ntabs", 42, 30, "start", "× ")
            + (d("z", 92, 44, 92, 88, None, "start", "Z ")
               if d.tool["z"] not in ("", None) else ""))


def surfacing(d):
    out = axes(40, 120) + rect(90, 30, 170, 74, art.WOOD, 2, art.EDGE)
    out += path("M100 42H250V58H100V74H250V90H130", DEEP, 1.5) + bit(130, 90,
                                                                     9)
    return (out + d("FlatWidth", 90, 20, 260, 20, (175, 15))
            + d("FlatHeight", 272, 30, 272, 104)
            + d.point("XStart", "YStart", 90, 104, 82, 92, "end")
            + d.label("FlatDepth", 340, 108, "end", "↧ "))


def helix(d):
    pts = [(180 + 24 * math.cos(t / 10), 44 + t * .222 + 6
            * math.sin(t / 10)) for t in range(0, 314)]
    out = ground() + area("M140 44h80v76h-80z", DEEP) \
        + path(line(pts), WAY, 1.8) + mill(204, 42, 30, 4)
    return (out + d("CutDiam", 140, 129, 220, 129, (132, 132), "end", "Ø ")
            + d("Pitch", 122, 60, 122, 74, (114, 71), "end")
            + d("Depth", 244, 44, 244, 120, None, "start", "Z "))


def trochoid(d):
    pts = loops([(90, 72), (210, 72)], 18, 16)
    out = rect(20, 24, 332, 96, art.WOOD, 3, art.EDGE) + area(
        "M20.6 40H210a32 32 0 0 1 0 64H20.600z", DEEP)
    return (out + path(line(pts), WAY, 1.4) + bit(*pts[-1], 13)
            + d("dia", 262, 54, 262, 90, None, "start", "Ø ")
            + d("rdoc", 122, 114, 138, 114, (146, 118), "start"))


def turning(d):
    out = rect(14, 40, 20, 80, art.STEEL, 3, art.INK) \
        + rect(34, 62, 120, 36, "#d3a869", 0, art.EDGE) \
        + rect(154, 44, 150, 72, art.WOOD, 2, art.EDGE) + mill(142, 62, 22, 4)
    return (out + d("StockLeng", 34, 130, 304, 130, (320, 134), "start")
            + d("ReduceDepth", 60, 44, 60, 62, (68, 57), "start")
            + rule(34, 44, 154, 44)
            + d.label("PassDepth", 184, 30, "start", "↧ ")
            + d.label("Stepover", 124, 26, "end", "← "))


def letters(d):
    out = rect(20, 20, 332, 104, art.WOOD, 3, art.EDGE)
    a = "M90 100L112 44L134 100M98 82H126"
    b = "M154 44V100H172a15 15 0 0 0 0-30H154M154 44H168a13 13 0 0 1 0 26"
    c = "M236 55a24 28 0 1 0 0 34"
    return (out + path(a + b + c, DEEP, 9) + path(a + b + c, WAY, 1)
            + d("FontSize", 66, 44, 66, 100, (58, 76), "end")
            + rule(66, 44, 112, 44) + rule(66, 100, 90, 100)
            + d.label("Depth", 330, 76, "end", "↧ "))


def crate(d):
    out = (area("M90 40L180 64V128L90 104z", "#d3a869")
           + area("M270 40L180 64V128L270 104z", art.WOOD)
           + area("M90 40L180 16L270 40L180 64z", art.DARK)
           + area("M104 40L180 20L256 40L180 60z", DEEP))
    for i in range(5):
        y = 64 + 12.8 * i
        out += area(f"M180 {y}l-14 -3.700v12.800l14 3.700z", art.WOOD) \
            if i % 2 else area(f"M180 {y}l14 -3.700v12.800l-14 3.700z",
                               "#c1935a")
    return (out + d("dx", 90, 116, 172, 138, (118, 138), "end")
            + d("dy", 188, 138, 270, 116, (242, 138), "start")
            + d("dz", 284, 40, 284, 104)
            + d.label("nz", 180, 12, "middle", "⋮ "))


def bowl(d):
    return (ground(40) + area("M96 40A78 78 0 0 0 252 40z", DEEP)
            + path("M96 40A78 78 0 0 0 252 40", art.DARK, 1.6)
            + d("D", 96, 28, 252, 28, None, "middle", "Ø "))


def gear(d):
    pts, n = [], 16
    for i in range(n):
        a = 2 * math.pi * i / n
        for t, r in ((-.13, 48), (-.06, 60), (.06, 60), (.13, 48)):
            pts.append((130 + r * math.cos(a + t), 70 + r * math.sin(a + t)))
    try:
        size = N(f"{float(d.tool['m']) * float(d.tool['Z']):g}")
    except (TypeError, ValueError):
        size = "?"
    return (area(line(pts, True), art.WOOD, f'stroke="{art.EDGE}"')
            + disc(130, 70, 54, "none", "@accent", 1.4,
                   'stroke-dasharray="4 3"')
            + disc(130, 70, 10, "@bg", art.EDGE)
            + d.label("Z", 214, 50, "start", "Z = ")
            + d.label("m", 214, 72, "start", "m = ")
            + path("M184 70h22", "@accent", 1.4)
            + f'<text x="214" y="94" font-size="13" fill="@accent">Ø {size}'
              "</text>")


def puzzle(d):
    inner = art.jigsaw()
    return (f'<g transform="translate(108 14) scale(2.400)">{inner}</g>'
            + d("width", 120, 130, 269, 130, (278, 134), "start")
            + d("height", 288, 24, 288, 119)
            + d.label("piece_count", 100, 76, "end", "× "))


def ell(x, y, more="", ghost=False):
    return art.ell(x, y, more, ghost, 3.4)


def move(d):
    return (axes() + ell(66, 64, ghost=True) + ell(236, 30)
            + rule(66, 112, 66, 126) + rule(236, 78, 236, 126)
            + d("xinc", 66, 126, 236, 126, (150, 121))
            + d("yinc", 316, 30, 316, 64, None)
            + rule(298, 30, 316, 30) + rule(128, 64, 316, 64)
            + d.label("nbrepeat", 170, 40, "middle", "× "))


def turn(d):
    return (axes() + ell(196, 60) + ell(196, 60, "rotate(-58 -76 40)", True)
            + rule(120, 100, 250, 100) + rule(120, 100, 190, -6)
            + path("M176 100A56 56 0 0 0 150 53", d.color("alpha"), 2)
            + arrow(151, 54, 212, d.color("alpha"), 5)
            + d.label("alpha", 186, 84, "start", "", "°")
            + d.point("xcenter", "ycenter", 120, 100, 110, 88, "end")
            + d.label("nbrepeat", 330, 40, "end", "× "))


def grid(d):
    out = "".join(art.ell(90 + 74 * i, 20 + 40 * j, "", bool(i or j), 2.4)
                  for i in range(3) for j in range(3))
    return (out + rule(90, 20, 90, 8) + rule(164, 20, 164, 8)
            + d("dx", 90, 11, 164, 11, (172, 15), "start")
            + d("dy", 312, 20, 312, 60) + d.label("nx", 262, 13, "middle",
                                                  "", " ×")
            + d.label("ny", 78, 82, "end", "", " ×"))


def hilbert(d):
    return (f'<g transform="translate(94 2) scale(2.700)">{art.hilbert()}</g>'
            + d("Size", 256, 15.5, 256, 118)
            + d.label("Order", 120, 72, "end", "n = ")
            + d.label("Depth", 340, 112, "end", "↧ "))


def rosette(d):
    return (disc(130, 70, 60, "none", "@accent", 2)
            + disc(166, 70, 24, "none", "@soft", 1.6)
            + disc(152, 70, 3, art.TIP)
            + d("RadiusExternal", 130, 70, 87.6, 27.6, (76, 24), "end", "R ")
            + d("RadiusInternal", 166, 70, 183, 87, (198, 104), "start",
                "r ")
            + d("RadiusOffset", 166, 62, 152, 62, (200, 50), "start")
            + d.label("Depth", 340, 112, "end", "↧ "))


def zigzag(d):
    return (path("M80 24H270V48H80V72H270V96H80V118H270", width=2.6)
            + d("LineLen", 80, 14, 270, 14, (300, 18), "start")
            + d("Step", 286, 48, 286, 72)
            + d.label("Nlines", 66, 72, "end", "× ")
            + d.label("Depth", 340, 122, "end", "↧ "))


def relief(d):
    hills = "V84C60 78 80 44 120 44S170 88 206 84S256 60 284 62S330 84 352 86"
    return (path("M20 40H352", "@soft", 1, dash="3 3")
            + area("M20 134" + hills + "V134z", art.WOOD)
            + path("M20 84C60 78 80 44 120 44S170 88 206 84S256 60 284 62"
                   "S330 84 352 86", art.EDGE, 2) + mill(284, 62, 18, 4)
            + d("Depth", 206, 40, 206, 84, None, "start")
            + d("MaxSize", 20, 26, 250, 26))


def contour(d):
    out = rect(20, 8, 332, 126, art.WOOD, 3, art.EDGE)
    inside = d.tool["direction"] != "outside"
    k = -14 if inside else 14
    out += path(art.box(120 - k, 34 - k, 132 + 2 * k, 74 + 2 * k,
                        8 if inside else 18), DEEP, 28)
    out += path(art.box(120, 34, 132, 74, 3), "@bg", 2.4)
    out += path(art.box(120 - k, 34 - k, 132 + 2 * k, 74 + 2 * k,
                        8 if inside else 18), WAY, 1.4, dash="4 3")
    return (out + bit(252 + k, 71, 14)
            + d.label("offset", 60, 76, "middle", "+ "))


def knife(d):
    return (path("M60 112H210V20", "@soft", 1.6, dash="4 4")
            + path("M60 112H222A24 24 0 0 0 210 90V20", width=3)
            + disc(210, 60, 4, "@text") + area("M210 60l-7 40h14z", art.STEEL,
                                               f'stroke="{art.INK}"')
            + d("offset", 236, 60, 236, 100)
            + d.label("angle", 190, 102, "end", "> ", "°"))


def looped(d):
    way = [(60, 76), (300, 76)]
    out = rect(20, 24, 332, 104, art.WOOD, 3, art.EDGE) \
        + path("M60 76H300", DEEP, 60) + path(line(loops(way, 18, 16)), WAY,
                                              1.2)
    a = "trochcutdiam" if "trochcutdiam" in d.tool.values else "diam"
    out += d(a, 40, 46, 40, 106, (46, 40), "start", "Ø ")
    if a == "diam":
        out += d("ae", 172, 114, 188, 114, (196, 119), "start")
    return (out + d.label("targetDepth", 334, 72, "end", "↧ ")
            + d.label("depthIncrement", 334, 92, "end", "≡ "))


def plotted(d):
    return (axes(60, 70) + path("M80 70C110 0 140 0 170 70S230 140 260 70",
                                width=2.6)
            + d("dimX", 80, 128, 260, 128, (276, 132), "start")
            + d("dimY", 292, 18, 292, 122))


ART = {
 "Cut": cut, "Drill": drill, "SimpleLine": segment,
 "SimpleRectangle": rectangle, "SimpleArc": arc, "SimpleDrill": hole,
 "Tabs": tabs, "Flatten": surfacing, "Helical": helix,
 "Trochoidal": trochoid, "Rotary turn": turning, "Text": letters,
 "Box": crate, "Bowl": bowl, "involuteGear": gear, "Jigsaw": puzzle,
 "SimpleTranslate": move, "SimpleRotate": turn, "Tile": grid,
 "Hilbert": hilbert, "Spirograph": rosette, "Zig-Zag": zigzag,
 "Heightmap": relief, "Profile": contour, "DragKnife": knife,
 "Trochoid_Path": looped, "Trochoidal 3D": looped, "Function": plotted,
}


def draw(tool, active=""):
    """The drawing, or None. Escaped: a text may be typed in"""
    f = ART.get(tool.name)
    return f(Dims(tool, active)) if f else None
