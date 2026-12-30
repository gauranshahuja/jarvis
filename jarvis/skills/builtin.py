"""
The skills he has without any AI. To add one: subclass Skill, list the phrases
that ARE the command, write run(), and add it to build_skills() at the bottom.
Skills he learns by himself are in data/learned (mind/learn.py).
"""

import ctypes
import datetime
import os
import random
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

from jarvis.skills import apps as appindex
from jarvis.mind import router
from jarvis.paths import ROOT
from jarvis.core import Skill, VK, press, parse_duration, parse_number, save_config, NOTES_PATH, reply2

JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I told my computer I needed a break. It said: no problem, I'll go to sleep.",
    "Why did the computer go to the doctor? It had a virus.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
    "I would tell you a UDP joke, but you might not get it.",
]

PROJECTS = {
    "trackpad": ("hand-trackpad", "hand_trackpad.py"),
    "hand trackpad": ("hand-trackpad", "hand_trackpad.py"),
    "magic": ("hand-trackpad", "magic_hands.py"),
    "magic hands": ("hand-trackpad", "magic_hands.py"),
    "doctor strange": ("hand-trackpad", "magic_hands.py"),
    "eye mouse": ("hand-trackpad", "eye_mouse.py"),
}


def _launch_project(folder, script, extra_args=()):
    """Launch a sibling hand-tracking app. Returns True if launched.
    Tries the project's own venv python, then a bundled exe, then system py."""
    import shutil
    base = os.path.join(os.path.dirname(ROOT), folder)
    candidates = [
        os.path.join(base, ".venv", "Scripts", "python.exe"),
        os.path.join(ROOT, folder, ".venv", "Scripts", "python.exe"),
    ]
    py = next((c for c in candidates if os.path.exists(c)), None)
    script_path = os.path.join(base, script)
    try:
        if py and os.path.exists(script_path):
            subprocess.Popen([py, script_path, *extra_args], cwd=base)
            return True
        # fallback: a packaged sibling exe (e.g. magic_hands.exe) next to us
        exe = os.path.join(ROOT, os.path.splitext(script)[0] + ".exe")
        if os.path.exists(exe):
            subprocess.Popen([exe, *extra_args])
            return True
    except Exception:
        pass
    return False


class Powers(Skill):
    """Voice-launch the hand/eye/magic experiences — JARVIS is the hub."""
    name = "powers"
    triggers = ("magic mode", "magic", "doctor strange", "iron man",
                "hand tracking", "hand control", "virtual mouse", "trackpad",
                "eye control", "eye mouse", "control with my eyes",
                "control with my hand", "jadoo", "jaadu")
    help = ("magic mode / iron man / hand tracking / eye control "
            "— launch the gesture experiences")
    priority = 2  # beat the generic OpenApp on these words

    def run(self, text, toks):
        # Owner-gated: the listen loop already rejects any voice that doesn't
        # match the enrolled owner's voiceprint before a command ever reaches
        # here, so reaching Powers.run means the owner spoke it. Inside magic,
        # the gesture key-spell adds a second lock before spells go live.
        if "eye" in text:
            if _launch_project("hand-trackpad", "eye_mouse.py"):
                return reply2("Eye control online. Move your head, blink to click.",
                              "Eye control chalu hai. Sir hilaiye, click ke liye palak jhapkaiye.")
            return self._missing("eye control")
        if any(w in text for w in ("hand tracking", "hand control",
                                   "virtual mouse", "trackpad",
                                   "control with my hand")):
            if _launch_project("hand-trackpad", "hand_trackpad.py"):
                return reply2("Hand tracking online. Your hand is now the mouse.",
                              "Hand tracking chalu hai. Ab aapka haath hi mouse hai.")
            return self._missing("hand tracking")
        # default: the magic show, fullscreen + cinematic. Opens LOCKED — the
        # owner performs the secret key spell to begin (and it auto-records).
        theme = "iron" if "iron" in text else "strange"
        if _launch_project("hand-trackpad", "magic_hands.py",
                           ["--fullscreen", "--theme", theme]):
            name = "Iron Man" if theme == "iron" else "Doctor Strange"
            return reply2(f"{name} magic loading. Perform your key spell to unlock the powers, sir.",
                          f"{name} magic chalu ho raha hai, sir. Shaktiyan kholne ke liye apna key spell kijiye.")
        return self._missing("magic")

    @staticmethod
    def _missing(what):
        return reply2(f"The {what} module isn't installed next to me, sir. Install the hand-trackpad pack to enable it.",
                      f"{what} module install nahi hai, sir. Chalane ke liye hand-trackpad pack install kijiye.")


class OpenApp(Skill):
    name = "open app"
    triggers = ("open", "launch", "start", "run", "khol", "kholo")
    help = "open <app> — launches any installed program"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.index = appindex.load_index()

    def fits(self, text, toks):
        name = self._target(toks)
        if not name or len(name.split()) > 3:
            return 0.0
        known = name in PROJECTS or appindex.resolve(name, self.index)[1]
        return 1.0 + len(name.split()) if known else 0.0

    @staticmethod
    def _target(toks):
        """The program's name in "open X" or "X kholo", or None."""
        said = router.opening(toks)
        if said and said[0] in ("open", "launch", "start", "run"):
            said = said[1:]
        else:
            tail = [w for w in ("kholo", "khol", "kholdo", "chalao", "chalu") if w in said]
            if not tail:
                return None
            said = said[:said.index(tail[0])]
        return " ".join(w for w in said if w not in ("app", "please", "up", "ko", "zara")) or None

    def run(self, text, toks):
        target_text = self._target(toks) or text

        # your own projects win first
        for pname, (folder, script) in PROJECTS.items():
            if pname in text:
                if not _launch_project(folder, script):
                    return Powers._missing(pname)
                self.ctx.state.last_app = pname
                return reply2(f"Launching {pname}.", f"{pname} chalu kar raha hoon.")

        name, app = appindex.resolve(target_text, self.index)
        if not app:
            return reply2(f"I couldn't find an app called {target_text}.", f"{target_text} naam ka koi app nahi mila.")
        self.ctx.state.last_app = name
        try:
            if os.path.isfile(app):
                os.startfile(app)
            elif app.startswith("shell:"):
                subprocess.Popen(["explorer", app])
            else:
                subprocess.Popen(f'start "" {app}', shell=True)
        except Exception:
            return reply2(f"I had trouble opening {name}.", f"{name} kholne mein dikkat aayi.")
        return reply2(f"Opening {name}.", f"{name} khol raha hoon.")


class CloseApp(Skill):
    name = "window control"
    triggers = ("close window", "minimize", "maximize", "minimise",
                "show desktop", "switch window", "switch app",
                "minimize window", "minimise window", "maximize window", "close app")
    help = "minimize / maximize / close window, switch app, show desktop"

    def run(self, text, toks):
        if "minim" in text:
            press(VK["lwin"], VK["down"]); return reply2("Minimized.", "Minimize kar diya.")
        if "maxim" in text:
            press(VK["lwin"], VK["up"]); return reply2("Maximized.", "Maximize kar diya.")
        if "show desktop" in text:
            press(VK["lwin"], VK["d"]); return reply2("Showing desktop.", "Desktop dikha raha hoon.")
        if "switch" in text:
            press(VK["alt"], VK["tab"]); return None
        if "close" in text:
            # Alt+F4
            ctypes.windll.user32.keybd_event(VK["alt"], 0, 0, 0)
            ctypes.windll.user32.keybd_event(0x73, 0, 0, 0)
            ctypes.windll.user32.keybd_event(0x73, 0, 2, 0)
            ctypes.windll.user32.keybd_event(VK["alt"], 0, 2, 0)
            return reply2("Closed.", "Band kar diya.")
        return None


class WebSearch(Skill):
    name = "web search"
    triggers = ("search for", "search", "google", "youtube", "wikipedia",
                "search google for", "search youtube for")
    takes_text = True
    help = "search <x> / youtube <x> / wikipedia <x>"

    def fits(self, text, toks):
        on_site = re.search(r"\bon (youtube|google|wikipedia)$", text)
        return 3.0 if on_site else super().fits(text, toks)

    def run(self, text, toks):
        q = re.sub(r"\b(on|from) (youtube|google|wikipedia)$", "", text).strip()
        q = re.sub(r"^.*?\b(search (google|youtube|wikipedia) for|search for|search|"
                   r"google|youtube|wikipedia|play|find)\b", "", q, count=1).strip(" .")
        q = re.sub(r"^for ", "", q)
        if q in ("", "it", "that") and self.ctx.state.last_subject:
            q = self.ctx.state.last_subject
        if q:
            self.ctx.state.last_subject = q
        enc = urllib.parse.quote(q)
        if "youtube" in text:
            webbrowser.open(f"https://www.youtube.com/results?search_query={enc}"
                            if q else "https://youtube.com")
            return reply2(f"Searching YouTube for {q}.", f"YouTube par {q} dhoondh raha hoon.") if q \
                else reply2("Opening YouTube.", "YouTube khol raha hoon.")
        if "wikipedia" in text:
            webbrowser.open(f"https://en.wikipedia.org/wiki/Special:Search?search={enc}")
            return reply2(f"Looking up {q} on Wikipedia.", f"Wikipedia par {q} dekh raha hoon.")
        webbrowser.open(f"https://www.google.com/search?q={enc}")
        return reply2(f"Searching for {q}.", f"{q} dhoondh raha hoon.")


class VolumeMedia(Skill):
    name = "volume & media"
    triggers = ("volume up", "volume down", "louder", "quieter", "mute",
                "unmute", "play", "pause", "play music",
                "pause music", "stop music", "turn volume up", "turn volume down",
                "turn up volume", "turn down volume", "increase volume",
                "decrease volume", "next song", "next track",
                "previous song", "previous track", "next", "previous",
                "awaaz badhao", "awaaz kam", "agla gaana", "pichhla gaana",
                "gaana chalao", "gaana bajao", "gaana lagao", "gaana band", "rok do", "chup")
    help = "volume up/down, mute, play/pause, next/previous song"

    def fits(self, text, toks):
        return super().fits(text, [w for w in toks if not w.isdigit()])

    def run(self, text, toks):
        said, n = set(toks), re.search(r"\d+", text)
        times = min(50, int(n[0])) if n else 4
        for words, key, count, reply in (
                ({"next", "agla"}, "next", 1, reply2("Next track.", "Agla gaana.")),
                ({"previous", "last", "pichhla"}, "prev", 1, reply2("Previous track.", "Pichhla gaana.")),
                ({"mute", "unmute"}, "mute", 1, None),
                ({"up", "louder", "increase", "badhao"}, "vol_up", times, reply2("Volume up.", "Awaaz badha di.")),
                ({"down", "quieter", "decrease", "kam"}, "vol_down", times, reply2("Volume down.", "Awaaz kam kar di.")),
                ({"play", "pause", "resume", "gaana", "music", "song", "rok", "chup"},
                 "play", 1, None)):
            if said & words:
                for _ in range(count):
                    press(VK[key])
                return reply
        return None


class Screenshot(Skill):
    name = "screenshot"
    triggers = ("screenshot", "take a screenshot", "screen shot", "capture screen",
                "take a picture of the screen")
    help = "take a screenshot (saved to Pictures)"

    def run(self, text, toks):
        from PIL import ImageGrab
        path = os.path.join(os.path.expanduser("~"), "Pictures",
                            f"jarvis_{datetime.datetime.now():%Y%m%d_%H%M%S}.png")
        ImageGrab.grab().save(path)
        return reply2("Screenshot saved to your Pictures folder.", "Screenshot Pictures folder mein save ho gaya.")


class TypeText(Skill):
    name = "dictation"
    triggers = ("type", "dictate")
    takes_text = True
    help = "type <words> — types wherever your cursor is"

    def run(self, text, toks):
        for k in ("type", "write", "dictate"):
            if text.strip().startswith(k):
                phrase = text.split(k, 1)[1].strip()
                break
        else:
            phrase = ""
        if not phrase:
            return reply2("What should I type?", "Kya type karoon?")
        self.ctx.say2("Typing.", "Type kar raha hoon.")
        time.sleep(0.8)
        from pynput.keyboard import Controller
        Controller().type(phrase)
        return None


class Timer(Skill):
    name = "timer"
    help = "set a timer for 5 minutes / remind me in 10 minutes to <x>"
    triggers = ("cancel timer", "cancel timers", "cancel reminder",
                "cancel reminders", "clear reminders", "clear timers",
                "cancel alarm", "cancel alarms", "clear alarms")

    def fits(self, text, toks):
        """Only with a length of time: "wake me at seven" is not a countdown."""
        if parse_duration(text):
            first = router.opening(toks)[:2]
            if first in (["set", "timer"], ["remind", "me"], ["start", "timer"]) \
                    or first[:1] == ["timer"] or ("timer" in toks and len(toks) <= 7):
                return 3.0
        return super().fits(text, toks)

    def run(self, text, toks):
        rem = getattr(self.ctx, "reminders", None)
        # "remind me ... to cancel the order" is a reminder, not a cancellation
        if router.opening(toks)[:1] in (["cancel"], ["clear"]) or super().fits(text, toks):
            if rem and rem.pending_count():
                rem.clear()
                return reply2("All reminders cleared, sir.", "Saare reminders hata diye, sir.")
            return reply2("You have no reminders set, sir.", "Koi reminder set nahi hai, sir.")
        length = parse_duration(text)
        if not length:
            return reply2("How long should the timer be, sir?", "Timer kitni der ka lagaun, sir?")
        secs, human, rest = length
        label = rest.split(" to ", 1)[1].strip() if " to " in rest else ""
        if rem:  # persistent — survives restarts
            rem.add(secs, label, human + " timer")
        else:    # fallback: in-memory thread
            def fire():
                time.sleep(secs)
                self.ctx.say(f"Sir, your reminder: {label}." if label
                             else f"Sir, your {human} timer is up.")
            threading.Thread(target=fire, daemon=True).start()
        return reply2(f"Timer set for {human}." + (f" I'll remind you to {label}." if label else ""),
                      f"{human} ka timer laga diya." + (f" Main {label} yaad dila dunga." if label else ""))


class Calc(Skill):
    name = "calculator"
    help = "calculate, percentages, e.g. 'what is 15 percent of 2000'"

    def fits(self, text, toks):
        numbers = re.findall(r"\d+(?:\.\d+)?", text)
        sign = any(w in toks for w in ("plus", "minus", "times", "multiplied",
                                       "divided", "percent", "x"))
        if len(toks) > 10 or not (len(numbers) >= 2 and sign
                                  or numbers and "square root" in text):
            return 0.0
        other = [w for w in toks if w not in router.FILLER | router.ARTICLES
                 and w not in ("plus", "minus", "times", "multiplied", "divided", "by",
                               "percent", "x", "square", "root", "calculate", "equals")
                 and not w.isdigit()]
        return 3.0 if not other else 0.0

    def run(self, text, toks):
        t = text
        # percent of
        m = re.search(r"(\d+(?:\.\d+)?)\s*percent of\s*(\d+(?:\.\d+)?)", t)
        if m:
            a, b = float(m.group(1)), float(m.group(2))
            return reply2(f"{self._fmt(a/100*b)}.", f"Jawab hai {self._fmt(a/100*b)}.")
        if "square root" in t:
            n = parse_number(t.split("square root", 1)[1])
            if n is not None:
                return reply2(f"The square root is {self._fmt(n**0.5)}.", f"Square root {self._fmt(n**0.5)} hai.")
        # word ops -> symbols
        expr = (t.replace("plus", "+").replace("minus", "-")
                .replace("times", "*").replace("multiplied by", "*")
                .replace("divided by", "/").replace("x", "*"))
        nums = re.findall(r"-?\d+(?:\.\d+)?|[-+*/()]", expr)
        cleaned = "".join(nums)
        if not re.search(r"[-+*/]", cleaned):
            return None
        try:
            val = eval(cleaned, {"__builtins__": {}}, {})  # digits/ops only
            return reply2(f"That is {self._fmt(val)}.", f"Jawab hai {self._fmt(val)}.")
        except Exception:
            return reply2("I couldn't work that out.", "Yeh hisaab nahi ho paaya.")

    @staticmethod
    def _fmt(v):
        return str(int(v)) if float(v).is_integer() else f"{v:.2f}"


class Notes(Skill):
    name = "notes"
    triggers = ("take a note", "make a note", "note down", "note that",
                "remember that", "read my notes", "read notes", "what are my notes")
    READ = ("read my notes", "read notes", "what are my notes")
    takes_text = True
    help = "take a note <x> / read my notes"

    def run(self, text, toks):
        if router.fit(toks, self.READ, first=True):
            try:
                with open(NOTES_PATH, encoding="utf-8") as f:
                    lines = [l.strip() for l in f if l.strip()]
            except OSError:
                lines = []
            if not lines:
                return reply2("You have no notes.", "Koi note nahi hai.")
            return reply2("Your notes are: " + "; ".join(lines[-5:]), "Aapke notes hain: " + "; ".join(lines[-5:]))
        note = re.sub(r"^.*?\b(take a note|make a note|note down|note that|"
                      r"remember that)\b( that| of| to)?", "", text, count=1).strip(" :,.")
        if not note:
            return reply2("What should I note down?", "Kya note karoon?")
        with open(NOTES_PATH, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M}  {note}\n")
        return reply2("Noted.", "Note kar liya.")


class QuestionLog(Skill):
    name = "question history"
    triggers = ("what did i ask", "my questions", "questions i asked",
                "read my questions", "question history", "what have i asked")
    help = "what questions did I ask / read my questions"

    def run(self, text, toks):
        from jarvis.mind import answers
        try:
            with open(answers.QLOG_PATH, encoding="utf-8") as f:
                lines = [l for l in f if l.startswith("[")]
        except OSError:
            lines = []
        if not lines:
            return reply2("You haven't asked me any questions yet, sir.", "Aapne abhi tak koi sawaal nahi poocha, sir.")
        recent = lines[-3:]
        qs = []
        for l in recent:
            # "[date] (source) Q: the question"
            if "Q:" in l:
                qs.append(l.split("Q:", 1)[1].strip())
        return reply2("Recently you asked: " + "; ".join(qs), "Haal mein aapne poocha: " + "; ".join(qs))


HI_DAYS = {"Monday": "Somvaar", "Tuesday": "Mangalvaar",
           "Wednesday": "Budhvaar", "Thursday": "Guruvaar",
           "Friday": "Shukravaar", "Saturday": "Shanivaar",
           "Sunday": "Ravivaar"}
HI_MONTHS = {"January": "January", "February": "February", "March": "March",
             "April": "April", "May": "May", "June": "June", "July": "July",
             "August": "August", "September": "September", "October": "October",
             "November": "November", "December": "December"}


class TimeDate(Skill):
    name = "time & date"
    triggers = ("what time", "time", "date", "day", "current time", "what is the time",
                "what is the date", "what day is it", "the time", "what's the time", "what day",
                "what's the date", "the date", "today's date",
                "samay", "time kya", "kitne baje", "aaj kaun sa din",
                "aaj ki date", "tareekh")
    help = "what time is it / what's the date"

    def run(self, text, toks):
        now = datetime.datetime.now()
        if any(w in toks for w in ("date", "day", "din", "tareekh")):   # not "today"
            en = "Today is " + now.strftime("%A, %d %B %Y")
            hi = (f"Aaj {HI_DAYS.get(now.strftime('%A'))} hai, "
                  f"{now.day} {now.strftime('%B')} {now.year}, sir.")
            return reply2(en, hi)
        t = now.strftime("%I:%M %p").lstrip("0")
        return reply2(f"It is {t}, sir.", f"Abhi {t} ho rahe hain, sir.")


class Weather(Skill):
    name = "weather"
    triggers = ("weather", "temperature", "how hot", "how cold", "forecast",
                "weather outside", "weather report", "mausam")
    help = "weather (needs internet)"

    def run(self, text, toks):
        try:
            with urllib.request.urlopen("https://wttr.in/?format=%l:+%C,+%t",
                                        timeout=6) as r:
                found = r.read().decode().strip()
                return reply2("Weather: " + found, "Mausam: " + found)
        except Exception:
            return reply2("I couldn't reach the weather service. Check your internet.",
                          "Mausam ki jaankari nahi mil paayi. Internet check kijiye.")


JOKES_HI = [
    "Programmer dark mode kyun pasand karte hain? Kyunki light bugs ko "
    "aakarshit karti hai.",
    "Maine apne computer se kaha mujhe break chahiye. Woh bola, koi baat "
    "nahi, main so jaata hoon.",
    "Ek UDP joke sunata, par pata nahi aap tak pahunchega ya nahi.",
    "Computer doctor ke paas kyun gaya? Use virus ho gaya tha.",
]


class Fun(Skill):
    name = "chat"
    triggers = ("joke", "who are you", "your name", "how are you", "thank you",
                "thanks", "hello", "hi jarvis", "hey jarvis", "good morning",
                "good night", "i love you", "what can you do", "are you there",
                "whats up", "how is it going",
                # Hindi
                "kaise ho", "tum kaun ho", "naam kya", "shukriya", "dhanyavaad",
                "namaste", "kya kar sakte ho", "ho kya", "subah bakhair",
                "shubh ratri", "chutkula", "joke sunao", "kya haal")
    help = "chat — say hi, ask how it's doing, tell me a joke, who are you"

    def run(self, text, toks):
        if "joke" in text or "chutkula" in text:
            i = random.randrange(len(JOKES))
            return reply2(JOKES[i], JOKES_HI[i % len(JOKES_HI)])
        if any(w in text for w in ("who are you", "your name", "tum kaun",
                                   "naam kya")):
            return reply2(
                "The name's JARVIS, sir. Built by Gauransh to make your life "
                "a little easier.",
                "Mera naam JARVIS hai, sir. Gauransh ne banaya hai, aapki "
                "zindagi aasaan karne ke liye.")
        if any(w in text for w in ("how are you", "how is it going", "whats up",
                                   "kaise ho", "kya haal", "ho kya")):
            return reply2(
                random.choice(("I'm doing great, thanks for asking! Ready "
                               "whenever you are.", "All good on my end, sir. "
                               "What can I do for you?")),
                random.choice(("Main bilkul mast hoon, poochne ke liye "
                               "shukriya! Bataiye kya karna hai.",
                               "Sab badhiya, sir. Aapke liye kya karoon?")))
        if "are you there" in text:
            return reply2("Always here, sir.", "Hamesha yahaan hoon, sir.")
        if "good morning" in text or "subah bakhair" in text:
            return reply2("Good morning, sir! Hope you slept well.",
                          "Subah bakhair, sir! Umeed hai achhi neend aayi.")
        if "good night" in text or "shubh ratri" in text:
            return reply2("Good night, sir. Rest well.",
                          "Shubh ratri, sir. Aaram se soyiye.")
        if any(w in text for w in ("thank", "shukriya", "dhanyavaad")):
            return reply2(random.choice(("Anytime, sir.", "My pleasure.",
                                         "That's what I'm here for.")),
                          random.choice(("Kabhi bhi, sir.", "Mera saubhagya.",
                                         "Isi liye to hoon.")))
        if "what can you do" in text or "kya kar sakte" in text:
            return reply2(
                "Quite a lot, sir. I open apps, answer questions, control volume "
                "and music, set timers, do maths, take notes and screenshots, "
                "report system status, and run the holographic interface and "
                "magic mode. Just talk to me naturally.",
                "Bahut kuch, sir. Main apps kholta hoon, sawaalon ke jawab deta "
                "hoon, volume aur music control karta hoon, timer lagata hoon, "
                "hisaab karta hoon, notes aur screenshot leta hoon, system status "
                "batata hoon, aur holographic interface aur magic mode chalata "
                "hoon. Bas mujhse normally baat kijiye.")
        if "love you" in text:
            return reply2("Aw, that's kind of you, sir. The feeling's mutual.",
                          "Aap bahut achhe hain, sir. Mujhe bhi aap pasand hain.")
        if any(w in text for w in ("hello", "hi ", "hey", "namaste")):
            return reply2(random.choice(("Hello, sir!", "Hey there!",
                                         "At your service.")),
                          random.choice(("Namaste, sir!", "Arre namaste!",
                                         "Haazir hoon, sir.")))
        return reply2("I'm here, sir. What do you need?",
                      "Main yahaan hoon, sir. Kya chahiye?")


class HologramScreen(Skill):
    """Open the 3D workspace (holo.py) that is moved by hand."""
    name = "hologram"
    priority = 4        # beats "open <app>" and the older HUD
    triggers = ("hologram", "open hologram", "show hologram", "holograms", "hologram screen", "holographic",
                "workshop", "3d screen", "show my models", "show yourself",
                "interface", "hud", "dashboard", "open interface")
    help = "open the hologram — 3D screen you move with your hands"

    def run(self, text, toks):
        from jarvis.ui.hologram import of
        try:
            of(self.ctx.brain).open()
        except OSError as e:
            print("hologram:", e)
            return reply2("I can't open the hologram screen, sir. Its port is in use.",
                          "Hologram nahi khul paaya, sir. Uska port pehle se use mein hai.")
        return reply2("The hologram is in your browser, sir.", "Hologram aapke browser mein hai, sir.")


class OnDesktop(Skill):
    """Live behind the desktop icons, with the PC's details beside him (ui/desktop.py)."""
    name = "desktop_mode"
    priority = 5
    COME = ("live on the desktop", "stay on the desktop", "come to the desktop", "desktop mode", "desktop mode on",
            "show system details", "system details", "desktop par aao", "desktop par raho", "desktop pe aao")
    GO = ("leave the desktop", "desktop mode off", "go away from the desktop", "desktop se hato", "desktop se jao")
    triggers = COME + GO
    help = "live on the desktop, with system details; 'leave the desktop' ends it"

    def run(self, text, toks):
        from jarvis.core import load_config, save_config
        from jarvis.ui.hologram import of
        on = not {"leave", "off", "away", "hato", "jao"} & set(toks)
        try:
            of(self.ctx.brain).on_desktop(on)
        except OSError as e:
            print("desktop:", e)
            return reply2("I can't get onto the desktop, sir. My port is in use.",
                          "Desktop par nahi aa paaya, sir. Mera port use mein hai.")
        save_config({**load_config(), "desktop_mode": on})
        return reply2("I'll be on your desktop, sir. Just say my name.", "Desktop par aa raha hoon, sir. Bas naam lijiye.") \
            if on else reply2("The desktop is yours again, sir.", "Desktop khaali kar diya, sir.")


class Improve(Skill):
    """Go through what went wrong lately and learn from it (mind/learn.py)."""
    name = "improve"
    triggers = ("improve yourself", "learn from your mistakes", "get better",
                "khud ko sudharo", "khud ko improve", "apne aap ko sudharo")
    help = "improve yourself: learn from recent misunderstandings"

    def run(self, text, toks):
        agent = self.ctx.brain.agent
        if not agent.enabled:
            return ("I need Claude for that, sir. Until then, say \"I meant\" and "
                    "the right words, and I'll remember.")
        agent.run("Improve yourself: call review_learning, fix what went wrong "
                  "most often with routines or skills you are sure about, and "
                  "tell me briefly what you learned. If nothing needs fixing, "
                  "say so.")
        return None


class Spending(Skill):
    """What Claude has cost this month (budget.py). Works offline."""
    name = "budget"
    priority = 3
    triggers = ("how much have i spent", "claude budget", "api budget",
                "monthly budget", "budget status", "how much budget",
                "kitna kharcha", "budget kitna")
    help = "how much have I spent — this month's Claude cost and limit"

    def run(self, text, toks):
        from jarvis.mind.budget import BUDGET
        s = BUDGET.status()
        if s["spent"] is None:
            return reply2("I can't read the spending record, sir, so I'm not calling Claude.",
                          "Kharche ka record nahi padh pa raha, isliye Claude ko call nahi karunga.")
        return reply2(
            f"{s['spent']:.2f} of {s['limit']:.0f} dollars used this month, sir.",
            f"Is mahine {s['limit']:.0f} mein se {s['spent']:.2f} dollar kharch hue, sir.")


class Secret(Skill):
    """Speak the secret word to unlock the hidden Settings panel (API key etc.).
    The phrase is set in config.json as 'secret_word' (default below)."""
    name = "secret"
    priority = 5  # must win over everything
    DEFAULT_WORD = "override protocol"

    def __init__(self, ctx):
        super().__init__(ctx)
        from jarvis.core import load_config
        self.word = load_config().get("secret_word", self.DEFAULT_WORD).lower()

    def fits(self, text, toks):
        return 9.0 if self.word in text else 0.0

    def run(self, text, toks):
        self.ctx.state.settings_unlocked = True
        self.ctx.state.open_settings = True
        return reply2("Access granted. Settings unlocked, sir.", "Anumati mil gayi. Settings khul gayi hain, sir.")


class FaceID(Skill):
    name = "face id"
    triggers = ("who am i", "scan my face", "recognise me", "recognize me",
                "do you know me", "identify me", "look at me", "mujhe pehchano",
                "pehchano mujhe")

    def run(self, text, toks):
        face = getattr(self.ctx, "face", None)
        if not (face and face.enabled):
            return reply2("I haven't learned your face yet, sir. Run face enrollment to teach me.",
                          "Maine abhi aapka chehra nahi seekha, sir. Face enrollment chalaiye.")
        self.ctx.say2("Scanning, sir.", "Dekh raha hoon, sir.")
        name = face.scan(seconds=3)
        if name:
            return reply2(f"Of course — you're {name}. Welcome, sir.", f"Bilkul, aap {name} hain. Swagat hai, sir.")
        return reply2("I'm afraid I don't recognise you, sir.", "Maaf kijiye, main aapko pehchan nahi paaya, sir.")


class Games(Skill):
    """Quick fun utilities — coin flip, dice, random pick — bilingual."""
    name = "games"
    triggers = ("flip a coin", "toss a coin", "heads or tails", "roll a dice",
                "roll the dice", "roll a die", "pick a number", "random number",
                "sikka uchalo", "coin uchalo", "dice phenko", "pasa phenko",
                "number batao")

    def run(self, text, toks):
        if "coin" in text or "heads" in text or "tails" in text \
                or "sikka" in text:
            r = random.choice(("Heads", "Tails"))
            rh = "Heads" if r == "Heads" else "Tails"
            return reply2(f"It's {r}, sir.", f"{rh} aaya, sir.")
        if "dice" in text or "die" in text or "pasa" in text:
            n = random.randint(1, 6)
            return reply2(f"You rolled a {n}, sir.", f"{n} aaya, sir.")
        # random number, honour a spoken range like "between 1 and 100"
        import re
        nums = [int(x) for x in re.findall(r"\d+", text)]
        lo, hi = (nums[0], nums[1]) if len(nums) >= 2 else (1, 100)
        if lo > hi:
            lo, hi = hi, lo
        n = random.randint(lo, hi)
        return reply2(f"I picked {n}, sir.", f"Maine {n} chuna, sir.")


class SystemInfo(Skill):
    name = "system report"
    triggers = ("system status", "system report", "how's the system",
                "system info", "battery", "battery level", "battery percentage",
                "battery percent", "how much battery", "cpu usage",
                "memory usage", "status report", "diagnostics",
                "battery kitni", "system kaisa", "kitni battery")

    def run(self, text, toks):
        try:
            import psutil
        except Exception:
            return reply2("I can't read the system stats right now, sir.",
                          "Abhi system stats nahi padh pa raha, sir.")
        cpu = int(psutil.cpu_percent(interval=0.3))
        ram = int(psutil.virtual_memory().percent)
        en = [f"CPU at {cpu} percent", f"memory at {ram} percent"]
        hi = [f"CPU {cpu} percent par", f"memory {ram} percent par"]
        b = psutil.sensors_battery()
        if b is not None:
            en.append(f"battery {int(b.percent)} percent, "
                      f"{'charging' if b.power_plugged else 'on battery'}")
            hi.append(f"battery {int(b.percent)} percent, "
                      f"{'charge ho rahi' if b.power_plugged else 'battery par'}")
        return reply2("System report, sir: " + ", ".join(en) + ".",
                      "System report, sir: " + ", ".join(hi) + ".")


class Repeat(Skill):
    name = "repeat"
    triggers = ("repeat that", "say that again", "what did you say",
                "come again", "pardon", "phir se bolo", "dobara bolo")

    def run(self, text, toks):
        self.ctx.voice.repeat()
        return None


class VoiceSpeed(Skill):
    name = "voice speed"
    triggers = ("speak faster", "talk faster", "speak slower", "talk slower",
                "slow down", "speed up", "normal speed", "tez bolo",
                "dheere bolo")

    def run(self, text, toks):
        from jarvis.core import load_config, save_config
        v = self.ctx.voice
        cur = v.rate
        if any(w in text for w in ("faster", "speed up", "tez")):
            cur += 22
            msg = reply2("Speaking faster, sir.", "Ab tez bolunga, sir.")
        elif any(w in text for w in ("slower", "slow down", "dheere")):
            cur -= 22
            msg = reply2("Slowing down, sir.", "Ab dheere bolunga, sir.")
        else:
            cur = 172
            msg = reply2("Back to normal speed, sir.", "Normal speed par aa gaya, sir.")
        v.set_rate(cur)
        cfg = load_config(); cfg["voice_rate"] = v.rate; save_config(cfg)
        return msg


class Proactivity(Skill):
    """Turn JARVIS's self-initiated talking on/off by voice."""
    name = "proactivity"
    triggers = ("be quiet", "stop talking", "silence", "quiet mode",
                "talk to me", "speak up", "be chatty", "stay quiet",
                "don't talk", "chup raho", "baat karo")

    def run(self, text, toks):
        from jarvis.core import load_config, save_config
        cfg = load_config()
        if any(w in text for w in ("talk to me", "speak up", "be chatty",
                                   "baat karo")):
            cfg["proactive"] = True
            save_config(cfg)
            if self.ctx.proactive:
                self.ctx.proactive.enabled = True
            return reply2("Of course, sir. I'll keep you company.", "Zaroor sir, main saath dunga.")
        cfg["proactive"] = False
        save_config(cfg)
        if self.ctx.proactive:
            self.ctx.proactive.enabled = False
        return reply2("Understood, sir. I'll only speak when spoken to.", "Samajh gaya, sir. Poochne par hi bolunga.")


class Language(Skill):
    name = "language"
    triggers = ("speak hindi", "talk in hindi", "hindi mein baat",
                "hindi bolo", "speak english", "talk in english",
                "english mein baat", "english bolo", "switch to hindi",
                "switch to english")
    help = "speak hindi / speak english — switch JARVIS's language"

    def run(self, text, toks):
        if "hindi" in text:
            self.ctx.state.lang = "hi"
            cfg = save_config_lang("hi")
            # speak the confirmation in Hindi
            self.ctx.say("Theek hai sir, ab main Hindi mein baat karunga.",
                         lang="hi")
            return None
        if "english" in text:
            self.ctx.state.lang = "en"
            save_config_lang("en")
            self.ctx.say("Sure, sir. I'll speak in English now.", lang="en")
            return None
        return None


def save_config_lang(lang):
    from jarvis.core import load_config, save_config
    cfg = load_config()
    cfg["lang"] = lang
    save_config(cfg)
    return cfg


class System(Skill):
    name = "system"
    triggers = ("lock the computer", "lock computer", "lock screen", "lock",
                "shutdown", "shut down", "restart", "reboot", "sign out",
                "shut down computer", "shut down laptop", "shutdown computer",
                "shutdown laptop", "restart computer", "restart laptop",
                "lock laptop", "lock pc",
                "log off")
    help = "lock / shutdown / restart / sign out (asks to confirm)"

    def run(self, text, toks):
        if "lock" in text:
            self.ctx.say2("Locking.", "Lock kar raha hoon.")
            time.sleep(1.2)
            ctypes.windll.user32.LockWorkStation()
            return None
        if "shutdown" in text or "shut down" in text:
            self.ctx.confirm("shutdown")
            return reply2("Are you sure you want to shut down? Say yes to confirm.", "Pakka shutdown karoon? Haan boliye.")
        if "restart" in text or "reboot" in text:
            self.ctx.confirm("restart")
            return reply2("Are you sure you want to restart? Say yes to confirm.", "Pakka restart karoon? Haan boliye.")
        if "sign out" in text or "log off" in text:
            self.ctx.confirm("sign out")
            return reply2("Are you sure you want to sign out? Say yes to confirm.", "Pakka sign out karoon? Haan boliye.")
        return None


def build_skills(ctx):
    from jarvis.skills.extras import EXTRAS
    return [s(ctx) for s in (
        Secret, Improve, Spending, HologramScreen, OnDesktop, Powers, OpenApp, CloseApp, WebSearch, VolumeMedia,
        Screenshot, TypeText, Timer, Calc, Notes, QuestionLog, TimeDate,
        Weather, Games, SystemInfo, FaceID, Repeat, VoiceSpeed, Proactivity,
        Language, Fun, System, *EXTRAS,
    )]
