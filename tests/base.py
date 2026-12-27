"""
Shared by all tests: a throw-away data folder, a scripted Claude, a silent voice.
No microphone, API key or internet is needed, and the real mouse, keyboard,
settings and spending record are never touched.

    .venv\\Scripts\\python.exe -m unittest discover -s tests -t .
"""

import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
import wave
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jarvis import paths  # noqa: E402

TMP = tempfile.mkdtemp(prefix="jarvis-test-")
paths.DATA_DIR = TMP            # before anything else reads it

from jarvis.mind import agent  # noqa: E402
from jarvis.mind import brain as brain_module  # noqa: E402
from jarvis.ui import phone as bridge  # noqa: E402
from jarvis.mind import budget  # noqa: E402
from jarvis.mind import claude_api  # noqa: E402
from tools import connector  # noqa: E402
from jarvis import core  # noqa: E402
from jarvis.ui import hologram as holo  # noqa: E402
from tools import install  # noqa: E402
from jarvis.mind import memory  # noqa: E402
from jarvis.mind import policy  # noqa: E402
from jarvis.hands import screen  # noqa: E402

screen.name_at = lambda point=None: ""     # never ask the real screen
screen.typed_text = lambda: ""
screen.typed_field = lambda: (1,)


def config(**values):
    core.save_config(values)


def usage(i=0, o=0, read=0, write=0, searches=0, iterations=None):
    return NS(input_tokens=i, output_tokens=o, cache_read_input_tokens=read,
              cache_creation_input_tokens=write, cache_creation=None,
              iterations=iterations, server_tool_use=NS(web_search_requests=searches))


def reply(stop, *content, model="claude-opus-5-6", u=None):
    return NS(stop_reason=stop, content=list(content), model=model,
              usage=u or usage(1000, 100))


def text(t, citations=None):
    return NS(type="text", text=t, citations=citations)


def tool(_name, _id="t1", _set=None, **args):
    return NS(type="tool_use", id=_id, name=_name, input=args, toolset_name=_set)


class FakeClaude:
    """Answers from a script and records what it was sent."""

    def __init__(self, *script):
        self.script, self.sent = list(script), []
        self.messages = NS(create=self.create)
        self.beta = NS(messages=self.messages)

    def create(self, **kw):
        kw["messages"] = list(kw["messages"])
        self.sent.append(kw)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step() if callable(step) else step


class Base(unittest.TestCase):
    def setUp(self):
        for name in os.listdir(TMP):
            if name.endswith(".json") and name != "appcache.json":
                os.remove(os.path.join(TMP, name))
        config(agent_enabled=True, anthropic_api_key="test")
        self.state = core.State()
        self.said = []
        real_loop, core.Voice._loop = core.Voice._loop, lambda s: None
        self.voice = core.Voice(self.state)
        core.Voice._loop = real_loop
        self.brain = brain_module.Brain(self.voice, self.state)
        self.agent = self.brain.agent

    def spoken(self):
        out = []
        while not self.voice.q.empty():
            out.append(self.voice.q.get()[0])
        return out

    def script(self, *steps):
        self.agent._client = FakeClaude(*steps)
        return self.agent._client
