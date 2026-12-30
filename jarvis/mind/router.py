"""
Who handles a sentence?

A skill gets it only if the WHOLE sentence is that command: one of its phrases,
plus filler words. A single matching word is not enough, or "how does a battery
work" ends in a battery report. Everything else is conversation, and goes to
Claude or to the offline model.
"""

import re

from jarvis.core import tokens
from jarvis.mind import hinglish

ARTICLES = {"the", "a", "an", "this", "my", "some"}
# words that change nothing about which command is meant
FILLER = set("""
please jarvis sir now just hey hi hello ok okay can could would will you me it is are
was am i to for of on in at do does did s re m what whats how much many so very too lot
tell show give check see let want need like here there right currently today and then
also again that your have got left by please
zara ji bhai yaar na hai hain ho hoga ka ki ke ko mein se kar karo kardo do dena de
hua hue mera meri mere mujhe abhi aaj thoda batao bata kya to
""".split())
LEAD = set("please jarvis sir now just hey hi hello ok okay can could would will you "
           "zara ji bhai yaar to so and then i want need".split())
# "an hour and a half" and "5 minutes and 30 seconds" are one length of time
_JOIN = re.compile(r"\s*(?:,|\band then\b|\bthen\b"
                   r"|\band\b(?! a half\b| [\w.]+ (?:hour|minute|min|second|sec)s?\b)"
                   r"|\baur phir\b|\bphir\b|\baur\b)\s+")


# "... and tell me the price": more is wanted than the first command can do
_MORE = re.compile(r"^(?:tell|read|show|find|check|compare|explain|send|save|write|"
                   r"open|summari[sz]e|let me know|batao|dikhao)\b")


def clean(text):
    """Speech as text, the way the skills expect it."""
    text = hinglish.romanise(text)
    text = text.lower().replace("%", " percent ").replace("’", "'")
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)            # 2,000
    text = re.sub(r"[.!?…]+(?=\s|$)", " ", text).replace(",", " , ")
    return re.sub(r"\s+", " ", text).strip(" ,")


def words(toks):
    return [w for w in toks if w not in ARTICLES]


def opening(toks):
    """The words after "please", "can you" and the like."""
    toks = words(toks)
    i = 0
    while i < len(toks) - 1 and toks[i] in LEAD:
        i += 1
    return toks[i:]


def fit(toks, phrases, first=False, extra=0):
    """How well a sentence IS one of these phrases: 0 = it is not."""
    best = 0.0
    said = opening(toks) if first else words(toks)
    for phrase in phrases:
        p = words(tokens(phrase))
        if not p:
            continue
        for at in range(1 if first else len(said) - len(p) + 1):
            if said[at:at + len(p)] != p:
                continue
            rest = said[:at] + said[at + len(p):]
            other = sum(w not in FILLER for w in rest)
            if first or other <= extra:
                best = max(best, len(p) + (.5 if at == 0 else 0) - .1 * other)
    return best


def pick(skills, text):
    """The skill this sentence is a command for, or None."""
    toks = tokens(text)
    scored = [(s.fits(text, toks), s.priority, i) for i, s in enumerate(skills)]
    if not scored:
        return None
    score, _, i = max(scored)
    return skills[i] if score > 0 else None


def plan(skills, text):
    """[(skill, its part of the sentence)], or [] when the skills can't cover
    all of it. "Open Chrome and turn the volume up" becomes two steps. A command
    in Hindi is handed on as the English one (hinglish.py)."""
    parts = [p for p in _JOIN.split(text) if p.strip()]
    if len(parts) > 1:
        english = [hinglish.translate(p) for p in parts]
        steps = [(pick(skills, p), p) for p in english]
        if all(s for s, _ in steps):
            return steps
    meant = hinglish.translate(text)
    if meant != text:               # the whole sentence is one Hindi command
        whole = pick(skills, meant)
        if whole is not None:
            return [(whole, meant)]
    whole = pick(skills, text)
    if whole is None:
        return []
    if len(parts) > 1 and (not whole.takes_text
                           or any(_MORE.match(p) for p in parts[1:])):
        return []
    return [(whole, text)]
