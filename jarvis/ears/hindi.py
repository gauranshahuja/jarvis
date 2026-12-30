"""
A second pair of ears for Hindi (Vosk, assets/vosk-hi).

Whisper is told to write English, and makes "a vas ba dao" of "awaaz badhao".
So every phrase is also heard in Hindi, at the same time, and the result is
spelt in Roman letters the way the commands are ("gaana bajao").
"""

import json
import os
import re
import unicodedata

from jarvis.paths import asset

SURE = .6                       # average confidence needed to be used at all

_CONSONANTS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह", (
    "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h").split()))
_VOWELS = dict(zip("अआइईउऊऋएऐओऔऑऍ", "a aa i ee u oo ri e ai o au o e".split()))
_SIGNS = dict(zip("ािीुूृेैोौॉॅ", "aa i ee u oo ri e ai o au o e".split()))
# English words and numbers as the Hindi model writes them
_KNOWN = {k: v for v, ks in {
    "chrome": "क्रोम", "time": "टाइम", "timer": "टाइमर", "minute": "मिनट मिनिट मिनटों",
    "second": "सेकंड सेकेंड", "hour": "घंटा घंटे", "volume": "वॉल्यूम वॉल्यूम", "music": "म्यूजिक म्यूज़िक",
    "screenshot": "स्क्रीनशॉट", "youtube": "यूट्यूब", "notepad": "नोटपैड", "whatsapp": "व्हाट्सएप वॉट्सऐप",
    "calculator": "कैलकुलेटर", "google": "गूगल", "battery": "बैटरी", "computer": "कंप्यूटर",
    "window": "विंडो", "open": "ओपन", "stop": "स्टॉप", "note": "नोट", "kya": "किया", "1": "एक", "2": "दो",
    "3": "तीन", "4": "चार", "5": "पांच पाँच", "6": "छह छः", "7": "सात", "8": "आठ", "9": "नौ",
    "10": "दस दास", "15": "पंद्रह पन्द्रह", "20": "बीस", "25": "पच्चीस", "30": "तीस", "40": "चालीस",
    "45": "पैंतालीस", "50": "पचास", "60": "साठ", "100": "सौ", "lock": "लॉक", "shutdown": "शटडाउन", "restart": "रीस्टार्ट रिस्टार्ट",
    "mute": "म्यूट", "minimize": "मिनिमाइज़ मिनिमाइज", "maximize": "मैक्सिमाइज़ मैक्सिमाइज",
    "hologram": "होलोग्राम", "search": "सर्च", "type": "टाइप", "video": "वीडियो", "desktop": "डेस्कटॉप"}.items() for k in ks.split()}


_BEFORE_DO = set("कर खोल लगा बता दे चला रोक बढ़ा बढ़ा घटा सुना हटा दिखा पढ़ पढ़ बजा".split())


def _letters(word):
    """One Devanagari word in Roman letters: गाना -> gaanaa."""
    parts = []                  # [text, is it a vowel, was it only implied]
    for c in unicodedata.normalize("NFD", word):
        if c in _CONSONANTS:
            parts += [[_CONSONANTS[c], False, False], ["a", True, True]]
        elif c in _SIGNS and parts:
            parts[-1] = [_SIGNS[c], True, False]
        elif c == "्" and parts:
            parts.pop()
        elif c in _VOWELS:
            parts.append([_VOWELS[c], True, False])
        elif c in "ंँ":
            parts.append(["n", False, False])
        elif c == "़" and len(parts) > 1:
            parts[-2][0] = {"j": "z", "ph": "f"}.get(parts[-2][0], parts[-2][0])
    if len(parts) > 2 and parts[-1][2]:
        parts.pop()             # the last implied "a" is not spoken: awaaz(a)
    for i in range(len(parts) - 3, 1, -1):      # nor one in the middle: kit(a)ne
        if (parts[i][2] and not parts[i - 1][1] and parts[i - 2][1]
                and not parts[i + 1][1] and parts[i + 2][1]):
            del parts[i]
    return "".join(p[0] for p in parts)


def _key(word):
    """The same for every usual spelling: awaaz, avaaj, aawaz -> avaj."""
    for a, b in (("w", "v"), ("z", "j"), ("chh", "ch"), ("ee", "i"), ("oo", "u")):
        word = word.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", word)


class Hindi:
    def __init__(self, folder, vocabulary=()):
        from vosk import Model
        self.model = Model(folder)
        self.learn(vocabulary)

    @classmethod
    def load(cls, vocabulary=()):
        folder = asset("vosk-hi")
        return cls(folder, vocabulary) if os.path.isdir(folder) else None

    def learn(self, vocabulary):
        """The spellings used in commands, so that words come out the same way."""
        self.spelling = {_key(w): w for w in vocabulary if w.isalpha()}

    def roman(self, text):
        out, last = [], ""
        for word in text.split():
            plain = _letters(word)
            if word == "दो" and last in _BEFORE_DO:     # "khol do", not "khol 2"
                out.append("do")
                continue
            last = word
            out.append(_KNOWN.get(word) or self.spelling.get(_key(plain)) or plain)
        return " ".join(out)

    def hear(self, pcm, after=0.0):
        """What was said after that many seconds: (Hindi, Roman), or ("", "")."""
        from vosk import KaldiRecognizer
        r = KaldiRecognizer(self.model, 16000)
        r.SetWords(True)
        r.AcceptWaveform(pcm)
        found = [w for w in json.loads(r.FinalResult()).get("result", ())
                 if (w["start"] + w["end"]) / 2 > after]
        if not found or sum(w["conf"] for w in found) / len(found) < SURE:
            return "", ""
        text = " ".join(w["word"] for w in found)
        return text, self.roman(text)
