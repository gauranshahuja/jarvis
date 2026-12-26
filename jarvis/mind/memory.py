"""
Long-term memory — lasting facts about the owner, kept across restarts.

Plain JSON on this PC (memory.json, git-ignored). The agent reads all of it at
the start of a conversation, and adds or removes facts with its tools.
"""

import json
import os
import threading
import time

from jarvis.paths import data

MEMORY_PATH = data("memory.json")
MAX_FACTS = 200
MAX_LENGTH = 300


class Memory:
    def __init__(self, path=None):
        self.path = path or MEMORY_PATH
        self._lock = threading.Lock()

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return [x for x in json.load(f) if isinstance(x.get("fact"), str)]
        except FileNotFoundError:
            return []

    def _write(self, items):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)

    def facts(self):
        with self._lock:
            try:
                return [x["fact"] for x in self._read()]
            except (OSError, ValueError) as e:
                print("memory unreadable:", e)
                return []

    def add(self, fact):
        """Returns (message, is_error)."""
        fact = " ".join(fact.split())
        if not fact or len(fact) > MAX_LENGTH:
            return f"A fact must be 1 to {MAX_LENGTH} characters.", True
        with self._lock:
            items = self._read()
            if any(x["fact"].lower() == fact.lower() for x in items):
                return "Already remembered.", False
            if len(items) >= MAX_FACTS:
                return "Memory is full. Forget something first.", True
            items.append({"fact": fact, "added": time.strftime("%Y-%m-%d")})
            self._write(items)
        return "Remembered.", False

    def remove(self, fact):
        """Remove by exact text. Returns (message, is_error)."""
        with self._lock:
            items = self._read()
            keep = [x for x in items if x["fact"].lower() != fact.strip().lower()]
            if len(keep) == len(items):
                return "No fact with exactly that text.", True
            self._write(keep)
        return "Forgotten.", False
