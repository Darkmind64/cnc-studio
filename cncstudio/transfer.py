# SPDX-License-Identifier: GPL-2.0-only
"""Machines, cutters and buttons in one file: backup, or another computer."""
import json
import math
import os
import time

import Utils

from . import cutters, library, macros, store
from .i18n import T

FORMAT = "cncstudio-settings"
LIMIT = 5_000_000  # bytes


def data(lib):
    from . import __version__
    return dict(format=FORMAT, version=1, program=__version__,
                machines=lib.own, machine=lib.machineId, cutters=lib.cutters,
                cutter=lib.cutterName, material=lib.material,
                places=lib.places, buttons=macros.read())


def save(lib, path):
    store.writeJson(path, data(lib))


def backup(lib):
    """Kept before a file replaces everything, the last five"""
    d = os.path.join(Utils.configDir, "backup")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, time.strftime("%Y-%m-%d_%H%M%S") + ".cncstudio")
    save(lib, path)
    for old in sorted(f for f in os.listdir(d)
                      if f.endswith(".cncstudio"))[:-5]:
        os.remove(os.path.join(d, old))
    return path


def real(v, low, high):
    v = float(v)
    if not math.isfinite(v) or not low <= v <= high:
        raise ValueError(v)
    return v


def text(v):
    if not isinstance(v, str) or not v.strip() or len(v) > 200:
        raise ValueError(v)
    return v.strip()


def readMachine(m):
    def some(v, high):
        return None if v in (None, 0) else real(v, 0, high)
    return dict(id=text(m["id"]), brand=str(m.get("brand") or "")[:80],
                name=text(m["name"]), note=str(m.get("note") or "")[:500],
                source=str(m.get("source") or "")[:200],
                x=real(m["x"], 1, 5000), y=real(m["y"], 1, 5000),
                z=real(m["z"], 1, 5000), feed=some(m.get("feed"), 50000),
                rpm=some(m.get("rpm"), 100000),
                homing=None if m.get("homing") is None
                else bool(m["homing"]), baud=int(real(
                    m.get("baud") or 115200, 1200, 4000000)),
                controller=str(m.get("controller") or "GRBL1")[:20])


def speeds(c):
    return dict(feed=real(c["feed"], 1, 20000),
                feedz=real(c["feedz"], 1, 20000),
                stepz=real(c["stepz"], .01, 50),
                rpm=real(c["rpm"], 0, 100000))


def readCutter(c):
    from . import materials
    if c["kind"] not in library.kinds():
        raise ValueError(c["kind"])
    out = dict(name=text(c["name"]), kind=c["kind"],
               diameter=real(c["diameter"], .01, 100),
               angle=real(c.get("angle") or 0, 0, 179),
               flutes=int(real(c.get("flutes") or 2, 1, 12)), **speeds(c))
    out.update({k: v for k, v in cutters.clean(
        {**c, **out}).items() if k in ("model", *cutters.EXTRA)})
    by = {k: speeds(v) for k, v in (c.get("by") or {}).items()
          if k in materials.ROWS}
    if by:
        out["by"] = by
    for k in "used", "limit":
        if c.get(k):
            out[k] = real(c[k], 0, 1e9)
    return out


def read(path):
    """Checked before anything is changed. Raises ValueError"""
    wrong = T("Ce fichier n'est pas une sauvegarde de CNC Studio, ou il est "
              "abîmé.", "This file is not a backup of CNC Studio, or it is "
              "damaged.")
    try:
        if os.path.getsize(path) > LIMIT:
            raise ValueError(wrong)
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if d["format"] != FORMAT:
            raise ValueError(wrong)
        if d["version"] != 1:
            raise ValueError(T(
                "Sauvegarde d'une version plus récente de CNC Studio : "
                "mettez-le d'abord à jour.", "Backup of a newer CNC Studio: "
                "update it first."))
        cutters = [readCutter(c) for c in d["cutters"]]
        if not cutters or len({c["name"] for c in cutters}) < len(cutters):
            raise ValueError(wrong)
        buttons = [dict(name=text(b["name"]),
                        lines=[str(s)[:500] for s in b["lines"]])
                   for b in d.get("buttons", [])]
        places = {str(k): [[text(n), real(x, -5000, 5000),
                            real(y, -5000, 5000)] for n, x, y in rows]
                  for k, rows in (d.get("places") or {}).items()}
        return dict(machines=[readMachine(m) for m in d["machines"]],
                    machine=str(d.get("machine") or ""), cutters=cutters,
                    cutter=str(d.get("cutter") or ""),
                    material=str(d.get("material") or ""), places=places,
                    buttons=buttons)
    except (KeyError, TypeError, AttributeError, OSError,
            json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValueError(wrong) from e
    except ValueError as e:
        raise ValueError(str(e) if " " in str(e) else wrong) from e


def replace(lib, d):
    from . import materials
    backup(lib)
    lib.own, lib.cutters = d["machines"], d["cutters"]
    lib.places = d["places"]
    lib.material = d["material"] if d["material"] in materials.ROWS else ""
    lib.machineId = d["machine"] if lib.machine(d["machine"]) else ""
    names = [c["name"] for c in lib.cutters]
    lib.cutterName = d["cutter"] if d["cutter"] in names else names[0]
    macros.write(d["buttons"])
    lib.apply()
    lib.save()


def add(lib, d):
    """What is not here yet. Nothing here is changed. Counts of machines,
    cutters, buttons and places"""
    backup(lib)
    count = [0, 0, 0, 0]
    ids = {m["id"]: m["id"] for m in library.builtinMachines()}
    same = {(m["brand"], m["name"]): m["id"] for m in lib.own}
    for m in d["machines"]:
        key = m["brand"], m["name"]
        new = same.get(key)
        if new is None:
            new = same[key] = lib.addMachine(m)["id"]
            count[0] += 1
        ids[m["id"]] = new
    for k, rows in d["places"].items():
        if k in ids:
            here = lib.places.get(ids[k], [])
            names = {p[0] for p in here}
            fresh = [p for p in rows if p[0] not in names]
            if fresh:
                lib.places[ids[k]] = here + fresh
                count[3] += len(fresh)
    names = {c["name"] for c in lib.cutters}
    for c in d["cutters"]:
        if c["name"] not in names:
            lib.cutters.append(c)
            count[1] += 1
    rows = macros.read()
    names = {r["name"] for r in rows}
    fresh = [b for b in d["buttons"] if b["name"] not in names]
    if fresh:
        macros.write(rows + fresh)
    count[2] = len(fresh)
    lib.apply()
    lib.save()
    return count
