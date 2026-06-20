"""
Path resolution that works both from source and from a PyInstaller .exe.

- APP_DIR  : the folder the app lives in (next to JARVIS.exe when frozen, or the
             source folder when running from Python). Read-only bundled data
             like the speech models and the hand model live here.
- DATA_DIR : where user-writable files go (config.json, notes.txt, voiceprint,
             recordings, logs). Same as APP_DIR so everything stays together in
             one portable folder the user can copy/move.
"""

import os
import sys


def _app_dir():
    if getattr(sys, "frozen", False):
        # PyInstaller: the exe's own directory (one-folder build). The bundled
        # read-only payload is unpacked to sys._MEIPASS, but our big data
        # folders (models) are shipped alongside the exe, so use its dir.
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


APP_DIR = _app_dir()
DATA_DIR = APP_DIR  # keep everything in one portable folder


def res(*parts):
    """Path to a bundled resource (models, .task) relative to the app dir.
    Falls back to PyInstaller's _MEIPASS if not found alongside the exe."""
    p = os.path.join(APP_DIR, *parts)
    if not os.path.exists(p) and hasattr(sys, "_MEIPASS"):
        alt = os.path.join(sys._MEIPASS, *parts)
        if os.path.exists(alt):
            return alt
    return p


def data(*parts):
    """Path to a user-writable file (config, recordings, logs)."""
    return os.path.join(DATA_DIR, *parts)
