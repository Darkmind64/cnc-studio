# SPDX-License-Identifier: GPL-2.0-only
"""Files of the settings: never half written, and one that is damaged is set
aside instead of stopping the program."""
import builtins
import codecs
import json
import os

damaged = []  # names of the files set aside, to tell the user


def write(path, text):
    """All of it or nothing, even if the power goes off"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def writeJson(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=1))


def aside(path):
    try:
        os.replace(path, path + ".bad")
    except OSError:
        return
    damaged.append(os.path.basename(path))


def readJson(path, kind):
    """An empty `kind` (dict, list) if the file is missing or damaged"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, kind):
            return data
    except OSError:
        return kind()
    except (ValueError, RecursionError):
        pass
    aside(path)
    return kind()


def readConfig(config, path):
    """The settings.ini of the user into a ConfigParser"""
    import configparser
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return
    except UnicodeDecodeError:
        aside(path)
        return
    try:
        configparser.ConfigParser(interpolation=None).read_string(text)
    except configparser.Error:
        aside(path)
        return
    config.read_string(text)


def openText(path, mode="r", *args, **kw):
    """open() for the engine: UTF-8, or the encoding of Windows for the
    files of older programs. The one of the computer otherwise, and an
    accent in a comment could stop the reading"""
    if "b" in mode or args or "encoding" in kw:
        return builtins.open(path, mode, *args, **kw)
    if mode not in ("r", "rt"):
        return builtins.open(path, mode, encoding="utf-8", **kw)
    with builtins.open(path, "rb") as f:
        raw = f.read()
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return builtins.open(path, mode, encoding="utf-16", **kw)
    try:
        raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return builtins.open(path, mode, encoding="cp1252",
                             errors="replace", **kw)
    return builtins.open(path, mode, encoding="utf-8-sig", **kw)
