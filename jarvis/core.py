"""
JARVIS core — shared infrastructure used by every skill.

Holds the assistant's running state, the text-to-speech voice, fuzzy text
matching helpers, persistent config/memory, and the Skill base class.
Nothing here knows about any specific command — skills plug into it.
"""

import contextlib
import ctypes
import json
import os
import queue
import re
import threading
import time

from jarvis.paths import data

CONFIG_PATH = data("config.json")
NOTES_PATH = data("notes.txt")

# "Jarvis, stop" silences him and cancels what the agent is doing
STOP_WORDS = ("stop", "stop it", "cancel", "enough", "quiet", "ruko", "ruk jao",
              "bas", "chup")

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
_WORDS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_WORDS.update({w: n * 10 for n, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
_SCALES = {"hundred": 100, "thousand": 1000}
_NUMBER = "|".join([*_WORDS, *_SCALES])


def parse_number(text):
    """First number in `text` as float, digits or words. None if none found."""
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if m:
        return float(m.group())
    m = re.search(rf"\b(?:(?:{_NUMBER})\b[\s-]*)+", text)
    if m:
        return float(_count(m.group()))
    return 0.5 if re.search(r"\bhalf\b", text) else None


def _count(words):
    """"one hundred twenty five" -> 125"""
    total = part = 0
    for w in re.findall(r"[a-z]+", words):
        if w == "thousand":
            total, part = total + max(part, 1) * 1000, 0
        elif w == "hundred":
            part = max(part, 1) * 100
        else:
            part += _WORDS[w]
    return total + part


_UNITS = (("hours?|hrs?|ghant[ae]", 3600, "hour"), ("minutes?|mins?", 60, "minute"),
          ("seconds?|secs?", 1, "second"))
_LENGTH = (rf"\b(?P<n>\d+(?:\.\d+)?|half(?: an?)?|(?:(?:{_NUMBER})[\s-]+)*(?:{_NUMBER})|an?)"
           rf"(?P<h1> and a half)?[\s-]*(?P<u>{'|'.join(u for u, _, _ in _UNITS)})\b"
           r"(?P<h2> and a half)?")


def parse_duration(text):
    """The length of time in a sentence: (seconds, "1 hour 30 minutes", the text
    without it). None when there is none. "in ..." wins over other lengths, as in
    "remind me to take a 5 minute break in 1 hour"."""
    groups = []                 # lengths that follow each other belong together
    for m in re.finditer(_LENGTH, text):
        if m["n"] == "a" and m["u"].startswith("sec"):
            continue            # "set a second timer": one more, not one second
        if groups and re.fullmatch(r"[\s,]*(?:and|aur)?[\s,]*", text[groups[-1][-1].end():m.start()]):
            groups[-1].append(m)
        else:
            groups.append([m])
    if not groups:
        return None
    found = next((g for lead in (r"\b(?:in|after)\s+$", r"\bfor\s+$") for g in groups
                  if re.search(lead, text[:g[0].start()])), groups[0])
    seconds = 0.0
    for m in found:
        n, unit = m["n"], next(s for u, s, _ in _UNITS if re.fullmatch(u, m["u"]))
        value = (float(n) if n[0].isdigit() else .5 if n.startswith("half")
                 else 1 if n in ("a", "an") else _count(n))
        seconds += (value + (.5 if m["h1"] or m["h2"] else 0)) * unit
    seconds = round(seconds)
    if seconds <= 0:
        return None
    left, spoken = seconds, []
    for _, size, name in _UNITS:
        n, left = divmod(left, size)
        if n:
            spoken.append(f"{n} {name}" + ("s" if n != 1 else ""))
    before = re.sub(r"\b(?:in|after|for|of)\s+$", "", text[:found[0].start()])
    rest = " ".join((before + " " + text[found[-1].end():]).split())
    return seconds, " ".join(spoken), rest


def norm(text):
    return re.sub(r"[^a-z0-9 ]", " ", text.lower())


def tokens(text):
    return [w for w in norm(text).split() if w]


# ---------------------------------------------------------------------------
# Shared state (read by the UI, written by the brain/ears)
# ---------------------------------------------------------------------------

class Work:
    """What he is doing on the screen right now, for the hologram, the phone
    page and the frame around the desktop. Written by screen.py."""

    def __init__(self):
        self.active = False
        self.where = "screen"       # or "phone"
        self.steps = []             # latest last
        self.picture = None         # jpeg bytes of the last look
        self.version = 0
        self.mark = None            # (x, y) of the last click, as shares 0..1

    def begin(self, where="screen"):
        self.where = where
        if not self.active:
            self.active, self.steps, self.mark = True, [], None

    def step(self, text, mark=None):
        self.steps = (self.steps + [text])[-6:]
        self.mark = mark

    def end(self):
        self.active = False

    def snapshot(self):
        return {"active": self.active, "steps": list(self.steps),
                "picture": self.version, "mark": self.mark, "where": self.where}


class State:
    def __init__(self):
        self.status = "loading"        # loading | listening | thinking
        self.problem = ""              # why he can't hear, shown in the window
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
        self.last_spoken = None         # (text, lang) of JARVIS's last line
        self.source = "voice"           # who is asking: "voice" or "remote"
        self.sources = []               # [(title, url)] behind the last answer
        self.work = Work()              # what he is doing on the screen
        self.on_desktop = False         # he stands behind the icons (ui/desktop.py)

    @property
    def awake(self):
        """Called by name, talking, or busy: not just waiting."""
        return bool(self.partial or self.speaking or self.status == "thinking" or self.work.active
                    or (self.conversation and time.time() < self.conv_until))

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
        self.neural = None      # NeuralVoice once loaded, else None
        self._engine = None     # Windows voice, created on first use
        self._cur_id = None
        self.cut = threading.Event()        # set = stop talking now
        self._capturing = threading.local()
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
        self._out(spoken, lang)

    def _out(self, spoken, lang):
        """To the speaker, or into the list of whoever is capturing."""
        captured = getattr(self._capturing, "lines", None)
        if captured is not None:
            captured.append(spoken)
        else:
            self.q.put((spoken, lang))

    @contextlib.contextmanager
    def capture(self):
        """Collect what JARVIS says on THIS thread instead of speaking it.
        The phone bridge uses it. Timers and other threads still speak."""
        lines = self._capturing.lines = []
        try:
            yield lines
        finally:
            self._capturing.lines = None

    def stop(self):
        """Cut him off: silence the current line and drop the waiting ones."""
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.cut.set()

    def set_rate(self, rate):
        self.rate = max(110, min(int(rate), 240))
        self._rate_dirty = True

    def repeat(self):
        s = getattr(self.state, "last_spoken", None)
        if s:
            self._out(*s)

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
        # natural British voice (neuralvoice.py) when it is installed
        try:
            from jarvis.voice.neural import NeuralVoice
            self.neural = NeuralVoice.load()
        except Exception as e:
            print("neural voice unavailable, using the Windows voice:", e)
        while True:
            text, lang = self.q.get()
            self.cut.clear()
            self.state.speaking = True
            try:
                if self.neural:
                    self.neural.speak(text, lang, self.rate, self.cut)
                else:
                    self._windows_say(text, lang)
            except Exception as e:
                print("speech error:", e)
                if self.neural:        # never go mute: Windows voice from here
                    self.neural = None
                    try:
                        self._windows_say(text, lang)
                    except Exception:
                        pass
            self.state.speaking = False

    def _windows_say(self, text, lang):
        """Built-in Windows voice. Only ever called from the _loop thread,
        because the pyttsx3 engine must stay on the thread that made it."""
        if self._engine is None:
            import pyttsx3
            self._engine = pyttsx3.init()
            self._engine.setProperty("rate", self.rate)
            self._rate_dirty = False
            self._en_id, self._hi_id = self._pick_voices(self._engine)
        engine = self._engine
        if self._rate_dirty:  # live speed change took effect
            engine.setProperty("rate", self.rate)
            self._rate_dirty = False
        # use the real Hindi voice for Hindi if we have one; else the
        # English voice reads the Hinglish words (still understandable)
        want = self._hi_id if (lang == "hi" and self._hi_id) else self._en_id
        if want and want != self._cur_id:
            engine.setProperty("voice", want)
            self._cur_id = want
        # one sentence at a time, so that stop() takes effect between them
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            if self.cut.is_set():
                break
            engine.say(sentence)
            engine.runAndWait()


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
    triggers = ()        # the phrases that ARE this command (see mind/router.py)
    takes_text = False   # the phrase opens the sentence, the rest is free text
    extra = 0            # other meaningful words allowed around the phrase
    help = ""            # one line shown in the help/UI
    priority = 0         # decides between skills that fit equally well

    def __init__(self, ctx):
        self.ctx = ctx   # Context: .say, .state, .config, etc.

    def fits(self, text, toks):
        """0 when this sentence is not this command, more for a longer match."""
        from jarvis.mind.router import fit
        return fit(toks, self.triggers, self.takes_text, self.extra)

    def run(self, text, toks):
        """Do the thing. Return a string to speak, or None if already spoke."""
        raise NotImplementedError
