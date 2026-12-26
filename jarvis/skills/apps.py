"""
App discovery — the Start Menu, the registry (Chrome is only there on some PCs)
and the Store apps, so JARVIS knows every installed program. Cached to disk; refreshes in the background.
"""

import os
import glob
import json
import subprocess
import threading
import time

from jarvis.core import norm
from jarvis.paths import data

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
    for name, target in [*_registered(), *_store()]:
        found.setdefault(name, target)
    return found


def _registered():
    """Programs that told Windows where they are: (name, path)."""
    import winreg
    where = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            key = winreg.OpenKey(root, where)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                name = winreg.EnumKey(key, i)
                try:
                    path = os.path.expandvars(winreg.QueryValue(key, name)).strip('"')
                except OSError:
                    continue            # an entry without a path
                if name.lower().endswith(".exe") and os.path.isfile(path):
                    yield norm(name[:-4]).strip(), path


def _store():
    """Apps from the Microsoft Store: (name, address)."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
             "ConvertTo-Json @(Get-StartApps | Where-Object AppID -like '*!*')"],
            capture_output=True, timeout=30, creationflags=0x08000000).stdout
        for app in json.loads(out.decode("utf-8")):
            yield norm(app["Name"]).strip(), "shell:AppsFolder\\" + app["AppID"]
    except (OSError, ValueError, subprocess.SubprocessError, KeyError, TypeError):
        return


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
            index.update(apps)      # usable at once, not only next time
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
