# SPDX-License-Identifier: GPL-2.0-only
"""Sounds at the end of a program, for an alarm and for a pause"""
import os
import sys
import wave

import numpy as np

import Utils

RATE = 22050
# (Hz, seconds), 0 Hz for a silence
NOTES = {
    "done": ((659, .16), (784, .16), (1047, .42)),
    "wait": ((880, .18), (0, .10), (880, .18), (0, .45)) * 2,
    "alarm": ((988, .16), (622, .16)) * 5,
}


def enabled():
    return Utils.getBool("Studio", "sound", True)


def make(kind):
    """The file of a sound"""
    path = os.path.join(Utils.configDir, f"{kind}.wav")
    if not os.path.exists(path):
        parts = []
        for hz, s in NOTES[kind]:
            t = np.arange(int(RATE * s)) / RATE
            tone = np.sin(2 * np.pi * hz * t) \
                + 0.35 * np.sin(6 * np.pi * hz * t)
            edge = np.minimum(1, np.minimum(t, t[::-1]) / 0.012)
            parts.append(tone * edge * 0.6 * bool(hz))
        data = (np.concatenate(parts) * 22000).astype("<i2").tobytes()
        with wave.open(path, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes(data)
    return path


last = None  # for the tests


def play(kind, force=False):
    global last
    if not force and not enabled():
        return
    last = kind
    try:
        path = make(kind)
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME
                               | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except (OSError, RuntimeError):
        pass  # no sound card
