# SPDX-License-Identifier: GPL-2.0-only
"""Buttons of the user: a name and lines of G-code"""
import json
import os
import re

from PySide6.QtWidgets import (QFormLayout, QGridLayout, QLineEdit,
                               QPlainTextEdit, QVBoxLayout)

import Interpreter
import Utils

from . import messages
from .i18n import T
from .widgets import Dialog, Panel, button, clear, expand, label, row


def path():
    return os.path.join(Utils.configDir, "buttons.json")


def read():
    try:
        with open(path(), encoding="utf-8") as f:
            return [r for r in json.load(f) if r.get("name")
                    and isinstance(r.get("lines"), list)]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def write(rows):
    with open(path() + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    os.replace(path() + ".tmp", path())


def risk(lines):
    """What a click does that has to be confirmed"""
    rows = [re.sub(r"\(.*?\)|;.*|\s", "", s).upper() for s in lines]
    text = "\n".join(rows)
    out = []
    if any(re.search(r"\$H|\$J|G38|G28(?!\.1)|G30(?!\.1)|%", s)
           or re.search(r"[XYZABC][-+.\d\[]", s)
           and not re.search(r"G10|G92|G28\.1|G30\.1", s) for s in rows):
        out.append(T("déplace la machine", "moves the machine"))
    if re.search(r"M0*[34](?!\d)", text):
        out.append(T("lance la broche", "starts the spindle"))
    if re.search(r"\$N?\d+=|\$RST", text):
        out.append(T("change un réglage de la machine",
                     "changes a setting of the machine"))
    if re.search(r"G10|G92", text):
        out.append(T("change le zéro pièce", "changes the work zero"))
    return out


class Edit(Dialog):
    def __init__(self, parent, item=None):
        super().__init__(parent)
        self.setWindowTitle(T("Bouton personnalisé", "Button of yours"))
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        form = QFormLayout()
        form.setSpacing(10)
        self.name = QLineEdit(item["name"] if item else "")
        self.lines = QPlainTextEdit("\n".join(item["lines"]) if item else "")
        self.lines.setMinimumHeight(140)
        form.addRow(T("Nom", "Name"), self.name)
        form.addRow(T("Commandes, une par ligne", "Commands, one per line"),
                    self.lines)
        lay.addLayout(form)
        self.error = label()
        lay.addWidget(self.error)
        self.remove = False
        drop = button(T("Supprimer", "Delete"), self.drop)
        drop.setVisible(item is not None)
        lay.addWidget(row(drop, None,
                          button(T("Annuler", "Cancel"), self.reject),
                          button(T("Enregistrer", "Save"), self.save,
                                 primary=True)))

    def value(self):
        return dict(name=self.name.text().strip(), lines=[
            s.strip() for s in self.lines.toPlainText().split("\n")
            if s.strip()])

    def drop(self):
        self.remove = True
        self.accept()

    def save(self):
        v = self.value()
        if not v["name"] or not v["lines"]:
            self.error.setText(T("Il faut un nom et au moins une commande.",
                                 "A name and at least one command are "
                                 "needed."))
        else:
            self.accept()


class MacroTab(Panel):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.add(row((label(T("Mes boutons", "My buttons"), h=1), 1),
                     button(T("Ajouter", "Add"), lambda: self.edit(None))))
        self.hint = self.add(label(T(
            "Vos commandes répétées en un appui, par exemple rejoindre une "
            "hauteur ou souffler les copeaux.",
            "Your repeated commands in one tap, for example go to a height "
            "or blow the chips."), soft=True))
        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        self.lay.addLayout(self.grid)
        self.end()
        self.rows = read()
        engine.sig.state.connect(self.update_)
        self.fill()

    def fill(self):
        clear(self.grid)
        self.go = []
        for i, r in enumerate(self.rows):
            b = expand(button(r["name"], lambda r=r: self.run(r)))
            b.setToolTip("\n".join(r["lines"]))
            self.go.append(b)
            self.grid.addWidget(b, i, 0)
            self.grid.addWidget(button("", lambda i=i: self.edit(i),
                                       icon="gear", flat=True,
                                       tip=T("Modifier", "Edit")), i, 1)
        self.hint.setVisible(not self.rows)
        self.update_()

    def update_(self):
        for b in self.go:
            b.setEnabled(self.engine.ready())

    def edit(self, i):
        d = Edit(self.window(), None if i is None else self.rows[i])
        if not d.exec():
            return
        if d.remove:
            del self.rows[i]
        elif i is None:
            self.rows.append(d.value())
        else:
            self.rows[i] = d.value()
        write(self.rows)
        self.fill()

    def run(self, r):
        e = self.engine
        errors = Interpreter.check(r["lines"], e, sandbox=True, python=False)
        if errors:
            e.sig.failed.emit(r["name"], "\n".join(errors[:5]))
            return
        why = risk(r["lines"])
        if why and not messages.ask(
                self.window(), r["name"],
                T("Ce bouton ", "This button ") + ", ".join(why) + T(
                    ". Rien ne vérifie la course.\n\n",
                    ". Nothing checks the travel.\n\n")
                + "\n".join(r["lines"][:12])
                + ("\n…" if len(r["lines"]) > 12 else ""),
                T("Envoyer", "Send")):
            return
        if not e.ready():
            return
        if r["lines"] == ["$H"]:
            e.home()
            return
        for line in e.foldG92():
            e.sendGCode(line)
        # a G91 or G20 left behind would change the next moves
        modes = [] if all(s.startswith("$") for s in r["lines"]) \
            else ["G90G21"]
        e.submit([*r["lines"], *modes], sandbox=True)
