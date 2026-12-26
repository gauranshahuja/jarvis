"""
Speech to words, with Whisper (offline, assets/whisper-*).

It is slower than Vosk but far better in noise, with accents and with mixed
Hindi and English. It is only given short phrases that are probably meant for
JARVIS, so the laptop is not busy with every sound in the room.
"""

import difflib
import os
import re

import numpy as np

from jarvis.core import load_config
from jarvis.paths import asset

# base takes 1 to 2 seconds for a command on a laptop, small takes 5
SIZES = ("base", "small", "tiny")
# a sample of what is said here, which steers spelling and the name
HINT = "Jarvis, open Chrome. Jarvis, gaana bajao. Jarvis, set a timer for 10 minutes."
# Without the name in the hint his name is often missed when others are talking;
# with it, Whisper now and then writes "Jarvis," over plain noise. So what could
# have come from the hint is written down a second time without it.
PLAIN_HINT = "Open Chrome. Gaana bajao. Set a timer for 10 minutes."
# what Whisper writes when there was nothing to hear
NOTHING = re.compile(r"^\W*(?:you|thank you|thanks for watching|bye|so|okay|the|uh|um|hmm)?\W*$",
                     re.IGNORECASE)


class Whisper:
    sure = 0.0

    def __init__(self, folder):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(folder, device="cpu", compute_type="int8",
                                  cpu_threads=max(2, (os.cpu_count() or 4) // 2))

    @classmethod
    def load(cls):
        """The installed model, or None when setup has not fetched one."""
        wanted = load_config().get("whisper_model")
        for size in ([wanted] if wanted else []) + list(SIZES):
            folder = asset("whisper-" + size)
            if os.path.exists(os.path.join(folder, "model.bin")):
                return cls(folder)
        return None

    def hear(self, pcm):
        """16 kHz mono int16 -> text, or "" when it is not speech."""
        sound = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        peak = float(np.abs(sound).max()) if len(sound) else 0.0
        if peak < .004:
            return ""
        sound = sound * min(20.0, .7 / peak)        # a distant voice, brought closer
        text = self._write(sound, HINT)
        if text and _plain(text) in _plain(HINT):
            again = self._write(sound, PLAIN_HINT)
            rest = after_name(text)
            if not rest or _plain(rest) not in _plain(again):
                return again            # the words, or the name, were not there
        return text

    def _write(self, sound, hint):
        parts, _ = self.model.transcribe(
            sound, language="en", beam_size=1, temperature=0,
            without_timestamps=True, condition_on_previous_text=False,
            initial_prompt=hint)
        parts = [p for p in parts if p.no_speech_prob < .75]
        # how sure it is of the words: 0 is certain, -1 is guessing
        self.sure = sum(p.avg_logprob for p in parts) / len(parts) if parts else -9.0
        text = " ".join(p.text.strip() for p in parts)
        return "" if NOTHING.match(text) or _echo(text) else text.strip()


def _plain(text):
    return " ".join(re.findall(r"\w+", text.lower()))


def _echo(text):
    """Whisper sometimes repeats its hint, or one word for ever, over noise."""
    words = re.findall(r"\w+", text.lower())
    return (len(words) >= 6 and len(set(words)) <= len(words) // 4) or \
        _plain(text) in (_plain(HINT), _plain(PLAIN_HINT))


def after_name(text, search=6):
    """What follows the name: "Okay Jarvis, open it" -> "open it". None when he
    was not named. The name may be misspelt: Jervis, Travis, Charvis."""
    for i, m in enumerate(re.finditer(r"[A-Za-z']+", text)):
        if i >= search:
            break
        word = m[0].lower().removesuffix("'s")
        if len(word) >= 5 and difflib.SequenceMatcher(None, word, "jarvis").ratio() >= .7:
            rest = text[m.end():]
            again = after_name(rest, 1)             # "Jarvis, Jarvis, ..."
            return (again if again is not None else rest).strip(" ,.!?-")
    return None
