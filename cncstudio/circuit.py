# SPDX-License-Identifier: GPL-2.0-only
"""Prepare > Printed circuit: files, settings, then one pass per cutter."""
import copy
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QSpinBox,
                               QVBoxLayout)

import Utils

from . import art, cutters, library, passes, theme, touch
from .dialogs import cutterBox
from .i18n import N, T
from .widgets import Duo, Panel, button, card, clear, label, number, row


class CircuitTab(Panel):
    FILTERS = {
        passes.COPPER: "Gerber (*.gbr *.ger *.gtl *.gbl)",
        passes.OUTLINE: "Gerber (*.gbr *.ger *.gm1 *.gko)",
        passes.DRILL: "Excellon (*.drl *.xln)"}

    def __init__(self, engine, goto):
        super().__init__()
        self.bridges, self.copper = [], None
        self.stale, self.boxed = "", None
        self.warned, self.notes = [], []
        self.made = None, None  # settings the passes were made with
        # a moment after the last change: a number is typed digit by digit
        self.later = QTimer(self)
        self.later.setSingleShot(True)
        self.later.setInterval(500)
        self.later.timeout.connect(self.again)
        self.engine, self.goto = engine, goto
        self.files = {}
        self.passes, self.active = [], None
        self.add(label(T("Graver un circuit imprimé",
                         "Engrave a printed circuit"), h=1))
        names = {passes.COPPER: T("Cuivre", "Copper"),
                 passes.OUTLINE: T("Contour", "Outline"),
                 passes.DRILL: T("Perçage", "Drill")}
        self.rows = {}
        items = [row((label(T("Fichiers de KiCad", "Files of KiCad"), h=2),
                      1),
                     button(T("Choisir le dossier", "Choose the folder"),
                            self.folder))]
        for key, name in names.items():
            shown = label("", soft=True)
            self.rows[key] = shown
            text = label(name, wrap=False)
            text.setFixedWidth(62)
            items.append(row(text, (shown, 1), button(
                "…", lambda k=key: self.choose(k), tip=T(
                    f"Choisir le fichier : {name}",
                    f"Choose the file: {name}"))))
        self.side = QComboBox()
        self.side.addItem(T("Dessus", "Front"), False)
        self.side.addItem(T("Dessous (retourné)", "Back (turned over)"),
                          True)
        self.side.currentIndexChanged.connect(lambda _i: self.rescan())
        items.append(row((label(T("Face gravée", "Engraved side")), 1),
                         self.side))
        files = card(*items)

        lib = engine.library

        def pick(kind):
            return next((c["name"] for c in lib.cutters
                         if c["kind"] == kind and cutters.general(c)),
                        None)
        self.engraver = cutterBox(engine, pick(library.VBIT),
                                  lambda _t: self.changed())
        self.outliner = cutterBox(engine, pick(library.MILL),
                                  lambda _t: self.changed())
        self.depth = number(Utils.getFloat("Studio", "pcbdepth", 0.1), 0.02,
                            1, 2, 0.02)
        self.board = number(Utils.getFloat("Studio", "pcbboard", 1.6), 0.2,
                            5, 2, 0.1)
        self.depth.valueChanged.connect(lambda _v: self.changed())
        self.board.valueChanged.connect(lambda _v: self.changed())
        for w, key in ((self.depth, "pcbdepth"), (self.board, "pcbboard")):
            w.valueChanged.connect(
                lambda v, key=key: Utils.setStr("Studio", key, str(v)))
        self.clearing = number(Utils.getFloat("Studio", "pcbclear", 0.0), 0,
                               5, 2, 0.1)
        self.clearing.setSpecialValueText(T("Un seul trait", "One cut"))
        self.clearing.setToolTip(T(
            "Plus large : les pistes sont plus faciles à souder, la gravure "
            "est plus longue. Les pistes voisines ne sont jamais entamées.",
            "Wider: the tracks are easier to solder, engraving takes longer. "
            "The tracks beside are never cut."))
        self.clearing.valueChanged.connect(lambda v: (
            Utils.setStr("Studio", "pcbclear", str(v)), self.changed()))
        self.tabs = QSpinBox()
        self.tabs.setRange(0, 20)
        self.tabs.setValue(4)
        self.tabs.valueChanged.connect(lambda _v: self.changed())
        self.tabs.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.wide = label(soft=True)
        self.add(Duo([files], [card(
            label(T("Réglages", "Settings"), h=2),
            row((label(T("Gravure", "Engraving")), 1), (self.engraver, 2)),
            row((label(T("Profondeur de gravure", "Engraving depth")), 1),
                self.depth),
            row((label(T("Cuivre retiré autour des pistes",
                         "Copper removed around the tracks")), 1),
                self.clearing),
            self.wide,
            row((label(T("Découpe", "Cut-out")), 1), (self.outliner, 2)),
            row((label(T("Épaisseur de la plaque", "Board thickness")), 1),
                self.board),
            row((label(T("Attaches", "Tabs")), 1), self.tabs))]))
        self.build = self.add(button(
            T("Préparer les passages", "Prepare the passes"), self.make,
            primary=True))
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        self.lay.addLayout(self.list)
        self.end()
        engine.sig.finished.connect(self.finished)
        engine.sig.running.connect(lambda _r: self.fill())
        engine.sig.zero.connect(self.fill)
        self.showFiles()
        self.showWidth()

    # --- files
    def folder(self):
        d = touch.openFolder(
            self, T("Dossier de fabrication de KiCad", "KiCad plot folder"),
            Utils.getStr("Studio", "pcbdir"))
        if d:
            self.openFolder(d)

    def openFolder(self, d):
        self.dir = d
        Utils.setStr("Studio", "pcbdir", d.replace("%", "%%"))
        self.files = passes.findFiles(d, self.side.currentData())
        self.showFiles()
        self.changed()

    def rescan(self):
        if getattr(self, "dir", None):
            self.openFolder(self.dir)

    def choose(self, key):
        f = touch.openFile(
            self, "", Utils.getStr("Studio", "pcbdir"), self.FILTERS[key])
        if f:
            self.files[key] = passes.drills(*os.path.split(f)) \
                if key == passes.DRILL else f
            self.showFiles()
            self.changed()

    def showFiles(self):
        for key, w in self.rows.items():
            f = self.files.get(key)
            names = [os.path.basename(x) for x in
                     (f if isinstance(f, list) else [f]) if x]
            w.setText("\n".join(names) or T("aucun", "none"))
        self.build.setEnabled(bool(self.files.get(passes.COPPER))
                              and not self.engine.running)

    def showWidth(self):
        c = self.engine.library.raw(self.engraver.currentText())
        w, d = cutters.width(c, self.depth.value()), self.clearing.value()
        n = passes.cuts(w, d)
        more = (f". {n} traits par piste" if n > 1 else
                ". Déjà plus large que la valeur demandée" if d else "",
                f". {n} cuts for each track" if n > 1 else
                ". Already wider than asked" if d else "")
        self.wide.setText(N(T(f"Largeur gravée à cette profondeur : "
                              f"{w:.2f} mm" + more[0],
                              f"Width engraved at this depth: {w:.2f} mm"
                              + more[1])))

    def refill(self):
        self.engraver.refill()
        self.outliner.refill()
        self.changed()

    # --- passes
    def changed(self):
        """A setting: the passes already made follow it"""
        if not hasattr(self, "wide"):
            return  # the page is being built
        self.showWidth()
        if self.passes:
            self.later.start()

    def settings(self):
        """What the engraving comes from, then the other passes"""
        def cut(name, kind):
            c = self.engine.library.cutter(name, kind)
            # not the time it was used: it changes with each program
            return {k: v for k, v in c.items()
                    if k not in ("used", "limit", "by")}
        f = dict(self.files)
        both = (self.side.currentData(), f.get(passes.COPPER),
                f.get(passes.OUTLINE))
        return ((*both, cut(self.engraver.currentText(), passes.BOARD),
                 self.depth.value(), self.clearing.value()),
                (*both, f.get(passes.DRILL),
                 cut(self.outliner.currentText(), passes.BOARD),
                 self.board.value(), self.tabs.value()))

    def again(self):
        """Makes again what the settings changed, and shows it"""
        now = copy.deepcopy(self.settings())
        todo = [a != b for a, b in zip(now, self.made)]
        e = self.engine
        if not self.passes or not any(todo) or e.running:
            return  # once the program is over, see finished()
        if not self.files.get(passes.COPPER):
            return
        text = self.window().prepare.program.pending()
        if self.active and not text:
            passes.keep(e, self.active)
        if text or any(p.edited for p in self.passes
                       if todo[p.kind != passes.COPPER]):
            self.stale = T(
                "Réglages changés. Ce passage a été modifié à la main : "
                "« Préparer les passages » le remplacera.",
                "Settings changed. This pass was modified by hand: “Prepare "
                "the passes” will replace it.")
            self.fill()
            return
        old, active = self.passes, self.active
        try:
            made, b = self.run(*todo)
        except Exception as error:
            Utils.addException()
            e.library.apply()
            self.stale = T(f"Réglages impossibles : {error}",
                           f"These settings can't be used: {error}")
            if active:
                self.load(active, fit=False, keep=False)
            self.fill()
            return
        self.stale, self.made = "", now
        if not todo[0]:
            made = old[:1] + made
        elif not todo[1]:
            made += old[1:]
        for p in made:  # the same as one already machined
            p.done = any(p.title == q.title and p.blocks == q.blocks
                         and p.cutter == q.cutter and q.done for q in old)
        self.passes = made
        if todo[0]:
            self.bridges, self.copper = b.bridges, b.copper
            self.warned = b.warned
            show = made[0]
        else:
            show = next((p for p in made if active and p.title
                         == active.title), made[-1])
        if todo[1]:
            self.notes = b.notes
        self.load(show, fit=self.boxed != b.box, keep=False)
        self.boxed = b.box

    def run(self, engraving=True, rest=True):
        lib = self.engine.library
        b = passes.Builder(self.engine, self.side.currentData())
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            return b.build(
                self.files,
                lib.cutter(self.engraver.currentText(), passes.BOARD),
                self.depth.value(),
                lib.cutter(self.outliner.currentText(), passes.BOARD),
                self.board.value(), self.tabs.value(), self.clearing.value(),
                engraving, rest), b
        finally:
            QApplication.restoreOverrideCursor()

    def make(self):
        e = self.engine
        if not self.window().saved():
            return
        self.later.stop()
        self.stale, self.warned, self.notes = "", [], []
        self.bridges, self.copper = [], None
        try:
            made, b = self.run()
            self.made = copy.deepcopy(self.settings())
            self.warned, self.notes = b.warned, b.notes
            self.bridges = b.bridges
            self.copper, self.boxed = b.copper, b.box
        except Exception as error:
            Utils.addException()
            e.library.apply()
            e.gcode.init()
            e.refresh()
            made = []
            e.sig.failed.emit(T("Préparation impossible",
                                "Could not prepare"), str(error))
        self.passes, self.active = made, None
        e.passCutter = None
        if made:
            self.load(made[0])
            QTimer.singleShot(50, lambda: self.verticalScrollBar().setValue(
                self.verticalScrollBar().maximum()))
        self.fill()

    def load(self, p, fit=True, keep=True):
        e = self.engine
        if e.running:
            return
        if keep and self.active and self.active is not p:
            passes.keep(e, self.active)
        self.active = p
        e.passCutter = p.cutter["name"]
        passes.show(e, p)
        e.gcode.resetModified()
        if fit:
            self.window().view.fit()
        self.showBridges()
        self.fill()

    def showBridges(self):
        """Tracks too close to be parted, on the engraving"""
        self.window().view.setZones(
            "bridges", self.bridges if self.active
            and self.active.kind == passes.COPPER else [])
        self.window().view.setCopper(self.copper if self.active else None)

    def closed(self):
        """Another program was opened"""
        self.passes, self.active = [], None
        self.stale = ""
        self.later.stop()
        self.showBridges()
        self.engine.passCutter = None
        self.fill()

    def finished(self, complete):
        if self.active and complete:
            self.active.done = True
        if self.passes:  # settings changed while it ran
            self.later.start()
        self.fill()

    def next(self):
        return next((p for p in self.passes if not p.done), None)

    def fill(self):
        clear(self.list)
        self.showFiles()
        if not self.passes:
            return
        e = self.engine
        self.list.addWidget(label(T("Passages, dans l'ordre",
                                    "Passes, in order"), h=2))
        for p in self.passes:
            on = p is self.active
            state = (T("Terminé", "Done") if p.done else
                     T("Affiché", "Shown") if on else "")
            s = label(state, wrap=False)
            s.setStyleSheet("font-weight: 700; color: " + theme.colors[
                "good" if p.done else "accent"])
            b = button(T("Afficher", "Show"), lambda p=p: self.load(p))
            b.setVisible(not on)
            b.setEnabled(not e.running)
            self.list.addWidget(card(
                row((label(p.title, h=2), 1), s),
                row(art.cutterPicture(p.cutter),
                    (label(p.cutter["name"], soft=True), 1), b)))
        for text in [self.stale] * bool(self.stale) + self.warned \
                + self.notes:
            self.list.addWidget(label(text))
        first = self.passes[0]
        if self.active is first and not first.done:
            self.list.addWidget(button(
                T("Mesurer le relief de la plaque", "Probe the board relief"),
                lambda: self.goto("map")))

