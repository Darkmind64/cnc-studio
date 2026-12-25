# SPDX-License-Identifier: GPL-2.0-only
"""Prepare: tools, program, printed circuit."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout,
                               QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QStackedWidget, QTabWidget,
                               QVBoxLayout, QWidget)

import Utils
from CNC import CNC

from . import catalog
from .i18n import N, T
from .widgets import Panel, button, card, clear, label, number, row


class ToolForm(Panel):
    """Parameters of one tool, preview, apply"""

    def __init__(self, engine, back):
        super().__init__()
        self.engine, self.tool = engine, None
        self.back = back
        self.add(row(button(T("‹ Tous les outils", "‹ All the tools"),
                            self.leave, flat=True), None))
        self.title = self.add(label(h=1))
        self.text = self.add(label(soft=True))
        self.sel = self.add(label())
        self.box = QWidget()
        self.form = QFormLayout(self.box)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setSpacing(8)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.add(self.box)
        self.preview = button(T("Aperçu", "Preview"), self.run, primary=True)
        self.keep = button(T("Garder", "Keep"), self.accept, primary=True)
        self.drop = button(T("Annuler l'aperçu", "Discard"), self.cancel)
        self.state = label(soft=True)
        self.add(self.state)
        self.add(row(self.preview, self.keep, self.drop, None))
        self.end()
        engine.sig.program.connect(self.refresh)
        engine.sig.running.connect(lambda _r: self.refresh())

    def open(self, tool, values=None):
        self.tool = tool
        _cat, self.needs, name, text = catalog.info(tool)
        self.title.setText(name)
        self.text.setText(text)
        for k, v in (values or {}).items():
            tool[k] = v
        while self.form.rowCount():
            self.form.removeRow(0)
        for var in tool.variables:
            n, t, default, text = var[:4]
            if t == "sep":
                continue
            if n == "name":
                continue
            w = self.field(n, t, default)
            if w is None:
                continue
            if len(var) > 4 and var[4]:
                w.setToolTip(str(var[4]))
            if isinstance(w, QCheckBox):
                w.setText(text)
                self.form.addRow(w)
            else:
                self.form.addRow(text, w)
        self.box.setVisible(self.form.rowCount() > 0)
        self.refresh()

    def field(self, n, t, default):
        tool = self.tool
        value = tool[n] if tool[n] not in ("", None) else default

        def put(v):
            tool[n] = v
        if t == "bool":
            w = QCheckBox()
            w.setChecked(str(value) not in ("0", "False", ""))
            w.toggled.connect(lambda v: put(int(v)))
            return w
        if "," in t:
            w = QComboBox()
            for choice in t.split(","):
                w.addItem(_(choice), choice)
            w.setCurrentIndex(max(0, w.findData(value)))
            w.currentIndexChanged.connect(lambda _i: put(w.currentData()))
            return w
        if t == "db":
            w = QComboBox()
            w.addItem(T("Fraise actuelle", "Current tool"), "")
            for key, text in self.engine.tools[n].items():
                w.addItem(text, key)
            w.setCurrentIndex(max(0, w.findData(value)))
            w.currentIndexChanged.connect(lambda _i: put(w.currentData()))
            return w
        if t in ("file", "output"):
            edit = QLineEdit(str(value or ""))
            edit.textChanged.connect(put)

            def browse():
                f, _x = QFileDialog.getOpenFileName(self, "", edit.text())
                if f:
                    edit.setText(f)
            return row((edit, 1), button("…", browse, tip=T(
                "Choisir un fichier", "Choose a file")))
        if t in ("float", "mm", "int"):
            w = QLineEdit("" if value in ("", None) else f"{float(value):g}")

            def parse(text):
                try:
                    v = float(text.replace(",", "."))
                    put(int(v) if t == "int" else v)
                except ValueError:
                    put("" if t != "int" else 0)
            w.textChanged.connect(parse)
            return w
        w = QLineEdit(str(value or ""))
        w.textChanged.connect(put)
        return w

    def refresh(self):
        e = self.engine
        shown = e.previewCount is not None
        n = len(e.editor.blocks)
        self.preview.setText(T("Recalculer", "Recompute") if shown
                             else T("Aperçu", "Preview"))
        self.preview.setProperty("primary", not shown)
        self.preview.style().polish(self.preview)
        self.keep.setVisible(shown)
        self.drop.setVisible(shown)
        self.state.setVisible(shown)
        self.state.setText(T("Résultat affiché dans la vue. Il n'est pas "
                             "encore gardé.", "Result shown in the view, not "
                             "kept yet."))
        if self.tool is None:
            return
        self.sel.setVisible(self.needs)
        self.sel.setText(
            T(f"{n} bloc(s) sélectionné(s)", f"{n} block(s) selected") if n
            else T("Sélectionnez des blocs dans l'onglet Programme.",
                   "Select blocks in the Program tab."))
        self.preview.setEnabled(not e.running and (n > 0 or not self.needs))

    def run(self):
        blocks = list(self.source) if self.engine.previewCount is not None \
            else list(self.engine.editor.blocks)
        self.engine.cancelPreview()
        self.source = blocks
        self.engine.editor.selectBlocks(blocks)
        if not self.engine.previewTool(self.tool):
            self.engine.keepPreview()
        self.window().view.fit()

    def accept(self):
        self.engine.keepPreview()

    def cancel(self):
        self.engine.cancelPreview()
        self.engine.editor.selectBlocks(self.source)
        self.engine.sig.program.emit()

    def leave(self):
        if self.engine.previewCount is not None:
            self.cancel()
        self.back()


class ToolsTab(QStackedWidget):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        page = Panel()
        self.search = QLineEdit()
        self.search.setPlaceholderText(T("Rechercher un outil",
                                         "Search a tool"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill)
        page.add(self.search)
        page.add(self.cutter())
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        page.lay.addLayout(self.list)
        page.end()
        self.addWidget(page)
        self.form = ToolForm(engine, lambda: self.setCurrentIndex(0))
        self.addWidget(self.form)
        self.fill()

    # Tool and material: what the CAM tools use when nothing else is chosen
    def cutter(self):
        box = QWidget()
        form = QFormLayout(box)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)
        for key, text, low, high, dec, unit in (
                ("diameter", T("Diamètre", "Diameter"), 0.01, 100, 3, " mm"),
                ("cutfeed", T("Avance X/Y", "Feed X/Y"), 1, 20000, 0,
                 " mm/min"),
                ("cutfeedz", T("Avance Z", "Feed Z"), 1, 20000, 0, " mm/min"),
                ("stepz", T("Profondeur par passe", "Depth per pass"), 0.01,
                 50, 2, " mm"),
                ("thickness", T("Épaisseur du brut", "Stock thickness"), 0.1,
                 300, 2, " mm"),
                ("safe", T("Hauteur de sécurité", "Safe height"), 0.1, 100, 1,
                 " mm")):
            v = Utils.getFloat("Studio", key, float(CNC.vars[key]))
            CNC.vars[key] = v
            w = number(v, low, high, dec, 1.0 if dec < 2 else 0.1, unit)

            def put(value, key=key):
                CNC.vars[key] = value
                Utils.setStr("Studio", key, str(value))
            w.valueChanged.connect(put)
            form.addRow(text, w)
        box.setVisible(False)
        head = button("", lambda: box.setVisible(not box.isVisible()),
                      flat=True)

        def title():
            head.setText(T("Fraise ", "Tool ") + N(f"{CNC.vars['diameter']:g} "
                         f"mm, {CNC.vars['cutfeed']:g} mm/min  ▾"))
        for w in box.findChildren(QDoubleSpinBox):
            w.valueChanged.connect(lambda _v: title())
        title()
        return card(row(head, None), box)

    def fill(self):
        import unicodedata

        def plain(s):
            return "".join(c for c in unicodedata.normalize("NFD", s.lower())
                           if unicodedata.category(c) != "Mn")
        clear(self.list)
        find = plain(self.search.text()).split()
        rows = {}
        for tool in self.engine.tools.pluginList():
            cat, _needs, name, text = catalog.info(tool)
            hay = plain(f"{name} {text} {tool.name}")
            if all(w in hay for w in find):
                rows.setdefault(cat, []).append((name, text, tool))
        for key, title in catalog.categories():
            if key not in rows:
                continue
            self.list.addWidget(label(title, h=2))
            order = list(catalog.TOOLS)
            for name, text, tool in sorted(
                    rows[key], key=lambda r: order.index(r[2].name)
                    if r[2].name in order else 999):
                b = button("", lambda t=tool: self.open(t), name="row")
                lay = QVBoxLayout(b)
                lay.setContentsMargins(10, 7, 10, 7)
                lay.setSpacing(1)
                a, d = label(name, wrap=False), label(text, soft=True)
                f = a.font()
                f.setBold(True)
                a.setFont(f)
                for w in (a, d):
                    w.setAttribute(
                        Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                    lay.addWidget(w)
                b.setAccessibleName(name)
                b.setFixedHeight(76 if len(text) > 50 else 58)
                self.list.addWidget(b)
        if not rows:
            self.list.addWidget(label(T("Aucun outil trouvé.",
                                        "No tool found."), soft=True))

    def open(self, tool, values=None):
        self.form.open(tool, values)
        self.setCurrentIndex(1)


class ProgramTab(QWidget):
    def __init__(self, engine):
        super().__init__()
        self.setObjectName("panel")
        self.engine, self.loading = engine, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        self.info = label(soft=True)
        lay.addWidget(self.info)
        self.list = QListWidget()
        self.list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self.selected)
        self.list.itemChanged.connect(self.toggled)
        lay.addWidget(self.list, 2)
        g = engine.gcode
        self.tools = [
            button("", self.move(g.orderUpBlockUndo, -1), icon="up",
                   tip=T("Monter", "Move up")),
            button("", self.move(g.orderDownBlockUndo, 1), icon="down",
                   tip=T("Descendre", "Move down")),
            button(T("Dupliquer", "Duplicate"), self.duplicate),
            button(T("Supprimer", "Delete"), self.delete)]
        lay.addWidget(row(*self.tools, None))
        lay.addWidget(label(T("G-code du bloc", "G-code of the block"), h=2))
        self.edit = QPlainTextEdit()
        self.edit.setFont(QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont))
        self.edit.textChanged.connect(
            lambda: self.apply.setEnabled(not self.loading))
        lay.addWidget(self.edit, 3)
        self.apply = button(T("Appliquer les modifications",
                              "Apply the changes"), self.applyText,
                            primary=True)
        self.apply.setEnabled(False)
        lay.addWidget(row(self.apply, None))
        engine.sig.program.connect(self.fill)
        engine.sig.running.connect(lambda r: self.setEnabled(not r))

    def fill(self):
        e = self.engine
        self.loading = True
        self.list.clear()
        for i, b in enumerate(e.gcode.blocks):
            name = {"Header": T("En-tête", "Header"),
                    "Footer": T("Fin", "Footer")}.get(b.name(), b.name())
            it = QListWidgetItem(f"{name}   ({len(b)})")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if b.enable
                             else Qt.CheckState.Unchecked)
            self.list.addItem(it)
            it.setSelected(i in e.editor.blocks)
        if e.editor.blocks:
            self.list.scrollToItem(self.list.item(e.editor.blocks[0]))
        box = e.path.cutBounds()
        if box:
            d = box[1] - box[0]
            self.info.setText(N(T(
                f"{d[0]:.1f} × {d[1]:.1f} mm, profondeur "
                f"{-min(box[0][2], 0):.2f} mm, environ {minutes(e)}",
                f"{d[0]:.1f} × {d[1]:.1f} mm, depth "
                f"{-min(box[0][2], 0):.2f} mm, about {minutes(e)}")))
        else:
            self.info.setText(T("Programme vide", "Empty program"))
        self.loading = False
        self.showText()

    def showText(self):
        self.loading = True
        rows = self.engine.editor.blocks
        one = len(rows) == 1
        self.edit.setReadOnly(not one)
        self.edit.setPlainText(
            "\n".join(self.engine.gcode.blocks[rows[0]]) if one else "")
        self.edit.setPlaceholderText("" if one else T(
            "Sélectionnez un seul bloc pour voir et modifier ses lignes.",
            "Select a single block to see and edit its lines."))
        self.apply.setEnabled(False)
        self.loading = False

    def selected(self):
        if self.loading:
            return
        self.engine.editor.blocks = sorted(
            i.row() for i in self.list.selectedIndexes())
        self.showText()
        w = self.window()
        w.view.reload()
        w.prepare.tools.form.refresh()

    def toggled(self, item):
        if self.loading:
            return
        g = self.engine.gcode
        g.addUndo(g.setBlockEnableUndo(
            self.list.row(item),
            item.checkState() == Qt.CheckState.Checked))
        self.engine.refresh()

    def move(self, undo, step):
        def do():
            rows = self.engine.editor.blocks
            if len(rows) == 1 and 0 <= rows[0] + step < len(
                    self.engine.gcode.blocks):
                self.engine.gcode.addUndo(undo(rows[0]))
                self.engine.editor.blocks = [rows[0] + step]
                self.engine.refresh()
        return do

    def duplicate(self):
        g = self.engine.gcode
        with g.undoGroup("Duplicate"):
            for b in sorted(self.engine.editor.blocks, reverse=True):
                g.addUndo(g.cloneBlockUndo(b, b + 1))
        self.engine.refresh()

    def delete(self):
        self.engine.editor.deleteBlock()
        self.engine.refresh()

    def applyText(self):
        b = self.engine.editor.blocks[0]
        g = self.engine.gcode
        g.addUndo(g.setBlockLinesUndo(b, self.edit.toPlainText().split("\n")))
        self.engine.refresh()


def minutes(engine):
    s = int(engine.path.minutes * 60)
    return f"{s // 3600} h {s % 3600 // 60:02d}" if s >= 3600 else \
        f"{s // 60} min {s % 60:02d} s"


class CircuitTab(Panel):
    """Printed circuit, step by step"""

    def __init__(self, engine, goto):
        super().__init__()
        self.engine, self.goto = engine, goto
        self.done = set()
        self.add(label(T("Graver un circuit imprimé",
                         "Engrave a printed circuit"), h=1))
        self.add(label(T(
            "Exportez de KiCad les fichiers Gerber (cuivre et contour) et de "
            "perçage, puis suivez les étapes.",
            "Export the Gerber (copper and outline) and drill files from "
            "KiCad, then follow the steps."), soft=True))
        self.diameter = number(0.2, 0.05, 3, 2, 0.05)
        self.depth = number(0.1, 0.02, 1, 2, 0.02)
        self.board = number(1.6, 0.2, 5, 2, 0.1)
        self.cards = []
        self.step("copper", T("1. Pistes", "1. Copper"),
                  T("Largeur gravée par la pointe",
                    "Width cut by the bit"), self.diameter,
                  T("Importer le cuivre", "Import the copper"), self.copper)
        self.step("cut", T("2. Profondeur de gravure", "2. Engraving depth"),
                  T("Profondeur dans le cuivre", "Depth into the copper"),
                  self.depth, T("Régler la profondeur", "Set the depth"),
                  self.engrave)
        self.step("map", T("3. Relief de la plaque", "3. Board relief"),
                  T("La gravure suivra les creux et les bosses.",
                    "The engraving will follow the bumps."), None,
                  T("Mesurer le relief", "Probe the relief"),
                  lambda: self.goto("map"))
        self.step("drill", T("4. Perçage", "4. Drilling"),
                  T("Épaisseur de la plaque", "Board thickness"), self.board,
                  T("Importer les perçages", "Import the holes"), self.drill)
        self.step("outline", T("5. Découpe", "5. Cut-out"),
                  T("Contour extérieur, avec attaches.",
                    "Outside outline, with tabs."), None,
                  T("Importer le contour", "Import the outline"),
                  self.outline)
        self.end()

    def step(self, key, title, text, field, action, slot):
        b = button(action, slot)
        rows = [label(title, h=2)]
        rows.append(row((label(text, soft=True), 1), field) if field
                    else label(text, soft=True))
        rows.append(row(b, None))
        self.add(card(*rows))

    def choose(self, title, filters):
        f, _x = QFileDialog.getOpenFileName(
            self, title, Utils.getStr("File", "dir"), filters)
        return f

    def importLayer(self, filename):
        """Adds the file to the program, returns the new blocks"""
        import fileformats
        e = self.engine
        g = e.gcode
        CNC.vars["diameter"] = self.diameter.value()
        if not g.blocks:
            e.openFile(filename)
            return [i for i, b in enumerate(g.blocks)
                    if b.name() not in ("Header", "Footer")]
        part = type(g)()
        fileformats.find(filename, "import").load(part, filename)
        blocks = [b for b in part.blocks
                  if b.name() not in ("Header", "Footer")]
        pos = len(g.blocks) - (g.blocks[-1].name() == "Footer")
        g.insBlocks(pos, blocks, "Import")
        e.refresh()
        return list(range(pos, pos + len(blocks)))

    def attempt(self, fn, filename):
        try:
            fn(filename)
        except Exception as error:
            Utils.addException()
            self.engine.sig.failed.emit(
                T("Import impossible", "Import failed"), str(error))

    def copper(self, filename=None):
        filename = filename or self.choose(
            T("Couche de cuivre", "Copper layer"),
            "Gerber (*.gbr *.ger *.gtl *.gbl)")
        if filename:
            self.attempt(self._copper, filename)

    def _copper(self, filename):
        g = self.engine.gcode
        new = self.importLayer(filename)
        # the isolation is the one to engrave, not the copper itself
        keep = [i for i in new if "isolation" in g.blocks[i].name()]
        with g.undoGroup("Isolation"):
            for i in new:
                g.addUndo(g.setBlockEnableUndo(i, i in keep))
        self.engine.editor.selectBlocks(keep)
        self.engine.refresh()
        self.isolation = keep

    def engrave(self):
        e = self.engine
        keep = [i for i, b in enumerate(e.gcode.blocks)
                if "isolation" in b.name() and b.enable]
        if keep:
            e.editor.selectBlocks(keep)
            e.sig.program.emit()
        self.goto("tool", "Cut", dict(
            depth=-self.depth.value(), stepz=self.depth.value(), surface=0.0))

    def drill(self, filename=None):
        filename = filename or self.choose(
            T("Fichier de perçage", "Drill file"), "Excellon (*.drl *.xln)")
        if filename:
            self.attempt(self._drill, filename)

    def _drill(self, filename):
        self.engine.editor.selectBlocks(self.importLayer(filename))
        self.engine.sig.program.emit()
        self.goto("tool", "Drill", dict(depth=-self.board.value() - 0.2))

    def outline(self, filename=None):
        filename = filename or self.choose(
            T("Contour de la carte", "Board outline"),
            "Gerber (*.gbr *.ger *.gm1 *.gko)")
        if filename:
            self.attempt(self._outline, filename)

    def _outline(self, filename):
        self.engine.editor.selectBlocks(self.importLayer(filename))
        self.engine.sig.program.emit()
        self.goto("tool", "Profile", dict(direction="outside"))


class Prepare(QTabWidget):
    def __init__(self, engine, goto):
        super().__init__()
        self.tools = ToolsTab(engine)
        self.program = ProgramTab(engine)
        self.circuit = CircuitTab(engine, goto)
        self.addTab(self.tools, T("Outils", "Tools"))
        self.addTab(self.program, T("Programme", "Program"))
        self.addTab(self.circuit, T("Circuit imprimé", "Printed circuit"))


def projectName(engine):
    return os.path.basename(engine.gcode.filename or "")
