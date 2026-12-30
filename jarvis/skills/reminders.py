"""
Persistent timers & reminders — they survive JARVIS restarts.

Each reminder is saved to reminders.json with its absolute fire time. A
background scheduler fires due ones (speaks + beeps) and, on startup, reloads
any that are still pending — so "remind me in 30 minutes" still goes off even
if you close and reopen JARVIS (or it fires immediately if it came due while
closed).
"""

import ctypes
import json
import threading
import time

from jarvis.core import reply2
from jarvis.paths import data

STORE = data("reminders.json")


def _load():
    try:
        with open(STORE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _save(items):
    try:
        with open(STORE, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2)
    except OSError:
        pass


class Reminders:
    def __init__(self, voice):
        self.voice = voice
        self.items = _load()          # [{"at": epoch, "label": str, "human": str}]
        self.lock = threading.Lock()

    def add(self, secs, label, human):
        item = {"at": time.time() + secs, "label": label, "human": human}
        with self.lock:
            self.items.append(item)
            _save(self.items)

    def _fire(self, item):
        label = item.get("label")
        if label:
            self.voice.say(reply2(f"Sir, your reminder: {label}.", f"Sir, aapka reminder: {label}."))
        else:
            human = item.get("human", "timer")
            self.voice.say(reply2(f"Sir, your {human} is up.", f"Sir, aapka {human} poora ho gaya."))
        try:
            for _ in range(2):
                ctypes.windll.user32.MessageBeep(0)
                time.sleep(0.3)
        except Exception:
            pass

    def pending_count(self):
        return len(self.items)

    def clear(self):
        with self.lock:
            self.items = []
            _save(self.items)

    def run(self):
        """Scheduler loop — fires due reminders, including any that came due
        while JARVIS was closed."""
        while True:
            now = time.time()
            due = []
            with self.lock:
                keep = []
                for it in self.items:
                    (due if it["at"] <= now else keep).append(it)
                if due:
                    self.items = keep
                    _save(self.items)
            for it in due:
                self._fire(it)
            time.sleep(2)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
