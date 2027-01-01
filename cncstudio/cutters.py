# SPDX-License-Identifier: GPL-2.0-only
"""The models of cutters and drills: what they are for, their real profile
(the same for their picture and for the finished part) and a catalogue of
usual sizes.

A cutter is a dict. "kind" is what the engine has to know of it, "model" which
one it is. Optional, in mm: "shank" and "wide" (diameters of the shank and of
the largest part that cuts), "length" (what cuts, from the tip), "corner"
(radius) and "neck" (diameter above the head).
"""
import math

from .i18n import N, T

MILL, VBIT, DRILL, BALL = "mill", "vbit", "drill", "ball"

# id: kind, name fr, en, use fr, en
MODELS = {
    "mill": (MILL, "Fraise droite", "End mill",
             "Découpe, poches et rainures. Les copeaux montent.",
             "Cutting out, pockets and grooves. The chips go up."),
    "single": (MILL, "Fraise à une dent", "Single flute",
               "Plastiques et aluminium : beaucoup de place pour les "
               "copeaux, la matière fond moins.",
               "Plastics and aluminium: much room for the chips, the "
               "material melts less."),
    "down": (MILL, "Fraise descendante", "Down-cut",
             "Hélice à gauche : bord du dessus net sur bois et contreplaqué. Les copeaux "
             "restent dans la rainure : passes légères.",
             "Left-hand helix: clean top edge in wood and plywood. The chips stay in the "
             "groove: light passes."),
    "compress": (MILL, "Fraise à compression", "Compression",
                 "Contreplaqué et mélaminé : les deux faces sont nettes si "
                 "la première passe dépasse la partie montante du bout.",
                 "Plywood and melamine: both faces are clean when the first "
                 "pass is deeper than the up-cut part of the tip."),
    "straight": (MILL, "Fraise à dents droites", "Straight flutes",
                 "Bois et MDF : bords nets dessus et dessous.",
                 "Wood and MDF: clean edges above and below."),
    "fishtail": (MILL, "Fraise à queue de poisson", "Fishtail bit",
                 "Plonge bien dans les circuits imprimés et les plastiques "
                 "minces : ses deux pointes coupent le bord d'abord.",
                 "Plunges well in circuit boards and thin plastics: its two "
                 "points cut the edge first."),
    "corn": (MILL, "Fraise diamantée « maïs »", "Corn (router) bit",
             "Détourage des circuits imprimés et de la fibre de verre.",
             "Cutting out circuit boards and glass fibre."),
    "rough": (MILL, "Fraise d'ébauche", "Roughing end mill",
              "Enlève vite la matière et laisse un bord strié : finissez "
              "avec une fraise droite.",
              "Removes material fast and leaves a ribbed edge: finish with "
              "an end mill."),
    "bull": (MILL, "Fraise torique", "Bull nose",
             "Fond plat aux angles arrondis, bout plus solide.",
             "Flat bottom with rounded corners, a stronger tip."),
    "bowl": (MILL, "Fraise à creuser (plateaux)", "Bowl and tray bit",
             "Vide-poches et plateaux : fond plat et grand congé au pied "
             "des parois.",
             "Trays and bowls: flat bottom and a wide radius at the foot of "
             "the sides."),
    "surface": (MILL, "Fraise à surfacer", "Surfacing bit",
                "Aplanir un martyr ou une planche, 0,2 à 0,5 mm à la fois. "
                "Trop large pour la broche d'une petite machine.",
                "Levelling a spoilboard or a plank, 0.2 to 0.5 mm at a "
                "time. Too wide for the spindle of a small machine."),
    "tslot": (MILL, "Fraise à rainure en T", "T-slot cutter",
              "Élargit le fond d'une rainure déjà ouverte. Elle entre par "
              "le côté, jamais droit dans la matière.",
              "Widens the bottom of a groove already open. It comes in from "
              "the side, never straight down."),
    "disc": (MILL, "Fraise disque à rainurer", "Slotting cutter",
             "Rainure fine dans un chant, pour une languette ou un fond. "
             "Elle entre par le côté, à sa profondeur finale.",
             "A thin groove in an edge, for a tongue or a back. It comes in "
             "from the side, at its final depth."),
    "keyhole": (MILL, "Fraise « trou de serrure »", "Keyhole bit",
                "Rainure d'accrochage sur une tête de vis : elle plonge à "
                "sa profondeur finale, avance, puis ressort par le même "
                "trou.",
                "Hanging slot for a screw head: it plunges to its final "
                "depth, goes forward, then leaves by the same hole."),
    "dovetail": (MILL, "Fraise à queue d'aronde", "Dovetail",
                 "Assemblages et rainures qui retiennent. Elle entre par le "
                 "côté, à sa profondeur finale.",
                 "Joints and grooves that hold. It comes in from the side, "
                 "at its final depth."),
    "round": (MILL, "Fraise à arrondir", "Round-over",
              "Arrondit l'arête d'une planche, en suivant son contour.",
              "Rounds the edge of a plank, following its outline."),
    "cove": (MILL, "Fraise à congé", "Cove bit",
             "Creuse un quart de rond dans l'arête d'une planche.",
             "Hollows a quarter round in the edge of a plank."),
    "ogee": (MILL, "Fraise à doucine", "Ogee bit",
             "Moulure en S sur l'arête d'une planche.",
             "An S-shaped moulding on the edge of a plank."),
    "core": (BALL, "Fraise à gorge (fond rond)", "Core box bit",
             "Cannelures et larges rainures à fond rond dans le bois.",
             "Flutes and wide round-bottomed grooves in wood."),
    "lollipop": (BALL, "Fraise sucette", "Lollipop cutter",
                 "Ébavure et creuse sous un bord. Elle entre par le côté, "
                 "jamais droit dans la matière.",
                 "Deburrs and hollows under an edge. It comes in from the "
                 "side, never straight down."),
    "ball": (BALL, "Fraise boule", "Ball nose",
             "Reliefs, formes creuses et rainures à fond rond.",
             "Reliefs, hollow shapes and round-bottomed grooves."),
    "tapered": (BALL, "Fraise boule conique", "Tapered ball nose",
                "Reliefs fins : petit bout, corps solide.",
                "Fine reliefs: a small tip on a strong body."),
    "vbit": (VBIT, "Pointe à graver", "Engraving bit",
             "Circuits imprimés et gravure fine.",
             "Circuit boards and fine engraving."),
    "pyramid": (VBIT, "Pointe pyramide (3 faces)", "Pyramid engraver",
                "Gravure fine dans le laiton et l'aluminium.",
                "Fine engraving in brass and aluminium."),
    "vflute": (VBIT, "Fraise en V", "V-groove bit",
               "Lettres, gravure en V et rainures de pliage.",
               "Lettering, V-carving and folding grooves."),
    "vspiral": (VBIT, "Fraise en V hélicoïdale", "Spiral V-bit",
                "Gravure en V plus nette dans le bois et les plastiques : "
                "l'hélice sort les copeaux.",
                "Cleaner V-carving in wood and plastics: the helix takes the "
                "chips out."),
    "vinsert": (VBIT, "Fraise en V à plaquette", "Insert V-bit",
                "Grandes enseignes et pliage de panneaux. La plaquette se "
                "change. Trop large pour une petite machine.",
                "Large signs and folding of panels. The insert is replaced. "
                "Too wide for a small machine."),
    "chamfer": (VBIT, "Fraise à chanfreiner", "Chamfer mill",
                "Casse les arêtes et fait les chanfreins.",
                "Breaks the edges and cuts chamfers."),
    "drill": (DRILL, "Foret hélicoïdal", "Twist drill",
              "Trous dans le bois, le plastique et les métaux. Sa queue a "
              "son diamètre : il faut la pince qui va avec.",
              "Holes in wood, plastic and metals. Its shank has its own "
              "diameter: it needs the matching collet."),
    "pcb": (DRILL, "Foret pour circuit imprimé", "Circuit board drill",
            "Carbure à queue de 3,175 mm, avec bague. Très cassant : jamais "
            "de mouvement de côté.",
            "Carbide with a 3.175 mm shank and a ring. Very brittle: never "
            "any sideways move."),
    "spot": (DRILL, "Foret à pointer", "Spotting drill",
             "Marque le trou pour que le foret suivant ne glisse pas.",
             "Marks the hole so that the next drill does not wander."),
    "centre": (DRILL, "Foret à centrer", "Centre drill",
               "Amorce un trou, avec un cône de 60°.",
               "Starts a hole, with a 60° cone."),
    "brad": (DRILL, "Foret à bois (3 pointes)", "Brad point drill",
             "Trous nets dans le bois, sans éclats autour.",
             "Clean holes in wood, no splinters around."),
    "sink": (DRILL, "Fraise à fraisurer", "Countersink",
             "Loge une tête de vis fraisée dans un trou déjà percé.",
             "Seats a flat screw head in a hole already drilled."),
}
FAMILIES = (
    ("Fraises à fond plat", "Flat bottom", (
        "mill", "single", "down", "compress", "straight", "fishtail", "corn",
        "rough", "bull", "bowl", "surface")),
    ("Fraises de forme", "Form cutters", (
        "ball", "tapered", "core", "round", "cove", "ogee", "lollipop",
        "tslot", "disc", "keyhole", "dovetail")),
    ("Gravure et V", "Engraving and V", (
        "vbit", "pyramid", "vflute", "vspiral", "vinsert", "chamfer")),
    ("Forets", "Drills", (
        "drill", "pcb", "brad", "spot", "centre", "sink")),
)
# The figures a model needs beside its diameter
FIELDS = {
    "angle": ("vbit", "pyramid", "vflute", "vspiral", "vinsert", "chamfer",
              "tapered", "spot", "sink", "dovetail"),
    "corner": ("bull", "bowl", "round", "cove", "ogee"),
    "wide": ("vflute", "vspiral", "vinsert", "chamfer", "tapered", "centre"),
    "neck": ("tslot", "disc", "keyhole", "lollipop"),
}
EXTRA = "shank", "length", "corner", "wide", "neck"
UNDERCUT = "tslot", "disc", "keyhole", "lollipop", "dovetail"
# Their edge makes a moulding: the diameter is the one of their tip
EDGES = {"round": 2, "cove": 2, "ogee": 4}  # radii in their width
# What a contour, a pocket or a hole can be given to without asking
GENERAL = ("mill", "single", "down", "compress", "straight", "fishtail",
           "corn", "rough", "bull", "ball", "core", "vbit", "pyramid",
           "vspiral", "drill", "pcb")


def title(model):
    return T(*MODELS[model][1:3])


def use(model):
    return T(*MODELS[model][3:5])


def model(c):
    """Those of the older versions have none: the plain one of their kind"""
    m = c.get("model")
    return m if m in MODELS and MODELS[m][0] == c["kind"] else c["kind"]


def general(c):
    return model(c) in GENERAL


def needs(c, key):
    return model(c) in FIELDS[key]


def clean(c):
    """Without what can't be right, from a file changed by hand"""
    out = {k: v for k, v in c.items() if k not in EXTRA and k != "model"}
    if model(c) != c["kind"]:
        out["model"] = model(c)
    for k in EXTRA:
        v = c.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) \
                and 0 < v <= 200:
            out[k] = float(v)
    return out


# --- sizes, given or usual
def shank(c):
    d = c["diameter"]
    if c.get("shank"):
        return c["shank"]
    if d <= 3.175:
        return 3.175
    return d if c["kind"] == DRILL else 6.0


def wide(c):
    """Diameter of the largest part that cuts"""
    m, d = model(c), c["diameter"]
    if m in EDGES:
        return d + EDGES[m] * corner(c)
    if c["kind"] == VBIT or m in ("tapered", "centre"):
        return max(d, c.get("wide") or shank(c))
    return d


def corner(c):
    d = c["diameter"]
    if model(c) in EDGES:
        return c.get("corner") or 3.0
    return min(c.get("corner") or d / 8, d / 2)


def neck(c):
    """Diameter above the head of a cutter that undercuts"""
    d = c["diameter"]
    if model(c) == "dovetail":
        side = math.tan(math.radians(min(c["angle"] or 14, 60)))
        return max(d - 2 * length(c) * side, d * .2)
    return min(c.get("neck") or d * .4, d * .9)


def length(c):
    """What cuts, from the tip"""
    if model(c) == "lollipop":  # up to its neck
        r, n = c["diameter"] / 2, neck(c) / 2
        return r + math.sqrt(r * r - n * n)
    if c.get("length"):
        return c["length"]
    d, m = c["diameter"], model(c)
    if m in ("tslot", "disc", "keyhole"):
        return d * (.1 if m == "disc" else .25 if m == "tslot" else .4)
    if m in ("surface", "dovetail"):
        return d * .5
    if c["kind"] == DRILL:
        return max(1.0, min(10 * d, 10 + 5 * d))
    if c["kind"] == VBIT:
        return max(h for _r, h in profile(c)) or 5.0
    return max(.8, min(4 * d, 10 + 2 * d), m == "tapered" and 15)


def profile(c):
    """(radius, height above the tip), from the axis to the largest radius:
    what the cutter leaves below it"""
    m, r, R = model(c), max(c["diameter"], .01) / 2, wide(c) / 2

    def cone(a, b, half):
        return [(a, 0.0), (b, (b - a) / math.tan(math.radians(half)))]

    def arc(x, z, rad, a0, a1, n=24):
        return [(x + rad * math.sin(a), z - rad * math.cos(a)) for a in (
            a0 + (a1 - a0) * i / n for i in range(n + 1))]
    right = math.pi / 2
    if c["kind"] == VBIT:
        if not c["angle"]:
            return [(r, 0.0)]
        return cone(r, max(r, R), min(c["angle"], 178) / 2)
    if m in ("ball", "core", "lollipop"):
        return arc(0, r, r, 0, right)
    if m == "tapered":
        half = math.radians(min(max(c["angle"], .5), 90) / 2)
        out = arc(0, r, r, 0, right - half)
        x, z = out[-1]
        if R > x:
            out.append((R, z + (R - x) / math.tan(half)))
        return out
    if m in ("bull", "bowl"):
        k = corner(c)
        return arc(r - k, k, k, 0, right)
    if m == "round":  # hollow: it leaves a rounded edge
        k = corner(c)
        return [(r, 0.0)] + [
            (r + k - k * math.cos(a), k * math.sin(a))
            for a in (right * i / 24 for i in range(1, 25))]
    if m == "cove":
        k = corner(c)
        return arc(r, k, k, 0, right)
    if m == "ogee":  # hollow below, rounded above
        k = corner(c)
        return arc(r, k, k, 0, right) + [
            (r + 2 * k - k * math.cos(a), k + k * math.sin(a))
            for a in (right * i / 24 for i in range(1, 25))]
    if m == "brad":
        return [(0.0, 0.0), (r * .2, r * .45), (r, r * .5)]
    if m == "centre":
        tip = cone(0, r, 59)
        h = tip[-1][1] + 2 * r
        return tip + [(r + 1e-4, h), (R, h + (R - r) / math.tan(
            math.radians(30)))] if R > r else tip
    if c["kind"] == DRILL:
        point = {"drill": 118, "pcb": 130}.get(m) or min(c["angle"] or 90,
                                                         178)
        return cone(0, r, point / 2)
    return [(r, 0.0)]


def width(c, depth):
    """Width left at a depth: a pointed bit cuts wider deeper"""
    depth, m = abs(depth), model(c)
    if c["kind"] == VBIT and c["angle"]:
        w = c["diameter"] + 2 * depth * math.tan(
            math.radians(c["angle"] / 2))
        return min(w, wide(c)) if c.get("wide") else w
    if m in EDGES or m in ("tapered", "centre"):
        return max(c["diameter"], 2 * max(
            (r for r, h in between(profile(c)) if h <= depth), default=0))
    return c["diameter"]


def menu(w, rows=None):
    """The models in a box, by family. rows: only these"""
    from . import art, library
    for fr, en, ids in FAMILIES:
        ids = [m for m in ids if rows is None or m in rows]
        if ids:
            w.addItem(T(fr, en))
            head = w.model().item(w.count() - 1)
            head.setEnabled(False)
        for m in ids:
            w.addItem(art.icon(sample(m, library)), title(m), m)


def sample(m, library):
    """One that shows what the model looks like"""
    d = {"bowl": 19.0, "disc": 20.0, "keyhole": 9.5, "core": 10.0,
         "cove": 4.0, "ogee": 4.0, "surface": 22.0, "tslot": 12.0, "dovetail": 10.0, "sink": 10.4,
         "round": 4.0, "pcb": 1.2}.get(m, .2 if MODELS[m][0] == VBIT
                                       else 1.0 if m in ("tapered", "centre")
                                       else 3.0)
    c = library.cutter("", MODELS[m][0], d, {"tapered": 9.0, "vflute": 90.0,
                                             "vinsert": 90.0,
                                             "chamfer": 60.0,
                                             "dovetail": 14.0}.get(m, 40.0)
                       if needs(dict(kind=MODELS[m][0], model=m), "angle")
                       else 0.0, 1 if m == "single" else 2)
    if m != c["kind"]:
        c["model"] = m
    if m == "chamfer":
        c["diameter"] = .8
    elif m == "vinsert":
        c["wide"] = 25.4
    return c


def between(points, n=40):
    """The same profile with more points on its long lines"""
    out = points[:1]
    for (r0, h0), (r1, h1) in zip(points, points[1:]):
        k = n if len(points) < 9 or h1 - h0 > 1 else 1
        out += [(r0 + (r1 - r0) * i / k, h0 + (h1 - h0) * i / k)
                for i in range(1, k + 1)]
    return out


# --- usual sizes. Each row: model, flutes, shank, sizes. A size: diameter,
# length that cuts, then what the model needs
_F = 3.175  # 1/8 inch, the collet of the small machines
_V = 6.35, 12.7  # 1/4 and 1/2 inch
_C = [
    ("mill", 2, _F, ((.2, .6), (.3, 1), (.4, 1.2), (.5, 1.5), (.6, 2),
                     (.8, 3), (1, 4), (1.2, 5), (1.4, 6), (1.5, 6), (1.6, 6),
                     (1.8, 8), (2, 8), (2, 12), (2, 15), (2.2, 8), (2.4, 9),
                     (2.5, 10), (2.5, 17), (3, 12), (3, 17), (_F, 8),
                     (_F, 12), (_F, 17), (_F, 22), (_F, 25), (_F, 32))),
    ("mill", 2, 4, ((4, 12), (4, 17), (4, 22), (4, 32))),
    ("mill", 2, 6, ((4, 15), (5, 15), (5, 22), (6, 15), (6, 25), (6, 32),
                    (6, 42))),
    ("mill", 2, 6.35, ((_F, 12), (6.35, 22), (6.35, 25), (6.35, 32))),
    ("mill", 2, 8, ((8, 25), (8, 42))),
    ("mill", 3, _F, ((1, 3), (1.5, 4.5), (2, 6), (2.5, 8), (3, 9), (_F, 12))),
    ("mill", 3, 6, ((4, 12), (5, 15), (6, 18))),
    ("mill", 4, _F, ((1, 3), (1.5, 4), (2, 6), (2.5, 7), (3, 8), (_F, 12),
                     (_F, 17))),
    ("mill", 4, 4, ((4, 11),)),
    ("mill", 4, 6, ((4, 11), (5, 13), (6, 16), (6, 25))),
    ("mill", 4, 8, ((8, 20),)),
    ("fishtail", 2, _F, ((.8, 3), (1, 4), (1.2, 5), (1.5, 6), (1.8, 7),
                         (2, 8), (2.5, 10), (3, 12), (_F, 12), (_F, 17))),
    ("single", 1, _F, ((.8, 3), (1, 4), (1.2, 5), (1.5, 6), (1.8, 6), (2, 8),
                       (2, 12), (2.5, 12), (3, 12), (3, 17), (_F, 12),
                       (_F, 17), (_F, 22), (_F, 25), (_F, 32))),
    ("single", 1, 4, ((4, 12), (4, 17), (4, 22), (4, 32))),
    ("single", 1, 6, ((5, 17), (5, 22), (6, 17), (6, 22), (6, 32))),
    ("single", 1, 6.35, ((6.35, 22),)),
    ("down", 2, _F, ((.8, 3), (1, 4), (1.5, 6), (2, 8), (2.5, 10), (3, 12),
                     (_F, 12), (_F, 17), (_F, 22))),
    ("down", 2, 4, ((4, 17), (4, 22))),
    ("down", 2, 6, ((5, 17), (6, 22), (6, 32))),
    ("down", 2, 6.35, ((6.35, 25),)),
    ("down", 2, 8, ((8, 25),)),
    ("compress", 2, _F, ((2, 8), (2.5, 10), (_F, 12), (_F, 17), (_F, 22))),
    ("compress", 2, 4, ((4, 17), (4, 22))),
    ("compress", 2, 6, ((5, 17), (6, 22), (6, 32))),
    ("compress", 2, 6.35, ((6.35, 25),)),
    ("compress", 2, 8, ((8, 32),)),
    ("straight", 2, _F, ((.8, 3), (1, 4), (1.5, 6), (2, 8), (2.5, 10),
                         (3, 12), (_F, 12), (_F, 17), (_F, 22))),
    ("straight", 2, 6, ((4, 15), (5, 15), (6, 20), (8, 20), (10, 20),
                        (12, 20))),
    ("straight", 2, 6.35, ((_F, 12), (6.35, 25), (9.5, 25), (12.7, 20),
                           (19, 20))),
    ("corn", 6, _F, ((.5, 2.5), (.6, 3), (.8, 4), (.9, 5), (1, 5), (1.1, 5),
                     (1.2, 6), (1.3, 6), (1.4, 7), (1.5, 7), (1.6, 7),
                     (1.8, 8), (2, 8.5), (2.2, 9), (2.4, 9.5), (2.5, 9.5),
                     (3, 10.5), (_F, 10.5))),
    ("rough", 3, _F, ((_F, 12),)),
    ("rough", 3, 6, ((4, 11), (5, 13), (6, 16), (6, 22))),
    ("rough", 3, 8, ((8, 20),)),
    ("bull", 2, _F, ((1, 3, .1), (1, 3, .2), (1.5, 4, .2), (2, 6, .2),
                     (2, 6, .5), (3, 8, .2), (3, 8, .5), (_F, 12, .5),
                     (_F, 12, 1))),
    ("bull", 4, 6, ((4, 11, .5), (4, 11, 1), (5, 13, .5), (6, 16, .5),
                    (6, 16, 1), (6, 16, 2))),
    ("bowl", 2, 6, ((12, 12, 3), (16, 12, 3))),
    ("bowl", 2, 6.35, ((12.7, 12, 3.2), (19, 16, 3.2), (19, 16, 6.35),
                       (31.75, 16, 6.35))),
    ("surface", 2, 6, ((16, 10), (20, 10), (22, 10), (25, 10))),
    ("surface", 2, 6.35, ((22, 12), (25.4, 12), (38.1, 12))),
    ("ball", 2, _F, ((.3, 1), (.4, 1.2), (.5, 1.5), (.6, 2), (.8, 3), (1, 4),
                     (1.2, 5), (1.5, 6), (1.8, 7), (2, 8), (2, 12),
                     (2.5, 10), (3, 12), (3, 17), (_F, 12), (_F, 17),
                     (_F, 22), (_F, 32))),
    ("ball", 2, 4, ((4, 17), (4, 22), (4, 32))),
    ("ball", 2, 6, ((5, 20), (6, 22), (6, 32))),
    ("ball", 2, 6.35, ((6.35, 25),)),
    ("ball", 2, 8, ((8, 25),)),
    ("tapered", 2, _F, ((.2, 15), (.4, 15), (.5, 15), (.6, 15), (.8, 15),
                        (1, 15), (1.5, 15), (2, 15))),
    ("tapered", 2, 4, ((.5, 20), (1, 20), (1.5, 20), (2, 20))),
    ("tapered", 2, 6, ((.5, 30), (1, 30), (1.5, 30), (2, 30), (3, 30),
                       (4, 30))),
    ("tapered", 2, 6.35, ((.5, 30), (1, 30), (1.5, 30), (2, 30))),
    ("core", 2, 6, ((4, 10), (6, 12), (8, 12), (10, 12), (12, 12))),
    ("core", 2, 6.35, ((6.35, 10), (9.5, 10), (12.7, 11), (19, 13),
                       (25.4, 17))),
    ("round", 2, 6, ((3, 3, 2), (3, 4, 3), (4, 5, 4), (4, 6, 5), (4, 8, 6))),
    ("round", 2, 6.35, ((4, 5, 3.2), (4, 8, 6.35), (4, 11, 9.5),
                        (4, 14, 12.7))),
    ("cove", 2, 6, ((3, 4, 3), (4, 6, 5), (4, 8, 6))),
    ("cove", 2, 6.35, ((4, 5, 3.2), (4, 8, 6.35), (4, 11, 9.5))),
    ("ogee", 2, 6, ((3, 5, 2), (4, 7, 3))),
    ("ogee", 2, 6.35, ((4, 8, 3.2), (4, 10.5, 4.75))),
    ("tslot", 4, 6, ((8, 2, 3.5), (10, 3, 4), (12, 4, 5), (16, 5, 6))),
    ("disc", 8, 6, ((12, 1, 5), (16, 1.5, 6), (20, 2, 6), (25, 2, 6),
                    (25, 3, 6))),
    ("keyhole", 2, 6, ((8, 3, 4), (10, 4, 5))),
    ("keyhole", 2, 6.35, ((9.5, 4, 4.75), (12.7, 5, 6.3))),
    ("lollipop", 2, _F, ((1, None, .6), (1.5, None, .9), (2, None, 1.2),
                         (3, None, 1.8))),
    ("lollipop", 2, 6, ((4, None, 2.4), (5, None, 3), (6, None, 3.6),
                        (8, None, 5))),
    ("dovetail", 2, 6, ((6, 6, 7.5), (8, 7, 14), (10, 9, 14))),
    ("dovetail", 2, 6.35, ((9.5, 9, 14), (12.7, 12, 14), (12.7, 15, 7),
                           (19, 16, 14))),
    ("vbit", 1, _F, tuple((t, None, a) for t, angles in (
        (.1, (10, 15, 20, 25, 30, 40, 45, 60, 90)),
        (.2, (10, 15, 20, 25, 30, 40, 45, 60, 90)),
        (.3, (15, 20, 30, 45, 60, 90)), (.4, (20, 30, 45, 60)),
        (.5, (20, 30, 45, 60, 90)), (.8, (30, 60)), (1, (30, 60)))
        for a in angles)),
    ("vbit", 1, 4, tuple((.1, None, a) for a in (15, 20, 30, 45, 60, 90))),
    ("vbit", 1, 6, tuple((t, None, a) for t in (.1, .2, .5) for a in (
        15, 20, 30, 45, 60, 90))),
    ("pyramid", 3, _F, tuple((t, None, a) for t in (.1, .2) for a in (
        15, 20, 30, 45, 60, 90))),
    ("pyramid", 3, 6, tuple((.2, None, a) for a in (30, 45, 60, 90))),
    ("vflute", 2, _F, tuple((t, None, a, _F) for t in (.1, .2) for a in (
        15, 20, 30, 45, 60, 90, 120))),
    ("vflute", 2, 4, tuple((.2, None, a, 4) for a in (30, 60, 90))),
    ("vflute", 2, 6, tuple((.2, None, a, w) for w, angles in (
        (6, (15, 30, 45, 60, 90, 120)), (8, (60, 90)), (10, (60, 90, 120)),
        (12, (60, 90, 120)), (16, (90,)), (20, (90, 120)))
        for a in angles)),
    ("vflute", 2, _V[0], tuple((.2, None, a, w) for w, angles in (
        (6.35, (15, 30, 45, 60, 90)), (9.5, (90,)),
        (12.7, (30, 45, 60, 90, 120)), (15.9, (90,)), (19, (60, 90)),
        (22, (60, 90)), (25.4, (60, 90, 120)),
        (31.75, (90, 120, 130, 150))) for a in angles)),
    ("vflute", 2, _V[1], tuple((.2, None, a, w) for w, angles in (
        (25.4, (60, 90, 120)), (38.1, (90,)), (50.8, (90,)))
        for a in angles)),
    ("vspiral", 2, _F, tuple((.1, None, a, _F) for a in (
        15, 20, 30, 45, 60, 90))),
    ("vspiral", 2, 6, tuple((.2, None, a, 6) for a in (20, 30, 45, 60, 90))),
    ("vinsert", 1, 6, ((.2, None, 60, 27), (.2, None, 120, 35))),
    ("vinsert", 1, _V[0], ((.2, None, 45, 18.4), (.2, None, 90, 25.4))),
    ("vinsert", 1, _V[1], ((.2, None, 91, 38.1), (.2, None, 110, 44.45),
                           (.2, None, 120, 51.6))),
    ("chamfer", 2, _F, tuple((t, None, a, _F) for t in (.5, 1) for a in (
        45, 60, 90, 120))),
    ("chamfer", 3, 4, ((.8, None, 60, 4), (.8, None, 90, 4))),
    ("chamfer", 3, 6, ((1, None, 60, 6), (1, None, 90, 6), (1, None, 120, 6),
                       (2, None, 90, 8), (2, None, 90, 10),
                       (2, None, 90, 12))),
    ("chamfer", 2, 6.35, ((6, None, 90, 25.4),)),
    ("drill", 2, 0, ((.5, 6), (.6, 7), (.8, 10), (1, 12), (1.2, 16),
                     (1.5, 18), (1.6, 20), (1.8, 22), (2, 24), (2.5, 30),
                     (3, 33), (3.2, 36), (3.3, 36), (3.5, 39), (4, 43),
                     (4.2, 43), (4.5, 47), (5, 52), (5.5, 57), (6, 57),
                     (6.5, 63), (7, 69), (8, 75), (10, 87))),
    ("pcb", 2, _F, ((.2, 3), (.25, 4), (.3, 5), (.35, 6), (.4, 6), (.5, 7),
                    (.6, 8), (.7, 9.5)) + tuple((n / 10, 10.5) for n in (
                        *range(8, 32),)) + ((_F, 10.5),)),
    ("brad", 2, 0, ((3, 30), (4, 40), (5, 50), (6, 55), (7, 65), (8, 70),
                    (10, 80))),
    ("spot", 2, _F, ((1, 3, 90), (2, 6, 90), (3, 8, 90), (_F, 8, 60),
                     (_F, 8, 90), (_F, 8, 120))),
    ("spot", 2, 4, ((4, 10, 90),)),
    ("spot", 2, 6, ((4, 10, 90), (5, 13, 90), (6, 16, 90), (6, 16, 120))),
    ("spot", 2, 8, ((8, 20, 90),)),
    ("centre", 2, _F, ((.5, 4, _F), (.8, 4.5, _F), (1, 5, _F))),
    ("centre", 2, 4, ((1.6, 6, 4),)),
    ("centre", 2, 5, ((2, 7, 5),)),
    ("centre", 2, 6.3, ((2.5, 9, 6.3),)),
    ("centre", 2, 8, ((3.15, 11, 8),)),
    ("sink", 3, 4, ((4.3, 4, 90),)),
    ("sink", 3, 5, ((5, 5, 90), (6.3, 6, 90))),
    ("sink", 3, 6, ((8.3, 8, 90), (10.4, 9, 90), (12.4, 10, 90))),
    ("sink", 3, 10, ((16.5, 13, 90), (20.5, 16, 90))),
]


def catalogue(machine=None):
    """All of them, with careful speeds for hardwood, or for the circuit
    boards when they are made for these"""
    from . import library, materials
    out = []
    for m, flutes, sh, sizes in _C:
        for size in sizes:
            d, long, *more = size
            c = library.cutter("", MODELS[m][0], float(d), 0.0, flutes,
                               model=m, shank=float(sh or d))
            if long:
                c["length"] = float(long)
            for key in ("angle", "corner", "neck", "wide"):
                if more and m in FIELDS[key] and m != "tapered":
                    c[key] = float(more.pop(0))
            if m == "tapered":  # thin at the tip, the shank at the top
                c["wide"] = c["shank"]
                c["angle"] = taper(d / 2, c["wide"] / 2, long)
            c["name"] = name(c)
            c.update(materials.suggest(
                c, "fr4" if m in ("vbit", "pcb", "corn") else "hard",
                machine))
            out.append(clean(c))
    return out


def taper(r, R, long):
    """Angle that goes from a ball to the shank over a length"""
    low, high = .1, 89.0
    for _i in range(40):
        a = (low + high) / 2
        h = math.radians(a)
        if r * (1 - math.sin(h)) + (R - r * math.cos(h)) / math.tan(h) > long:
            low = a
        else:
            high = a
    return round(2 * low, 2)


def name(c):
    m, d = model(c), c["diameter"]
    bits = [title(m)]
    if m == "mill" and c["flutes"] != 2:
        bits.append(T(f"{c['flutes']} dents", f"{c['flutes']} flutes"))
    if m in EDGES:
        bits.append(f"R{corner(c):g}")
    elif m == "tapered":
        bits.append(f"R{d / 2:g}")
    elif m in ("vflute", "vspiral", "vinsert", "chamfer"):
        bits.append(f"{c['angle']:g}° Ø{wide(c):g}")
        bits.append(T(f"pointe {d:g}", f"tip {d:g}"))
    elif c["kind"] == VBIT:
        bits.append(f"{c['angle']:g}° {d:g} mm")
    else:
        bits.append(f"{d:g}")
        if c.get("length") and m not in ("pcb", "drill", "brad", "centre"):
            bits.append(f"× {c['length']:g}")
        if m in ("bull", "bowl"):
            bits.append(f"R{corner(c):g}")
        elif m in ("spot", "sink", "dovetail"):
            bits.append(f"{c['angle']:g}°")
        bits.append("mm")
    if c["kind"] != DRILL and c.get("shank", 3.175) != 3.175 \
            or m == "spot" and c["shank"] != 3.175:
        bits.append(T(f"(queue {c['shank']:g})", f"({c['shank']:g} shank)"))
    return N(" ".join(bits))
