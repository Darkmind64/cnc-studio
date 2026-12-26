# SPDX-License-Identifier: GPL-2.0-only
"""Windows of the libraries: machines and cutters."""
import copy

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout,
                               QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QSpinBox,
                               QVBoxLayout, QWidget)

from PySide6.QtCore import QSize, Qt

from . import art, library, materials
from . import messages
from .i18n import N, T
from .library import grbl
from .widgets import Dialog, button, label, number, row


def fullName(m):
    return f"{m['brand']} {m['name']}".strip()


def describe(m):
    text = f"{m['x']:g} × {m['y']:g} × {m['z']:g} mm"
    if m["rpm"]:
        text += f", {m['rpm']:.0f} " + T("tr/min", "rpm")
    return N(text)


class Machines(Dialog):
    def __init__(self, engine, parent):
        super().__init__(parent)
        self.engine, self.lib = engine, engine.library
        self.loading = False
        self.setWindowTitle(T("Bibliothèque de machines", "Machine library"))
        self.resize(900, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        body = QHBoxLayout()
        body.setSpacing(18)
        lay.addLayout(body, 1)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(T("Rechercher une machine",
                                         "Search a machine"))
        self.search.textChanged.connect(lambda _t: self.fill())
        self.list = QListWidget()
        self.list.setIconSize(art.BENCH)
        self.list.setMinimumWidth(330)
        self.list.currentItemChanged.connect(lambda *_a: self.show_())
        left.addWidget(self.search)
        left.addWidget(self.list, 1)
        left.addWidget(row(
            button(T("Dupliquer", "Duplicate"), self.copy),
            button(T("Lire la machine", "Read the machine"), self.read,
                   tip=T("Crée un profil avec les réglages de la machine "
                         "connectée", "Makes a profile from the settings of "
                         "the connected machine")), None))
        body.addLayout(left)
        box = QWidget()
        right = QVBoxLayout(box)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)
        body.addWidget(box, 1)
        self.title = label(h=1)
        self.note = label(soft=True)
        self.picture = art.Picture("", 168, 112, QSize(168, 112))
        texts = QVBoxLayout()
        texts.addWidget(self.title)
        texts.addWidget(self.note)
        texts.addStretch(1)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(texts, 1)
        right.addLayout(head)
        self.fields = QWidget()
        form = QFormLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        self.name = QLineEdit()
        form.addRow(T("Nom", "Name"), self.name)
        self.axis = {}
        for a in "xyz":
            self.axis[a] = number(100, 1, 5000, 1)
            form.addRow(T(f"Course {a.upper()}", f"{a.upper()} travel"),
                        self.axis[a])
        self.feed = number(0, 0, 50000, 0, 100, " mm/min")
        self.rpm = number(0, 0, 100000, 0, 500, T(" tr/min", " rpm"))
        for w in (self.feed, self.rpm):
            w.setSpecialValueText(T("inconnue", "unknown"))
        form.addRow(T("Avance maximale", "Fastest feed"), self.feed)
        form.addRow(T("Broche maximale", "Fastest spindle"), self.rpm)
        self.homing = QCheckBox(T("Fins de course (prise d'origine)",
                                  "Limit switches (homing)"))
        form.addRow(self.homing)
        self.baud = QComboBox()
        self.baud.addItems(["115200", "250000", "230400", "57600", "38400",
                            "19200", "9600"])
        form.addRow(T("Vitesse du port", "Port speed"), self.baud)
        right.addWidget(self.fields)
        self.bSave = button(T("Enregistrer le profil", "Save the profile"),
                            self.save)
        self.bDelete = button(T("Supprimer", "Delete"), self.delete)
        right.addWidget(row(self.bSave, self.bDelete, None))
        right.addStretch(1)
        lay.addWidget(label(T(
            "Le profil règle seulement CNC Studio : rien n'est écrit dans la "
            "machine. Une fois connectée, la course la plus courte entre le "
            "profil et GRBL est retenue.",
            "The profile only sets CNC Studio: nothing is written to the "
            "machine. Once connected, the shorter travel of the profile and "
            "GRBL is used."), soft=True))
        lay.addWidget(row(None, button(T("Fermer", "Close"), self.reject),
                          button(T("Utiliser cette machine",
                                   "Use this machine"), self.use,
                                 primary=True)))
        self.fill(self.lib.machineId)

    def fill(self, select=None):
        select = select or (self.current() or {}).get("id")
        words = self.search.text().lower().split()
        self.loading = True
        self.list.clear()
        for m in self.lib.machines():
            text = fullName(m)
            if not all(w in text.lower() for w in words):
                continue
            it = QListWidgetItem(
                text + ("  ✓" if m["id"] == self.lib.machineId else "")
                + "\n" + describe(m))
            it.setIcon(art.benchIcon(m))
            it.setData(Qt.ItemDataRole.UserRole, m["id"])
            self.list.addItem(it)
            if m["id"] == select:
                self.list.setCurrentItem(it)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self.loading = False
        self.show_()

    def current(self):
        it = self.list.currentItem()
        return self.lib.machine(it.data(Qt.ItemDataRole.UserRole)) \
            if it else None

    def show_(self):
        m = self.current()
        if self.loading or m is None:
            return
        given = bool(m.get("builtin"))
        self.picture.set_(art.bench(m, 168, 112))
        self.title.setText(fullName(m))
        note = m.get("note", "")
        if given:
            if m["homing"] is None:
                note += T(" Fins de course à vérifier.",
                          " Limit switches to be checked.")
            if m.get("source"):
                note += T(" Source : ", " Source: ") + m["source"] + "."
            note += T(" Dupliquez le profil pour le modifier.",
                      " Duplicate the profile to change it.")
        self.note.setText(note.strip())
        self.name.setText(fullName(m))
        for a in "xyz":
            self.axis[a].setValue(m[a])
        self.feed.setValue(m["feed"] or 0)
        self.rpm.setValue(m["rpm"] or 0)
        self.homing.setChecked(bool(m["homing"]))
        self.baud.setCurrentText(str(m["baud"]))
        self.fields.setEnabled(not given)
        self.bSave.setVisible(not given)
        self.bDelete.setVisible(not given)

    def copy(self):
        m = self.current()
        if m:
            m = dict(m, brand="", name=fullName(m) + T(" (copie)", " (copy)"),
                     note="", source="", homing=bool(m["homing"]))
            self.search.clear()
            self.fill(self.lib.addMachine(m)["id"])

    def read(self):
        if not self.engine.connected() or grbl("130") is None:
            messages.tell(self, self.windowTitle(), T(
                "Connectez d'abord une machine GRBL.",
                "Connect a GRBL machine first."))
            return
        m = dict(brand="", name=T("Ma machine", "My machine"), note="",
                 source="", x=grbl("130"), y=grbl("131"), z=grbl("132"),
                 feed=min(grbl("110") or 0, grbl("111") or 0) or None,
                 rpm=grbl("30"), homing=bool(grbl("22")), baud=115200,
                 controller=self.engine.controller)
        self.search.clear()
        self.fill(self.lib.addMachine(m)["id"])

    def save(self):
        m = self.current()
        name = self.name.text().strip()
        if not m or m.get("builtin") or not name:
            return
        m.update(brand="", name=name, feed=self.feed.value() or None,
                 rpm=self.rpm.value() or None,
                 homing=self.homing.isChecked(),
                 baud=int(self.baud.currentText()),
                 **{a: w.value() for a, w in self.axis.items()})
        self.lib.save()
        if m["id"] == self.lib.machineId:
            self.lib.apply()
        self.fill(m["id"])

    def delete(self):
        m = self.current()
        if m and messages.ask(self, self.windowTitle(), T(
                f"Supprimer « {fullName(m)} » ?",
                f"Delete “{fullName(m)}”?"), T("Supprimer", "Delete")):
            self.lib.removeMachine(m["id"])
            self.fill()

    def use(self):
        m = self.current()
        if m:
            if not m.get("builtin"):
                self.save()
            self.lib.setMachine(m["id"])
            self.engine.sig.state.emit()
            self.accept()


class Cutters(Dialog):
    def __init__(self, engine, parent):
        super().__init__(parent)
        self.engine, self.lib = engine, engine.library
        self.loading = False
        self.setWindowTitle(T("Bibliothèque de fraises", "Cutter library"))
        self.resize(780, 660)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        body = QHBoxLayout()
        body.setSpacing(18)
        lay.addLayout(body, 1)
        left = QVBoxLayout()
        self.list = QListWidget()
        art.icons(self.list)
        self.list.setMinimumWidth(290)
        self.list.currentItemChanged.connect(lambda *_a: self.show_())
        left.addWidget(self.list, 1)
        left.addWidget(row(button(T("Ajouter", "Add"), self.add),
                           button(T("Dupliquer", "Duplicate"), self.copy),
                           button(T("Supprimer", "Delete"), self.delete),
                           None))
        body.addLayout(left)
        box = QWidget()
        form = QFormLayout(box)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        body.addWidget(box, 1)
        self.name = QLineEdit()
        self.kind = art.icons(QComboBox())
        for k, text in library.kinds().items():
            self.kind.addItem(art.icon(library.cutter(
                "", k, .2 if k == library.VBIT else 2.0, 40)), text, k)
        self.kind.currentIndexChanged.connect(
            lambda _i: self.angle.setEnabled(
                self.kind.currentData() == library.VBIT))
        self.flutes = QSpinBox()
        self.flutes.setRange(1, 12)
        self.flutes.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.w = dict(
            diameter=number(1, 0.01, 100, 3, 0.1),
            angle=number(0, 0, 179, 0, 5, "°"),
            feed=number(1, 1, 20000, 0, 50, " mm/min"),
            feedz=number(1, 1, 20000, 0, 10, " mm/min"),
            stepz=number(1, 0.01, 50, 2, 0.1),
            rpm=number(0, 0, 100000, 0, 500, T(" tr/min", " rpm")))
        self.angle = self.w["angle"]
        self.picture = art.cutterPicture(self.lib.cutter(),
                                         QSize(330, 76), True)
        form.addRow(self.picture)
        self.kind.currentIndexChanged.connect(lambda _i: self.draw())
        self.flutes.valueChanged.connect(lambda _v: self.draw())
        for key in ("diameter", "angle"):
            self.w[key].valueChanged.connect(lambda _v: self.draw())
        form.addRow(T("Nom", "Name"), self.name)
        form.addRow(T("Type", "Type"), self.kind)
        for key, text in (
                ("diameter", T("Diamètre (ou pointe)", "Diameter (or tip)")),
                ("angle", T("Angle", "Angle"))):
            form.addRow(text, self.w[key])
        form.addRow(T("Dents", "Flutes"), self.flutes)
        self.material = QComboBox()
        self.material.addItem(T("En général", "In general"), "")
        for k, text in materials.names().items():
            self.material.addItem(text, k)
        self.material.setCurrentIndex(max(0, self.material.findData(
            self.lib.material)))
        self.material.currentIndexChanged.connect(lambda _i: self.speeds())
        self.bSuggest = button(T("Proposer", "Suggest"), self.suggest, tip=T(
            "Valeurs de départ pour cette matière, à essayer sur une chute",
            "Starting values for this material, to try on a scrap"))
        form.addRow(T("Matière", "Material"),
                    row((self.material, 1), self.bSuggest))
        for key, text in (
                ("feed", T("Avance X/Y", "Feed X/Y")),
                ("feedz", T("Avance Z", "Feed Z")),
                ("stepz", T("Profondeur par passe", "Depth per pass")),
                ("rpm", T("Broche", "Spindle"))):
            form.addRow(text, self.w[key])
        self.used = label()
        self.bReset = button(T("Remettre à zéro", "Reset"), self.reset)
        form.addRow(T("Temps d'usinage", "Time used"),
                    row((self.used, 1), self.bReset))
        self.limit = number(0, 0, 1000, 1, 1, " h")
        self.limit.setSpecialValueText(T("aucun", "none"))
        form.addRow(T("Rappel d'usure après", "Remind after"), self.limit)
        form.addRow(button(T("Enregistrer la fraise", "Save the cutter"),
                           self.store))
        lay.addWidget(label(T(
            "Les fraises fournies ont des valeurs de départ prudentes : "
            "ajustez-les à votre machine et à la matière.",
            "The cutters given have careful starting values: adjust them to "
            "your machine and material."), soft=True))
        lay.addWidget(row(None, button(T("Fermer", "Close"), self.reject),
                          button(T("Utiliser cette fraise",
                                   "Use this cutter"), self.use,
                                 primary=True)))
        self.fill(self.lib.cutterName)

    def fill(self, select=None):
        self.loading = True
        self.list.clear()
        for c in self.lib.cutters:
            self.list.addItem(QListWidgetItem(art.icon(c), c["name"]))
            if c["name"] == select:
                self.list.setCurrentRow(self.list.count() - 1)
        if self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        self.loading = False
        self.show_()

    def current(self):
        i = self.list.currentRow()
        return self.lib.cutters[i] if 0 <= i < len(self.lib.cutters) else None

    def show_(self):
        c = self.current()
        if self.loading or c is None:
            return
        self.name.setText(c["name"])
        self.kind.setCurrentIndex(self.kind.findData(c["kind"]))
        self.flutes.setValue(int(c["flutes"]))
        for k in "diameter", "angle":
            self.w[k].setValue(c[k])
        self.angle.setEnabled(c["kind"] == library.VBIT)
        self.limit.setValue(c.get("limit", 0) / 3600)
        self.speeds()
        self.showUsed()

    def speeds(self):
        """Those of the material, the general ones when it has none"""
        c, key = self.current(), self.material.currentData()
        if c:
            for k, v in self.lib.suited(c, key).items():
                if k in materials.KEYS:
                    self.w[k].setValue(v)
        self.bSuggest.setEnabled(bool(key))

    def suggest(self):
        c = library.cutter("", self.kind.currentData(),
                           self.w["diameter"].value(), self.angle.value(),
                           self.flutes.value())
        for k, v in materials.suggest(c, self.material.currentData(),
                                      self.lib.machine()).items():
            self.w[k].setValue(v)

    def showUsed(self):
        s = int(self.current().get("used", 0) / 60)
        self.used.setText(f"{s // 60} h {s % 60:02d}")
        self.bReset.setEnabled(bool(self.current().get("used")))

    def reset(self):
        self.current().pop("used", None)
        self.lib.save()
        self.showUsed()

    def draw(self):
        """The cutter as typed, before it is saved"""
        self.picture.set_(art.cutter(library.cutter(
            "", self.kind.currentData(), self.w["diameter"].value(),
            self.angle.value(), self.flutes.value()), 330, 76, True))

    def free(self, name, but=None):
        used = {c["name"] for c in self.lib.cutters if c is not but}
        out, i = name, 2
        while out in used:
            out, i = f"{name} ({i})", i + 1
        return out

    def add(self, c=None):
        c = c or library.cutter(T("Nouvelle fraise", "New cutter"),
                                library.MILL, 3.175)
        c["name"] = self.free(c["name"])
        self.lib.cutters.append(c)
        self.lib.save()
        self.fill(c["name"])

    def copy(self):
        if self.current():
            c = copy.deepcopy(self.current())
            c.pop("used", None)  # another cutter, a new one
            self.add(c)

    def delete(self):
        c = self.current()
        if c and len(self.lib.cutters) > 1:
            self.lib.cutters.remove(c)
            if self.lib.cutterName == c["name"]:
                self.lib.cutterName = self.lib.cutters[0]["name"]
            self.lib.apply()
            self.lib.save()
            self.fill()

    def store(self):
        c = self.current()
        name = self.name.text().strip()
        if not c or not name:
            return
        active = c["name"] == self.lib.cutterName
        c.update(name=self.free(name, c), kind=self.kind.currentData(),
                 flutes=self.flutes.value(), limit=round(
                     self.limit.value() * 3600),
                 **{k: self.w[k].value() for k in ("diameter", "angle")})
        speeds = {k: self.w[k].value() for k in materials.KEYS}
        key = self.material.currentData()
        if speeds != {k: self.lib.suited(c, key)[k] for k in speeds}:
            self.lib.keepSpeeds(c, key, speeds)
        if c["kind"] != library.VBIT:
            c["angle"] = 0.0
        if active:
            self.lib.cutterName = c["name"]
        self.lib.apply()
        self.lib.save()
        self.fill(c["name"])

    def use(self):
        self.store()
        c = self.current()
        if c:
            self.lib.setCutter(c["name"])
            self.accept()


def cutterBox(engine, name=None, changed=None):
    """A list of the cutters of the library"""
    w = art.icons(QComboBox())

    def fill(select=None):
        w.blockSignals(True)
        select = select or w.currentText() or name
        w.clear()
        for c in engine.library.cutters:
            w.addItem(art.icon(c), c["name"])
        w.setCurrentIndex(max(0, w.findText(select or "")))
        w.blockSignals(False)
    w.refill = fill
    fill(name)
    if changed:
        w.currentTextChanged.connect(changed)
    return w
