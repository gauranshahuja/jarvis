"""
Proactive voice — JARVIS speaks on its own, so it feels alive rather than
purely reactive. Runs on a background thread:

  - greets you a moment after startup (time-aware)
  - announces the hour on the hour ("It's 3 o'clock, sir")
  - gentle late-night nudge after 11 PM
  - occasional idle check-in if you've been quiet a long while

All offline. It never interrupts you mid-command (waits until JARVIS isn't
already speaking and you're not in an active conversation). Toggle with the
'proactive' config flag or the voice commands "be quiet" / "talk to me".
"""

import datetime
import random
import threading
import time

from core import load_config


IDLE_LINES = [
    ("Standing by, sir.", "Taiyaar hoon, sir."),
    ("I'm here whenever you need me.", "Jab zaroorat ho, yahaan hoon, sir."),
    ("All systems nominal, sir.", "Sab kuch theek hai, sir."),
]


def _hour_phrase(h, lang="en"):
    h12 = h % 12 or 12
    if lang == "hi":
        part = ("subah" if h < 12 else "dopahar" if h < 17
                else "shaam" if h < 21 else "raat")
        return f"Abhi {part} ke {h12} baj rahe hain, sir."
    ampm = ("in the morning" if h < 12 else "in the afternoon" if h < 17
            else "in the evening" if h < 21 else "at night")
    return f"It's {h12} o'clock {ampm}, sir."


def _greeting(lang="en"):
    h = datetime.datetime.now().hour
    if lang == "hi":
        if h < 12:
            return "Subah bakhair, sir. Sab kuch taiyaar hai."
        if h < 17:
            return "Namaste, sir. Shubh dopahar."
        if h < 21:
            return "Shubh sandhya, sir."
        return "Itni raat tak jaag rahe hain, sir? Main yahaan hoon."
    if h < 12:
        return "Good morning, sir. Systems are ready."
    if h < 17:
        return "Good afternoon, sir."
    if h < 21:
        return "Good evening, sir."
    return "Working late again, sir? I'm right here."


class Proactive:
    def __init__(self, voice, state):
        self.voice = voice
        self.state = state
        cfg = load_config()
        self.enabled = bool(cfg.get("proactive", True))
        self.announce_hour = bool(cfg.get("announce_hour", True))
        self.last_spoken = 0.0
        self.last_hour = -1
        self.last_night_nudge = None
        self.started = time.time()

    def _can_speak(self):
        """Don't talk over the user or over JARVIS itself."""
        if not self.enabled or self.state.speaking:
            return False
        if self.state.conversation and time.time() < self.state.conv_until:
            return False
        return time.time() - self.last_spoken > 8

    def _say(self, text):
        self.last_spoken = time.time()
        self.voice.say(text)

    def _lang(self):
        return getattr(self.state, "lang", "en")

    def run(self):
        # opening greeting shortly after launch (after any boot greeting)
        time.sleep(6)
        if self._can_speak():
            self._say(_greeting(self._lang()))

        while True:
            time.sleep(20)
            if not self.enabled:
                continue
            now = datetime.datetime.now()
            lang = self._lang()

            # hourly chime
            if (self.announce_hour and now.minute == 0
                    and now.hour != self.last_hour and self._can_speak()):
                self.last_hour = now.hour
                self._say(_hour_phrase(now.hour, lang))
                continue

            # late-night nudge (once per night, after 11 PM)
            if now.hour >= 23 and self.last_night_nudge != now.date() \
                    and self._can_speak():
                self.last_night_nudge = now.date()
                self._say("Bahut raat ho gayi, sir. Aaram karna mat bhooliye."
                          if lang == "hi" else
                          "It's getting quite late, sir. Don't forget to rest.")
                continue

            # rare idle check-in after a long quiet stretch
            quiet = time.time() - max(self.last_spoken, self._last_activity())
            if quiet > 1800 and self._can_speak() and random.random() < 0.15:
                en, hi = random.choice(IDLE_LINES)
                self._say(hi if lang == "hi" else en)

    def _last_activity(self):
        # last time anything was heard/said, from the conversation log timing
        return self.state.conv_until - 8 if self.state.history else self.started

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
