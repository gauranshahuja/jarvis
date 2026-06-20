"""
Web answer engine — when JARVIS doesn't know something, it looks it up online
and reads back a short spoken answer. No API key needed.

Sources tried in order:
  1. DuckDuckGo Instant Answer API (definitions, facts, "who/what is X")
  2. Wikipedia REST summary (people, places, things)
Falls back to opening a Google search if neither has a direct answer.

Every question asked is logged to questions_log.txt with its answer, so you
have a record of everything you asked.
"""

import datetime
import json
import os
import re
import urllib.parse
import urllib.request

from core import HERE
from paths import data

QLOG_PATH = data("questions_log.txt")
UA = {"User-Agent": "Mozilla/5.0 (JARVIS voice assistant)"}
TIMEOUT = 7


def _get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def _clean(text, max_sentences=2):
    """Trim a blurb to a couple of speakable sentences."""
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?]) ", text)
    out = " ".join(parts[:max_sentences]).strip()
    return out


# --- the bits of a question that are just filler, stripped to a clean query ---
_LEADERS = (
    "who is", "who was", "who are", "what is", "what's", "whats", "what are",
    "what was", "where is", "where's", "when is", "when was", "why is",
    "why do", "why does", "how many", "how much", "how does", "how do",
    "tell me about", "do you know", "can you tell me", "explain",
    "definition of", "meaning of", "search for", "google", "look up",
)


def to_query(text):
    q = text.strip().rstrip("?.!").lower()
    for lead in _LEADERS:
        if q.startswith(lead + " "):
            q = q[len(lead) + 1:]
            break
    # drop a leading "the/a/an"
    q = re.sub(r"^(the|a|an) ", "", q).strip()
    return q or text.strip()


def duckduckgo(query):
    url = ("https://api.duckduckgo.com/?q=" + urllib.parse.quote(query)
           + "&format=json&no_html=1&skip_disambig=1")
    try:
        data = json.loads(_get(url))
    except Exception:
        return None
    if data.get("AbstractText"):
        return _clean(data["AbstractText"])
    if data.get("Answer"):
        return _clean(str(data["Answer"]))
    if data.get("Definition"):
        return _clean(data["Definition"])
    topics = data.get("RelatedTopics") or []
    for t in topics:
        if isinstance(t, dict) and t.get("Text"):
            return _clean(t["Text"])
    return None


def wikipedia(query):
    url = ("https://en.wikipedia.org/api/rest_v1/page/summary/"
           + urllib.parse.quote(query.replace(" ", "_")))
    try:
        data = json.loads(_get(url))
    except Exception:
        return None
    if data.get("type", "").endswith("disambiguation"):
        return None
    extract = data.get("extract")
    return _clean(extract) if extract else None


def log_question(question, answer, source):
    try:
        with open(QLOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M}] ({source}) "
                    f"Q: {question}\n   A: {answer}\n")
    except OSError:
        pass


def answer(question):
    """Return (spoken_answer, source) or (None, None) if nothing found."""
    query = to_query(question)
    for name, fn in (("DuckDuckGo", duckduckgo), ("Wikipedia", wikipedia)):
        try:
            res = fn(query)
        except Exception:
            res = None
        if res and len(res) > 3:
            log_question(question, res, name)
            return res, name
    log_question(question, "(no direct answer — opened web search)", "search")
    return None, None
