"""
Keeps Claude API spending under a monthly limit ("monthly_budget_usd", 400).

Before a call: the most that call could cost is added to what is already spent.
If that would pass the limit, the call is not made at all.
After a call: the real cost is worked out from the token counts the API returns,
and written to spend.json.

This counts JARVIS's own calls only. For a second lock that Anthropic enforces,
set the same limit at https://platform.claude.com/spending/spend-limits
"""

import json
import os
import threading
import time

from jarvis.core import load_config
from jarvis.paths import data

SPEND_PATH = data("spend.json")
DEFAULT_LIMIT = 400.0
ALERTS = (50, 80, 95)               # percent

# US dollars per million tokens, from
# https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-26):
# input, 5-minute cache write, 1-hour cache write, cache read, output
PRICES = {
    "claude-fable-5-2": (8, 10, 16, .20, 40),
    "claude-fable-5-1": (10, 12.5, 20, .25, 50),
    "claude-fable-5": (10, 12.5, 20, 1, 50),
    "claude-opus-5-6": (4, 5, 8, .20, 20),
    "claude-opus-5-5": (4, 5, 8, .20, 20),
    "claude-opus-5": (5, 6.25, 10, .50, 25),
    "claude-opus-4-8": (5, 6.25, 10, .50, 25),
    "claude-opus-4-7": (5, 6.25, 10, .50, 25),
    "claude-opus-4-6": (5, 6.25, 10, .50, 25),
    "claude-sonnet-5-6": (2, 2.5, 4, .10, 10),
    "claude-sonnet-5-5": (2, 2.5, 4, .10, 10),
    "claude-sonnet-5": (2, 2.5, 4, .20, 10),
    "claude-sonnet-4-6": (3, 3.75, 6, .30, 15),
    "claude-haiku-5-5": (.10, .125, .20, .01, .50),
    "claude-haiku-4-5": (1, 1.25, 2, .10, 5),
}
HIGHEST = (10, 12.5, 20, 1, 50)     # an unlisted model is counted at this rate
HAIKU_LONG = 100_000                # Haiku 5.5 costs 5x for longer prompts
SEARCH = 0.01                       # one web search
IMAGE_TOKENS = 4784                 # the most one picture can count for
TOOLSET_TOKENS = 5000               # screen control definitions (about 4,520)
SEARCH_TOKENS = 20_000              # room kept for the text a search returns


class BudgetExceeded(Exception):
    pass


def prices(model):
    best = max((m for m in PRICES if model == m or model.startswith(m + "-")),
               key=len, default=None)
    return PRICES.get(best, HIGHEST)


def _attempt(model, u):
    """Cost of one attempt from its token counts."""
    p_in, p_5m, p_1h, p_read, p_out = prices(model)
    plain = u.input_tokens or 0
    read = u.cache_read_input_tokens or 0
    written = u.cache_creation_input_tokens or 0
    hour = getattr(getattr(u, "cache_creation", None),
                   "ephemeral_1h_input_tokens", 0) or 0
    cost = (plain * p_in + (written - hour) * p_5m + hour * p_1h
            + read * p_read + (u.output_tokens or 0) * p_out) / 1e6
    if model.startswith("claude-haiku-5-5") and plain + read + written > HAIKU_LONG:
        cost *= 5
    return cost


def cost(message):
    """What a finished call cost, in dollars."""
    usage = message.usage
    attempts = getattr(usage, "iterations", None) or []
    if attempts:        # every model that ran, a declined first attempt included
        total = sum(_attempt(getattr(a, "model", None) or message.model, a)
                    for a in attempts)
    else:
        total = _attempt(message.model, usage)
    server = getattr(usage, "server_tool_use", None)
    return total + (getattr(server, "web_search_requests", 0) or 0) * SEARCH


def most(model, request):
    """The most a request can cost. Text can never be more tokens than it has
    bytes, so counting bytes errs on the high side."""
    size, pictures = 0, 0

    def walk(x):
        nonlocal size, pictures
        if hasattr(x, "model_dump"):
            x = x.model_dump()
        if isinstance(x, dict):
            if x.get("type") == "image":
                pictures += 1
                return
            for k, v in x.items():
                size += len(k)
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif x is not None:
            size += len(str(x).encode("utf-8"))
    for part in ("system", "tools", "messages"):
        walk(request.get(part))
    searches = 0
    for tool in request.get("tools") or []:
        kind = str(tool.get("type", ""))
        if kind.startswith("web_search"):
            searches += tool.get("max_uses", 5)
        elif kind.startswith("computer_toolset"):
            size += TOOLSET_TOKENS
    tokens_in = size + pictures * IMAGE_TOKENS + searches * SEARCH_TOKENS + 2000
    _, write, hour, _, out = prices(model)
    if "1h" in str(request.get("system")):
        write = hour
    if model.startswith("claude-haiku-5-5"):
        write, out = write * 5, out * 5
    return ((tokens_in * write + request.get("max_tokens", 0) * out) / 1e6
            + searches * SEARCH)


class Budget:
    def __init__(self, path=None):
        self.path = path or SPEND_PATH
        self._lock = threading.RLock()
        self._held = 0.0            # reserved by calls that are running now
        self._alert = None

    @staticmethod
    def month():
        return time.strftime("%Y-%m", time.gmtime())

    @staticmethod
    def limit():
        try:
            return max(0.0, float(load_config().get("monthly_budget_usd",
                                                    DEFAULT_LIMIT)))
        except (TypeError, ValueError):
            return DEFAULT_LIMIT

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            # not knowing what was spent must not mean "nothing was spent"
            raise BudgetExceeded(f"spend.json cannot be read ({e})") from e

    def spent(self):
        with self._lock:
            return float(self._read().get(self.month(), {}).get("usd", 0.0))

    def status(self):
        try:
            return {"spent": round(self.spent(), 2), "limit": self.limit()}
        except BudgetExceeded:
            return {"spent": None, "limit": self.limit()}

    def reserve(self, amount):
        with self._lock:
            if self.spent() + self._held + amount > self.limit():
                raise BudgetExceeded("the monthly limit is reached")
            self._held += amount

    def release(self, amount):
        with self._lock:
            self._held = max(0.0, self._held - amount)

    def add(self, model, usd):
        with self._lock:
            books = self._read()
            m = books.setdefault(self.month(), {"usd": 0.0, "calls": 0, "models": {}})
            before = m["usd"]
            m["usd"] = round(before + usd, 6)
            m["calls"] += 1
            m["models"][model] = round(m["models"].get(model, 0.0) + usd, 6)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(books, f, indent=2)
            os.replace(tmp, self.path)
            limit = self.limit()
            for mark in ALERTS:
                if limit and before < limit * mark / 100 <= m["usd"]:
                    self._alert = mark

    def alert(self):
        """A line to say when a mark was just passed, once."""
        with self._lock:
            mark, self._alert = self._alert, None
        if mark is None:
            return None
        return (f"A note on the budget, sir: {mark} percent of this month's "
                f"{self.limit():.0f} dollars is used.")


BUDGET = Budget()
