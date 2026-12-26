"""
One place for how JARVIS calls the Claude API, shared by brain.py and agent.py.
Every call goes through the monthly budget (budget.py).
"""

from jarvis.mind import budget
from jarvis.mind.budget import BUDGET, BudgetExceeded  # noqa: F401  (for callers)

DEFAULT_MODEL = "claude-opus-5-6"
TIMEOUT = 180               # seconds for one call

# Models where a safety refusal can be retried on another model by the API
_FALLBACK_DEFAULT = ("claude-fable-5-", "claude-mythos-5-", "claude-opus-5",
                     "claude-sonnet-5-")
_FALLBACK_ARRAY = ("claude-fable-5", "claude-mythos-5")

# Offered in Settings. Any other valid model ID in config.json works too.
MODELS = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5",
          "claude-fable-5-2", "claude-fable-5", "claude-opus-4-8",
          "claude-sonnet-4-6", "claude-haiku-4-5")
# Models that accept the current screen control tool, computer_toolset_20260801
_SCREEN = ("claude-fable-5", "claude-mythos-5", "claude-opus-5",
           "claude-opus-4-8", "claude-sonnet-5", "claude-haiku-5-5")


def can_use_screen(model):
    return model.startswith(_SCREEN)


def connect(key):
    import anthropic
    # one retry: a retried call can be billed twice
    return anthropic.Anthropic(api_key=key, timeout=TIMEOUT, max_retries=1)


def create(client, model, effort=None, **kwargs):
    """client.messages.create with the options each model accepts, inside the
    monthly budget. Raises BudgetExceeded instead of calling when it is used up."""
    worst = budget.most(model, kwargs)
    second = model.startswith(_FALLBACK_DEFAULT + _FALLBACK_ARRAY)
    if second:              # a refusal may run the request again elsewhere
        worst += budget.most("claude-opus-4-8", kwargs)
    BUDGET.reserve(worst)
    try:
        message = _send(client, model, effort, kwargs)
        BUDGET.add(message.model, budget.cost(message))
        return message
    except Exception as e:
        if type(e).__name__ in ("APITimeoutError", "APIConnectionError"):
            # it may have run without us seeing the bill: count the most
            BUDGET.add(model, worst)
        raise
    finally:
        BUDGET.release(worst)


def _send(client, model, effort, kwargs):
    # Haiku 4.5 rejects the effort setting
    if effort and not model.startswith("claude-haiku-4-5"):
        kwargs["output_config"] = {"effort": effort}
    if model.startswith(_FALLBACK_DEFAULT):
        return client.beta.messages.create(
            model=model, betas=["server-side-fallback-2026-07-01"],
            fallbacks="default", **kwargs)
    if model.startswith(_FALLBACK_ARRAY):
        return client.beta.messages.create(
            model=model, betas=["server-side-fallback-2026-06-01"],
            fallbacks=[{"model": "claude-opus-4-8"}], **kwargs)
    return client.messages.create(model=model, **kwargs)


def text_of(message):
    return "".join(b.text for b in message.content if b.type == "text").strip()


def sources_of(message):
    """[(title, url)] cited in a reply that used web search, without repeats."""
    found = {}
    for block in message.content:
        for c in getattr(block, "citations", None) or []:
            url = getattr(c, "url", None)
            if url:
                found.setdefault(url, getattr(c, "title", None) or url)
    return [(title, url) for url, title in found.items()]
