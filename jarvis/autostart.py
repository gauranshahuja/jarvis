"""Start with Windows: one entry for this user, switched in Settings."""

import os
import sys
import winreg

from jarvis.paths import ROOT

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "JARVIS"

# The program may lie on a drive that appears only some time after signing in
# (Google Drive, a network), so a small file on this PC waits for it.
STARTER = '''"""Made by JARVIS (Settings, "Start with Windows"). Waits for his folder, then starts him."""
import os, subprocess, time
PYTHON, ROOT = {python!r}, {root!r}
for _ in range(150):
    if os.path.exists(PYTHON) and os.path.exists(os.path.join(ROOT, "main.py")):
        subprocess.Popen([PYTHON, "main.py"], cwd=ROOT)
        break
    time.sleep(2)
'''


def starter():
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "JARVIS", "start.pyw")


def enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            return bool(winreg.QueryValueEx(key, NAME)[0])
    except OSError:
        return False


def set_enabled(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        if not on:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
            return
        if getattr(sys, "frozen", False):
            command = f'"{sys.executable}"'
        else:
            os.makedirs(os.path.dirname(starter()), exist_ok=True)
            with open(starter(), "w", encoding="utf-8") as f:
                f.write(STARTER.format(python=os.path.join(os.path.dirname(sys.executable), "pythonw.exe"),
                                       root=ROOT))
            command = f'"{os.path.join(sys.base_prefix, "pythonw.exe")}" "{starter()}"'
        winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command)
