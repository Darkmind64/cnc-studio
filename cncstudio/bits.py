# SPDX-License-Identifier: GPL-2.0-only
"""Pictures of the cutters, seen from the side, drawn from their own figures:
the outline is the profile the finished part is computed with."""
import math

from . import cutters
from .art import INK, area, line, path
from .i18n import N, T

# light, middle, dark of the metal, then the hollow of the flutes
TONES = {
    "steel": ("#f4f7fa", "#b4bfca", "#75838f", "#56626e"),
    "carbide": ("#dfe3e8", "#8f99a4", "#565f69", "#3a424b"),
    "gold": ("#ffe9ad", "#e3ab45", "#a06f1e", "#6d4a12"),
    "blue": ("#cfdcf5", "#6484bd", "#34497a", "#263557"),
}
COATED = {"mill": "gold", "down": "gold", "compress": "gold", "ball": "gold",
          "tapered": "blue", "bull": "blue", "rough": "blue",
          "drill": "steel", "spot": "gold", "centre": "steel",
          "brad": "steel", "sink": "gold", "single": "steel",
          "chamfer": "blue", "vspiral": "blue",
          "fishtail": "blue", "lollipop": "gold", "disc": "steel"}
# degrees of the helix, width of a hollow (radians)
TWIST = {"mill": (30, 1.15), "single": (24, 2.5), "down": (-30, 1.15),
         "compress": (30, 1.15), "rough": (30, .9), "bull": (35, .8),
         "ball": (30, 1.15), "tapered": (22, 1.15), "drill": (27, 1.35),
         "pcb": (32, 1.35), "brad": (27, 1.35), "spot": (22, 1.25),
         "centre": (12, 1.2), "tslot": (14, .8), "disc": (14, .8),
         "keyhole": (10, 1.2), "lollipop": (20, 1.1), "fishtail": (28, 1.15),
         "vspiral": (24, 1.2)}
RING = 3.7  # radius of the ring of a circuit board drill
PINCH = math.tan(math.radians(30))


def gradient(key, tone):
    a, b, c, _d = TONES[tone]
    return (f'<linearGradient id="{key}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{b}"/>'
            f'<stop offset=".3" stop-color="{a}"/>'
            f'<stop offset=".62" stop-color="{b}"/>'
            f'<stop offset="1" stop-color="{c}"/></linearGradient>')


def outline(c, long):
    """(distance from the tip, radius): what cuts, then the neck"""
    m, r = cutters.model(c), max(c["diameter"], .01) / 2
    if m == "brad":
        # a centre point, and two lips that cut the fibres first
        out = [(0, 0), (.75 * r, .24 * r), (.85 * r, .74 * r), (.3 * r, r)]
    else:
        out = [(h, x) for x, h in cutters.profile(c)]
    top = out[-1][1]
    long = max(long, out[-1][0])
    if m in cutters.UNDERCUT:
        n = cutters.neck(c) / 2
        out += [(long, n)] if m == "dovetail" else [(long, top), (long, n)]
        if m == "lollipop":  # the top of the ball too
            r, high = top, cutters.length(c)
            stop = math.acos(max(-1.0, min(1.0, (high - r) / r)))
            out = out[:25] + [(r + r * math.sin(a), r * math.cos(a)) for a in (
                (math.pi / 2 - stop) * i / 12 for i in range(1, 13))]
            long = high
        return out, long, n
    out.append((long, top))
    return out, long, top


def radius(points):
    def at(x):
        for (x0, r0), (x1, r1) in zip(points, points[1:]):
            if x0 <= x <= x1:
                return r0 + (r1 - r0) * (x - x0) / (x1 - x0) if x1 > x0 \
                    else max(r0, r1)
        return points[-1][1]
    return at


class Sheet:
    """From mm along and across the cutter to the picture"""

    def __init__(self, k, end, y):
        self.k, self.end, self.y = k, end, y

    def at(self, x, r):
        return self.end - x * self.k, self.y + r * self.k

    def both(self, points, first=()):
        """The outline of a turned part, closed"""
        up = [self.at(x, -max(r, 0)) for x, r in points]
        down = [self.at(x, max(r, 0)) for x, r in points]
        return line(up[::-1] + [self.at(*p) for p in first] + down, True)


def helix(s, at, x0, x1, big, n, twist, wide, tone):
    """The hollows of the flutes on the side that is seen, and their edge"""
    light, _b, _c, dark = TONES[tone]
    if big * s.k < 1.3 or x1 <= x0:
        return []
    pitch = 2 * math.pi * big / math.tan(math.radians(abs(twist)))
    way = -1 if twist > 0 else 1  # the chips go up, or down
    step = pitch / n
    if step * s.k < 3:  # too fine to be seen
        step = 3 / s.k
    wide = min(wide, step / pitch * 2 * math.pi * .62)
    steps = 10
    first = x0 - pitch if way > 0 else x0
    if n == 1:  # one hollow: turned to where it is seen from the tip on
        first += .42 * pitch
    count = min(60, int((x1 - first + pitch) / step) + 2)
    out = []
    for i in range(count):
        base = first + i * step
        rows, cut = [[], []], set()
        for side, more in ((0, 0.0), (1, wide)):
            for j in range(steps + 1):
                a = math.pi * j / steps
                x = base + way * (a + more) * pitch / 2 / math.pi
                if not x0 <= x <= x1 and not side:
                    cut.add(j)
                x = min(max(x, x0), x1)
                rows[side].append(s.at(x, -at(x) * math.cos(a)))
        if max(abs(p[0] - q[0]) for p, q in zip(*rows)) < .3:
            continue
        out.append(area(line(rows[0] + rows[1][::-1], True), dark,
                        'fill-opacity="0.82"'))
        if big * s.k > 5:
            edge = [p for j, p in enumerate(rows[0]) if j not in cut]
            if len(edge) > 1:
                out.append(path(line(edge), light, max(.7, big * s.k * .07)))
    return out


def strip(s, at, x0, x1, low, high, color, more=""):
    """A flat or a hollow along the cutter, between two parts of its
    radius"""
    xs = [x0 + (x1 - x0) * i / 24 for i in range(25)]
    return area(line([s.at(x, low * at(x)) for x in xs]
                     + [s.at(x, high * at(x)) for x in xs[::-1]], True),
                color, more)


def draw(c, w, h, sizes=False):
    """Lying, tip on the right. With sizes: its figures written"""
    m, d = cutters.model(c), max(.01, float(c["diameter"]))
    S = cutters.shank(c) / 2
    R = max(d, cutters.wide(c)) / 2
    tall = sizes and h >= 96  # room for its length too
    end = w - (62 if sizes else 2)
    room = h * (.46 if sizes else .84)
    biggest = max(S, R, RING if m == "pcb" else 0)
    k = room / 2 / biggest
    long = cutters.length(c)
    if not sizes:  # an icon: the long ones are shortened
        long = min(long, max(5.2 * max(R, S), 20 / k if m == "pcb" else 0))
    pts, long, top = outline(c, long)
    taper = (S - top) / PINCH if S > top else (top - S) * .35
    if m in cutters.UNDERCUT:
        taper = min(taper, 2 * S)
    reach = long + taper + (
        cutters.neck(c) * 1.5 if m in cutters.UNDERCUT else 0)
    k = min(k, .74 * (end - 2) / reach)
    y = h * (.42 if tall else .5)
    s = Sheet(k, end, y)
    thin = .55 / k  # what is thinner is still seen
    pts = [(x, max(r, thin) if i or r else r)
           for i, (x, r) in enumerate(pts)]
    at, pen = radius(pts), max(.7, min(1.3, h / 60))
    ink = f'stroke="{INK}" stroke-width="{pen:.2f}" stroke-linejoin="round"'
    tone = COATED.get(m, "carbide")
    dark = TONES[tone][3]
    out = [gradient("s", "steel" if tone != "carbide" else "carbide"),
           gradient("m", tone)]
    # the shank, out of the picture on the left
    back = (end - 2) / k
    x = long
    body = [(x, max(top, thin))]
    if m in cutters.UNDERCUT:
        x += cutters.neck(c) * 1.5
        body.append((x, top))
    body += [(x + taper, S), (max(back, x + taper), S)]
    out.append(area(s.both(body), "url(#s)", ink))
    if m == "pcb":
        a = max(20.0 if sizes else 0, long + taper + 1)
        a = min(a, back - 5)
        # one colour a size, as the makers do
        ring = ("#d6453d", "#2f7fd1", "#e2b71f", "#2f9e5b", "#8a4fc0",
                "#e57a25", "#30a7b5", "#c64b8c")[round(d * 10) % 8]
        out.append(area(s.both([(a, RING), (a + 3.6, RING)]), ring, ink))
        out.append(strip(s, lambda _x: RING, a, a + 3.6, -.62, -.28,
                         "#ffffff", 'fill-opacity="0.45"'))
    notch = [(.55 * R, 0)] if m in ("corn", "fishtail") else []
    shape = pts
    if m == "rough":  # a wavy edge that breaks the chips
        wave = max(.45 * R, 3.2 / k)
        n = max(2, int(long / wave)) * 6
        shape = [(long * i / n, R * (.95 + .05 * math.cos(
            math.pi * i / 3))) for i in range(n + 1)]
        at = radius(shape)
    ground = "url(#m)" if m not in ("vbit", "pyramid") else "url(#s)"
    out.append(area(s.both(shape, notch), ground, ink))
    edge = TONES[tone][0]
    flutes = max(1, int(c["flutes"]))
    if m in TWIST:
        twist, hollow = TWIST[m]
        if m == "compress":
            up = min(max(d, .2 * long), .45 * long)
            out += helix(s, at, 0, up, R, flutes, twist, hollow, tone)
            out += helix(s, at, up, long, R, flutes, -twist, hollow, tone)
            out.append(path(line([s.at(up, -at(up)), s.at(up, at(up))]),
                            edge, .8))
        elif m == "centre":
            r = d / 2
            tip = cutters.profile(c)
            low = tip[1][1] + d if len(tip) > 2 else 0
            out.append(strip(s, at, .1 * r, low, .05, .75, dark))
            out += helix(s, at, low, long, R, flutes, twist, hollow, tone)
        else:
            # up to the point of a drill, not on it
            first = next((x for x, r in pts if r >= .55 * d / 2), 0) \
                if c["kind"] == "drill" else 0
            out += helix(s, at, first, long, R, flutes, twist, hollow, tone)
    elif m == "corn":
        for way in 40, -40:
            step = max(.5 * R, 2.6 / k)
            lean = math.pi * R / math.tan(math.radians(50))
            i = -lean
            while i < long + lean and R * k > 1.3:
                seg = [(i + (1 if way > 0 else -1) * lean * (j / 8 - .5),
                        -R * math.cos(math.pi * j / 8)) for j in range(9)]
                seg = [s.at(*p) for p in seg if 0 <= p[0] <= long]
                if len(seg) > 1:
                    out.append(path(line(seg), dark, max(
                        .6, min(1.5, step * k * .22))))
                i += step
    elif m == "straight" or m in ("vflute", "chamfer", "dovetail", "sink",
                                  "core", "bowl") or m in cutters.EDGES:
        out.append(strip(s, at, 0, long, .02, .78, dark,
                         'fill-opacity="0.85"'))
        out.append(strip(s, at, 0, long, .78, 1, edge))
        if flutes > 2 or m == "sink":
            out.append(strip(s, at, 0, long, -.86, -.4, dark,
                             'fill-opacity="0.7"'))
        elif R * k > 4:
            out.append(strip(s, at, 0, long, -1, -.82, dark,
                             'fill-opacity="0.45"'))
    elif m == "surface":
        cut = .82 * long
        out.append(area(line([s.at(0, .2 * R), s.at(0, R), s.at(long, R),
                              s.at(long, .45 * R), s.at(cut, .2 * R)], True),
                        dark))
        out.append(area(line([s.at(-.02 * long, .42 * R),
                              s.at(-.02 * long, 1.02 * R),
                              s.at(cut, 1.02 * R), s.at(cut, .42 * R)], True),
                        "#e3ab45", ink))
        px, py = s.at(cut / 2, .72 * R)
        q = min(.13 * R, .2 * cut) * k
        if q > 1:
            out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{q:.1f}" '
                       f'fill="#56626e" {ink}/>')
        out.append(strip(s, at, 0, cut, -1.02, -.9, "#e3ab45", ink))
    elif m == "vinsert":
        # one replaceable plate, held by a screw, in an open pocket
        out.append(strip(s, at, 0, long, -.1, 1, dark))
        out.append(strip(s, at, 0, .86 * long, .12, 1.03, "#e3ab45", ink))
        out.append(strip(s, at, 0, .86 * long, .9, 1.03, "#ffe9ad"))
        px, py = s.at(.62 * long, .55 * at(.62 * long))
        q = .16 * R * k
        if q > 1:
            out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{q:.1f}" '
                       f'fill="#56626e" {ink}/>')
    elif m == "vbit":
        # half of it is ground away: a flat, rounded where it ends
        tip = pts[-2][0] if len(pts) > 1 else 0
        a, b = tip, max(tip * 1.25, tip + 1.6 * R)
        face = [s.at(0, -pts[0][1]), s.at(a, -R)]
        px, py = s.at(b, 0)
        qx, _q = s.at(b, -R)
        ax, ay = s.at(a + .2 * (b - a), -R)
        fx, fy = s.at(0, pts[0][1])
        gx, gy = s.at(a + .2 * (b - a), R)
        lx, ly = s.at(a, R)
        out.append(area(
            f"M{line(face)[1:]}L{ax:.2f} {ay:.2f}Q{qx:.2f} {ay:.2f} {px:.2f} "
            f"{py:.2f}Q{qx:.2f} {gy:.2f} {gx:.2f} {gy:.2f}L{lx:.2f} {ly:.2f}"
            f"L{fx:.2f} {fy:.2f}z", "#eef2f6", ink))
        ox, oy = s.at(tip * .12, 0)
        out.append(path(f"M{ox:.2f} {oy:.2f}H{px + 2:.2f}", "#b4bfca",
                        max(.5, pen * .6)))
    elif m == "pyramid":
        # three flats meet on a ridge, and end in arcs on the round shank
        tip = pts[-2][0] if len(pts) > 1 else 0
        far = tip + .9 * R
        for lo, hi, color in ((-1, -.3, "#dfe5ec"), (-.3, 1, "#8d99a5")):
            a, b = s.at(tip, lo * R), s.at(tip, hi * R)
            q = s.at(far + .7 * R, (lo + hi) / 2 * R)
            t = s.at(0, 0)
            out.append(area(f"M{t[0]:.2f} {t[1]:.2f}L{a[0]:.2f} {a[1]:.2f}"
                            f"Q{q[0]:.2f} {q[1]:.2f} {b[0]:.2f} {b[1]:.2f}z",
                            color, ink))
    if sizes:
        out += figures(c, m, s, pts, long, back, S, w, h, end, tall)
    return "".join(out)


def figures(c, m, s, pts, long, back, S, w, h, end, tall):
    d, y = c["diameter"], s.y
    size = max(min(h * .15, 14), 12)
    font = f'font-size="{size:.1f}" font-family="Segoe UI, DejaVu Sans, ' \
        'sans-serif" fill="@text"'

    def write(x, y_, text, anchor="start"):
        return f'<text x="{x:.1f}" y="{y_:.1f}" text-anchor="{anchor}" ' \
            f'{font}>{N(text)}</text>'
    r = max(d / 2 * s.k, .7)
    # the widest place of its diameter, from the tip
    far = min(next((x for x, a in pts if a >= d / 2 * .999), 0), d) * s.k
    x = end + 6
    out = [path(f"M{end - far + 3:.1f} {y - r:.2f}H{x + 3}"
                f"M{end - far + 3:.1f} {y + r:.2f}H{x + 3}", "@accent", 1.2),
           write(x, y - max(r, 1) - 4, f"Ø {d:g}")]
    more = []
    if cutters.needs(c, "angle") and c["angle"]:
        more.append(f"{c['angle']:g}°")
    if cutters.needs(c, "corner"):
        more.append(f"R {cutters.corner(c):g}")
    if m in ("ball", "tapered", "core", "lollipop"):
        more = [f"R {d / 2:.3g}"]
    if more:
        out.append(write(x, y + max(r, 1) + size + 1, more[0]))
    if tall:
        a, b, low = end - long * s.k, end, h - 21
        out.append(path(f"M{a:.1f} {low - 4}V{low + 4}M{b:.1f} {low - 4}"
                        f"V{low + 4}M{a:.1f} {low}H{b:.1f}", "@accent", 1.2))
        out.append(write(max((a + b) / 2, 26), h - 4, f"{long:.3g} mm",
                         "middle"))
        out.append(write(4, h - 4 if a > 130 else 11, T(
            f"queue {2 * S:g}", f"shank {2 * S:g}")))
    return out
