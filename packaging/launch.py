# SPDX-License-Identifier: GPL-2.0-only
"""Starts CNC Studio, or says in plain words why it can't. Only the standard
library here: the rest may be what is missing."""
import hashlib
import os
import sys
import traceback

PAGE = "https://github.com/Darkmind64/cnc-studio/releases"


def damaged(root):
    """Files missing or changed since the program was built"""
    lost, changed = [], []
    with open(os.path.join(root, "files.txt"), encoding="utf-8") as f:
        for row in f:
            sha, name = row.rstrip("\n").split(" ", 1)
            try:
                with open(os.path.join(root, name), "rb") as src:
                    if hashlib.sha256(src.read()).hexdigest() != sha:
                        changed.append(name)
            except FileNotFoundError:
                lost.append(name)
            except OSError as e:
                changed.append(f"{name} ({e})")
    return lost, changed


def cause(error):
    """The first error: numpy wraps it in a page of advice"""
    texts, seen = [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        texts.append(str(error))
        error = error.__cause__ or error.__context__
    whole = "\n".join(texts)
    for line in whole.splitlines():
        if "DLL load failed" in line or "WinError" in line:
            return line.strip()
    return min(texts, key=len)[:300]


def explain(error):
    import ctypes
    import locale
    root = getattr(sys, "_MEIPASS", "")
    try:
        lost, changed = damaged(root)
    except OSError:
        lost, changed = ["files.txt"], []
    why = cause(error)
    fr = (locale.windows_locale.get(
        ctypes.windll.kernel32.GetUserDefaultUILanguage()) or "fr"
        ).startswith("fr")
    bad = lost + changed
    if bad:
        text = (
            f"L'installation est abîmée : {len(bad)} fichier(s) manquant(s) "
            "ou modifié(s).\n\n" + "\n".join(bad[:6]) + "\n\nUne mise à jour "
            "interrompue ou un antivirus en est souvent la cause. "
            "Réinstallez CNC Studio, vos réglages sont conservés."
            if fr else
            f"The installation is damaged: {len(bad)} file(s) missing or "
            "changed.\n\n" + "\n".join(bad[:6]) + "\n\nOften an interrupted "
            "update or an antivirus. Install CNC Studio again, your settings "
            "are kept.")
    else:
        text = (
            "Tous les fichiers sont intacts, mais Windows en a refusé un.\n\n"
            f"{why}\n\nCause fréquente : un antivirus, ou le « Contrôle "
            "intelligent des applications » de Windows 11, qui bloque les "
            "programmes non signés."
            if fr else
            "All the files are intact, but Windows refused one.\n\n"
            f"{why}\n\nOften an antivirus, or the Smart App Control of "
            "Windows 11, which blocks programs that are not signed.")
    try:
        folder = os.environ.get("CNCSTUDIO_CONFIG") or os.path.join(
            os.environ["APPDATA"], "CNC Studio")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "start-error.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(["Missing:", *lost, "Changed:", *changed, "",
                               sys.version, "", *traceback.format_exception(
                                   error)]))
        text += ("\n\nDétails : " if fr else "\n\nDetails: ") + path
    except (OSError, KeyError):
        pass
    text += ("\n\nOuvrir la page de téléchargement ?" if fr
             else "\n\nOpen the download page?")
    if ctypes.windll.user32.MessageBoxW(None, text, "CNC Studio",
                                        0x10 | 0x4 | 0x10000) == 6:
        os.startfile(PAGE)


try:
    from cncstudio.app import main
    import cncstudio.app
    cncstudio.app.ready()
except (ImportError, OSError) as e:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        raise
    explain(e)
    sys.exit(1)
main()
