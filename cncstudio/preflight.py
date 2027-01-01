# SPDX-License-Identifier: GPL-2.0-only
"""Checks before a program is sent. BLOCK stops the start, WARN asks."""
from CNC import CNC

from . import cutters
from .i18n import N, T
from .toolpath import travel

OK, WARN, BLOCK = "ok", "warn", "block"

# Words GRBL 1.1 runs, and the ones the engine handles for it
GRBL = {"G" + g for g in (
    "0 1 2 3 4 10 17 18 19 20 21 28 28.1 30 30.1 38.2 38.3 38.4 38.5 40 "
    "43.1 49 53 54 55 56 57 58 59 61 80 90 91 91.1 92 92.1 93 94").split()}
GRBL |= {"M" + m for m in "0 1 2 3 4 5 6 7 8 9 30".split()}
GRBL |= {"G" + g for g in "81 82 83 85 86 89 98 99".split()}  # expanded
TOL = 0.01


def number(key):
    try:
        return float(CNC.vars.get("grbl_" + key))
    except (TypeError, ValueError):
        return None


def run(engine, at=None):
    """at: block and line an interrupted program starts again from"""
    out = []

    def add(level, title, detail=""):
        out.append((level, N(title), N(detail)))
    p = engine.path
    hw = engine.hwState()

    # --- machine
    if not engine.connected():
        add(BLOCK, T("Machine non connectée", "Machine not connected"),
            T("Ouvrez la connexion en bas de la fenêtre.",
              "Open the connection at the bottom of the window."))
    elif engine.estop():
        add(BLOCK, T("Arrêt d'urgence enfoncé", "Emergency stop pressed"),
            T("Déverrouillez le bouton, puis refaites l'origine.",
              "Release the button, then home the machine."))
    elif hw != "Idle":
        add(BLOCK, T(f"La machine n'est pas prête ({hw})",
                     f"The machine is not ready ({hw})"),
            T("Déverrouillez-la ou attendez la fin du mouvement.",
              "Unlock it or wait for the end of the move."))
    else:
        add(OK, T("Machine connectée et prête", "Machine connected, ready"))

    lost = engine.lostPlace()
    if lost == "home":
        add(BLOCK, T("Position perdue : origine machine à refaire",
                     "Position lost: homing needed"),
            T("La machine s'est arrêtée brutalement, elle ne sait plus "
              "exactement où elle est. Faites « Origine machine » : vos "
              "zéros seront de nouveau justes.",
              "The machine stopped abruptly and no longer knows exactly "
              "where it is. Use “Home”: your zeros are then right again."))
    elif lost:
        add(BLOCK, T("Position perdue : zéro pièce à refaire",
                     "Position lost: work zero to be set again"),
            T("La machine s'est arrêtée brutalement et n'a pas de prise "
              "d'origine. Refaites le zéro de X, Y et Z.",
              "The machine stopped abruptly and has no homing. Set the zero "
              "of X, Y and Z again."))
    if at:
        if engine.connected() and number("22") and not engine.homed \
                and not lost:
            add(BLOCK, T("Origine machine à refaire", "Homing needed"),
                T("Après une coupure ou une alarme, la machine ne sait plus "
                  "où elle est.", "After a power cut or an alarm the machine "
                  "no longer knows where it is."))
        add(WARN, T("Le programme reprend en cours de route",
                    "The program starts part way"),
            T("Si vous avez changé la fraise, refaites d'abord le zéro Z. La "
              "pièce ne doit pas avoir bougé.", "If you changed the cutter, "
              "set the Z zero first. The work must not have moved."))
    # --- program
    cut, box = p.cutBounds(), p.allBounds()
    if cut is None:
        add(BLOCK, T("Aucun usinage dans le programme",
                     "Nothing to machine in the program"))
        return out
    errors = engine.checkLines()
    if errors or p.errors:
        first = errors[0] if errors else f"{p.errors[0][2]}: {p.errors[0][3]}"
        add(BLOCK, T("Lignes illisibles ou refusées",
                     "Unreadable or refused lines"), first)
    unknown = sorted(p.words - GRBL)
    if unknown and engine.controller.startswith("GRBL"):
        add(WARN, T("Commandes inconnues de GRBL 1.1",
                    "Commands unknown to GRBL 1.1"),
            ", ".join(unknown[:12]))
    elif not errors and not p.errors:
        add(OK, T("Toutes les commandes sont reconnues",
                  "All the commands are known"))
    if len(p.tools) > 1 and CNC.toolPolicy == 1:
        add(WARN, T(f"{len(p.tools)} outils dans le programme",
                    f"{len(p.tools)} tools in the program"),
            T("Les changements d'outil sont ignorés : tout sera usiné avec "
              "la même fraise.", "Tool changes are skipped: everything will "
              "be cut with the same tool."))

    # --- travel
    unknown = []
    if engine.connected():
        box, unknown = engine.reach()
    if unknown:
        add(WARN, T("Zéro pièce inconnu : ", "Work zero not known: ")
            + " ".join(unknown), T(
                "La machine n'a pas donné leur position : la course n'est "
                "pas contrôlée pour ces parties du programme.",
                "The machine did not give their position: the travel is not "
                "checked for these parts of the program."))
    fixed = sorted(p.words & {"G28", "G30"})
    if fixed:
        add(WARN, T("Le programme va à une position enregistrée : ",
                    "The program goes to a stored position: ")
            + " ".join(fixed), T(
                "Elle est dans la mémoire de la machine et n'est pas "
                "contrôlée. Vérifiez que le trajet est libre.",
                "It is in the memory of the machine and is not checked. Make "
                "sure the way is clear."))
    moved = sorted(p.words & {"G10", "G92"})
    if moved:
        add(WARN, T("Le programme déplace le zéro pièce : ",
                    "The program moves the work zero: ") + " ".join(moved),
            T("La course ne peut pas être contrôlée après cette commande.",
              "The travel can't be checked after this command."))
    size = box[1] - box[0]
    big = [a.upper() for k, a in enumerate("xyz") if size[k] > travel(a) + TOL]
    if big:
        add(BLOCK, T("Programme plus grand que la machine",
                     "Program larger than the machine"),
            " ".join(f"{a} {size['XYZ'.index(a)]:.1f} > "
                     f"{travel(a.lower()):.0f} mm" for a in big))
    elif engine.connected():
        homing = number("22")
        if engine.table():
            outside = engine.outside(*box)
            if outside:
                add(BLOCK, T("Le programme sort de la course",
                             "The program leaves the travel"),
                    T("Dépassement ", "Beyond by ") + ", ".join(outside))
            else:
                add(OK, T("Le programme tient dans la course",
                          "The program fits the travel"))
        elif homing:
            add(WARN, T("Course non vérifiable", "Travel can't be checked"),
                T("Faites « Origine machine » pour que le logiciel situe le "
                  "plateau.", "Use “Home” so the program can locate the "
                  "table."))
        else:
            add(WARN, T("Course non vérifiable", "Travel can't be checked"),
                T("Sans prise d'origine machine ($22=0), seule la taille est "
                  "contrôlée. Assurez-vous que la place est libre.",
                  "Without homing ($22=0) only the size is checked. Make "
                  "sure there is room."))

    # --- work zero
    if engine.passCutter and engine.connected() \
            and engine.zCutter != engine.passCutter:
        add(BLOCK, T("Zéro Z à refaire", "Z zero to be set again"),
            T(f"Montez « {engine.passCutter} », puis refaites le zéro Z.",
              f"Fit “{engine.passCutter}”, then set the Z zero again."))
    if engine.connected():
        missing = [a.upper() for a in "xyz" if a not in engine.zeroed]
        if missing:
            add(WARN, T("Zéro pièce non réglé depuis la connexion : ",
                        "Work zero not set since the connection: ")
                + " ".join(missing),
                T("Le zéro mémorisé par la machine sera utilisé. Pour le "
                  "refaire : Régler, Déplacer, machine à l'arrêt.",
                  "The zero stored in the machine will be used. To set it "
                  "again: Set up, Move, with the machine still."))
        else:
            add(OK, T("Zéro pièce réglé sur X, Y et Z",
                      "Work zero set on X, Y and Z"))

    if engine.connected() and engine.g92():
        add(BLOCK, T("Zéro pièce temporaire (G92)",
                     "Temporary work zero (G92)"),
            T("La machine l'oublierait à la prochaine coupure. Refaites un "
              "zéro sur n'importe quel axe : il sera enregistré pour de bon.",
              "The machine would forget it at the next power off. Set a zero "
              "again on any axis: it is then stored for good."))
    # --- relief
    if engine.gcode.probe.points and not engine.mapDone():
        add(BLOCK, T("Mesure du relief incomplète", "Relief not complete"),
            T("Refaites la mesure ou effacez-la.", "Measure again or clear "
              "it."))
    elif engine.mapDone():
        r = engine.gcode.probe
        out_ = max(r.xmin - cut[0][0], cut[1][0] - r.xmax,
                   r.ymin - cut[0][1], cut[1][1] - r.ymax)
        if engine.mapMoved:
            add(WARN, T("Zéro X ou Y changé depuis la mesure du relief",
                        "X or Y zero changed since the relief"),
                T("Le relief ne correspond plus à la pièce : mesurez-le de "
                  "nouveau.", "The relief no longer matches the work: "
                  "measure it again."))
        elif out_ > 2 and -cut[0][2] < 0.5:
            add(WARN, T("Programme plus grand que le relief mesuré",
                        "Program larger than the relief"),
                T(f"Il dépasse de {out_:.1f} mm.",
                  f"It is {out_:.1f} mm beyond."))
        else:
            add(OK, T("Relief appliqué", "Relief applied"))

    # --- profile
    if engine.connected():
        diff = engine.library.differences()
        if diff:
            add(WARN, T("La machine diffère du profil choisi",
                        "The machine differs from the profile"),
                ", ".join(diff))

    worn = engine.library.worn(engine.inUse())
    if worn:
        hours = worn["used"] / 3600
        add(WARN, T(f"Fraise à vérifier : {worn['name']}",
                    f"Cutter to check: {worn['name']}"),
            T(f"{hours:.1f} h d'usinage. Changez-la si elle est usée, puis "
              "remettez son compteur à zéro dans la bibliothèque de fraises.",
              f"{hours:.1f} h of machining. Change it if it is worn, then "
              "reset its counter in the cutter library."))
    # --- feed, spindle, depth
    if not p.feedFirst:
        add(BLOCK, T("Aucune vitesse d'avance avant la première coupe",
                     "No feed before the first cut"),
            T("Dans Préparer, Programme, ajoutez par exemple F300 à la fin de "
              "la première ligne G1, puis « Appliquer les modifications ».",
              "In Prepare, Program, add for example F300 at the end of the "
              "first G1 line, then “Apply the changes”."))
    machine = engine.library.machine()
    rpm = number("30") or (machine and machine["rpm"])
    if not p.spindleFirst:
        add(WARN, T("Broche non démarrée avant la première coupe",
                    "Spindle not started before the first cut"),
            T("Normal si vous l'allumez à la main.",
              "Fine if you switch it on by hand."))
    elif rpm and p.maxSpindle > rpm:
        add(WARN, T("Vitesse de broche au-dessus du maximum",
                    "Spindle speed above the maximum"),
            f"S{p.maxSpindle:.0f} > {rpm:.0f}")
    else:
        add(OK, T("Broche et avance définies", "Spindle and feed set"))
    if p.sinkingRapids:
        add(WARN, T("Déplacement rapide sous la surface",
                    "Rapid move below the surface"),
            T(f"{p.sinkingRapids} déplacement(s) G0 en X/Y avec Z négatif.",
              f"{p.sinkingRapids} G0 move(s) in X/Y with a negative Z."))
    c = engine.library.raw(engine.inUse())
    if cutters.model(c) in cutters.UNDERCUT:
        add(WARN, T("Cette fraise coupe en dessous de son col",
                    "This cutter cuts below its neck"), cutters.use(
                        cutters.model(c)))
    add(OK, T(f"Profondeur maximale {-min(cut[0][2], 0):.2f} mm",
              f"Deepest cut {-min(cut[0][2], 0):.2f} mm"))
    return out


def worst(results):
    levels = [r[0] for r in results]
    return BLOCK if BLOCK in levels else WARN if WARN in levels else OK
