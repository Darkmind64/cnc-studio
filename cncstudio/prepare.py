# SPDX-License-Identifier: GPL-2.0-only
"""Prepare: tools, program, printed circuit."""
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout,
                               QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QStackedWidget, QTabWidget,
                               QVBoxLayout, QWidget)

import Utils
from CNC import CNC

from . import art, catalog, touch
from .circuit import CircuitTab
from .dialogs import Cutters, cutterBox
from .i18n import N, T
from .widgets import (Duo, Panel, Row, button, card, clear, label, number,
                      row)


class ToolForm(Panel):
    """Parameters of one tool, preview, apply"""

    def __init__(self, engine, back):
        super().__init__()
        self.engine, self.tool = engine, None
        self.back = back
        self.add(row(button(T("‹ Tous les outils", "‹ All the tools"),
                            self.leave, flat=True), None))
        self.title, self.text = label(h=1), label(soft=True)
        self.picture = art.picture("", QSize(108, 72))
        head = QWidget()
        lay = QHBoxLayout(head)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        for w in (self.title, self.text):
            texts.addWidget(w)
        texts.addStretch(1)
        lay.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(texts, 1)
        self.add(head)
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
        self.picture.set_(art.scene(tool.name))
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
                f = touch.openFile(self, "", edit.text())
                if f:
                    edit.setText(f)
            return row((edit, 1), button("…", browse, tip=T(
                "Choisir un fichier", "Choose a file")))
        if t in ("float", "mm", "int"):
            w = QLineEdit("" if value in ("", None) else f"{float(value):g}")
            w.setProperty("numeric", True)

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

    # Cutter and stock: what the CAM tools use when nothing else is chosen
    def cutter(self):
        lib = self.engine.library
        self.box = cutterBox(self.engine, lib.cutterName, self.setCutter)
        self.values = label(soft=True)
        self.stock = number(float(CNC.vars["thickness"]), 0.1, 300, 2, 0.5)
        self.safe = number(float(CNC.vars["safe"]), 0.1, 100, 1, 1)
        for w, key in ((self.stock, "thickness"), (self.safe, "safe")):
            def put(v, key=key):
                CNC.vars[key] = v
                Utils.setStr("Studio", key, str(v))
                lib.apply()
            w.valueChanged.connect(put)
        self.showCutter()
        return card(
            row(label(T("Fraise", "Cutter"), h=2), (self.box, 1),
                button(T("Gérer", "Manage"), self.manage)),
            self.values,
            row((label(T("Épaisseur du brut", "Stock thickness")), 1),
                self.stock),
            row((label(T("Hauteur de sécurité", "Safe height")), 1),
                self.safe))

    def setCutter(self, name):
        self.engine.library.setCutter(name)
        self.showCutter()

    def showCutter(self):
        c = self.engine.library.cutter()
        self.values.setText(N(
            f"{c['feed']:g} mm/min, " + T("passe", "pass")
            + f" {c['stepz']:g} mm, {c['rpm']:g} " + T("tr/min", "rpm")))

    def manage(self):
        Cutters(self.engine, self).exec()
        self.box.refill(self.engine.library.cutterName)
        self.showCutter()
        self.window().prepare.circuit.refill()

    def fill(self):
        import unicodedata

        def plain(s):
            return "".join(c for c in unicodedata.normalize("NFD", s.lower())
                           if unicodedata.category(c) != "Mn")
        clear(self.list)
        find = plain(self.search.text()).split()
        rows = {}
        for tool in self.engine.tools.pluginList():
            if tool.name in catalog.HIDDEN:
                continue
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
                a, d = label(name), label(text, soft=True)
                f = a.font()
                f.setBold(True)
                a.setFont(f)
                b = Row(lambda t=tool: self.open(t), art.picture(tool.name),
                        a, d)
                b.setAccessibleName(name)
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
        self.list = QListWidget()
        self.list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self.selected)
        self.list.itemChanged.connect(self.toggled)
        g = engine.gcode
        self.tools = [
            button("", self.move(g.orderUpBlockUndo, -1), icon="up",
                   tip=T("Monter", "Move up")),
            button("", self.move(g.orderDownBlockUndo, 1), icon="down",
                   tip=T("Descendre", "Move down")),
            button(T("Dupliquer", "Duplicate"), self.duplicate),
            button(T("Supprimer", "Delete"), self.delete)]
        self.all = button(T("Tout / aucun", "All / none"), self.selectAll)
        self.all.hide()
        self.edit = QPlainTextEdit()
        self.edit.setFont(QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont))
        self.edit.textChanged.connect(
            lambda: self.apply.setEnabled(not self.loading))
        self.apply = button(T("Appliquer les modifications",
                              "Apply the changes"), self.applyText,
                            primary=True)
        self.apply.setEnabled(False)
        self.duo = Duo(
            [self.info, (self.list, 1), row(*self.tools, self.all, None)],
            [label(T("G-code du bloc", "G-code of the block"), h=2),
             (self.edit, 1), row(self.apply, None)], fill=True)
        self.duo.setWide(False, (2, 3))
        lay.addWidget(self.duo)
        engine.sig.program.connect(self.fill)
        engine.sig.running.connect(lambda r: self.setEnabled(not r))

    def setTouch(self, on):
        """Without Ctrl, a tap adds a block or removes it"""
        M = QListWidget.SelectionMode
        self.list.setSelectionMode(M.MultiSelection if on
                                   else M.ExtendedSelection)
        self.all.setVisible(on)

    def selectAll(self):
        if self.list.selectedIndexes():
            self.list.clearSelection()
        else:
            self.list.selectAll()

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
