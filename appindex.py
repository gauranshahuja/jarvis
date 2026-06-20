"""
App discovery — scan the Start Menu so JARVIS knows every installed program,
not just a hardcoded list. Cached to disk; refreshes in the background.
"""

import os
import glob
import json
import threading
import time

from core import HERE, norm
from paths import data

CACHE = data("appcache.json")

START_DIRS = [
    os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                 r"Microsoft\Windows\Start Menu\Programs"),
    os.path.join(os.environ.get("AppData", ""),
                 r"Microsoft\Windows\Start Menu\Programs"),
]

# common spoken aliases -> the real Start-Menu name fragment
ALIASES = {
    "browser": "chrome", "google": "chrome", "vs code": "visual studio code",
    "code": "visual studio code", "word": "word", "excel": "excel",
    "powerpoint": "powerpoint", "files": "file explorer",
    "file manager": "file explorer", "music": "spotify", "discord": "discord",
}

# always-available builtins (these aren't .lnk files)
BUILTINS = {
    "notepad": "notepad", "calculator": "calc", "calc": "calc",
    "paint": "mspaint", "command prompt": "cmd", "terminal": "wt",
    "settings": "ms-settings:", "task manager": "taskmgr",
    "file explorer": "explorer", "explorer": "explorer", "files": "explorer",
    "control panel": "control",
}


def _scan():
    found = {}
    for d in START_DIRS:
        if not d or not os.path.isdir(d):
            continue
        for lnk in glob.glob(os.path.join(d, "**", "*.lnk"), recursive=True):
            name = norm(os.path.splitext(os.path.basename(lnk))[0])
            # drop noise like "uninstall ...", "... documentation"
            if any(bad in name for bad in ("uninstall", "readme", "documentation",
                                           "release notes", "website")):
                continue
            found.setdefault(name, lnk)
    return found


def load_index(refresh_async=True):
    """Return {spoken_name: launch_target}. Uses cache, refreshes in bg."""
    index = dict(BUILTINS)
    try:
        with open(CACHE, encoding="utf-8") as f:
            index.update(json.load(f))
    except (OSError, ValueError):
        pass

    if refresh_async:
        def bg():
            apps = _scan()
            try:
                with open(CACHE, "w", encoding="utf-8") as f:
                    json.dump(apps, f)
            except OSError:
                pass
        threading.Thread(target=bg, daemon=True).start()
    return index


def resolve(spoken, index):
    """Best matching launch target for a spoken app name, or None."""
    spoken = norm(spoken).strip()
    if not spoken:
        return None, None
    spoken = ALIASES.get(spoken, spoken)
    if spoken in index:
        return spoken, index[spoken]
    # substring / word-overlap fallback
    best, best_name, best_score = None, None, 0.0
    swords = set(spoken.split())
    for name, target in index.items():
        if spoken in name or name in spoken:
            return name, target
        overlap = len(swords & set(name.split()))
        if overlap and overlap / len(swords) > best_score:
            best, best_name, best_score = target, name, overlap / len(swords)
    return (best_name, best) if best_score >= 0.5 else (None, None)
