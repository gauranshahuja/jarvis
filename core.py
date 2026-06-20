"""
JARVIS core — shared infrastructure used by every skill.

Holds the assistant's running state, the text-to-speech voice, fuzzy text
matching helpers, persistent config/memory, and the Skill base class.
Nothing here knows about any specific command — skills plug into it.
"""

import ctypes
import json
import os
import queue
import re
import threading
import time

from paths import APP_DIR, DATA_DIR, res, data  # noqa: E402

HERE = APP_DIR  # back-compat: existing code reads core.HERE
CONFIG_PATH = data("config.json")
NOTES_PATH = data("notes.txt")

# Windows virtual key codes for volume / media keys (no extra libs needed)
VK = {"mute": 0xAD, "vol_down": 0xAE, "vol_up": 0xAF,
      "next": 0xB0, "prev": 0xB1, "play": 0xB3,
      "lwin": 0x5B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10,
      "tab": 0x09, "left": 0x25, "right": 0x27, "up": 0x26, "down": 0x28,
      "d": 0x44, "m": 0x4D}


def press(*codes):
    """Tap (or hold-combo) virtual keys. Multiple codes = chord."""
    u = ctypes.windll.user32
    for c in codes:
        u.keybd_event(c, 0, 0, 0)
    for c in reversed(codes):
        u.keybd_event(c, 0, 2, 0)


# --- numbers spoken as words -> ints, so "five" and "5" both work ---------
_WORDS = {"zero": 0, "one": 1, "two": 2, "to": 2, "three": 3, "four": 4,
          "for": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
          "thirty": 30, "forty": 45, "forty five": 45, "sixty": 60,
          "hundred": 100, "thousand": 1000, "half": 0.5, "a": 1, "an": 1}


def parse_number(text):
    """First number in `text` as float, digits or words. None if none found."""
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if m:
        return float(m.group())
    for w in text.split():
        if w in _WORDS:
            return float(_WORDS[w])
    return None


# --- fuzzy matching: how well does a phrase match a set of trigger words? --

def norm(text):
    return re.sub(r"[^a-z0-9 ]", " ", text.lower())


def tokens(text):
    return [w for w in norm(text).split() if w]


def score_phrase(text_tokens, triggers):
    """
    Best match score (0..1) of any trigger against the spoken tokens.
    A trigger is a phrase; we reward how many of its words appear, and give
    a big bonus when its words appear consecutively (so 'volume up' beats a
    stray 'up'). This is what lets natural sentences hit the right skill
    without hardcoding every phrasing.
    """
    best = 0.0
    joined = " " + " ".join(text_tokens) + " "
    for trig in triggers:
        tw = trig.split()
        if not tw:
            continue
        if (" " + trig + " ") in joined:        # exact substring = strong
            best = max(best, 1.0)
            continue
        # partial overlap, but filler words ("the", "a", "is"...) don't count —
        # otherwise "what is the tallest mountain" partially matches "the time"
        content = [w for w in tw if w not in STOPWORDS]
        if not content:
            continue
        hits = sum(1 for w in content if w in text_tokens)
        best = max(best, hits / len(content) * 0.8)
    return best


STOPWORDS = {"the", "a", "an", "is", "to", "for", "of", "my", "me", "it",
             "that", "this", "what", "whats", "please", "you", "your", "on",
             "in", "do", "can", "could", "would", "how", "i", "am", "are",
             "who", "where", "when", "why", "which", "was", "were", "be"}


# ---------------------------------------------------------------------------
# Shared state (read by the UI, written by the brain/ears)
# ---------------------------------------------------------------------------

class State:
    def __init__(self):
        self.status = "loading"        # loading | listening | thinking
        self.heard = ""                # last recognized speech
        self.partial = ""              # live partial transcript
        self.reply = ""                # last spoken reply
        self.speaking = False
        self.need_wake = True
        self.conversation = False      # follow-up window open (no wake word)
        self.conv_until = 0.0
        self.level = 0.0               # mic level 0..1 for the waveform
        self.history = []              # [(who, text)]
        self.last_app = None           # context: last app opened
        self.last_subject = None       # context: last search subject
        self.voice_score = None        # last speaker-match score (voice lock)
        self.lang = load_config().get("lang", "en")  # "en" or "hi" (Hinglish)
        self.settings_unlocked = False  # secret word spoken -> reveal settings
        self.open_settings = False      # one-shot flag: UI should open settings
        self.open_hud = False           # one-shot flag: UI should open the HUD
        self.last_spoken = None         # (text, lang) of JARVIS's last line

    def log(self, who, text):
        self.history.append((who, text))
        self.history = self.history[-8:]


# ---------------------------------------------------------------------------
# Voice (TTS on its own thread; a queue keeps speech from blocking commands)
# ---------------------------------------------------------------------------

class Voice:
    def __init__(self, state):
        self.q = queue.Queue()
        self.state = state
        # a touch slower than default = a measured, JARVIS-like delivery
        self.rate = load_config().get("voice_rate", 172)
        self._rate_dirty = False
        self.has_hindi = False  # set true if a real Hindi voice is found
        threading.Thread(target=self._loop, daemon=True).start()

    def say(self, text, lang=None):
        """Speak `text`. lang None -> use the state's current language.
        - A Bilingual reply (reply2) speaks its native Hindi version verbatim.
        - A plain English string is rewritten to Hinglish via the phrasebook."""
        if not text:
            return
        lang = lang or self.state.lang
        hi = getattr(text, "hi", None)
        if lang == "hi" and hi:
            spoken = hi                     # native Hindi — no mangling
        else:
            spoken = localize(str(text), lang)
        self.state.reply = spoken
        self.state.last_spoken = (spoken, lang)  # for "repeat that"
        self.state.log("jarvis", spoken)
        self.q.put((spoken, lang))

    def set_rate(self, rate):
        self.rate = max(110, min(int(rate), 240))
        self._rate_dirty = True

    def repeat(self):
        s = getattr(self.state, "last_spoken", None)
        if s:
            self.q.put(s)

    def _pick_voices(self, engine):
        """Find the most JARVIS-like English voice + a Hindi voice if present.
        Preference order for English: a male British voice (most JARVIS), then
        any male voice, then a British voice (e.g. Hazel), then anything."""
        voices = engine.getProperty("voices")
        hi_id = None
        # scored candidates: higher = more JARVIS-like
        best_en, best_score = None, -1
        MALE = ("david", "george", "james", "ryan", "mark", "guy", "male")
        BRIT = ("george", "ryan", "hazel", "great britain", "en-gb", "en_gb",
                "british", "uk")
        cfg_voice = load_config().get("voice_name", "").lower()
        for v in voices:
            n, vid = v.name.lower(), v.id.lower()
            if hi_id is None and ("hindi" in n or "hi-in" in vid
                                  or "heera" in n or "kalpana" in n
                                  or "india" in n):
                hi_id = v.id
            score = 0
            if cfg_voice and cfg_voice in n:
                score = 100                          # user override wins
            else:
                male = any(k in n or k in vid for k in MALE)
                brit = any(k in n or k in vid for k in BRIT)
                score = (4 if (male and brit) else 3 if male
                         else 2 if brit else 1)
            if score > best_score:
                best_en, best_score = v.id, score
        en_id = best_en or (voices[0].id if voices else None)
        self.has_hindi = hi_id is not None
        return en_id, hi_id

    def _loop(self):
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty("rate", self.rate)
        self._rate_dirty = False
        en_id, hi_id = self._pick_voices(engine)
        cur = None
        while True:
            text, lang = self.q.get()
            if self._rate_dirty:  # live speed change took effect
                engine.setProperty("rate", self.rate)
                self._rate_dirty = False
            # use the real Hindi voice for Hindi if we have one; else the
            # English voice reads the Hinglish words (still understandable)
            want = hi_id if (lang == "hi" and hi_id) else en_id
            if want and want != cur:
                engine.setProperty("voice", want)
                cur = want
            self.state.speaking = True
            try:
                engine.say(text)
                engine.runAndWait()
            except Exception:
                pass
            self.state.speaking = False


# ---------------------------------------------------------------------------
# Persistent config / memory
# ---------------------------------------------------------------------------

def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(data):
    tmp = CONFIG_PATH + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, CONFIG_PATH)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Hinglish localization — skills return English; this rewrites the spoken
# output to Hinglish (Roman Hindi) when the language is set to "hi". Longest
# phrases first so multi-word fragments win over single words.
# ---------------------------------------------------------------------------

_HINGLISH = [
    ("at your service, sir", "haazir hoon sir"),
    ("happy to help", "khushi hui madad karke"),
    ("my pleasure", "mera saubhagya"),
    ("that's what i'm here for", "isi liye to hoon"),
    ("let me look that up for you", "ek minute, dhoondhta hoon aapke liye"),
    ("good question", "achha sawaal"),
    ("let me find that out", "pata karta hoon"),
    ("one moment", "ek pal"),
    ("searching the web", "web par dhoondh raha hoon"),
    ("here's what i found", "yeh mila mujhe"),
    ("from what i can tell", "jitna mujhe pata hai"),
    ("are you sure you want to shut down", "kya aap pakka shutdown karna chahte hain"),
    ("are you sure you want to restart", "kya aap pakka restart karna chahte hain"),
    ("say yes to confirm", "confirm karne ke liye haan boliye"),
    ("opening", "khol raha hoon"),
    ("launching", "shuru kar raha hoon"),
    ("searching for", "dhoondh raha hoon"),
    ("searching youtube for", "youtube par dhoondh raha hoon"),
    ("volume up", "awaaz badha di"),
    ("volume down", "awaaz kam kar di"),
    ("next track", "agla gaana"),
    ("previous track", "pichhla gaana"),
    ("screenshot saved to your pictures folder",
     "screenshot aapke pictures folder mein save ho gaya"),
    ("timer set for", "timer laga diya"),
    ("i'll remind you to", "main aapko yaad dila dunga"),
    ("your reminder", "aapka reminder"),
    ("timer is up", "timer poora ho gaya"),
    ("noted", "note kar liya"),
    ("you have no notes", "koi note nahi hai"),
    ("your notes are", "aapke notes hain"),
    ("what should i type", "kya type karoon"),
    ("typing", "type kar raha hoon"),
    ("it is", "abhi"),
    ("today is", "aaj hai"),
    ("minimized", "minimize kar diya"),
    ("maximized", "maximize kar diya"),
    ("showing desktop", "desktop dikha raha hoon"),
    ("closed", "band kar diya"),
    ("locking", "lock kar raha hoon"),
    ("confirmed", "ho gaya"),
    ("cancelled", "radd kar diya"),
    ("goodbye, sir. powering down", "alvida sir, band ho raha hoon"),
    ("powering down", "band ho raha hoon"),
    ("jarvis online. all systems operational",
     "jarvis online. sab kuch theek hai"),
    ("voice lock active", "voice lock chaalu hai"),
    ("ai brain online", "ai dimaag chaalu hai"),
    ("all systems nominal", "sab kuch theek hai"),
    ("ready when you are", "main taiyaar hoon"),
    ("ready whenever you are", "main taiyaar hoon"),
    ("i'm doing great, thanks for asking", "main mast hoon, poochne ke liye shukriya"),
    ("all good on my end", "mere taraf sab badhiya"),
    ("what can i do for you", "main aapke liye kya karoon"),
    ("how can i help", "main kaise madad karoon"),
    ("good morning", "subah bakhair"),
    ("good night", "shubh ratri"),
    ("hope you slept well", "umeed hai achhi neend aayi"),
    ("rest well", "aaram se soyiye"),
    ("always here, sir", "hamesha yahaan hoon sir"),
    ("listening, sir", "sun raha hoon sir"),
    ("hello", "namaste"),
    ("hey there", "arre namaste"),
    ("what's up", "kya haal hai"),
    ("anytime, sir", "kabhi bhi sir"),
    ("i'm here, sir. what do you need", "main yahaan hoon sir, kya chahiye"),
    ("what do you need", "kya chahiye"),
    ("yes, sir", "ji sir"),
    ("sir", "sir"),
    ("the weather", "mausam"),
    ("weather", "mausam"),
    ("i couldn't find a clear answer", "mujhe saaf jawab nahi mila"),
    ("i've opened a web search for", "maine web search khol diya"),
    ("i couldn't reach", "main nahi pahunch saka"),
    ("something went wrong", "kuch gadbad ho gayi"),
]


def localize(text, lang):
    if lang != "hi" or not text:
        return text
    low = text.lower()
    # whole-string match first for exact replies
    for en, hi in _HINGLISH:
        if low == en:
            return hi[0].upper() + hi[1:]
    out = low
    for en, hi in _HINGLISH:
        out = out.replace(en, hi)
    return out[0].upper() + out[1:] if out else text


class Bilingual(str):
    """A reply that carries both an English and a native Hindi version. It IS a
    string (the English one) so existing code keeps working, but Voice.say picks
    the Hindi version verbatim when the language is 'hi' — no phrasebook mangling.

        return reply2("Opening Chrome, sir.", "Chrome khol raha hoon, sir.")
    """
    def __new__(cls, en, hi):
        obj = super().__new__(cls, en)
        obj.hi = hi
        return obj


def reply2(en, hi):
    return Bilingual(en, hi)


# ---------------------------------------------------------------------------
# Skill base class — every capability subclasses this
# ---------------------------------------------------------------------------

class Skill:
    name = "skill"
    triggers = ()        # phrases that should route here
    help = ""            # one line shown in the help/UI
    priority = 0         # higher wins ties when two skills score equally

    def __init__(self, ctx):
        self.ctx = ctx   # Context: .say, .state, .config, etc.

    def match(self, text, toks):
        """Return a 0..1 confidence that this skill should handle `text`."""
        return score_phrase(toks, self.triggers)

    def run(self, text, toks):
        """Do the thing. Return a string to speak, or None if already spoke."""
        raise NotImplementedError
