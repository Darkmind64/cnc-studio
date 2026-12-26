# SPDX-License-Identifier: GPL-2.0-only
"""No sleep of Windows while the machine works: the program would stop being
sent, with the tool turning in the material."""
import sys

CONTINUOUS, SYSTEM, DISPLAY = 0x80000000, 1, 2
state = False


def keep(on):
    """From the main thread: the request belongs to the thread"""
    global state
    if on == state:
        return True
    state = on
    if sys.platform != "win32":
        return True
    import ctypes
    f = ctypes.windll.kernel32.SetThreadExecutionState
    f.argtypes, f.restype = (ctypes.c_uint,), ctypes.c_uint
    return f(CONTINUOUS | (SYSTEM | DISPLAY if on else 0)) != 0
