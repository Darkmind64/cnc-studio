# SPDX-License-Identifier: GPL-2.0-only
"""Materials: starting values for a cutter, to be tried on a scrap.

Within what the makers of small machines publish (FoxAlien, SainSmart,
Sienci): wood 600 to 1200 mm/min, plastics 500 to 1000, engraving of circuits
200 to 400 by 0.05 to 0.2 mm, metals 200 to 500 by 0.1 to 0.5 mm, for a
3.175 mm end mill at 10,000 rpm. The low end is used, and less for a thinner
cutter."""
import math

from . import cutters, library
from .i18n import T

# id: name fr, en, chip (mm by tooth, for 3.175 mm), depth of a pass (part of
# the diameter), plunge (part of the feed), fastest spindle, engraving feed
# and depth, note fr, en
ROWS = {
    "soft": ("Bois tendre", "Softwood", .040, .40, .25, 12000, 600, .3,
             "", ""),
    "hard": ("Bois dur", "Hardwood", .030, .22, .20, 12000, 450, .2,
             "Une odeur de brûlé : avancez plus vite ou descendez moins.",
             "A smell of burning: feed faster or cut less deep."),
    "ply": ("Contreplaqué", "Plywood", .032, .28, .22, 12000, 500, .2,
            "", ""),
    "mdf": ("MDF", "MDF", .038, .32, .25, 12000, 600, .3,
            "Poussière très fine : aspirez et portez un masque.",
            "Very fine dust: use suction and a mask."),
    "acrylic": ("Acrylique (PMMA)", "Acrylic (PMMA)", .030, .18, .20, 10000,
                400, .2,
                "S'il fond ou colle à la fraise, avancez plus vite. Préférez "
                "une fraise à une dent.",
                "If it melts or sticks to the cutter, feed faster. Prefer a "
                "single flute."),
    "pom": ("POM, PEHD", "POM, HDPE", .036, .30, .25, 10000, 500, .3,
            "", ""),
    "fr4": ("Circuit imprimé (FR4)", "Circuit board (FR4)", .024, .16, .25,
            12000, 300, .1,
            "Poussière de verre nocive : aspirez et portez un masque.",
            "Harmful glass dust: use suction and a mask."),
    "brass": ("Laiton", "Brass", .012, .05, .15, 6000, 200, .05,
              "Lunettes : les copeaux sont projetés.",
              "Wear goggles: the chips fly."),
    "alu": ("Aluminium", "Aluminium", .012, .05, .15, 10000, 200, .05,
            "À la limite d'une petite machine : une broche de 75 W, comme "
            "celle de la Cubiko, ne permet qu'une gravure légère.",
            "The limit of a small machine: a 75 W spindle, as on the "
            "Cubiko, only allows light engraving."),
}
KEYS = "feed", "feedz", "stepz", "rpm"


def names():
    return {k: T(r[0], r[1]) for k, r in ROWS.items()}


def note(key):
    r = ROWS.get(key)
    return T(r[8], r[9]) if r else ""


def neat(v, step):
    return max(step, round(v / step) * step)


def suggest(c, key, machine=None):
    """Feed, plunge, depth of a pass and spindle for a cutter"""
    _f, _e, chip, part, plunge, fast, engrave, light, _n, _m = ROWS[key]
    m = machine or {}
    rpm = min(fast, m.get("rpm") or 10000)
    top = min(1000, m.get("feed") or 1000)
    d, model = max(c["diameter"], .05), cutters.model(c)
    kind = c["kind"]
    if kind == library.VBIT:
        feed, step = engrave, light
        down = feed * plunge
    elif kind == library.DRILL:
        # straight down: 1 % of the diameter by turn, half in metal
        down = rpm * d * (.005 if key in ("alu", "brass") else .01)
        down = min(max(down, 20), 150)
        feed, step = down, min(d, 1.0 if key != "alu" else .4)
    else:
        size = min(1.0, (d / 3.175) ** .7)
        teeth = min(int(c["flutes"]), 2)  # more: the chips do not get out
        feed = rpm * teeth * chip * size
        step = part * min(d, 6.0) * (.6 if kind == library.BALL else 1)
        if model in ("surface", "bowl"):
            step *= .25
        elif model in cutters.UNDERCUT or model in cutters.EDGES:
            feed *= .5
            if model in cutters.UNDERCUT:  # at its final depth at once
                step = max(step, cutters.length(c))
        down = feed * plunge
    feed = min(feed, top)
    return dict(feed=float(neat(feed, 10)),
                feedz=float(neat(min(down, feed), 10)),
                stepz=round(max(.02, math.floor(step * 100) / 100), 2),
                rpm=int(rpm))
