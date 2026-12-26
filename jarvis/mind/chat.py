"""
Conversation without Claude: a small language model that runs on this PC
(llama.cpp, assets/chat). Used when Claude is switched off, out of budget or out
of reach.

It is for talk only. When asked for facts it makes them up (tried: it invented a
prime minister), so facts never come from it: a question is looked up on the web
(answers.py) and read out as found, or he says that he doesn't know. Its Hindi is
poor too, so offline talk is in English.

The model takes 1 to 2 GB of memory, so it is started when first needed and
stopped after ten quiet minutes.
"""

import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
import urllib.request

from jarvis.core import load_config
from jarvis.mind import answers
from jarvis.mind.memory import Memory
from jarvis.paths import asset

FOLDER = asset("chat")
IDLE_SECONDS = 600
START_SECONDS = 60
TURNS = 6                   # exchanges kept as context
SPARE = 350 * 2**20         # memory left for everything else
NEEDS = 1.5                 # memory used, as a multiple of the file (measured)

PERSONA = (
    "You are JARVIS, a calm, dry-witted British butler, talking aloud with your "
    "user, whom you address as 'sir'. Answer in one or two short spoken sentences, "
    "no lists, no emoji. You run offline now: you can chat, but you cannot do "
    "things on the computer or know the news. Never invent facts, names, "
    "numbers or dates. If you are not certain, say that you don't know.")
KNOWN = "\n\nWhat you know about the user:\n"

QUESTION = re.compile(
    r"\?|^(?:what|who|whose|where|when|why|which|how|define|explain|tell me about|"
    r"is|are|was|were|does|do|did|can|kya|kaun|kahan|kab|kyun|kyon|kaise|kitna|kitne)\b"
    r"|\b(?:batao|kaun hai|kya hai|kahan hai)\b")
# questions about him or the talk itself: nothing to look up
PERSONAL = re.compile(r"\b(?:you|your|i|me|my|we|us|"
                      r"tum|tumhara|tumhe|aap|main|mujhe|mera|hum|ho|hoon|karu|karun)\b")


class Chat:
    def __init__(self, ctx):
        self.ctx = ctx
        self.history = []
        self.last_used = 0.0
        self._server = None         # (process, port, key)
        self._lock = threading.Lock()
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    # ----- answering --------------------------------------------------------

    def answer(self, text):
        self._cancel.clear()
        if len(text.split()) < 2 and text not in ("hello", "hi", "namaste"):
            self.ctx.say("Sorry sir, I didn't catch that.")
            return
        lookup = bool(QUESTION.search(text)) and not PERSONAL.search(text)
        if lookup:
            found, _ = answers.answer(text)
            self.ctx.say(found or "I couldn't find a reliable answer to that, sir, "
                         "so I'd rather not guess.")
            return
        if not self._ready():
            self.ctx.say("I can't really chat without Claude or the offline "
                         "model, sir. Commands still work.")
            return
        try:
            self._talk(text)
        except Exception as e:
            print("offline model:", type(e).__name__, e)
            self.ctx.say("My offline mind stumbled there, sir.")

    def _talk(self, text):
        if time.time() - self.last_used > 300:
            self.history = []
        facts = Memory().facts()[:12]
        system = PERSONA + (KNOWN + "\n".join("- " + f for f in facts) if facts else "")
        messages = [{"role": "system", "content": system}, *self.history,
                    {"role": "user", "content": text}]
        said = ""
        for sentence in self._sentences(messages):
            if self._cancel.is_set():
                break
            said += (" " if said else "") + sentence
            self.ctx.say(sentence, lang="en")
        if not said and not self._cancel.is_set():
            self.ctx.say("I have nothing sensible to say to that, sir.")
        self.history = (self.history + [
            {"role": "user", "content": text},
            {"role": "assistant", "content": said or "..."}])[-2 * TURNS:]
        self.last_used = time.time()

    def _sentences(self, messages):
        """The reply one sentence at a time, so he starts talking early."""
        _, port, key = self._server
        body = {"messages": messages, "stream": True, "max_tokens": 110,
                "temperature": .6, "top_p": .9, "repeat_penalty": 1.1,
                "chat_template_kwargs": {"enable_thinking": False}}
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        buffer, count = "", 0
        with urllib.request.urlopen(request, timeout=60) as r:
            for raw in r:
                if self._cancel.is_set():
                    return
                line = raw.decode("utf-8").strip()
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                choice = (json.loads(line[6:]).get("choices") or [{}])[0]
                buffer += (choice.get("delta") or {}).get("content") or ""
                while m := re.search(r"(?<=[.!?।])\s+", buffer):
                    sentence, buffer = _spoken(buffer[:m.start()]), buffer[m.end():]
                    if sentence:
                        yield sentence
                        count += 1
                        if count == 3:
                            return
        # what is left was cut off by the length limit unless it ends properly
        rest = _spoken(buffer)
        if rest and (count == 0 or rest[-1] in ".!?।"):
            yield rest

    # ----- the model's server -----------------------------------------------

    @staticmethod
    def model():
        """The best downloaded model that fits into the memory free now."""
        try:
            files = [os.path.join(FOLDER, f) for f in os.listdir(FOLDER)
                     if f.endswith(".gguf")]
        except OSError:
            return None
        wanted = load_config().get("chat_model")
        if wanted:
            files = [f for f in files if os.path.basename(f) == wanted] or files
        try:
            import psutil
            free = psutil.virtual_memory().available
        except Exception:
            free = 0
        fits = [f for f in files if os.path.getsize(f) * NEEDS + SPARE < free]
        return max(fits, key=os.path.getsize) if fits else None

    def _ready(self):
        with self._lock:
            if self._server and self._server[0].poll() is None:
                return True
            self._server = None
            exe, model = os.path.join(FOLDER, "llama", "llama-server.exe"), self.model()
            if not model or not os.path.exists(exe):
                return False
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            key = secrets.token_urlsafe(16)
            process = subprocess.Popen(
                [exe, "-m", model, "--host", "127.0.0.1", "--port", str(port),
                 "--api-key", key, "-c", "3072", "-np", "1",
                 "-t", str(max(2, (os.cpu_count() or 4) // 2)), "--no-webui"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            end = time.time() + START_SECONDS
            while time.time() < end and process.poll() is None:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2):
                        self._server = (process, port, key)
                        self.last_used = time.time()
                        _die_with_us(process)
                        threading.Thread(target=self._sleep_when_idle, args=(process,),
                                         daemon=True).start()
                        return True
                except OSError:
                    time.sleep(.2)
            process.kill()
            print("offline model did not start")
            return False

    def _sleep_when_idle(self, process):
        while process.poll() is None:
            time.sleep(15)
            if time.time() - self.last_used > IDLE_SECONDS:
                self.stop()
                return

    def stop(self):
        with self._lock:
            if self._server:
                self._server[0].kill()
                self._server = None


def _spoken(text):
    """Only what can be said aloud."""
    text = re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.S)
    text = re.sub(r"[*_#`>\[\]]|[\U0001F000-\U0001FAFF\u2600-\u27BF]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _die_with_us(process):
    """Windows ends the model's server when JARVIS ends, even in a crash."""
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE

        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64),
                        ("flags", wintypes.DWORD), ("c", ctypes.c_size_t),
                        ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                        ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6),
                        ("m", ctypes.c_size_t * 4)]
        info = Extended()
        info.basic.flags = 0x2000           # kill everything in the job on close
        job = wintypes.HANDLE(k.CreateJobObjectW(None, None))
        k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        k.AssignProcessToJobObject(job, wintypes.HANDLE(int(process._handle)))
        process.job = job                   # stays open as long as we live
    except (AttributeError, OSError) as e:
        print("offline model is not tied to this process:", e)
