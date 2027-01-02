# SPDX-License-Identifier: GPL-2.0-only
import html
import os
import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import (QFontDatabase, QIcon, QImage, QKeySequence,
                           QPainter, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox,
                               QComboBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QPlainTextEdit, QPushButton, QSizePolicy,
                               QSplitter, QStackedWidget, QTabWidget,
                               QVBoxLayout, QWidget)

import Utils
from CNC import CNC

from . import (APP, __version__, autostart, awake, lamp, messages, phone,
               preflight, recent, sounds, store, theme, touch, transfer)
from .check import Check
from .dialogs import Machines, describe, fullName
from .engine import SIMULATED, Engine, display, fileFilter, ports
from .i18n import T
from .machine import Machining, Positions, Readout, Setup
from .prepare import Prepare
from .sensors import Sensors
from .view3d import View3D
from .notice import Notice, Watcher
from .updater import Updater
from .widgets import Dialog, Duo, button, expand, label, row


def stateText(state, engine=None):
    main = state.split(":")[0]
    return {
        "Idle": T("Prête", "Ready"), "Run": T("Usinage", "Running"),
        "Jog": T("Déplacement", "Moving"), "Hold": T("En pause", "On hold"),
        "Home": T("Prise d'origine", "Homing"),
        "Alarm": T("Alarme", "Alarm"), "ALARM": T("Alarme", "Alarm"),
        "Door": T("Capot refermé", "Cover closed")
        if state == "Door:0" and not (engine and engine.ajar())
        else T("Capot ouvert", "Cover open"),
        "Check": T("Vérification", "Check"), "Sleep": T("Veille", "Asleep"),
        "Tool": T("Changement d'outil", "Tool change"),
        "Connected": T("Connexion", "Connecting"),
        "Not connected": T("Non connectée", "Not connected"),
        "Not responding": T("Ne répond pas", "Not responding"),
    }.get(main, state)


class Connect(Dialog):
    def __init__(self, engine, parent):
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle(T("Connexion à la machine",
                              "Connection to the machine"))
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)
        form = QFormLayout()
        form.setSpacing(10)
        self.machine = label()
        form.addRow(T("Machine", "Machine"), row(
            (self.machine, 1), button(T("Bibliothèque", "Library"),
                                      self.choose)))
        self.port = QComboBox()
        self.port.setEditable(True)
        self.baud = QComboBox()
        self.baud.addItems(["115200", "250000", "230400", "57600", "38400",
                            "19200", "9600"])
        self.baud.setCurrentText(Utils.getStr("Connection", "baud", "115200"))
        self.ctl = QComboBox()
        for name in engine.controllerList():
            tested = name.startswith("GRBL")
            self.ctl.addItem(name if tested else name + T(
                " (non testé)", " (not tested)"), name)
        self.ctl.setCurrentIndex(max(0, self.ctl.findData(engine.controller)))
        form.addRow(T("Port", "Port"), row(
            (self.port, 1), button(T("Actualiser", "Refresh"), self.scan)))
        form.addRow(T("Vitesse", "Speed"), self.baud)
        form.addRow(T("Contrôleur", "Controller"), self.ctl)
        lay.addLayout(form)
        self.error = label()
        self.error.setStyleSheet(f"color: {theme.colors['bad']}")
        self.error.hide()
        lay.addWidget(self.error)
        lay.addWidget(row(None, button(T("Fermer", "Close"), self.reject),
                          button(T("Se connecter", "Connect"), self.go,
                                 primary=True)))
        self.scan()
        self.showMachine()

    def choose(self):
        Machines(self.engine, self).exec()
        m = self.engine.library.machine()
        if m:
            self.baud.setCurrentText(str(m["baud"]))
        self.showMachine()

    def showMachine(self):
        m = self.engine.library.machine()
        self.machine.setText(f"{fullName(m)}\n{describe(m)}" if m else T(
            "Aucune machine choisie", "No machine chosen"))

    def scan(self):
        self.port.clear()
        for dev, text in ports():
            self.port.addItem(f"{dev}  {text}", dev)
        self.port.addItem(T("Machine simulée (pour essayer)",
                            "Simulated machine (to try)"), SIMULATED)
        last = Utils.getStr("Connection", "port")
        i = self.port.findData(last)
        if i >= 0:
            self.port.setCurrentIndex(i)
        elif last and not self.port.count():
            self.port.setEditText(last)

    def go(self):
        i = self.port.currentIndex()
        dev = self.port.currentText().strip()
        if i >= 0 and dev == self.port.itemText(i):
            dev = self.port.itemData(i)
        try:
            self.setEnabled(False)
            self.engine.openPort(dev, int(self.baud.currentText()),
                                 self.ctl.currentData())
        except Exception as e:
            self.engine.serial = None
            self.error.setText(T("Connexion impossible : ",
                                 "Could not connect: ") + str(e))
            self.error.show()
            return
        finally:
            self.setEnabled(True)
        self.accept()


class Checks(Dialog):
    MARK = {"ok": "✓", "warn": "!", "block": "✕"}

    def __init__(self, results, parent):
        super().__init__(parent)
        self.setWindowTitle(T("Contrôle avant démarrage",
                              "Checks before the start"))
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        worst = preflight.worst(results)
        c = theme.colors
        lay.addWidget(label({
            "ok": T("Tout est en ordre", "All good"),
            "warn": T("À vérifier avant de démarrer",
                      "To check before the start"),
            "block": T("Démarrage impossible", "Can't start")}[worst], h=1))
        order = {"block": 0, "warn": 1, "ok": 2}
        for level, title, detail in sorted(results,
                                           key=lambda r: order[r[0]]):
            mark = label(self.MARK[level], wrap=False)
            mark.setFixedWidth(22)
            mark.setAlignment(Qt.AlignmentFlag.AlignTop
                              | Qt.AlignmentFlag.AlignHCenter)
            col = {"ok": "good", "warn": "warn", "block": "bad"}[level]
            mark.setStyleSheet(f"color: {c[col]}; font-size: 16px; "
                               "font-weight: 700")
            text = f"<b>{html.escape(title)}</b>" if level != "ok" \
                else html.escape(title)
            if detail:
                text += (f"<br><span style='color:{c['soft']}'>"
                         f"{html.escape(detail)}</span>")
            lay.addWidget(row(mark, (label(text), 1)))
        lay.addSpacing(6)
        close = button(T("Revenir", "Go back"), self.reject)
        go = button(T("Démarrer quand même", "Start anyway") if worst ==
                    "warn" else T("Démarrer", "Start"), self.accept)
        go.setObjectName("go")
        go.setVisible(worst != "block")
        lay.addWidget(row(None, close, go))
        close.setDefault(True)
        close.setFocus()


def qr(text):
    import segno
    rows = [list(r) for r in segno.make(text, error="m").matrix]
    n, k = len(rows), 6
    im = QImage((n + 8) * k, (n + 8) * k, QImage.Format.Format_RGB32)
    im.fill(Qt.GlobalColor.white)
    p = QPainter(im)
    for y, r in enumerate(rows):
        for x, on in enumerate(r):
            if on:
                p.fillRect((x + 4) * k, (y + 4) * k, k, k,
                           Qt.GlobalColor.black)
    p.end()
    return QPixmap.fromImage(im)


class Settings(Dialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle(T("Réglages", "Settings"))
        self.setMinimumWidth(460)
        self.window_ = window
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        def page(text):
            w = QWidget()
            f = QFormLayout(w)
            f.setContentsMargins(2, 14, 2, 4)
            f.setSpacing(10)
            tabs.addTab(w, text)
            return f
        form = page(T("Général", "General"))
        self.theme = QComboBox()
        self.theme.addItem(T("Sombre", "Dark"), "dark")
        self.theme.addItem(T("Clair", "Light"), "light")
        self.theme.setCurrentIndex(0 if window.dark else 1)
        self.lang = QComboBox()
        # the engine knows others, the texts of CNC Studio do not
        for code, name in (("fr", "Français"), ("en", "English")):
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(
            "fr" if Utils.language.startswith("fr") else "en")))
        form.addRow(T("Thème", "Theme"), self.theme)
        self.ui = QComboBox()
        self.ui.addItem(T("Souris et clavier", "Mouse and keyboard"), False)
        self.ui.addItem(T("Écran tactile", "Touch screen"), True)
        self.ui.setCurrentIndex(int(touch.on()))
        self.full = QCheckBox(T("Plein écran en tactile",
                                "Full screen with touch"))
        self.full.setChecked(Utils.getBool("Studio", "touchfull", True))
        form.addRow(T("Interface (F11)", "Interface (F11)"), self.ui)
        form.addRow("", self.full)
        form.addRow(T("Langue (au prochain lancement)",
                      "Language (next start)"), self.lang)
        self.startup = QCheckBox(T("Ouvrir avec Windows, en tactile",
                                   "Open with Windows, touch interface"))
        self.startup.setChecked(autostart.get())
        self.startup.setEnabled(autostart.possible())
        form.addRow(T("Au démarrage", "At start"), self.startup)
        form.addRow("", label(T(
            "La dernière machine se connecte seule. Aucun mouvement n'est "
            "lancé.", "The last machine is connected by itself. No move is "
            "started."), soft=True))
        form = page(T("Alertes", "Alerts"))
        self.update_ = QCheckBox(T("Chercher les mises à jour chaque jour",
                                   "Look for updates every day"))
        self.update_.setChecked(Utils.getBool("Studio", "update", True))
        self.sound = QCheckBox(T("Son à la fin, pour une alarme ou une pause",
                                 "Sound at the end, for an alarm or a pause"))
        self.sound.setChecked(sounds.enabled())
        self.lamp = QCheckBox(T("Éclairage de la machine (Cubiko)",
                                "Light of the machine (Cubiko)"))
        self.lamp.setToolTip(T(
            "Il s'allume à la connexion et clignote à la fin, pour une pause "
            "ou une alarme.", "It turns on at the connection and blinks at "
            "the end, for a pause or an alarm."))
        self.lamp.setChecked(lamp.signals())
        self.big = QCheckBox(T("Message en grand", "Large message"))
        self.big.setChecked(Utils.getBool("Studio", "notice", True))
        form.addRow(T("Signaler", "Signal"), self.sound)
        form.addRow("", row(self.big, None, button(
            T("Écouter", "Listen"), lambda: sounds.play("done", True))))
        form.addRow("", self.lamp)
        form.addRow(T("Mises à jour", "Updates"), self.update_)
        form.addRow("", row(button(T("Vérifier maintenant", "Check now"),
                                   self.checkNow), None))
        form = page(T("Machine", "Machine"))
        m = window.engine.library.machine()
        self.machine = label(fullName(m) if m else T("Aucune", "None"))
        form.addRow(T("Machine", "Machine"), row(
            (self.machine, 1), button(T("Bibliothèque", "Library"),
                                      self.choose)))
        self.limits = label()
        self.bLimits = button("", self.setLimits)
        self.auto = QCheckBox(T("Se connecter seul à la dernière machine",
                                "Connect by itself to the last machine"))
        self.auto.setChecked(autostart.wanted())
        self.auto.setToolTip(T(
            "Au lancement, dès qu'elle est branchée. Aucun mouvement n'est "
            "lancé.", "At start, as soon as it is plugged in. No move is "
            "started."))
        form.addRow(T("Connexion", "Connection"), self.auto)
        self.rLimits = row((self.limits, 1), self.bLimits)
        form.addRow(T("Limites logicielles", "Soft limits"), self.rLimits)
        self.hold = QCheckBox(T("Arrêter la broche pendant une pause",
                                "Stop the spindle during a pause"))
        self.hold.setChecked(window.engine.stops())
        self.hold.setToolTip(T(
            "À la reprise, elle retrouve sa vitesse avant que la machine "
            "bouge.", "To resume, it gets back to its speed before the "
            "machine moves."))
        form.addRow(T("Pause", "Pause"), self.hold)
        form.addRow(T("Capteurs", "Sensors"), row(button(
            T("Tester les capteurs", "Test the sensors"),
            lambda: Sensors(window.engine, self).exec()), None))
        self.showLimits()
        window.engine.sig.state.connect(self.showLimits)
        form = page(T("Téléphone", "Phone"))
        self.backup = label(T(
            "Vos machines, vos fraises avec leurs réglages et leurs heures, "
            "les positions gardées et vos boutons, dans un seul fichier.",
            "Your machines, your cutters with their settings and hours, the "
            "places kept and your buttons, in a single file."), soft=True)
        self.phone = QCheckBox(T("Suivre l'usinage depuis un téléphone",
                                 "Follow the machining on a phone"))
        self.phone.setChecked(phone.enabled())
        self.phone.toggled.connect(self.setPhone)
        form.addRow(self.phone)
        form.addRow(label(T(
            "Une page à ouvrir sur le même réseau Wi-Fi : avancement, temps "
            "restant, alarmes. Elle ne donne aucune commande à la machine. "
            "Si Windows le demande, autorisez l'accès au réseau privé.",
            "A page to open on the same Wi-Fi: progress, time left, alarms. "
            "It gives the machine no command. If Windows asks, allow the "
            "private network."), soft=True))
        self.code = QLabel()
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.address = label()
        self.address.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.address.setAlignment(Qt.AlignmentFlag.AlignCenter)
        form.addRow(self.code)
        form.addRow(self.address)
        self.showPhone()
        form = page(T("Sauvegarde", "Backup"))
        form.addRow(self.backup)
        form.addRow(row(button(T("Enregistrer dans un fichier",
                                 "Save to a file"), self.export),
                        button(T("Reprendre un fichier", "Take a file"),
                               self.import_), None))
        self.told = label()
        form.addRow(self.told)
        lay.addWidget(label(T(
            f"{APP} {__version__}, fondé sur bCNC {Utils.__version__} de "
            "Vasilis Vlachoudis, Tomas Mudrunka et ses contributeurs. "
            "Licence GPL version 2.",
            f"{APP} {__version__}, based on bCNC {Utils.__version__} by "
            "Vasilis Vlachoudis, Tomas Mudrunka and contributors. GPL "
            "version 2."), soft=True))
        lay.addWidget(row(button(
            T("Copier le diagnostic", "Copy the diagnostic"),
            lambda: QApplication.clipboard().setText(
                window.engine.diagnostic()), tip=T(
                "Réglages de la machine et derniers messages, à joindre à un "
                "problème", "Settings of the machine and last messages, for "
                "a problem report")), None,
            button(T("Annuler", "Cancel"), self.reject),
                          button(T("Enregistrer", "Save"), self.save,
                                 primary=True)))

    def save(self):
        self.window_.setDark(self.theme.currentData() == "dark")
        if self.lang.currentData() != Utils.language[:2]:
            Utils.setStr("Studio", "language", self.lang.currentData())
        self.accept()
        Utils.setBool("Studio", "touchfull", self.full.isChecked())
        Utils.setBool("Studio", "update", self.update_.isChecked())
        autostart.set_(self.startup.isChecked())
        Utils.setBool("Studio", "autoconnect", self.auto.isChecked())
        if not self.auto.isChecked() and self.window_.connector:
            self.window_.connector.stop()
        Utils.setBool("Studio", "holdspindle", self.hold.isChecked())
        Utils.setBool("Studio", "sound", self.sound.isChecked())
        Utils.setBool("Studio", "notice", self.big.isChecked())
        Utils.setBool("Studio", "lamp", self.lamp.isChecked())
        self.window_.setTouch(self.ui.currentData())

    KIND = "CNC Studio (*.cncstudio)"

    def export(self):
        import time
        f = touch.saveFile(self, T("Sauvegarder les réglages",
                                   "Save the settings"),
                           os.path.join(os.path.expanduser("~"), time.strftime(
                               "CNC-Studio-%Y-%m-%d.cncstudio")), self.KIND)
        if not f:
            return
        if not f.lower().endswith(".cncstudio"):
            f += ".cncstudio"
        try:
            transfer.save(self.window_.engine.library, f)
            self.told.setText(T(f"Enregistré : {f}", f"Saved: {f}"))
        except OSError as e:
            messages.tell(self, self.windowTitle(), str(e))

    def import_(self):
        w = self.window_
        if w.engine.running:
            messages.tell(self, self.windowTitle(), T(
                "Attendez la fin de l'usinage.",
                "Wait for the end of the machining."))
            return
        f = touch.openFile(self, T("Reprendre des réglages",
                                   "Take settings"),
                           os.path.expanduser("~"), self.KIND)
        if not f:
            return
        try:
            d = transfer.read(f)
        except ValueError as e:
            messages.tell(self, self.windowTitle(), str(e))
            return
        n = [len(d[k]) for k in ("machines", "cutters", "buttons")]
        how = messages.choose(self, T("Reprendre des réglages",
                                      "Take settings"), T(
            f"Ce fichier contient {n[0]} machine(s) à vous, {n[1]} fraise(s) "
            f"et {n[2]} bouton(s).\n\nCompléter ajoute ce qui manque ici "
            "sans rien changer d'autre. Remplacer met tout comme dans le "
            "fichier ; vos réglages actuels sont d'abord copiés dans le "
            "dossier backup.",
            f"This file holds {n[0]} machine(s) of yours, {n[1]} cutter(s) "
            f"and {n[2]} button(s).\n\nComplete adds what is missing here "
            "and changes nothing else. Replace sets everything as in the "
            "file; your current settings are first copied to the backup "
            "folder."), [
                ("no", T("Annuler", "Cancel"), False),
                ("replace", T("Remplacer", "Replace"), False),
                ("add", T("Compléter", "Complete"), True)])
        try:
            if how == "add":
                a, b, c, p = transfer.add(w.engine.library, d)
                self.told.setText(T(
                    f"Ajouté : {a} machine(s), {b} fraise(s), {c} bouton(s), "
                    f"{p} position(s)",
                    f"Added: {a} machine(s), {b} cutter(s), {c} button(s), "
                    f"{p} place(s)"))
            elif how == "replace":
                transfer.replace(w.engine.library, d)
                self.told.setText(T("Réglages remplacés",
                                    "Settings replaced"))
            else:
                return
        except OSError as e:
            messages.tell(self, self.windowTitle(), str(e))
        w.libraryChanged()
        m = w.engine.library.machine()
        self.machine.setText(fullName(m) if m else T("Aucune", "None"))

    def setPhone(self, on):
        Utils.setBool("Studio", "phone", on)
        self.window_.phone.set_(on)
        self.showPhone()

    def showPhone(self):
        p = self.window_.phone
        url = p.url()
        self.code.setVisible(bool(url))
        if url:
            self.code.setPixmap(qr(url))
        self.address.setText(url or p.error)

    # The only setting of the machine CNC Studio writes, when asked here
    def showLimits(self):
        e = self.window_.engine
        on = e.softLimits()
        self.limits.setText(
            T("Machine non connectée", "Not connected") if not e.connected()
            else T("Impossibles sans prise d'origine ($22=0)",
                   "Need homing ($22=0)") if on is None
            else T("Activées", "On") if on else T("Désactivées", "Off"))
        self.bLimits.setText(T("Désactiver", "Switch off") if on
                             else T("Activer", "Switch on"))
        self.bLimits.setVisible(on is not None)
        self.bLimits.setEnabled(e.ready())

    def setLimits(self):
        e = self.window_.engine
        on = not e.softLimits()
        if messages.ask(self, T("Limites logicielles", "Soft limits"), T(
                "La machine refusera d'elle-même tout mouvement au-delà de sa "
                "course, quel que soit le logiciel. Après un tel refus, elle "
                "se met en alarme et il faut refaire l'origine.\n\nFaites "
                "« Origine machine » après chaque allumage : sans elle, ces "
                "limites sont mal placées.\n\nLe réglage $20=1 sera écrit "
                "dans la machine.",
                "The machine will refuse any move beyond its travel, whatever "
                "the software. After that it goes into alarm and has to be "
                "homed again.\n\nUse “Home” each time you switch it on: "
                "without it the limits are misplaced.\n\nThe setting $20=1 "
                "will be written to the machine.") if on else T(
                "La machine ne contrôlera plus sa course. Le réglage $20=0 "
                "sera écrit dans la machine.",
                "The machine will no longer check its travel. The setting "
                "$20=0 will be written to the machine."),
                T("Activer", "Switch on") if on
                else T("Désactiver", "Switch off")):
            e.setSoftLimits(on)

    def done(self, result):
        self.window_.engine.sig.state.disconnect(self.showLimits)
        super().done(result)

    def checkNow(self):
        self.save()
        self.window_.updater.check(True)

    def choose(self):
        e = self.window_.engine
        Machines(e, self).exec()
        m = e.library.machine()
        self.machine.setText(fullName(m) if m else T("Aucune", "None"))


class Menu(Dialog):
    """What the bar of the mouse interface holds, in large tiles"""

    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle(APP)
        e, g = w.engine, w.engine.gcode
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setSpacing(10)
        ok = e.connected()
        idle = not e.running
        for i, (icon, text, slot, able) in enumerate((
                ("open", T("Ouvrir", "Open"), w.open, idle),
                ("save", T("Enregistrer", "Save"), w.save, bool(g.blocks)),
                ("plug", T("Déconnecter", "Disconnect") if ok
                 else T("Connecter", "Connect"), w.connect_, True),
                ("undo", T("Annuler", "Undo"), e.undo,
                 idle and g.canUndo()),
                ("redo", T("Rétablir", "Redo"), e.redo,
                 idle and g.canRedo()),
                ("console", T("Console", "Console"), w.showConsole, True),
                ("theme", T("Thème clair", "Light theme") if w.dark
                 else T("Thème sombre", "Dark theme"),
                 lambda: w.setDark(not w.dark), True),
                *([("lamp", T("Éclairage", "Light"), w.lamp.toggle, True)]
                  if w.lamp.known else []),
                ("gear", T("Réglages", "Settings"),
                 lambda: Settings(w).exec(), True),
                ("download", T("Mise à jour", "Update"),
                 lambda: w.updater.check(True), True),
                ("mouse", T("Interface souris", "Mouse interface"),
                 w.toggleTouch, True),
                ("minus", T("Réduire", "Minimize"), w.showMinimized, True),
                ("close", T("Quitter", "Quit"), w.close, True))):
            b = expand(button(text, lambda s=slot: self.run(s), name="tile",
                              icon=icon))
            b.setEnabled(able)
            grid.addWidget(b, i // 3, i % 3)
        lay.addLayout(grid)
        lay.addWidget(label(w.port.text(), soft=True))
        lay.addStretch(1)
        lay.addWidget(row(None, button(T("Fermer", "Close"), self.reject)))

    def run(self, slot):
        self.accept()
        slot()


class Window(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.dark = Utils.getStr("Studio", "theme", "dark") != "light"
        touch.main = self
        self.touch = self.compact = self.viewing = False
        self.leaving = False
        self.connector = None  # looks for the last machine
        self.page = 0
        self.before = None  # the mouse window: size, maximized
        theme.apply(app, self, self.dark)
        self.engine = e = Engine()
        self.lamp = lamp.Lamp(self.engine)
        self.setAcceptDrops(True)
        self.resize(1360, 860)
        self.setMinimumSize(*self.least())
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.mouseBar, self.touchBar = self.top(), self.topTouch()
        lay.addWidget(self.mouseBar)
        lay.addWidget(self.touchBar)
        self.touchBar.hide()
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        b = QHBoxLayout(self.banner)
        b.setContentsMargins(16, 8, 16, 8)
        self.bannerText = label()
        self.bannerButton = button(T("Déverrouiller", "Unlock"),
                                   self.unlock)
        b.addWidget(self.bannerText, 1)
        b.addWidget(self.bannerButton)
        self.banner.hide()
        lay.addWidget(self.banner)
        self.updater = Updater(self)
        lay.addWidget(self.updater.strip)
        self.view = View3D(e)
        self.left = left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.viewBar())
        v.addWidget(self.view, 1)
        v.addWidget(self.previewBar())
        self.console = self.makeConsole()
        v.addWidget(self.console)
        self.side = side = QWidget()
        side.setObjectName("panel")
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(0)
        self.positions = QWidget()
        self.positions.setObjectName("panel")
        pl = QVBoxLayout(self.positions)
        pl.setContentsMargins(16, 12, 16, 8)
        pl.addWidget(Positions(e))
        s.addWidget(self.positions)
        self.stack = QStackedWidget()
        self.prepare = Prepare(e, self.goto)
        self.setup = Setup(e)
        self.machining = Machining(e)
        for w in (self.prepare, self.setup, self.machining):
            self.stack.addWidget(w)
        s.addWidget(self.stack, 1)
        side.setMinimumWidth(430)
        side.setMaximumWidth(560)
        self.split = split = QSplitter()
        split.setHandleWidth(1)
        split.addWidget(left)
        split.addWidget(side)
        split.setStretchFactor(0, 1)
        split.setSizes([920, 440])
        split.setCollapsible(1, False)
        lay.addWidget(split, 1)
        self.notice = Notice(split, self.lamp)
        self.watcher = Watcher(e, self.notice)
        self.phone = phone.Phone(e)
        self.phone.set_(phone.enabled())
        e.sig.finished.connect(lambda ok: ok or self.message(
            T("Programme arrêté", "Program stopped")))
        lay.addWidget(self.bottom())
        self.setCentralWidget(root)

        e.sig.state.connect(self.showState)
        e.sig.zero.connect(self.showState)
        e.sig.running.connect(self.onRunning)
        e.sig.program.connect(self.showProgram)
        e.sig.log.connect(self.onLog)
        e.sig.message.connect(self.message)
        # Queued: a window opened within the tick would stop the ticks, so the
        # program being sent and the end of a STOP
        e.sig.failed.connect(self.failed, Qt.ConnectionType.QueuedConnection)
        e.sig.checked.connect(lambda c: e.sig.failed.emit(*c.text()))
        for key, slot in ((QKeySequence.StandardKey.Open, self.open),
                          (QKeySequence.StandardKey.Save, self.save),
                          (QKeySequence.StandardKey.Undo, e.undo),
                          (QKeySequence.StandardKey.Redo, e.redo)):
            QShortcut(key, self, slot)
        QShortcut(QKeySequence("Escape"), self, self.setup.jog.halt)
        e.sig.program.connect(self.showPreview)
        QShortcut(QKeySequence("F11"), self, self.toggleTouch)
        self.setMode(0)
        self.showProgram()
        self.showState()

    # --- touch interface ---------------------------------------------------
    def toggleTouch(self):
        self.setTouch(not self.touch)

    def setTouch(self, on):
        """Same widgets, arranged for fingers. What is running goes on."""
        self.setup.jog.halt() if self.setup.jog.held else None
        full = Utils.getBool("Studio", "touchfull", True)
        if on == self.touch and on and full != self.isFullScreen():
            (self.showFullScreen if full else self.showNormal)()
        if on == self.touch:
            return
        self.touch = on
        self.setUpdatesEnabled(False)
        Utils.setBool("Studio", "touch", on)
        theme.apply(self.app, self, self.dark, on)
        touch.set_(self, on)
        self.mouseBar.setVisible(not on)
        self.touchBar.setVisible(on)
        for w in (self.dot, self.state, self.port, self.info):
            w.setVisible(not on)
        self.bConsole.setText("" if on else T("Console", "Console"))
        self.setup.setTouch(on)
        self.prepare.program.setTouch(on)
        self.setMinimumSize(*((640, 480) if on else self.least()))
        if on:
            self.before = self.normalGeometry(), self.isMaximized()
            if full:
                self.showFullScreen()
                touch.border(self)
        elif self.isFullScreen():
            rect, maximized = self.before
            self.showMaximized() if maximized else self.showNormal()
            if not maximized:
                self.setGeometry(rect)
        self.arrange()
        self.showState()
        self.prepare.tools.fill()
        self.setUpdatesEnabled(True)

    def least(self):
        room = self.app.primaryScreen().availableSize()
        return min(980, room.width()), min(640, room.height() - 32)

    def arrange(self):
        """One page at a time below 1000 px, two side by side above"""
        self.compact = self.touch and self.width() < 1000
        wide = self.compact and self.width() >= 700
        for d in self.findChildren(Duo):
            d.setWide(wide, (2, 3) if d is self.prepare.program.duo
                      else (3, 2) if d is self.setup.moves else (1, 1))
        self.machining.line2.setVisible(not wide)
        self.side.setMinimumWidth(500 if self.touch and not self.compact
                                  else 0 if self.compact else 430)
        self.side.setMaximumWidth(16777215 if self.compact else 560)
        self.split.setSizes([self.width() - 500, 500] if self.touch
                            else [920, 440])
        self.tmodes.button(3).setVisible(self.compact)
        self.setMode(3 if self.compact and self.viewing else self.page)
        QTimer.singleShot(0, self.view.fit)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.touch and ev.size().width() != ev.oldSize().width():
            self.arrange()

    def showView(self):
        """The view is a page of its own on a small screen"""
        if self.compact:
            self.setMode(3)

    def showPreview(self):
        on = self.compact and self.engine.previewCount is not None
        if on and not self.pbar.isVisibleTo(self.left):
            self.showView()
        self.pbar.setVisible(on)

    def previewBar(self):
        def then(slot):
            slot()
            self.setMode(0)
        form = self.prepareForm
        self.pbar = QWidget()
        self.pbar.setObjectName("panel")
        lay = QHBoxLayout(self.pbar)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.addWidget(button(T("‹ Paramètres", "‹ Parameters"),
                             lambda: self.setMode(0)))
        lay.addStretch(1)
        lay.addWidget(button(T("Annuler l'aperçu", "Discard"),
                             lambda: then(form().cancel)))
        lay.addWidget(button(T("Garder", "Keep"),
                             lambda: then(form().accept), primary=True))
        self.pbar.hide()
        return self.pbar

    def prepareForm(self):
        return self.prepare.tools.form

    def topTouch(self):
        bar = QWidget()
        bar.setObjectName("bar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(6)
        self.tmodes = QButtonGroup(self)
        for i, text in enumerate((T("Préparer", "Prepare"),
                                  T("Régler", "Set up"),
                                  T("Usiner", "Machine"),
                                  T("Vue", "View"))):
            b = button(text, lambda i=i: self.setMode(i), name="mode",
                       checkable=True)
            b.setMinimumWidth(98)
            self.tmodes.addButton(b, i)
            lay.addWidget(b)
        lay.addSpacing(6)
        self.tState = label("", h=2, wrap=False)
        self.tInfo = label("", soft=True, wrap=False)
        both = QVBoxLayout()
        both.setSpacing(0)
        for w in (self.tState, self.tInfo):
            w.setSizePolicy(QSizePolicy.Policy.Ignored,
                            QSizePolicy.Policy.Preferred)
            both.addWidget(w)
        lay.addLayout(both, 1)
        for icon, slot, tip in (
                ("mouse", self.toggleTouch, T("Interface souris (F11)",
                                              "Mouse interface (F11)")),
                ("menu", lambda: Menu(self).exec(), T("Menu", "Menu"))):
            b = button("", slot, name="mode", icon=icon, tip=tip)
            b.setIconSize(QSize(26, 26))
            b.setFixedWidth(54)
            lay.addWidget(b)
        return bar

    # --- pieces ------------------------------------------------------------
    def top(self):
        bar = QWidget()
        bar.setObjectName("bar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 9, 14, 9)
        lay.setSpacing(6)
        name = label(APP, h=1, wrap=False)
        lay.addWidget(name)
        lay.addSpacing(18)
        self.modes = QButtonGroup(self)
        for i, text in enumerate((T("Préparer", "Prepare"),
                                  T("Régler", "Set up"),
                                  T("Usiner", "Machine"))):
            b = button(text, lambda i=i: self.setMode(i), checkable=True)
            b.setMinimumWidth(96)
            self.modes.addButton(b, i)
            lay.addWidget(b)
        lay.addWidget(button("", self.toggleTouch, icon="touch", flat=True,
                             tip=T("Interface tactile (F11)",
                                   "Touch interface (F11)")))
        lay.addSpacing(12)
        self.file = label("", wrap=False)
        lay.addWidget(self.file)
        lay.addStretch(1)
        e = self.engine
        self.bOpen = button(T("Ouvrir", "Open"), self.open, icon="open")
        self.bSave = button("", self.save, icon="save", flat=True,
                            tip=T("Enregistrer", "Save"))
        self.bUndo = button("", e.undo, icon="undo", flat=True,
                            tip=T("Annuler", "Undo"))
        self.bRedo = button("", e.redo, icon="redo", flat=True,
                            tip=T("Rétablir", "Redo"))
        self.bLamp = button("", self.lamp.toggle, icon="lamp", flat=True,
                            checkable=True, tip=T("Éclairage de la machine",
                                                  "Light of the machine"))
        self.lamp.changed.connect(self.showLamp)
        self.showLamp()
        for b in (self.bUndo, self.bRedo, self.bSave, self.bOpen, self.bLamp,
                  button("", lambda: self.setDark(not self.dark),
                         icon="theme", flat=True,
                         tip=T("Thème clair ou sombre",
                               "Light or dark theme")),
                  button("", lambda: Settings(self).exec(), icon="gear",
                         flat=True, tip=T("Réglages", "Settings"))):
            lay.addWidget(b)
        return bar

    def showLamp(self):
        self.bLamp.setVisible(self.lamp.known)
        self.bLamp.setChecked(self.lamp.on)

    def viewBar(self):
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(2)
        for key, text in (("3d", "3D"), ("top", T("Dessus", "Top")),
                          ("front", T("Face", "Front")),
                          ("right", T("Droite", "Right"))):
            lay.addWidget(button(text, lambda k=key: self.view.setView(k),
                                 flat=True))
        lay.addWidget(button(T("Ajuster", "Fit"), self.view.fit, icon="fit",
                             flat=True))
        lay.addStretch(1)
        self.bCopper = button(T("Cuivre", "Copper"), lambda:
                              self.view.setShowCopper(
                                  self.bCopper.isChecked()), flat=True,
                              checkable=True, tip=T(
                                  "Montrer les pistes et le cuivre qui reste "
                                  "sur la plaque", "Show the tracks and the "
                                  "copper left on the board"))
        self.bCopper.setChecked(self.view.showCopper)
        self.bCopper.hide()
        self.view.copperChanged.connect(lambda: self.bCopper.setVisible(
            bool(self.view.copper)))
        lay.addWidget(self.bCopper)
        self.bPart = button(T("Pièce finie", "Finished part"),
                            lambda: self.view.setFinished(
                                self.bPart.isChecked()), flat=True,
                            checkable=True, tip=T(
                                "La pièce telle qu'elle sortira, en 3D",
                                "The part as it will come out, in 3D"))
        lay.addWidget(self.bPart)
        self.bConsole = button(T("Console", "Console"), self.toggleConsole,
                               icon="console", flat=True,
                               tip=T("Console", "Console"))
        lay.addWidget(self.bConsole)
        return bar

    def makeConsole(self):
        w = QWidget()
        w.setObjectName("panel")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(2000)
        self.text.setFont(QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont))
        self.entry = QLineEdit()
        self.entry.setPlaceholderText(T("Commande G-code ou $",
                                        "G-code or $ command"))
        self.entry.returnPressed.connect(self.sendCommand)
        lay.addWidget(self.text)
        lay.addWidget(row((self.entry, 1), button(T("Envoyer", "Send"),
                                                  self.sendCommand)))
        w.setFixedHeight(210)
        w.hide()
        return w

    def bottom(self):
        bar = QWidget()
        bar.setObjectName("bar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)
        self.dot = label("●", wrap=False)
        self.state = label("", h=2, wrap=False)
        self.port = label("", soft=True, wrap=False)
        self.bConnect = button("", self.connect_, icon="plug")
        self.info = label("", soft=True, wrap=False)
        for w in (self.dot, self.state, self.port, self.bConnect, self.info):
            lay.addWidget(w)
        self.readout = Readout(self.engine)
        self.readout.hide()
        lay.addWidget(self.readout)
        lay.addStretch(1)
        self.bGo = button(T("Démarrer", "Start"), self.start, name="go")
        self.bPause = button(T("Pause", "Pause"), self.engine.pause,
                             name="pause")
        self.bStop = button("STOP", name="stop", tip=T(
            "Arrête le programme par l'USB. Ne remplace pas un arrêt "
            "d'urgence câblé.", "Stops the program over USB. It does not "
            "replace a wired emergency stop."))
        self.bStop.pressed.connect(self.stop)
        for b in (self.bGo, self.bPause, self.bStop):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            lay.addWidget(b)
        return bar

    # --- actions -----------------------------------------------------------
    def setMode(self, i):
        if hasattr(self, "notice"):
            self.notice.hide()
        self.viewing = i == 3
        self.tmodes.button(i).setChecked(True)
        if i < 3:
            self.page = i
            self.modes.button(i).setChecked(True)
            self.stack.setCurrentIndex(i)
        self.positions.setVisible(self.page > 0 and not self.touch)
        self.left.setVisible(self.viewing or not self.compact)
        self.side.setVisible(not self.viewing or not self.compact)

    def goto(self, where, name="", values=None):
        if where == "probe":
            self.setMode(1)
            self.setup.setCurrentIndex(1)
        elif where == "map":
            self.setMode(1)
            self.setup.setCurrentIndex(2)
        elif where == "tool":
            self.setMode(0)
            self.prepare.setCurrentIndex(0)
            self.prepare.tools.open(self.engine.tools[name], values)

    def libraryChanged(self):
        self.prepare.tools.refill()
        self.prepare.circuit.refill()
        self.setup.macros.fill()
        self.view.outdated()
        self.engine.sig.state.emit()

    def chooseMachine(self):
        """At the first start"""
        Machines(self.engine, self).exec()

    def setDark(self, dark):
        self.dark = dark
        Utils.setStr("Studio", "theme", "dark" if dark else "light")
        theme.apply(self.app, self, dark, self.touch)
        for b in self.findChildren(QPushButton):
            if hasattr(b, "iconName"):
                b.setIcon(theme.icon(b.iconName))
        self.view.reload()
        self.engine.sig.state.emit()

    def toggleConsole(self):
        self.console.setVisible(not self.console.isVisible())

    def showConsole(self):
        self.showView()
        self.toggleConsole()

    def saved(self):
        """False if the user wants to keep working on unsaved changes"""
        if not self.prepare.program.settle():
            return False
        if not self.engine.gcode.isModified() or not self.engine.gcode.blocks:
            return True
        r = messages.choose(
            self, APP, T("Enregistrer les modifications du programme ?",
                         "Save the changes of the program?"),
            [("cancel", T("Annuler", "Cancel"), False),
             ("discard", T("Ne pas enregistrer", "Don't save"), False),
             ("save", T("Enregistrer", "Save"), True)])
        if r == "save":
            return self.save()
        return r == "discard"

    def open(self):
        if self.engine.running or not self.saved():
            return
        f = ""
        if recent.existing():
            d = recent.Recent(self)
            d.exec()
            if d.chosen is None:
                return
            f = d.chosen
        f = f or touch.openFile(
            self, T("Ouvrir", "Open"), Utils.getStr("File", "dir"),
            fileFilter("load"))
        if f:
            self.openFile(f)

    def openFile(self, f):
        try:
            self.prepare.circuit.closed()
            self.engine.openFile(f)
            self.engine.gcode.resetModified()
            self.showView()
            self.view.fit()
            recent.remember(self.engine, f)
        except Exception as e:
            Utils.addException()
            self.failed(T("Ouverture impossible", "Could not open"), str(e))

    def save(self):
        if not self.prepare.program.settle():
            return False
        name = self.engine.gcode.filename
        if not name:
            name = touch.saveFile(
                self, T("Enregistrer", "Save"), Utils.getStr("File", "dir"),
                fileFilter("save"))
        if not name:
            return False
        try:
            self.engine.save(name)
            self.engine.gcode.resetModified()
        except Exception as e:
            self.failed(T("Enregistrement impossible", "Could not save"),
                        str(e))
            return False
        self.showProgram()
        try:
            recent.remember(self.engine, name)
        except OSError:
            pass
        self.message(T("Enregistré : ", "Saved: ") + display(name))
        return True

    def connect_(self):
        e = self.engine
        looking = self.connector and self.connector.timer.isActive()
        if looking:
            self.connector.stop()
        if e.connected():
            if e.running and not messages.ask(self, APP, T(
                    "Un programme est en cours. L'arrêter et se déconnecter ?",
                    "A program is running. Stop it and disconnect?"),
                    T("Arrêter", "Stop it")):
                return
            e.close()
        else:
            Connect(e, self).exec()
            if looking and not e.connected():
                self.connector.timer.start()

    def start(self):
        e = self.engine
        if e._pause:
            e.resume()
            return
        if e.previewCount is not None:
            self.failed(T("Aperçu en attente", "Preview pending"), T(
                "Gardez ou annulez d'abord l'aperçu de l'outil.",
                "Keep or discard the preview of the tool first."))
            return
        if not self.prepare.program.settle():
            return
        if Checks(preflight.run(e), self).exec():
            self.setMode(2)
            e.start()

    def verify(self):
        """The program read by the machine, without a move"""
        e = self.engine
        if not self.prepare.program.settle():
            return
        line = Check.writes(e)
        if line:
            self.failed(T("Vérification impossible", "Can't check"), T(
                f"La ligne « {line} » changerait la mémoire de la machine, "
                "même pendant une vérification.",
                f"The line “{line}” would change the memory of the machine, "
                "even during a check."))
        else:
            e.verify()

    def startAt(self, block, line):
        """An interrupted program, from one of its lines"""
        e = self.engine
        if e.running or not self.prepare.program.settle() \
                or not Checks(preflight.run(e, (block, line)), self).exec():
            return
        try:
            e.startAt(block, line)
        except ValueError as error:
            self.failed(T("Reprise impossible", "Can't start again"),
                        str(error))

    def offerResume(self):
        """After a power cut, at the start of CNC Studio"""
        d = self.engine.memory.data
        f = d and d.get("file")
        if not f or not os.path.isfile(f) or self.engine.gcode.filename:
            return
        if messages.ask(self, T("Programme interrompu",
                                "Program interrupted"), T(
                f"{display(f)} s'est arrêté à {d['done'] * 100:.0f} %. "
                "L'ouvrir pour le reprendre ?",
                f"{display(f)} stopped at {d['done'] * 100:.0f} %. Open it "
                "to start it again?"), T("Ouvrir", "Open")):
            self.openFile(f)
            if self.machining.at is None:
                self.failed(T("Reprise impossible", "Can't start again"), T(
                    "Le fichier a changé depuis.",
                    "The file has changed since."))
            else:
                self.setMode(2)
        else:
            self.engine.memory.forget()

    def stop(self):
        if self.engine.connected():
            self.setup.jog.halt()
            self.engine.stopRun()

    def unlock(self):
        self.engine.unlock()

    def sendCommand(self):
        text = self.entry.text().strip()
        if text and self.engine.connected():
            if (self.engine.running and not self.engine._toolChange
                    or self.engine.check):
                self.message(T("Non envoyé : un programme est en cours",
                               "Not sent: a program is running"))
                return
            if text.upper() == "$H":
                self.engine.home()
            else:
                self.engine.submit([text], sandbox=True)
            self.entry.clear()

    # --- display -----------------------------------------------------------
    def showState(self):
        e = self.engine
        ok = e.connected()
        state = e.statusText() or ""
        main = e.hwState()
        c = theme.colors
        col = (c["soft"] if not ok else c["bad"] if main in ("Alarm", "ALARM")
               or e._noReply else c["warn"] if main in ("Hold", "Door", "Tool")
               else c["accent"] if main in ("Run", "Jog", "Home")
               else c["good"])
        self.dot.setStyleSheet(f"color: {col}; font-size: 16px")
        self.state.setText(stateText(CNC.vars["state"] if not e._noReply
                                     else state, e))
        self.port.setText(T("machine simulée", "simulated machine")
                          if e.simulator else
                          f"{e.controller}, {display(e.serial.port)}"
                          if ok and getattr(e.serial, "port", None) else "")
        self.bConnect.setText(T("Déconnecter", "Disconnect") if ok
                              else T("Connecter la machine",
                                     "Connect the machine"))
        paused = e._pause
        self.bGo.setText(T("Reprendre", "Resume") if paused
                         else T("Démarrer", "Start"))
        self.bGo.setEnabled(e.free() and not paused
                            or paused and not e.ajar() and not e.soft
                            and not e.guard)
        self.tState.setText(self.state.text())
        self.tState.setStyleSheet(f"color: {col}")
        self.readout.setVisible(self.touch and ok)
        self.bConnect.setVisible(not (self.touch and ok))
        self.bPause.setEnabled(ok and not paused and not e.check
                               and (e.running or main in ("Run", "Jog")))
        self.bStop.setEnabled(ok)
        awake.keep(ok and (e.running or e.spinning()))
        self.showBanner(ok, main)

    def showBanner(self, ok, main):
        e = self.engine
        text, hint = "", False
        slot = name = None
        if ok and e.estop():
            text = T("Arrêt d'urgence enfoncé. Réglez le problème, puis "
                     "déverrouillez le bouton.", "Emergency stop pressed. "
                     "Solve the problem, then release the button.")
        elif ok and e.struck and main != "Home":
            text = T("Arrêt d'urgence relâché. La machine a pu perdre sa "
                     "position. Dégagez le plateau, puis refaites l'origine : "
                     "elle va bouger.", "Emergency stop released. The machine "
                     "may have lost its position. Clear the table, then home "
                     "it: it will move.")
            slot, name = e.home, T("Origine machine", "Home")
        elif ok and e.closed:
            text = T("Capot refermé. Appuyez sur Reprendre quand vos mains "
                     "sont dégagées.", "Cover closed. Press Resume once your "
                     "hands are clear.")
        elif ok and main == "Door":
            text = T("Capot ouvert : la machine est arrêtée. Refermez-le, "
                     "puis appuyez sur Reprendre.",
                     "Cover open: the machine is stopped. Close it, then "
                     "press Resume.") if e.ajar() else T(
                "Capot refermé. Appuyez sur Reprendre quand vos mains sont "
                "dégagées.", "Cover closed. Press Resume once your hands "
                "are clear.")
        elif ok and main in ("Alarm", "ALARM"):
            from controllers._GenericGRBL import ERROR_CODES
            why = ERROR_CODES.get(CNC.vars["state"], "")
            text = T("Machine en alarme. ", "Machine in alarm. ") + why
            if not why:
                text += T("Vérifiez la machine avant de déverrouiller.",
                          "Check the machine before unlocking.")
        elif ok and CNC.vars.get("errcode"):
            from controllers._GenericGRBL import ERROR_CODES
            code = CNC.vars["errcode"]
            text = f"{CNC.vars.get('errline', '')} : " \
                f"{ERROR_CODES.get(code, code)}"
        elif ok and not e.running and e.passCutter \
                and e.zCutter != e.passCutter:
            text = T(f"Montez « {e.passCutter} », puis refaites le zéro Z.",
                     f"Fit “{e.passCutter}”, then set the Z zero again.")
            hint = True
        elif ok and e._msg:
            text = e._msg
        alarm = main in ("Alarm", "ALARM")
        self.bannerText.setText(text)
        self.bannerButton.setVisible(bool(slot) or main != "Door"
                                     and not e.closed and not e.estop())
        self.bannerButton.setIcon(theme.icon("unlock")
                                  if alarm and not slot else QIcon())
        self.bannerButton.setText(name if slot
                                  else T("Déverrouiller", "Unlock") if alarm
                                  else T("Palper Z", "Probe Z") if hint
                                  else "OK")
        c = theme.colors
        self.banner.setStyleSheet(
            f"QFrame#banner {{ background: {c['raised']}; border-left: 5px "
            f"solid {c['bad'] if alarm else c['warn']}; }}")
        self.banner.setVisible(bool(text))
        try:
            self.bannerButton.clicked.disconnect()
        except RuntimeError:
            pass
        self.bannerButton.clicked.connect(
            lambda *_a: slot() if slot else self.unlock() if alarm
            else self.goto("probe") if hint else e.clearError())

    def showProgram(self):
        g = self.engine.gcode
        name = display(g.filename) or (T("Sans titre", "Untitled")
                                       if g.blocks else "")
        self.file.setText(name + (" •" if name and g.isModified() else ""))
        self.tInfo.setText(self.file.text())
        self.bUndo.setEnabled(g.canUndo())
        self.bRedo.setEnabled(g.canRedo())
        self.bSave.setEnabled(bool(g.blocks))

    def onRunning(self, running):
        for b in (self.bOpen, self.bUndo, self.bRedo):
            b.setEnabled(not running)
        if not running:
            self.showProgram()
        self.showState()

    def onLog(self, kind, line):
        c = theme.colors
        col = {"send": c["accent"], "error": c["bad"], "end": c["warn"],
               "ok": c["soft"]}.get(kind, c["text"])
        self.text.appendHtml(f"<span style='color:{col}'>"
                             f"{html.escape(line)}</span>")
        # the engine says "ended" also for a program that was stopped
        if kind == "end" and not line[:1].isdigit() and line \
                and self.engine.complete_():
            self.message(line)

    def message(self, text):
        self.tInfo.setText(text)
        self.tInfo.setToolTip(text)
        self.info.setText(self.info.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, 420))

    def failed(self, title, text):
        messages.tell(self, title, text)

    # --- window ------------------------------------------------------------
    def asked(self, file):
        """CNC Studio was started again, maybe with a file"""
        if self.isMinimized():
            self.setWindowState(self.windowState()
                                & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()
        if not os.path.isfile(file):
            return
        if self.engine.running or self.engine.check:
            self.message(T(f"Non ouvert, un programme est en cours : "
                           f"{display(file)}", "Not opened, a program is "
                           f"running: {display(file)}"))
        elif QApplication.activeModalWidget():
            self.message(T(f"Non ouvert, fermez d'abord la fenêtre en "
                           f"attente : {display(file)}", "Not opened, close "
                           f"the open window first: {display(file)}"))
        elif self.saved():
            self.openFile(file)

    def tellDamaged(self):
        names = ", ".join(store.damaged)
        store.damaged.clear()
        self.tell(T(
            f"Fichier de réglages abîmé : {names}\n\nUne coupure de courant "
            "en est souvent la cause. CNC Studio repart avec ce qui était "
            "lisible et les valeurs de départ pour le reste. Vérifiez la "
            "machine et les fraises choisies avant d'usiner. L'ancien "
            "fichier est gardé à côté, avec la fin « .bad ».",
            f"Damaged settings file: {names}\n\nOften a power cut. CNC "
            "Studio starts with what could be read and the first values for "
            "the rest. Check the machine and the cutters chosen before "
            "machining. The old file is kept beside, ending in “.bad”."))

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls() and not self.engine.running:
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        f = ev.mimeData().urls()[0].toLocalFile()
        if os.path.isfile(f) and self.saved():
            self.openFile(f)

    def tell(self, text):
        messages.tell(self, APP, text)

    sure = False  # the program ends with this window

    def endAnyway(self):
        """The driver of a port may never answer: out after a while, with
        the settings saved"""
        import threading
        try:
            self.engine.saveConfig()
            self.engine.keep()
        except OSError:
            pass

        def end():
            time.sleep(20)
            os._exit(0)
        threading.Thread(target=end, daemon=True).start()

    def leave(self):
        """Closes for an update: the program was saved or left just before"""
        self.leaving = True
        self.close()

    def closeEvent(self, ev):
        e = self.engine
        if e.running and not messages.ask(self, APP, T(
                "Un programme est en cours. L'arrêter et quitter ?",
                "A program is running. Stop it and quit?"),
                T("Arrêter et quitter", "Stop and quit")):
            ev.ignore()
            return
        if not self.leaving and not self.saved():
            ev.ignore()
            return
        self.setup.jog.halt()
        if self.sure:
            self.endAnyway()
        touch.set_(self, False)
        self.phone.set_(False)
        self.view.end()
        e.shutdown()
        awake.keep(False)
        ev.accept()
