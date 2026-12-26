# SPDX-License-Identifier: GPL-2.0-only
"""The program read by the machine itself, in the check mode of GRBL ($C): it
answers each line as if it ran it, and nothing moves. With its soft limits on
it also refuses what leaves its travel, by an alarm that ends the reading."""
import re

from CNC import CNC

from .i18n import T

# What the check mode really writes in the memory of the machine, or needs
WRITES = re.compile(r"G0*(10|28\.1|30\.1)(?![\d.])|^\s*(\$|%%)", re.I)


class Check:
    def __init__(self, engine):
        import time
        self.engine = engine
        self.errors = []     # ((block, line) or None, text, code)
        self.total = 0
        self.cancelled = False
        self.failure = ""
        self.modes = list(CNC.vars["G"])
        self.limits = bool(engine.softLimits() and engine.homed)
        self.stage = "enter"
        self.until = time.time() + 5
        for line in engine.foldG92():  # leaving the mode forgets the G92
            engine.sendGCode(line)
        engine.sendGCode("$C")

    @staticmethod
    def writes(engine):
        """First line that would change the memory of the machine, or ''"""
        return next((str(x) for b in engine.gcode.blocks if b.enable
                     for x in b if WRITES.search(re.sub(r"\(.*?\)|;.*", "",
                                                        str(x)))), "")

    def refused(self, code, failed, alarm):
        """From the serial thread. True: the reading goes on"""
        e = self.engine
        if self.stage != "run":
            return False
        i = e._acked - 1
        self.errors.append((
            e._paths[i] if 0 <= i < len(e._paths) else None,
            str(failed or "").strip(), code.strip()))
        return not alarm

    def step(self, now):
        e = self.engine
        if self.stage == "enter":
            if e.hwState() == "Check":
                self.stage = "run"
                e.job, e.manual, e.aborted = "check", False, False
                e.shift, e.done0 = None, 0.0
                e.total = self.total = sum(
                    len(b) for b in e.gcode.blocks if b.enable)
                e.submit(e.gcode.compile(), sandbox=True, python=False,
                         job=True)
            elif now > self.until:
                self.failure = T(
                    "La machine n'est pas passée en mode vérification.",
                    "The machine did not enter its check mode.")
                self.end()
        elif self.stage == "run":
            if e.running or e.programs:
                return
            self.stage = "leave"
            self.cancelled = e.aborted
            if CNC.vars.get("errline") and not self.errors:
                self.errors.append((None, CNC.vars["errline"],
                                    CNC.vars.get("errcode") or ""))
            # Its reset is the only way out, also after an alarm. The modes
            # of the program are not the ones to come back to
            CNC.vars["G"] = self.modes
            CNC.updateG()
            e.purgeController()
        elif not e._purge and e.queue.empty() and not e.sline \
                and e.hwState() not in ("Check", "ALARM", "Alarm"):
            e.clearError()
            self.end()
        elif e._purge:
            self.until = now + 5
        elif now > self.until:  # the state tells what is wrong
            self.end()

    def end(self):
        e = self.engine
        e.check, e.job = None, ""
        e.sig.state.emit()
        if not self.cancelled:
            e.sig.checked.emit(self)

    def text(self):
        """Title and text for the user"""
        from controllers._GenericGRBL import ERROR_CODES
        if self.failure:
            return T("Vérification impossible", "Can't check"), self.failure
        if not self.errors:
            said = T(f"La machine accepte les {self.total} lignes du "
                     "programme.", f"The machine accepts the {self.total} "
                     "lines of the program.")
            if self.limits:
                said += T(" Aucune ne sort de sa course.",
                          " None leaves its travel.")
            return T("Programme accepté", "Program accepted"), said + T(
                "\n\nElle a lu les commandes, sans bouger. Elle ne voit ni "
                "les brides, ni la fraise montée, ni la profondeur dans la "
                "pièce.", "\n\nIt read the commands, without moving. It sees "
                "neither the clamps, nor the cutter fitted, nor the depth in "
                "the work.")
        rows = []
        for where, line, code in self.errors[:8]:
            at = T(f"Ligne {where[1] + 1} du bloc "
                   f"« {self.engine.gcode.blocks[where[0]].name()} » : ",
                   f"Line {where[1] + 1} of block "
                   f"“{self.engine.gcode.blocks[where[0]].name()}”: ") \
                if where and where[0] < len(self.engine.gcode.blocks) else ""
            rows.append(f"{at}{line}\n{ERROR_CODES.get(code, code)}")
        n = len(self.errors)
        if n > 8:
            rows.append(T(f"Et {n - 8} autres.", f"And {n - 8} more."))
        if self.errors[-1][2].startswith("ALARM"):
            rows.append(T("La lecture s'est arrêtée là. Rien n'a bougé.",
                          "The reading ended there. Nothing moved."))
        return T(f"{n} ligne(s) refusée(s)", f"{n} line(s) refused"), \
            "\n\n".join(rows)
