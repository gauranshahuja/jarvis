"""
The decision, for every sentence, in this order:

  1. an open question ("shall I delete it?")      -> this is the answer
  2. commands he knows (skills, taught routines)  -> done at once, offline, free
  3. Claude with tools, when switched on          -> mind/agent.py
  4. the offline model, or a web look-up          -> mind/chat.py

3 falls through to 4 when Claude can't be reached or the budget is used up, so
he always has something to say.
"""

import os
import random
import subprocess
import threading
import time

from jarvis.core import STOP_WORDS, load_config, reply2, tokens
from jarvis.ears.hindi import _key
from jarvis.mind import hinglish, router
from jarvis.mind.agent import NO, YES, Agent, agreed
from jarvis.mind.chat import Chat
from jarvis.mind.learn import Learned
from jarvis.skills.builtin import build_skills

CONFIRM_SECONDS = 30        # "shut down?" without an answer means no
POWER = {"shutdown": ["/s", "/t", "5"], "restart": ["/r", "/t", "5"], "sign out": ["/l"]}
GOODBYE = ("goodbye", "good bye", "bye jarvis", "bye", "power down", "exit", "quit",
           "shut yourself down", "band ho jao", "alvida")


class Context:
    """Passed to every skill: gives them a voice, shared state, and helpers."""
    def __init__(self, voice, state):
        self._voice = voice
        self.state = state
        self.config = load_config()
        self._pending = None
        self.proactive = None  # set by main() once the scheduler exists
        self.face = None       # set by main() once face recognition loads
        self.reminders = None  # set by main() once the reminder store exists
        self.holo = None       # the 3D screen, once it has been opened
        self.brain = None

    def say(self, text, lang=None):
        self._voice.say(text, lang=lang)

    def say2(self, en, hi):
        """Speak the English or native-Hindi version per the current language."""
        self._voice.say(reply2(en, hi))

    @property
    def voice(self):
        return self._voice

    def confirm(self, action):
        self._pending = (action, time.time() + CONFIRM_SECONDS)

    @property
    def pending(self):
        """What waits for a yes, or None. It does not wait for ever."""
        if self._pending and time.time() > self._pending[1]:
            self._pending = None
        return self._pending[0] if self._pending else None

    def clear_pending(self):
        self._pending = None


class Brain:
    def __init__(self, voice, state):
        self.voice = voice
        self.state = state
        self._hindi, self._by_name = "", True     # how the sentence was heard
        self.lock = threading.RLock()   # microphone and phone take turns
        self.hub = None                 # other computers, once the bridge is up
        self.ctx = Context(voice, state)
        self.ctx.brain = self
        self.learned = Learned()
        self.chat = Chat(self.ctx)
        self._load()

    def _load(self):
        self.skills = build_skills(self.ctx) + self.learned.skills(self.ctx)
        self.agent = Agent(self)
        self.agent.hub = self.hub

    def reload_settings(self):
        """After Settings are saved or a skill is learned: no restart needed."""
        with self.lock:
            self.ctx.config = load_config()
            self._load()

    def reload_skills(self):
        """After he learned something; the conversation carries on."""
        self.skills = build_skills(self.ctx) + self.learned.skills(self.ctx)

    def connect_devices(self, hub):
        self.hub = self.agent.hub = hub

    def interrupt(self):
        """"Jarvis, stop": silence him and cancel what he is doing."""
        self.voice.stop()
        self.ctx.clear_pending()
        self.agent.cancel()
        self.chat.cancel()

    # ----- one sentence -----------------------------------------------------

    @property
    def asking(self):
        """He has asked something and waits for a yes or no."""
        return bool(self.agent.pending or self.ctx.pending)

    def knows(self, text):
        """Is this, as it stands, something he can act on without Claude?"""
        toks = tokens(text)
        if self.asking:
            return any(w in YES or w in NO for w in toks)
        return bool(toks) and bool(text in STOP_WORDS or router.fit(toks, GOODBYE)
                                   or self.learned.routine(text)
                                   or router.plan(self.skills, text))

    def vocabulary(self):
        """Every word his commands are made of, as they are spelt here."""
        phrases = [t for s in self.skills for t in s.triggers]
        known = {w for p in phrases for w in tokens(p)} | router.FILLER | set(YES + NO)
        spelt = {_key(w) for w in known}    # keep one spelling: gaana, not gana too
        return known | {w for w in hinglish.WORDS if _key(w) not in spelt}

    def handle(self, text, hindi="", by_name=True):
        """`hindi` is what the Hindi recogniser made of the same words. Without
        his name it may not have been meant for him. Returns who dealt with it."""
        with self.lock:
            # typed in Devanagari: keep the original for Claude too
            if not hindi and hinglish.romanise(text) != text:
                hindi = text
            text = router.clean(text)
            if not text:
                return
            self.state.log("you", text)
            self.state.status = "thinking"
            began = time.time()
            self._hindi, self._by_name = hindi, by_name
            by = self._handle(text)
            self.learned.journal(text, by, time.time() - began)
            note = self.agent.enabled and self.learned.nudge()
            if note:
                self.ctx.say(note)
            return by

    def _handle(self, text):
        """Deal with it, and return who did."""
        toks = tokens(text)
        if self.agent.pending:
            self.agent.resume(text, toks)
            return "answer"
        if self.ctx.pending:
            return self._confirm(toks)
        if router.fit(toks, GOODBYE):
            self.ctx.say2("Goodbye, sir.", "Alvida, sir.")
            time.sleep(1.8)
            os._exit(0)

        text = self.learned.correct(text)
        lesson, meant = self.learned.teach(text)
        if lesson:
            self.ctx.say(lesson)
            return "lesson"
        text = meant or text
        steps = self.learned.routine(text) or [text]
        done = [self._one(step) for step in steps]
        return done[0] if len(done) == 1 else "routine"

    def _one(self, text):
        # "remember that ..." is for Claude's memory when he is there
        lasting = self.agent.enabled and text.startswith(("remember", "forget", "yaad rakh"))
        plan = [] if lasting else router.plan(self.skills, text)
        for skill, part in plan:
            self._run(skill, part)
        if plan:
            return plan[0][0].name
        heard = text + (f"\n(The Hindi recogniser heard: {self._hindi})" if self._hindi else "")
        if not self._by_name:
            heard += "\n(Said without your name.)"
        if not self._by_name and self.agent.enabled and not self.agent.meant(heard):
            return "nobody"
        if self.agent.enabled and self.agent.run(heard, self._by_name):
            return "nobody" if self.agent.silent else "claude"
        self.chat.answer(text)
        return "offline"

    def _run(self, skill, text):
        try:
            reply = skill.run(text, tokens(text))
        except Exception as e:
            print(f"skill error in {skill.name!r}: {type(e).__name__}: {e}")
            self.learned.failed(skill, e)
            reply = reply2(random.choice(("My apologies, sir, that didn't work.",
                                          "Something went wrong with that one, sir.")),
                           "Maaf kijiye sir, yeh nahi ho paaya.")
        if reply:
            self.ctx.say(reply)

    def _confirm(self, toks):
        action = self.ctx.pending
        self.ctx.clear_pending()
        if agreed(toks):
            self.ctx.say2("Confirmed.", "Theek hai, kar raha hoon.")
            subprocess.Popen(["shutdown", *POWER[action]])
        else:
            self.ctx.say2("Cancelled.", "Radd kar diya.")
        return "answer"
