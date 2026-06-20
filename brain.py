"""
Brain — routes spoken text to the best skill, handles confirmation flows,
conversation context, and an optional Claude AI fallback for anything the
local skills don't understand.
"""

import os
import random
import time
import urllib.parse
import webbrowser

from core import tokens, load_config
from skills import build_skills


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

    def say(self, text, lang=None):
        self._voice.say(text, lang=lang)

    def say2(self, en, hi):
        """Speak the English or native-Hindi version per the current language."""
        from core import reply2
        self._voice.say(reply2(en, hi))

    @property
    def voice(self):
        return self._voice

    def confirm(self, action):
        self._pending = action

    @property
    def pending(self):
        return self._pending

    def clear_pending(self):
        self._pending = None


class Brain:
    THRESHOLD = 0.34  # below this, no local skill is confident enough

    def __init__(self, voice, state):
        self.voice = voice
        self.state = state
        self.ctx = Context(voice, state)
        self.skills = build_skills(self.ctx)
        self.ai = AIBrain(self.ctx)

    def reload_settings(self):
        """Re-read config.json after the Settings panel saves — picks up a new
        API key (AI brain on/off) and an updated secret word, with no restart."""
        self.ctx.config = load_config()
        self.ai = AIBrain(self.ctx)
        self.skills = build_skills(self.ctx)  # rebuilds Secret with new word

    def handle(self, text):
        text = text.strip().lower()
        if not text:
            return
        self.state.log("you", text)
        self.state.status = "thinking"
        toks = tokens(text)

        # ----- pending yes/no confirmation -----
        if self.ctx.pending:
            action = self.ctx.pending
            self.ctx.clear_pending()
            if any(w in toks for w in ("yes", "yeah", "yep", "confirm", "do it",
                                       "sure", "haan")):
                import subprocess
                self.voice.say("Confirmed.")
                cmd = "shutdown /s /t 5" if action == "shutdown" else "shutdown /r /t 5"
                subprocess.Popen(cmd, shell=True)
            else:
                self.voice.say("Cancelled.")
            return

        # ----- quit / sleep -----
        if any(w in (" " + text + " ") for w in (" goodbye ", " good bye ",
                " bye jarvis ", " power down ", " shut yourself ", " exit ")):
            self.voice.say("Goodbye, sir. Powering down.")
            time.sleep(2.2)
            os._exit(0)

        # ----- score every skill, pick the best -----
        scored = [(s.match(text, toks), s.priority, s) for s in self.skills]
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        best_score, _, best = scored[0]

        if best_score >= self.THRESHOLD:
            try:
                reply = best.run(text, toks)
            except Exception as e:
                # warm, human apology instead of a robotic error
                reply = random.choice((
                    "My apologies, sir — that didn't go through. Shall I try again?",
                    "Something went wrong on my end, sir. Do forgive me.",
                    "I ran into a snag with that one, sir."))
                print(f"skill error in {best.name!r}: {e}")
            if reply:
                self.voice.say(reply)
            return

        # ----- fallback: unrecognised speech -----
        # Only treat it as a real question worth answering. Random chatter,
        # half-heard words, or stray noise should NOT trigger a web search.
        if not self._looks_like_question(text, toks):
            self.voice.say(random.choice((
                "Sorry sir, I didn't catch that.",
                "I'm not sure what you mean. Try asking me a question, or say "
                "'what can you do'.",
                "Hmm, I didn't quite get that.")))
            return

        # 1) Claude AI brain if a key is configured (most natural)
        if self.ai.available:
            self.ai.answer(text)
            return
        # 2) otherwise look it up on the web and read back a short answer
        self._web_answer(text)

    # words/shapes that mark genuine questions worth answering
    _Q_WORDS = ("what", "who", "where", "when", "why", "which", "how",
                "whats", "tell me", "explain", "define", "meaning",
                "search", "google", "look up", "kya", "kaun", "kahan",
                "kab", "kyun", "kaise", "batao", "kitna")

    def _looks_like_question(self, text, toks):
        if len(toks) < 2:               # one stray word — ignore
            return False
        t = " " + text + " "
        if "?" in text:
            return True
        if any(t.find(" " + w + " ") == 0 or text.startswith(w)
               for w in self._Q_WORDS):
            return True
        return any(w in toks for w in ("search", "google", "define",
                                       "batao", "explain"))

    def _web_answer(self, text):
        import answers
        # acknowledge like a person would, then go look
        self.voice.say(random.choice((
            "Hmm, let me look that up for you.",
            "Good question — give me a second.",
            "Let me find that out.",
            "One moment, searching the web.",
        )))
        reply, source = answers.answer(text)
        if reply:
            # spoken like a person, not a database dump
            lead = random.choice(("Here's what I found.", "So,", "Right,",
                                  "Okay,", "From what I can tell,"))
            self.voice.say(f"{lead} {reply}")
        else:
            # no clear answer — just say so, don't pop open a browser uninvited
            self.voice.say("I couldn't find a clear answer to that one, sir.")


class AIBrain:
    """
    Optional: if a Claude API key is set (config.json 'anthropic_api_key' or the
    ANTHROPIC_API_KEY env var), unknown commands get a real answer. Without a
    key, everything still works offline — this just stays dormant.
    """
    def __init__(self, ctx):
        self.ctx = ctx
        cfg = load_config()
        self.key = cfg.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
        self.model = cfg.get("ai_model", "claude-fable-5")
        self.available = bool(self.key)
        self._client = None
        self.history = []          # rolling [{role, content}] for context
        self.last_used = 0.0       # forget context after a long gap
        self.MAX_TURNS = 6         # keep last 6 exchanges (12 messages)

    def _client_or_none(self):
        if self._client is None:
            try:
                import anthropic
                self._client = anthropic.Anthropic(api_key=self.key)
            except Exception:
                self.available = False
                return None
        return self._client

    SYSTEM = ("You are JARVIS, Tony Stark's witty, warm, unflappably polite "
              "British AI butler — now serving your own user. You are speaking "
              "out loud, so reply in at most two natural spoken sentences. "
              "Address the user as 'sir'. Be helpful and a touch witty, never "
              "robotic. No markdown, no lists, no emoji, no stage directions — "
              "just what you'd say aloud.")
    SYSTEM_HI = (SYSTEM + " Reply in Hinglish (Roman Hindi mixed with English), "
                 "the way an Indian would speak casually.")

    def answer(self, text):
        client = self._client_or_none()
        if not client:
            self.ctx.say("My AI brain isn't available right now.")
            return
        self.ctx.say("Let me think.")
        try:
            reply = self._ask(client, text)
            reply = reply or "I have no answer for that, sir."
            # remember this exchange so follow-up questions have context
            self._remember(text, reply)
            # the AI already wrote in the right language — speak it verbatim
            # (lang="en" skips the Hinglish phrasebook rewrite)
            self.ctx.say(reply, lang="en")
        except Exception:
            self.ctx.say("I couldn't reach my AI brain. Check the API key or "
                         "your internet connection.")

    def _remember(self, user_text, reply):
        import time as _t
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": reply})
        self.history = self.history[-self.MAX_TURNS * 2:]
        self.last_used = _t.time()

    def _messages(self, text):
        """Build the message list: prior context (if recent) + this question."""
        import time as _t
        if self.history and _t.time() - self.last_used > 180:
            self.history = []  # forget after 3 minutes of silence
        return self.history + [{"role": "user", "content": text}]

    def forget(self):
        self.history = []

    def _ask(self, client, text):
        # Fable 5 is the most capable model. Thinking is always on (omit the
        # `thinking` param) and refusal fallbacks are opt-in — include the
        # server-side `fallbacks` param so a refusal doesn't hard-fail.
        system = self.SYSTEM_HI if self.ctx.state.lang == "hi" else self.SYSTEM
        kwargs = dict(model=self.model, max_tokens=200, system=system,
                      messages=self._messages(text))
        if self.model.startswith("claude-fable") or self.model.startswith("claude-mythos"):
            msg = client.beta.messages.create(
                betas=["server-side-fallback-2026-06-01"],
                fallbacks=[{"model": "claude-opus-4-8"}],
                **kwargs)
        else:
            msg = client.messages.create(**kwargs)
        if getattr(msg, "stop_reason", None) == "refusal":
            return "I'd rather not answer that one, sir."
        return "".join(b.text for b in msg.content if b.type == "text").strip()
