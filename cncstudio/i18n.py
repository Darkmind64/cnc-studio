# SPDX-License-Identifier: GPL-2.0-only
"""Texts of the new interface: T(french, english). The texts of the engine
use its own catalogs."""
import re

import Utils


def french():
    return Utils.language.startswith("fr")


def N(text):
    """Numbers of a text, with the comma of the language"""
    return re.sub(r"(\d)\.(\d)", r"\1,\2", text) if french() else text


def T(fr, en):
    return fr if french() else en
