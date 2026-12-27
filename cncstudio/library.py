# SPDX-License-Identifier: GPL-2.0-only
"""Libraries of machines and cutters, kept in the settings folder.

The machines given here come from the makers' published figures. They only
set CNC Studio: nothing is written to the machine, and what GRBL reports
once connected goes first.
"""
import math
import os

import Utils
from CNC import CNC

from . import store, toolpath
from .i18n import T

# id, brand, name, X, Y, Z travel (mm), fastest feed (mm/min, None when the
# maker gives none), spindle (rpm), limit switches, source, note (fr, en)
_M = [
    ("cubiko", "Genmitsu", "Cubiko", 145, 110, 39, 2000, 10000, True,
     "sainsmart.com, manualslib.de",
     "Palpeur Z fourni avec la machine. Réglages comparés à ceux d'une vraie "
     "machine.",
     "Z probe supplied with the machine. Settings compared with a real "
     "machine."),
    ("3018pro", "Genmitsu", "3018-PRO", 300, 180, 45, None, 9000, False,
     "sainsmart.com",
     "Broche de 9 000 à 20 000 tr/min selon la version : valeur la plus "
     "basse retenue. Pas de fins de course.",
     "Spindle from 9,000 to 20,000 rpm depending on the version: the lowest "
     "is used. No limit switches."),
    ("3018prover", "Genmitsu", "3018-PROVer (V1)", 260, 155, 35, None, 10000,
     True, "sainsmart.com, all3dp.com", "", ""),
    ("3018prover2", "Genmitsu", "3018-PROVer V2", 284, 180, 40, 2000, 10000,
     True, "sainsmart.com, manualslib.de", "", ""),
    ("3020promax", "Genmitsu", "3020-PRO MAX", 300, 200, 72, None, 12000,
     True, "sainsmart.com", "", ""),
    ("3020promax2", "Genmitsu", "3020-PRO MAX V2", 300, 205, 78, None, 12000,
     None, "sainsmart.com", "", ""),
    ("4030xl", "Genmitsu", "PROVerXL 4030", 400, 300, 110, 2000, 12000, True,
     "cnx-software.com, all3dp.com", "", ""),
    ("4030xl2", "Genmitsu", "PROVerXL 4030 V2", 400, 300, 110, 5000, 10000,
     None, "sainsmart.com", "", ""),
    ("4040pro", "Genmitsu", "4040-PRO", 400, 400, 78, None, None, None,
     "easel.com", "Vitesse de broche non publiée.",
     "Spindle speed not published."),
    ("masuter", "FoxAlien", "Masuter 4040", 400, 380, 55, None, 10000, None,
     "easel.com", "", ""),
    ("4040xe", "FoxAlien", "4040-XE", 400, 400, 55, 2000, 10000, True,
     "foxalien.com",
     "Course Z de 55 ou 65 mm selon la version : la plus courte est retenue.",
     "Z travel of 55 or 65 mm depending on the version: the shortest is "
     "used."),
    ("xepro", "FoxAlien", "XE-PRO", 400, 400, 95, None, 12000, None,
     "woodartsupply.com", "", ""),
    ("vevor3018", "VEVOR", "3018", 300, 180, 40, None, None, None,
     "walmart.com", "Vitesse de broche non publiée.",
     "Spindle speed not published."),
    ("3018", T, "", 300, 180, 40, None, 9000, False, "",
     "Pour les 3018 sans marque : mesurez la course réelle.",
     "For unbranded 3018 machines: measure the real travel."),
]

# Travel ($130 to $132) read on real machines, longer than the published one:
# no difference to report, the published one stays the limit
REPORTED = {"cubiko": (152, 113, 39)}


def builtinMachines():
    out = []
    for (k, brand, name, x, y, z, feed, rpm, homing, src, fr, en) in _M:
        if brand is T:
            brand, name = T("Générique", "Generic"), "3018"
        out.append(dict(id=k, brand=brand, name=name, x=x, y=y, z=z,
                        feed=feed, rpm=rpm, homing=homing, source=src,
                        note=T(fr, en), baud=115200, controller="GRBL1",
                        builtin=True))
    return out


MILL, VBIT, DRILL, BALL = "mill", "vbit", "drill", "ball"


def kinds():
    return {MILL: T("Fraise droite", "End mill"),
            VBIT: T("Pointe à graver", "Engraving bit"),
            DRILL: T("Foret", "Drill"),
            BALL: T("Fraise boule", "Ball nose")}


def cutter(name, kind, diameter, angle=0.0, flutes=2, feed=300.0, feedz=60.0,
           stepz=0.5, rpm=9000):
    return dict(name=name, kind=kind, diameter=diameter, angle=angle,
                flutes=flutes, feed=feed, feedz=feedz, stepz=stepz, rpm=rpm)


def starters():
    """Careful values, to be adjusted to the machine and the material"""
    return [
        cutter(T("Pointe 20° 0,1 mm", "Bit 20° 0.1 mm"), VBIT, 0.1, 20, 1,
               300, 60, 0.1),
        cutter(T("Fraise 1 mm", "End mill 1 mm"), MILL, 1.0, 0, 2, 250, 60,
               0.3),
        cutter(T("Fraise 2 mm", "End mill 2 mm"), MILL, 2.0, 0, 2, 350, 80,
               0.5),
        cutter(T("Fraise 3,175 mm", "End mill 3.175 mm"), MILL, 3.175, 0, 2,
               500, 100, 0.5),
        cutter(T("Foret 0,8 mm", "Drill 0.8 mm"), DRILL, 0.8, 0, 2, 60, 60,
               0.8),
        cutter(T("Foret 1 mm", "Drill 1 mm"), DRILL, 1.0, 0, 2, 60, 60, 1.0),
    ]


def width(c, depth):
    """Width a cutter leaves at a depth: a pointed bit cuts wider deeper"""
    if c["kind"] == VBIT and c["angle"]:
        return c["diameter"] + 2 * abs(depth) * math.tan(
            math.radians(c["angle"] / 2))
    return c["diameter"]


def sound(data):
    """What can be used of a file changed by hand or damaged"""
    from . import materials

    def good(rows, texts, numbers):
        return [r for r in rows if isinstance(r, dict)
                and all(isinstance(r.get(k), str) for k in texts)
                and all(isinstance(r.get(k), (int, float))
                        and math.isfinite(r[k]) for k in numbers)] \
            if isinstance(rows, list) else []

    def rows(v):
        return [p for p in v if isinstance(p, list) and len(p) == 3
                and isinstance(p[0], str) and all(isinstance(
                    n, (int, float)) for n in p[1:])] \
            if isinstance(v, list) else []
    out = dict(
        machines=[{"feed": None, "rpm": None, "homing": None, "note": "",
                   "source": "", "baud": 115200, "controller": "GRBL1", **m}
                  for m in good(data.get("machines"),
                                ("id", "brand", "name"), "xyz")],
        cutters=[c for c in good(
            data.get("cutters"), ("name", "kind"),
            ("diameter", "angle", "flutes", "feed", "feedz", "stepz", "rpm"))
            if c["kind"] in kinds() and isinstance(c.get("by", {}), dict)])
    places = data.get("places")
    out["places"] = {k: rows(v) for k, v in places.items()} \
        if isinstance(places, dict) else {}
    for k in "machine", "cutter", "material":
        out[k] = data[k] if isinstance(data.get(k), str) else ""
    if out["material"] not in materials.ROWS:
        out["material"] = ""
    return out


class Library:
    def __init__(self, engine):
        self.engine = engine
        self.path = os.path.join(Utils.configDir, "library.json")
        read = store.readJson(self.path, dict)
        data = sound(read)
        rows = [(data[k], read.get(k) or []) for k in ("machines", "cutters")]
        if any(not isinstance(b, list) or len(a) != len(b) for a, b in rows):
            store.aside(self.path)  # what can't be used is not lost
        self.own = data["machines"]
        self.cutters = data["cutters"] or starters()
        self.machineId = data["machine"]
        self.cutterName = data["cutter"] or self.cutters[0]["name"]
        self.places = data["places"]  # machine: [name, x, y]
        self.material = data["material"]
        self.apply()
        if store.damaged:
            self.save()

    def save(self):
        store.writeJson(self.path, dict(
            machines=self.own, cutters=self.cutters, machine=self.machineId,
            cutter=self.cutterName, places=self.places,
            material=self.material))

    # --- machines
    def machines(self):
        return self.own + builtinMachines()

    def machine(self, key=None):
        key = self.machineId if key is None else key
        return next((m for m in self.machines() if m["id"] == key), None)

    def setMachine(self, key):
        self.machineId = key
        self.apply()
        self.save()

    def addMachine(self, m):
        used = {x["id"] for x in self.own}
        m = {k: v for k, v in m.items() if k != "builtin"}
        m["id"] = next(f"own{i}" for i in range(1, 10000)
                       if f"own{i}" not in used)
        self.own.append(m)
        self.save()
        return m

    def removeMachine(self, key):
        self.own = [m for m in self.own if m["id"] != key]
        if self.machineId == key:
            self.machineId = ""
        self.save()

    def differences(self):
        """What the connected machine says that the profile does not"""
        m, out = self.machine(), []
        if m is None:
            return out
        for key, what, value in (
                ("130", T("course X", "X travel"), m["x"]),
                ("131", T("course Y", "Y travel"), m["y"]),
                ("132", T("course Z", "Z travel"), m["z"])):
            real = grbl(key)
            known = REPORTED.get(m["id"], ())[int(key) - 130:][:1]
            if real is not None and abs(real - value) > 1 \
                    and real not in known:
                out.append(f"{what} {real:g} mm ({m['name']} : {value:g})")
        homing = grbl("22")
        if homing is not None and m["homing"] is not None \
                and bool(homing) != m["homing"]:
            out.append(T("fins de course activés", "homing on") if homing
                       else T("fins de course désactivés", "homing off"))
        return out

    # --- cutters
    def raw(self, name=None):
        name = self.cutterName if name is None else name
        return next((c for c in self.cutters if c["name"] == name),
                    self.cutters[0])

    def cutter(self, name=None, material=None):
        """With its speeds for a material, the chosen one if none is given.
        Its general speeds when none were kept for this material"""
        return self.suited(self.raw(name), material)

    def suited(self, c, material=None):
        key = self.material if material is None else material
        return {**c, **c.get("by", {}).get(key, {})}

    def setMaterial(self, key):
        self.material = key
        self.apply()
        self.save()

    def keepSpeeds(self, c, key, values):
        """Speeds of a cutter for a material, or in general without one"""
        (c.setdefault("by", {}).setdefault(key, {}) if key
         else c).update(values)
        self.apply()
        self.save()

    def wear(self, name, seconds):
        """Time spent cutting, by cutter"""
        c = next((c for c in self.cutters if c["name"] == name), None)
        if c is not None and seconds > 0:
            c["used"] = round(c.get("used", 0) + seconds, 1)
            self.save()

    def worn(self, name=None):
        """The cutter if it went past its reminder"""
        c = self.raw(name)
        return c if c.get("limit") and c.get("used", 0) >= c["limit"] \
            else None

    def setCutter(self, name):
        self.cutterName = name
        self.apply()
        self.save()

    def drillFor(self, diameter):
        c = next((c for c in self.cutters if c["kind"] == DRILL
                  and abs(c["diameter"] - diameter) < 0.051), None)
        if c is None:
            c = cutter(T(f"Foret {diameter:g} mm", f"Drill {diameter:g} mm"),
                       DRILL, diameter, feed=60.0, stepz=min(diameter, 1.0))
        return c

    # --- to the engine
    def apply(self, c=None):
        """Sets the engine for the machine and a cutter"""
        m = self.machine()
        c = c or self.cutter()
        toolpath.profile = m is not None
        if m:
            for a in "xyz":
                setattr(CNC, "travel_" + a, float(m[a]))
        self.engine.respace()
        CNC.vars.update(diameter=c["diameter"], cutfeed=c["feed"],
                        cutfeedz=c["feedz"], stepz=c["stepz"])
        self.fillEndMills(c)
        rpm = c["rpm"]
        if m and m["rpm"]:
            rpm = min(rpm, m["rpm"])
        g = self.engine.gcode
        g.header = f"M3 S{rpm:.0f}\nG4 P3"
        g.footer = f"G0 Z{max(10.0, float(CNC.vars['safe'])):g}\nM5"

    def fillEndMills(self, current):
        """The end mills the CAM tools let choose from are this library"""
        em = self.engine.tools["EndMill"]
        em.values.clear()
        rows = list(self.cutters)
        at = next((i for i, c in enumerate(rows)
                   if c["name"] == current["name"]), None)
        if at is None:
            at = len(rows)
            rows.append(current)
        for i, c in enumerate(rows):
            for k, v in (("number", i + 1), ("name", c["name"]),
                         ("diameter", c["diameter"]), ("angle", c["angle"]),
                         ("flutes", c["flutes"]), ("stepover", 40.0),
                         ("shape", {VBIT: "V-cutting", BALL: "Ball End"}.get(
                             c["kind"], "Square End")),
                         ("axis", max(3.175, c["diameter"])),
                         ("length", max(20.0, 8 * c["diameter"]))):
                em.values[f"{k}.{i}"] = v
        em.n = len(rows)
        em.current = at
        em.update()
        CNC.vars["diameter"] = current["diameter"]


def grbl(key):
    try:
        return float(CNC.vars.get("grbl_" + key))
    except (TypeError, ValueError):
        return None
