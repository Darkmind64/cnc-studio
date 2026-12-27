# SPDX-License-Identifier: GPL-2.0-only
"""Prepare: tools, program, printed circuit."""
from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout,
                               QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QStackedWidget, QTabWidget,
                               QVBoxLayout, QWidget)

import Utils
from CNC import CNC

from . import art, catalog, fit, materials, messages, theme, touch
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
        self.scheme = art.Scheme()
        self.lay.insertWidget(self.lay.indexOf(self.sel), self.scheme)
        self.large = self.add(label())
        self.checked = None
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
            self.follow(w, n)
            if len(var) > 4 and var[4]:
                w.setToolTip(str(var[4]))
            if isinstance(w, QCheckBox):
                w.setText(text)
                self.form.addRow(w)
            else:
                self.form.addRow(text, w)
        self.box.setVisible(self.form.rowCount() > 0)
        self.scheme.set_(tool)
        self.refresh()

    def follow(self, w, n):
        """The field being filled lights up in the drawing"""
        for x in (w, *w.findChildren(QWidget)):
            x.setProperty("variable", n)
            x.installEventFilter(self)

    def eventFilter(self, w, ev):
        if ev.type() == QEvent.Type.FocusIn and w.property("variable"):
            self.scheme.light(w.property("variable"))
        return super().eventFilter(w, ev)

    # tools that follow a closed shape: does the cutter go everywhere?
    def side(self):
        t = self.tool
        if t.name == "Pocket":
            return fit.INSIDE, False
        if t.name == "Profile":
            return (fit.INSIDE if t["pocket"] else t["direction"]
                    or fit.INSIDE), False
        if t.name == "Offset":
            return t["ProfileDir"] or fit.INSIDE, True
        return None

    def checkSize(self):
        e, view = self.engine, getattr(self.window(), "view", None)
        if view is None or e.previewCount is not None:
            return  # the shapes are hidden: what was found stays
        how = self.side() if self.tool else None
        text, bad = "", []
        if how and e.editor.blocks:
            c = e.library.cutter()
            key = self.tool["endmill"]
            if key not in ("", None):
                name = e.tools["EndMill"].get(key, "name")
                c = e.library.cutter(name) if name else c
            d = c["diameter"]
            now = (e.path.seg.tobytes() if len(e.path.seg) < 50000 else
                   id(e.path.seg)), tuple(e.editor.blocks), how, d
            if now == self.checked:
                return
            self.checked = now
            outlines = fit.shapes(e, e.editor.blocks)
            if len(outlines) > 300:
                outlines = []
            bad = fit.zones(outlines, d, *how)
            if bad:
                other = fit.better(e.library, outlines, d, *how)
                text = T(f"« {c['name']} » n'entre pas dans {len(bad)} "
                         "endroit(s), en rouge sur la vue. ",
                         f"“{c['name']}” does not go in {len(bad)} place(s), "
                         "red in the view. ") + (T(
                    f"« {other['name']} » passerait partout.",
                    f"“{other['name']}” would go everywhere.") if other
                    else T("Aucune fraise de la bibliothèque n'y passe.",
                           "No cutter of the library does."))
        else:
            self.checked = None
        view.setZones("fit", bad)
        self.large.setText(text)
        self.large.setVisible(bool(text))
        self.large.setStyleSheet(
            f"color: {theme.colors['warn']}; font-weight: 700")

    def field(self, n, t, default):
        tool = self.tool
        value = tool[n] if tool[n] not in ("", None) else default

        def put(v):
            tool[n] = v
            self.scheme.update()
            self.checkSize()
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
            w.addItem(T("Aucune", "None") if n == "flat" else
                      T("Fraise actuelle", "Current tool"), "")
            for key, text in tool._db(n).items():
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
        self.checkSize()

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
        self.tool = None
        self.checkSize()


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
        self.material = QComboBox()
        self.material.addItem(T("Non précisée", "Not given"), "")
        for k, text in materials.names().items():
            self.material.addItem(text, k)
        self.material.currentIndexChanged.connect(
            lambda _i: self.setMaterial(self.material.currentData()))
        self.advice = label(soft=True)
        self.propose = button("", self.suggest)
        self.stock = number(float(CNC.vars["thickness"]), 0.1, 300, 2, 0.5)
        self.safe = number(float(CNC.vars["safe"]), 0.1, 100, 1, 1)
        for w, key in ((self.stock, "thickness"), (self.safe, "safe")):
            def put(v, key=key):
                CNC.vars[key] = v
                Utils.setStr("Studio", key, str(v))
                lib.apply()
                if key == "thickness" and touch.main:
                    touch.main.view.outdated()
            w.valueChanged.connect(put)
        self.refill()
        return card(
            row(label(T("Fraise", "Cutter"), h=2), (self.box, 1),
                button(T("Gérer", "Manage"), self.manage)),
            row(label(T("Matière", "Material"), wrap=False),
                (self.material, 1)),
            self.values, self.advice, row(self.propose, None),
            row((label(T("Épaisseur du brut", "Stock thickness")), 1),
                self.stock),
            row((label(T("Hauteur de sécurité", "Safe height")), 1),
                self.safe))

    def refill(self):
        lib = self.engine.library
        if lib.material not in materials.ROWS:
            lib.material = ""
        self.box.refill(lib.cutterName)
        self.material.blockSignals(True)
        self.material.setCurrentIndex(max(0, self.material.findData(
            lib.material)))
        self.material.blockSignals(False)
        self.showCutter()

    def changed(self):
        self.showCutter()
        self.engine.sig.state.emit()
        if touch.main:
            touch.main.view.outdated()
            self.form.refresh()

    def setCutter(self, name):
        self.engine.library.setCutter(name)
        self.changed()

    def setMaterial(self, key):
        self.engine.library.setMaterial(key)
        self.changed()

    def suggest(self):
        """Starting values for the material, used once agreed"""
        lib = self.engine.library
        c, key = lib.raw(), lib.material
        v = materials.suggest(c, key, lib.machine())
        if messages.ask(self, T("Valeurs de départ", "Starting values"), N(T(
                f"« {c['name']} » dans : {materials.names()[key]}\n\n"
                f"Avance {v['feed']:g} mm/min\n"
                f"Plongée {v['feedz']:g} mm/min\n"
                f"Passe de {v['stepz']:g} mm\nBroche {v['rpm']} tr/min\n\n"
                "Elles sont prudentes mais ne connaissent ni votre machine "
                "ni la qualité de la fraise : essayez sur une chute.",
                f"“{c['name']}” in: {materials.names()[key]}\n\n"
                f"Feed {v['feed']:g} mm/min\nPlunge {v['feedz']:g} mm/min\n"
                f"Pass of {v['stepz']:g} mm\nSpindle {v['rpm']} rpm\n\n"
                "They are careful but know neither your machine nor the "
                "quality of the cutter: try on a scrap."))
                + ("\n\n" + materials.note(key) if materials.note(key)
                   else ""),
                T("Utiliser ces valeurs", "Use these values")):
            lib.keepSpeeds(c, key, v)
            self.changed()

    def showCutter(self):
        lib = self.engine.library
        c, raw, key = lib.cutter(), lib.raw(), lib.material
        kept = key in raw.get("by", {})
        self.advice.setText("" if not key else materials.note(key) if kept
                            else T("Cette fraise n'est pas encore réglée "
                                   "pour cette matière : ses valeurs "
                                   "générales sont utilisées.",
                                   "This cutter is not set for this material "
                                   "yet: its general values are used."))
        self.advice.setVisible(bool(self.advice.text()))
        self.propose.setText(T("Revoir les valeurs proposées",
                               "See the suggested values") if kept else
                             T("Proposer des valeurs", "Suggest values"))
        self.propose.setProperty("primary", not kept)
        self.propose.style().polish(self.propose)
        self.propose.parentWidget().setVisible(bool(key)) \
            if self.propose.parentWidget() else None
        self.values.setText(N(
            f"{c['feed']:g} mm/min, " + T("passe", "pass")
            + f" {c['stepz']:g} mm, {c['rpm']:g} " + T("tr/min", "rpm")))

    def manage(self):
        Cutters(self.engine, self).exec()
        self.refill()
        self.changed()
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
        self.asking = False
        self.shown = None  # block in the editor: its number and its lines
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

    # --- changes typed and not applied: they are not machined
    def pending(self):
        return self.apply.isEnabled()

    def settle(self):
        """Asks what to do of them. False if the user goes back to them"""
        if not self.pending():
            return True
        r = messages.choose(self.window(), T(
            "Modifications non appliquées", "Changes not applied"), T(
            "Vous avez modifié le G-code d'un bloc sans l'appliquer. Ces "
            "modifications ne sont pas dans le programme.",
            "You changed the G-code of a block without applying it. These "
            "changes are not in the program."), [
                ("back", T("Revenir", "Go back"), False),
                ("drop", T("Abandonner", "Discard"), False),
                ("apply", T("Appliquer", "Apply"), True)])
        if r == "apply":
            self.applyText()
        elif r == "drop":
            self.apply.setEnabled(False)
            self.showText()
        return r in ("apply", "drop")

    def fill(self):
        e = self.engine
        typed = self.edit.toPlainText() if self.pending() else None
        shown = self.shown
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
        # the same block as before: what was typed is still there
        if typed is not None and shown and self.shown \
                and shown[1] == self.shown[1]:
            self.edit.setPlainText(typed)

    def showText(self):
        self.loading = True
        rows = self.engine.editor.blocks
        one = len(rows) == 1
        self.shown = (rows[0], list(self.engine.gcode.blocks[rows[0]])) \
            if one else None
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
        if self.pending():
            # Later: a question within a click would leave the button down
            QTimer.singleShot(0, self.leaveBlock)
            return
        self.engine.editor.blocks = sorted(
            i.row() for i in self.list.selectedIndexes())
        self.showText()
        w = self.window()
        w.view.reload()
        w.prepare.tools.form.refresh()

    def leaveBlock(self):
        if not self.pending() or self.asking:
            return
        rows = sorted(i.row() for i in self.list.selectedIndexes())
        if rows == [self.shown[0]]:
            return
        self.asking = True
        try:
            if not self.settle():
                rows = [self.shown[0]]
        finally:
            self.asking = False
        self.loading = True
        for i in range(self.list.count()):
            self.list.item(i).setSelected(i in rows)
        self.loading = False
        if rows != [self.shown[0]]:
            self.selected()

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
        g, b = self.engine.gcode, self.shown[0]
        self.apply.setEnabled(False)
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
