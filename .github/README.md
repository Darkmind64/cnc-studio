# CNC Studio

Interface moderne pour piloter une petite CNC sous GRBL, fondée sur le moteur de [bCNC](https://github.com/vlachoudis/bCNC). *English below.*

> **Version d'essai.** Testée surtout sur une machine simulée, en cours d'essai sur une Genmitsu Cubiko. Gardez la main sur la coupure d'alimentation. Le bouton STOP passe par l'USB et ne remplace pas un arrêt d'urgence câblé.

- Trois modes : Préparer, Régler, Usiner. Thème sombre ou clair, en français et en anglais.
- Plus de 50 outils (contour, poche, perçage, texte, engrenage...) avec recherche et aperçu avant de garder le résultat.
- Circuits imprimés depuis un dossier KiCad : un passage par fraise, avec relief de la plaque. Largeur de cuivre retirée autour des pistes au choix, sans toucher les voisines.
- Essais avant l'usinage : tour du tracé broche arrêtée, toucher au premier point gravé broche en marche.
- Interface tactile pour petits écrans (800 × 600, 1024 × 768), avec pavé numérique et clavier à l'écran. Bouton ou touche F11 pour passer de l'une à l'autre.
- Mise à jour depuis le logiciel : il cherche une nouvelle version sur GitHub une fois par jour (désactivable dans les réglages) et l'installe en un clic.
- Rectangle, ligne et arc usinés à la profondeur voulue, broche commandée à la main, limites logicielles de GRBL activables depuis les réglages.
- Reprise d'un programme interrompu, centre de pièce, positions mémorisées, boutons personnalisés, alertes sonores.
- Suivi de l'usinage depuis un téléphone du même réseau, en lecture seule (désactivé par défaut).
- Contrôle avant démarrage : course, zéro pièce, avance, broche, position perdue, commandes inconnues. Vérification du programme par la machine elle-même, sans bouger.
- Circuit imprimé : le dessin suit les réglages et montre le cuivre qui restera.
- Catalogue de plus de 500 fraises et forets dessinés à partir de leurs cotes.
- Aperçu de la pièce finie en 3D, vitesses par matière, temps d'usinage de chaque fraise.
- Genmitsu Cubiko : capot, arrêt d'urgence et éclairage reconnus.
- Bibliothèques de machines (Genmitsu Cubiko, 3018-PRO...) et de fraises.
- Machine simulée intégrée, pour essayer sans matériel.

## Installation

Téléchargez `CNC-Studio-…-setup.exe` ou la version portable dans les [Releases](https://github.com/Darkmind64/cnc-studio/releases). Au premier lancement, choisissez votre machine. Aucun droit administrateur n'est nécessaire. Le programme n'est pas signé : Windows peut afficher un avertissement SmartScreen.

Depuis le code source : `pip install -r cncstudio/requirements.txt` puis `python -m cncstudio`.

Seul GRBL 1.1 est testé. Les autres contrôleurs de bCNC sont proposés sans garantie.

## In English

A modern interface for small GRBL CNC machines on the engine of bCNC: three modes (Prepare, Set up, Machine), searchable CAM tools with preview, printed circuits from KiCad in one pass per cutter, wider clearing around the tracks, trials (way around the work, test touch) and checks before the start, machine and cutter libraries, a touch interface for small screens (F11), and a simulated machine. **Trial version, mostly tested on a simulated machine, trials on a Genmitsu Cubiko under way.** Get the installer or the portable version from the [Releases](https://github.com/Darkmind64/cnc-studio/releases), or run `python -m cncstudio` from source.

## Développement

- `cncstudio/` : l'interface (PySide6). `bCNC/` : le moteur, laissé identique à l'original pour pouvoir reprendre ses corrections.
- Tests : `python -m pytest unittests/studio/test_studio.py`
- Installateur Windows : `packaging\build.ps1` (PyInstaller et Inno Setup 6)

## Licence

GPL version 2, comme bCNC, de Vasilis Vlachoudis, Tomas Mudrunka et ses contributeurs. OpenCV n'est pas inclus, sa licence n'étant pas compatible.
