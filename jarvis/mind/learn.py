"""
How he gets better by himself. Three kinds of learning, all in data/learned:

  hearing.json    "I said ..."  what he misheard -> what you meant
  routines.json   "when I say movie time, open VLC and turn the volume up"
  skills/*.py     small skills Claude writes for things you keep asking

His own program, the budget and the rules are never touched. A new skill is
tried in a separate process first: it has to load, answer to its examples, and
leave every sentence in examples.py alone. One that fails twice in use is
switched off by itself. approved.json holds the fingerprint of each skill you
said yes to: a file that is new or was changed since is not run.

journal.jsonl notes each request and who dealt with it. It stays on this PC
until you ask him to improve; then Claude sees the ones that went wrong.
"""

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

from jarvis.core import Skill
from jarvis.mind import router
from jarvis.paths import ROOT, data

TEACH = re.compile(r"^(?:when|whenever|if|jab)(?: ever)? (?:i say|i tell you|main bolun|"
                   r"main kahun|main bolu) (.+?)(?: ,| then| toh?| you should) (.+)$")
MEANT = re.compile(r"^(?:no ,? ?|nahi ,? ?)?(?:i said|i meant|i mean|maine kaha|"
                   r"mera matlab(?: tha)?) ,? ?(.+)$")
RECENT = 45             # seconds in which "I said ..." refers to the last phrase
JOURNAL_BYTES = 2_000_000
NUDGE_AFTER = 6         # misunderstandings before he offers to learn from them

SKELETON = '''\
from jarvis.core import Skill

class CoinSkill(Skill):
    name = "coin flip"
    triggers = ("flip a coin", "toss a coin")   # the phrases that ARE the command
    takes_text = False      # True: the phrase comes first, the rest is free text
    help = "flip a coin"

    def run(self, text, toks):
        import random
        return random.choice(("Heads, sir.", "Tails, sir."))    # what he says
'''

TOOLS = [
    {"name": "learn_routine",
     "description": ("Teach yourself a phrase that stands for one or more "
                     "commands, e.g. phrase 'movie time', steps ['open vlc', "
                     "'volume up']. Each step is handled as if the user said "
                     "it. Works offline and costs nothing to run."),
     "input_schema": {"type": "object", "properties": {
         "phrase": {"type": "string"},
         "steps": {"type": "array", "items": {"type": "string"}, "minItems": 1}},
         "required": ["phrase", "steps"]}},
    {"name": "learn_skill",
     "description": ("Write yourself a new offline skill in Python, for "
                     "something that needs code and will be wanted again. Use "
                     "only the standard library. It is checked before it is "
                     "kept, and the result says what was wrong. Never delete "
                     "anything in a skill. Follow this shape:\n" + SKELETON),
     "input_schema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "Short, lowercase."},
         "code": {"type": "string"},
         "examples": {"type": "array", "items": {"type": "string"}, "minItems": 2,
                      "description": "Sentences that must reach this skill."}},
         "required": ["name", "code", "examples"]}},
    {"name": "review_learning",
     "description": ("See what went wrong lately (requests nobody understood, "
                     "corrections, failed skills) and what you have learned."),
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "unlearn",
     "description": "Drop a routine, correction or skill you learned, by name.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}},
                      "required": ["name"]}},
]


class Learned:
    def __init__(self, folder=None):
        self.folder = folder or data("learned")
        self.skill_folder = os.path.join(self.folder, "skills")
        os.makedirs(self.skill_folder, exist_ok=True)
        self.hearing = self._read("hearing.json")
        self.routines = self._read("routines.json")
        self.meta = self._read("state.json")
        self.approved = self._read("approved.json")     # skill -> sha256
        self.last = ("", 0.0, "")       # what was heard, when, who dealt with it
        self._failures = {}

    def _path(self, name):
        return os.path.join(self.folder, name)

    def _read(self, name):
        try:
            with open(self._path(name), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            print(f"learned/{name} unreadable:", e)
            return {}

    def _write(self, name, value):
        tmp = self._path(name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(value, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self._path(name))

    # ----- used on every sentence -------------------------------------------

    def correct(self, text):
        return self.hearing.get(text, text)

    def routine(self, text):
        return self.routines.get(" ".join(router.words(text.split())))

    def teach(self, text):
        """A lesson given in plain words: (what to say, what to do now)."""
        m = TEACH.match(text)
        if m:
            steps = self._steps(m[2])
            return self.add_routine(m[1], steps)[0], None
        m = MEANT.match(text)
        if m and time.time() - self.last[1] < RECENT:
            heard, meant = self.last[0], m[1].strip(" ,")
            # a correction of what he HEARD; a change of mind is not one
            if self.last[2] in ("offline", "claude", "nobody") and heard != meant \
                    and len(heard.split()) <= 8:
                self.hearing[heard] = meant
                self._write("hearing.json", self.hearing)
            return None, meant
        return None, None

    @staticmethod
    def _steps(text):
        parts = [p.strip() for p in re.split(r" , | and then | then | and | aur ", text)]
        return [p for p in parts if p]

    def journal(self, text, by, seconds):
        self.last = (text, time.time(), by)
        self._note({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "said": text[:300],
                    "by": by, "s": round(seconds, 1)})

    def _note(self, entry):
        path = self._path("journal.jsonl")
        try:
            if os.path.exists(path) and os.path.getsize(path) > JOURNAL_BYTES:
                os.replace(path, path + ".old")
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as e:
            print("journal:", e)

    def entries(self):
        try:
            with open(self._path("journal.jsonl"), encoding="utf-8") as f:
                return [json.loads(x) for x in f if x.strip()]
        except (OSError, ValueError):
            return []

    def trouble(self):
        """What went wrong since the last review."""
        since, out, all_ = self.meta.get("reviewed", ""), [], self.entries()
        for i, e in enumerate(all_):
            if e["t"] <= since:
                continue
            after = all_[i + 1] if i + 1 < len(all_) else {}
            if e["by"] in ("nobody", "failed"):
                out.append(e)
            elif MEANT.match(after.get("said", "")):
                out.append(dict(e, corrected_to=after["said"]))
        return out

    def nudge(self):
        """Offer to learn, at most once a day."""
        today = time.strftime("%Y-%m-%d")
        if self.meta.get("nudged") == today or len(self.trouble()) < NUDGE_AFTER:
            return None
        self.meta["nudged"] = today
        self._write("state.json", self.meta)
        return ("I've misunderstood you a few times today, sir. Say \"improve "
                "yourself\" and I'll learn from it.")

    # ----- learning ---------------------------------------------------------

    def add_routine(self, phrase, steps):
        phrase = " ".join(router.words(router.clean(phrase).split()))
        steps = [router.clean(s) for s in steps if str(s).strip()]
        if not phrase or not steps or len(steps) > 12:
            return "A routine needs a phrase and 1 to 12 steps.", True
        if phrase in (" ".join(router.words(s.split())) for s in steps):
            return "A routine can't contain itself.", True
        self.routines[phrase] = steps
        self._write("routines.json", self.routines)
        return f"Learned, sir. \"{phrase}\" now means: {', then '.join(steps)}.", False

    def add_skill(self, name, code, examples):
        """Check a skill in its own process, then keep it. (message, is_error)"""
        slug = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")[:40]
        if not slug or getattr(sys, "frozen", False):
            return "Skills need a name, and can only be learned when run from source.", True
        trial = os.path.join(self.skill_folder, slug + ".trial")
        with open(trial, "w", encoding="utf-8", newline="") as f:
            f.write(code)
        try:
            p = subprocess.run(
                [sys.executable, "-B", "-m", "jarvis.mind.learn", trial,
                 json.dumps(list(examples))], cwd=ROOT, capture_output=True,
                text=True, timeout=40, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if p.returncode:
                return "Not kept. " + (p.stdout + p.stderr).strip()[-900:], True
            final = os.path.join(self.skill_folder, slug + ".py")
            if os.path.exists(final):
                os.replace(final, final[:-3] + ".previous")
            os.replace(trial, final)
            self.approved[slug] = fingerprint(code)     # of what you were shown
            self._write("approved.json", self.approved)
        except subprocess.TimeoutExpired:
            return "Not kept. The check took longer than 40 seconds.", True
        finally:
            if os.path.exists(trial):
                os.remove(trial)
        self._failures.pop(slug, None)
        self._note({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "said": slug, "by": "learned"})
        return f"Checked and kept. It works from now on: {', '.join(examples[:3])}.", False

    def remove(self, name):
        key = " ".join(router.words(router.clean(str(name)).split()))
        slug = re.sub(r"[^a-z0-9]+", "_", key).strip("_")
        path = os.path.join(self.skill_folder, slug + ".py")
        if key in self.routines:
            del self.routines[key]
            self._write("routines.json", self.routines)
        elif key in self.hearing:
            del self.hearing[key]
            self._write("hearing.json", self.hearing)
        elif slug and os.path.exists(path):
            os.replace(path, path[:-3] + ".previous")
        else:
            return "Nothing learned under that name.", True
        return "Dropped.", False

    def skills(self, ctx):
        out = []
        for f in sorted(os.listdir(self.skill_folder)):
            if f.endswith(".py"):
                try:
                    out += load(os.path.join(self.skill_folder, f), ctx,
                                self.approved.get(f[:-3], ""))
                except Exception as e:
                    print(f"learned skill {f} does not load:", e)
        return out

    def failed(self, skill, error):
        """A skill crashed in use. A learned one is switched off the second time."""
        self._note({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "said": skill.name,
                    "by": "failed", "error": f"{type(error).__name__}: {error}"[:200]})
        path = getattr(skill, "learned_from", None)
        if path:
            n = self._failures[path] = self._failures.get(path, 0) + 1
            if n >= 2 and os.path.exists(path):
                os.replace(path, path[:-3] + ".broken")

    def review(self):
        trouble = self.trouble()[-40:]
        files = sorted(os.listdir(self.skill_folder))
        self.meta["reviewed"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self._write("state.json", self.meta)
        return json.dumps({
            "went_wrong": trouble or "nothing since the last review",
            "routines": self.routines, "hearing_corrections": self.hearing,
            "skills": [f for f in files if f.endswith(".py")],
            "switched_off": [f for f in files if f.endswith(".broken")],
        }, ensure_ascii=False, indent=1)


def fingerprint(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def load(path, ctx, approved=None):
    """The skills in one file, ready to use. `approved` is the fingerprint its
    code must have; None only while a new one is being checked."""
    with open(path, encoding="utf-8", newline="") as f:
        code = f.read()
    if approved is not None and fingerprint(code) != approved:
        raise PermissionError("you have not approved this code")
    spec = importlib.util.spec_from_loader(
        "learned_" + re.sub(r"\W", "_", os.path.basename(path)), loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(compile(code, path, "exec"), module.__dict__)
    found = [c for c in vars(module).values() if isinstance(c, type)
             and issubclass(c, Skill) and c is not Skill]
    skills = [c(ctx) for c in found]
    for s in skills:
        s.learned_from = path
    return skills


def check(path, examples):
    """Problems with a new skill, as text; empty when it is fine."""
    from types import SimpleNamespace

    from jarvis.core import State, tokens
    from jarvis.mind.examples import COMMANDS, CONVERSATION
    ctx = SimpleNamespace(say=lambda *a, **k: None, state=State(), config={},
                          brain=None, pending=None, reminders=None)
    try:
        new = load(path, ctx)
    except Exception as e:
        return f"It does not load: {type(e).__name__}: {e}"
    if not new:
        return "It defines no class based on Skill."
    if len(examples) < 2:
        return "Give at least two example sentences."
    for s in new:
        if not s.triggers or not isinstance(s.triggers, (tuple, list)):
            return "triggers must be a tuple of phrases."
        if s.priority > 2:
            return "priority must be 2 or less."
    for text in examples:
        t = router.clean(text)
        if not any(s.fits(t, tokens(t)) for s in new):
            return f"The example {text!r} does not reach it. Add that phrase to triggers."
    for text in list(CONVERSATION) + list(COMMANDS):
        t = router.clean(text)
        if any(s.fits(t, tokens(t)) for s in new):
            return f"It would take over {text!r}. Make the triggers more precise."
    return ""


if __name__ == "__main__":
    problem = check(sys.argv[1], json.loads(sys.argv[2]))
    print(problem)
    sys.exit(1 if problem else 0)
