"""
The ears. Three steps, each only when the one before calls for it:

  1. a tiny recogniser listens for the name all the time (3% of one core)
  2. the phrase around it is recorded until you stop speaking
  3. Whisper turns that phrase into words, and checks that the name is in it;
     the Hindi model hears it too, for what is not English (hindi.py)

While JARVIS talks, step 1 is stricter, because the microphone may hear him.
"""

import collections
import concurrent.futures
import json
import os
import queue
import threading
import time

import numpy as np

from jarvis.core import STOP_WORDS, load_config
from jarvis.ears.words import after_name
from jarvis.mind import router
from jarvis.paths import asset

RATE = 16000
BLOCK = 2000                # samples: one eighth of a second
PER_SECOND = RATE / BLOCK
BEFORE = 1.6                # seconds kept from before the name was noticed
PAUSE = .8                  # this much quiet ends a phrase
LONGEST = 12.0              # seconds a phrase may last
CONVERSATION = 8.0          # seconds in which the name isn't needed again
SURE = -.5                  # less sure words need the name (right ones: above -.2)
FAR = .4                    # quieter than this share of your voice = somebody else

NAME_ONLY = '["jarvis", "[unk]"]'
# While he talks the ordinary words are there to catch his own voice coming back
# from a loudspeaker: with the name alone, half his sentences sounded like it.
OVER_HIM = json.dumps(
    ["jarvis"] + "the a sir service charge java harvest is are has very this that "
    "jar just of and in it have will your i to three we was with for on at first "
    "there degrees services charging started".split() + ["[unk]"])
OVER_HIM_BLOCKS = 4         # the name has to stay recognised this long


def loudness(pcm):
    a = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    return float(np.sqrt(np.mean(a * a))) / 32768 if len(a) else 0.0


class Speech:
    """Is somebody speaking? Silero's voice detector, on the last half second."""

    def __init__(self):
        self.model = None
        try:
            from faster_whisper.vad import get_vad_model
            self.model = get_vad_model()
        except Exception as e:
            print("voice detector unavailable, using loudness:", e)
        self.floor = .002

    def there(self, recent, level):
        self.floor = min(level, self.floor * 1.01 + 1e-6) if level else self.floor
        if self.model is None:
            return level > max(.006, self.floor * 3)
        a = np.frombuffer(recent, dtype="<i2").astype(np.float32) / 32768
        a = a[-(len(a) // 512) * 512:]
        if len(a) < 512:
            return False
        a = a * min(20.0, .5 / max(1e-4, float(np.abs(a).max())))
        return float(np.max(self.model(a)[-4:])) > .5


class VoskWords:
    """English words when Whisper is not installed."""

    def __init__(self, model):
        from vosk import KaldiRecognizer
        self.recogniser = KaldiRecognizer(model, RATE)

    def hear(self, pcm):
        self.recogniser.AcceptWaveform(pcm)
        return json.loads(self.recogniser.FinalResult()).get("text", "").strip()


class Ears:
    def __init__(self, brain, state, auth=None):
        self.brain, self.state, self.auth = brain, state, auth
        self.barge_in = load_config().get("barge_in", True)
        self.before = collections.deque(maxlen=int(BEFORE * PER_SECOND))
        self.phrase = None          # blocks of the phrase being recorded
        self.named = False          # the name was noticed in it
        self.loudest = 0.0
        self.quiet = 0
        self.your_level = 0.0       # how loud you were last time you named him
        self.over_him = 0
        self.phrases, self.commands = queue.Queue(), queue.Queue()
        self.hindi = self.model = None
        self.beside = concurrent.futures.ThreadPoolExecutor(1)

    # ----- set-up -----------------------------------------------------------

    def load(self):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        model = self.model = Model(asset("vosk-en"))
        self.name = KaldiRecognizer(model, RATE, NAME_ONLY)
        self.strict = KaldiRecognizer(model, RATE, OVER_HIM)
        self.speech = Speech()
        self.words = None
        try:
            from jarvis.ears.words import Whisper
            self.words = Whisper.load()
        except Exception as e:
            print("Whisper unavailable, using Vosk:", e)
        self.words = self.words or VoskWords(model)
        try:
            from jarvis.ears.hindi import Hindi
            self.hindi = Hindi.load(self.brain.vocabulary())
        except Exception as e:
            print("Hindi model unavailable:", e)

    def run(self):
        """Listen until JARVIS ends. If that can't be done, say why."""
        try:
            self._listen()
        except Exception as e:
            print("not listening:", type(e).__name__, e)
            self.state.status = "listening"         # no longer loading
            if type(e).__name__ == "PortAudioError":
                self.state.problem = "No microphone. Connect one and restart JARVIS."
                self.brain.voice.say("I can't find a microphone, sir.")
            else:
                self.state.problem = "I can't listen. The console says why."
                self.brain.voice.say("Something is wrong with my hearing, sir.")

    def _listen(self):
        import sounddevice as sd
        self.load()
        threading.Thread(target=self._understand, daemon=True).start()
        threading.Thread(target=self._work, daemon=True).start()
        blocks = queue.Queue()
        with sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, dtype="int16",
                               channels=1, callback=lambda d, *_: blocks.put(bytes(d))):
            self.state.status = "listening"
            while True:
                self.block(blocks.get())

    # ----- one block of sound -----------------------------------------------

    def block(self, data):
        if self.state.speaking:
            self._while_he_talks(data)
            return
        level = loudness(data)
        self.state.level = min(1.0, level * 11)
        self.before.append(data)
        found = self._heard(self.name, data)
        speaking = self.speech.there(b"".join(list(self.before)[-4:]), level)

        if self.phrase is None:
            if found or (speaking and self._expecting()):
                self._begin(found)
            return
        self.phrase.append(data)
        self.named = self.named or found
        self.loudest = max(self.loudest, level)
        # over: silence, or only somebody quieter in the background
        self.quiet = 0 if speaking and level > self.loudest * FAR * .6 else self.quiet + 1
        if self.quiet >= PAUSE * PER_SECOND or len(self.phrase) >= LONGEST * PER_SECOND:
            self._finish()

    def _begin(self, named):
        self.phrase = list(self.before)
        self.named, self.quiet = named, 0
        self.loudest = max(loudness(b) for b in self.phrase)
        self.state.partial = "…"

    def _finish(self):
        self.phrases.put((b"".join(self.phrase), self.named, self.loudest))
        self.phrase = None
        self.before.clear()
        self.name.Reset()
        self.state.partial = ""

    @staticmethod
    def _heard(recogniser, data):
        done = recogniser.AcceptWaveform(data)
        r = json.loads(recogniser.Result() if done else recogniser.PartialResult())
        return "jarvis" in (r.get("text") or r.get("partial") or "").split()

    def _expecting(self):
        """You may speak without the name just now."""
        s = self.state
        return (not s.need_wake or self.brain.asking
                or (s.conversation and time.time() < s.conv_until))

    def _while_he_talks(self, data):
        self.state.level = 0.0
        self.phrase = None
        self.before.append(data)
        if time.time() < self.state.conv_until:
            self.state.conv_until = time.time() + CONVERSATION
        if not self.barge_in:
            return
        self.over_him = self.over_him + 1 if self._heard(self.strict, data) else 0
        # lines in which he says his own name can't be told apart
        if self.over_him >= OVER_HIM_BLOCKS and "jarvis" not in self.state.reply.lower():
            self.over_him = 0
            self.strict.Reset()
            self.brain.voice.stop()
            self.open_conversation()
            self._begin(True)

    # ----- phrases to commands, on their own threads ------------------------

    def _understand(self):
        while True:
            pcm, named, level = self.phrases.get()
            try:
                self.understand(pcm, named, level)
            except Exception as e:
                print("listening:", type(e).__name__, e)

    def understand(self, pcm, named, level):
        expecting, by_name = self._expecting(), True
        if not named and level < self.your_level * FAR:
            return                          # somebody else, further away
        beside = self.beside.submit(self._in_hindi, pcm, named) if self.hindi else None
        text = self.words.hear(pcm)
        command = after_name(text) if text else None
        clear = command is not None and (not command or self.brain.knows(router.clean(command)))
        hindi, roman, name_there = beside.result() if beside and not clear else ("", "", False)
        if roman and self.brain.knows(roman) and (command is not None or name_there or expecting) \
                and not self.brain.knows(router.clean(text)):
            text, command, hindi = hindi, roman, ""     # a command, in Hindi
            self.your_level = level
        elif command is None:
            if not text or not expecting or not self._meant(text, hindi):
                return                      # not for him after all
            command = text
            by_name = False
        else:
            self.your_level = level
        if self.auth is not None and self.auth.enabled:
            score = self.state.voice_score = self.auth.score(pcm)
            if score < self.auth.threshold:
                self.state.heard = "Not your voice, so I ignored it"
                return
        self.state.heard = text
        if by_name:
            self.open_conversation()
        said = router.clean(command)
        if not said:
            self.brain.voice.say(self._yes())
        elif said in STOP_WORDS and not self.brain.asking:
            self.brain.interrupt()
        else:
            self.commands.put((said, "" if self.brain.knows(said) else hindi, by_name))

    def _meant(self, text, hindi):
        """Without his name: is it a sentence, or a scrap from the room?"""
        said = router.clean(text)
        if self.brain.knows(said) or said in STOP_WORDS:
            return True
        return len(said.split()) > 1 and (bool(hindi) or getattr(self.words, "sure", 0) > SURE)

    def _in_hindi(self, pcm, named):
        """(Hindi, the same in Roman letters, is the name in it) without the name."""
        from vosk import KaldiRecognizer
        end = 0.0
        if named:
            r = KaldiRecognizer(self.model, RATE, NAME_ONLY)
            r.SetWords(True)
            r.AcceptWaveform(pcm)
            end = next((w["end"] for w in json.loads(r.FinalResult()).get("result", ())
                        if w["word"] == "jarvis"), 0.0)
        return (*self.hindi.hear(pcm, end), end > 0)

    def _yes(self):
        import random
        return random.choice(("Yes, sir?", "At your service, sir.", "I'm here, sir."))

    def _work(self):
        while True:
            command, hindi, by_name = self.commands.get()
            by = None
            try:
                by = self.brain.handle(command, hindi, by_name)
            except Exception as e:
                print("command failed:", type(e).__name__, e)
                self.brain.voice.say("Something went wrong with that one, sir.")
            self.state.status = "listening"
            if by != "nobody":              # it wasn't for him: don't listen on
                self.open_conversation()

    def open_conversation(self):
        self.state.conversation = True
        self.state.conv_until = time.time() + CONVERSATION
