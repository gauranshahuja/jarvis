"""
Where things live, both from source and in the packaged app:

    assets/   downloaded by setup: speech models, voices, offline chat model
    data/     yours, never shared: settings, memory, spending, notes, voiceprint
    models/   .stl files for the hologram
"""

import os
import shutil
import sys

ROOT = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(ROOT, "data")

# personal files that earlier versions kept next to the program
_OLD = ("config.json", "memory.json", "spend.json", "notes.txt", "reminders.json",
        "questions_log.txt", "appcache.json", "voiceprint.npy", "face_model.yml",
        "face_name.txt", "face_samples")


def shipped(*parts):
    """A file that came with JARVIS. In the packaged app it may lie next to
    JARVIS.exe (your own copy, which wins) or in its _internal folder."""
    path = os.path.join(ROOT, *parts)
    inside = getattr(sys, "_MEIPASS", None)
    if inside and not os.path.exists(path) and os.path.exists(os.path.join(inside, *parts)):
        return os.path.join(inside, *parts)
    return path


def asset(*parts):
    return shipped("assets", *parts)


def data(*parts):
    os.makedirs(DATA_DIR, exist_ok=True)
    return os.path.join(DATA_DIR, *parts)


def bundled(*parts):
    """A file that ships inside the program itself (the web pages)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, *parts)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), *parts)


def adopt_old_files():
    """Bring personal files from the old place into data/, never overwriting."""
    for name in _OLD:
        old, new = os.path.join(ROOT, name), data(name)
        if os.path.exists(old) and not os.path.exists(new):
            shutil.move(old, new)
    settings = data("config.json")
    example = shipped("config.json.example")
    if not os.path.exists(settings) and os.path.exists(example):
        shutil.copyfile(example, settings)
