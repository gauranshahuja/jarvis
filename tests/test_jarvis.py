"""Policy, budget, Claude's agent, screen control, voice, phone, hologram, setup."""

from tests.base import *  # noqa: F401,F403  (first: it sets up the data folder)
from tests.base import NS, TMP, Base, FakeClaude, config, reply, text, tool, usage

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
from jarvis import paths
from jarvis.mind import agent
from jarvis.mind import brain as brain_module
from jarvis.ui import phone as bridge
from jarvis.mind import budget
from jarvis.mind import claude_api
from tools import connector
from jarvis import core
from jarvis.ui import hologram as holo
from tools import install
from jarvis.mind import memory
from jarvis.mind import policy
from jarvis.hands import screen


class Policy(unittest.TestCase):
    def test_what_deletes_asks_twice(self):
        twice = ["remove-item c:\\x", "del a.txt", "rm -rf /srv/x", "docker system prune",
                 "mysql -e 'drop table users'", "find . -name '*.log' -delete",
                 "clear-recyclebin -force", "[io.file]::delete('a')", "format d:"]
        once = ["docker run --rm hello", "stop-computer", "git commit -m x",
                "systemctl restart nginx", "npm run format-code"]
        for commands, times in ((twice, 2), (once, 1)):
            for c in commands:
                self.assertEqual(policy.decide(policy.AGENT_SHELL, c), policy.ASK, c)
                self.assertEqual(policy.times(policy.AGENT_SHELL, c), times, c)
        for c in ("get-childitem", "get-process | format-table", "get-date -format yyyy"):
            self.assertEqual(policy.decide(policy.AGENT_SHELL, c), policy.ALLOW, c)
        self.assertEqual(policy.decide(policy.AGENT_SCREEN, "left_click"), policy.ALLOW)
        self.assertEqual(policy.decide(policy.AGENT_DELETE, "a file"), policy.ASK)
        self.assertEqual(policy.decide(policy.REMOTE_COMMAND, "shutdown", True), policy.ALLOW)


class Money(Base):
    def test_cost_matches_the_price_list(self):
        m = reply("end_turn", u=usage(1_000_000, 1_000_000, 1_000_000, 1_000_000, 100))
        self.assertAlmostEqual(budget.cost(m), 4 + 20 + .20 + 5 + 1)
        # a refused first attempt is billed too, at its own model's price
        m = reply("end_turn", model="claude-opus-4-8", u=usage(1, 1, iterations=[
            NS(model="claude-opus-5-6", **vars(usage(1_000_000, 0))),
            NS(model="claude-opus-4-8", **vars(usage(1_000_000, 0)))]))
        self.assertAlmostEqual(budget.cost(m), 4 + 5)
        long = reply("end_turn", model="claude-haiku-5-5", u=usage(200_000, 0))
        self.assertAlmostEqual(budget.cost(long), .10)
        self.assertEqual(budget.prices("claude-something-new"), budget.HIGHEST)
        self.assertEqual(budget.prices("claude-opus-5-6-20260901")[0], 4)

    def test_estimate_is_never_below_the_real_cost(self):
        request = {"system": "नमस्ते " * 500, "max_tokens": 8000, "tools": [],
                   "messages": [{"role": "user", "content": [
                       {"type": "image", "source": {"data": "x" * 200_000}}]}]}
        guess = budget.most("claude-opus-5-6", request)
        real = budget._attempt("claude-opus-5-6", usage(0, 8000, 0, 4784 + 3500))
        self.assertGreater(guess, real)
        self.assertLess(guess, 1)       # the picture's bytes are not counted as text

    def test_no_call_past_the_limit(self):
        budget.BUDGET.add("claude-opus-5-6", 399.95)
        client = self.script(reply("end_turn", text("hello")))
        self.assertFalse(self.agent.run("say hello to me"))     # somebody else answers
        self.assertEqual((client.sent, self.agent.messages), ([], []))

    def test_unreadable_record_stops_calls(self):
        with open(budget.SPEND_PATH, "w") as f:
            f.write("{broken")
        client = self.script(reply("end_turn", text("hello")))
        self.agent.run("say hello to me")
        self.assertEqual(client.sent, [])
        self.assertIsNone(budget.BUDGET.status()["spent"])

    def test_lost_answer_counts_as_the_most(self):
        class APITimeoutError(Exception):
            pass
        self.script(APITimeoutError())
        self.assertFalse(self.agent.run("say hello to me"))
        self.assertGreater(budget.BUDGET.spent(), .1)

    def test_alert_once(self):
        budget.BUDGET.add("m", 199)
        self.assertIsNone(budget.BUDGET.alert())
        budget.BUDGET.add("m", 2)
        self.assertIn("50 percent", budget.BUDGET.alert())
        self.assertIsNone(budget.BUDGET.alert())

    def test_one_request_asks_before_it_gets_dear(self):
        dear = usage(0, 160_000)        # 3.20 dollars
        client = self.script(
            reply("tool_use", tool("jarvis_skill", command="what is 2 plus 2"), u=dear),
            reply("end_turn", text("Four, sir.")))
        self.agent.run("work this out for me")
        self.assertTrue(self.agent.pending)
        self.assertIn("3.20 dollars so far", self.spoken()[-1])
        self.brain.handle("yes")
        self.assertEqual(self.spoken()[-1], "Four, sir.")
        self.assertEqual(len(client.sent), 2)

    def test_spending_skill(self):
        budget.BUDGET.add("m", 12.5)
        self.brain.handle("how much have I spent")
        self.assertIn("12.50 of 400 dollars", self.spoken()[-1])


class Requests(Base):
    def test_options_per_model(self):
        for model, beta, effort in (("claude-opus-5-6", True, True),
                                    ("claude-fable-5", True, True),
                                    ("claude-opus-4-8", False, True),
                                    ("claude-haiku-4-5", False, False)):
            c = FakeClaude(reply("end_turn", text("x"), model=model))
            claude_api.create(c, model, effort="low", max_tokens=10, messages=[])
            self.assertEqual("fallbacks" in c.sent[0], beta, model)
            self.assertEqual("output_config" in c.sent[0], effort, model)
        self.assertFalse(claude_api.can_use_screen("claude-haiku-4-5"))
        self.assertFalse(claude_api.can_use_screen("claude-sonnet-4-6"))
        self.assertTrue(claude_api.can_use_screen("claude-sonnet-5-6"))

    def test_real_sdk_accepts_the_request(self):
        """The installed SDK builds our exact request; only the network is faked."""
        import anthropic
        import httpx2
        seen = {}

        def answer(request):
            seen.update(json.loads(request.content), beta=request.headers.get("anthropic-beta"))
            return httpx2.Response(200, json={
                "id": "msg_1", "type": "message", "role": "assistant",
                "model": "claude-opus-5-6", "stop_reason": "end_turn", "stop_sequence": None,
                "content": [{"type": "text", "text": "Good evening, sir."}],
                "usage": {"input_tokens": 1000, "output_tokens": 100,
                          "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}})
        self.agent._client = anthropic.Anthropic(
            api_key="test", http_client=anthropic.DefaultHttpxClient(
                transport=httpx2.MockTransport(answer)))
        self.agent._rules, rules = (lambda: setattr(self.agent, '_everything', True) or rules()), self.agent._rules
        self.agent.run("say good evening")
        self.assertEqual(self.spoken()[-1], "Good evening, sir.")
        self.assertEqual(seen["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", seen["beta"])
        kinds = [t.get("type") or t["name"] for t in seen["tools"]]
        self.assertIn("computer_toolset_20260801", kinds)
        self.assertIn("web_search_20260318", kinds)
        self.assertAlmostEqual(budget.BUDGET.spent(), .006)


class Agent(Base):
    def results(self, n=-1):
        return [m for m in self.agent.messages if m["role"] == "user"
                and isinstance(m["content"], list)][n]["content"]

    def test_delete_needs_two_yes(self):
        ran = []
        self.agent._run_shell = lambda c: (ran.append(c) or "exit code 0", False)
        self.script(reply("tool_use", tool("run_powershell", command="Remove-Item x",
                                           reason="tidy up")),
                    reply("end_turn", text("Gone, sir.")))
        self.agent.run("clean that up please")
        self.brain.handle("yes")
        self.assertEqual(ran, [])
        self.brain.handle("haan")
        self.assertEqual(ran, ["Remove-Item x"])

    def test_no_means_no(self):
        ran = []
        self.agent._run_shell = lambda c: (ran.append(c) or "", False)
        self.script(reply("tool_use", tool("run_powershell", command="del x", reason="r")),
                    reply("end_turn", text("Left alone.")))
        self.agent.run("clean that up please")
        self.brain.handle("no")
        self.assertEqual(ran, [])
        self.assertEqual(self.results()[0]["content"], "The user declined this action.")

    def test_long_search_continues_and_sources_are_kept(self):
        cite = NS(url="https://example.com/a", title="A page")
        c = self.script(reply("pause_turn", text("...")),
                        reply("end_turn", text("It is so.", [cite, cite])))
        self.agent.run("look this up for me")
        self.assertEqual(len(c.sent), 2)
        self.assertEqual(c.sent[1]["messages"][-1]["role"], "assistant")
        self.assertEqual(self.state.sources, [("A page", "https://example.com/a")])

    def test_dear_tools_come_only_when_asked_for(self):
        c = self.script(reply("end_turn", text("Tokyo, sir.")),
                        reply("tool_use", tool("more_tools")),
                        reply("end_turn", text("Version ten, sir.")))
        self.agent.run("what is the capital of japan")
        self.agent.run("what is the latest version of kicad")
        kinds = [{t.get("type") or t["name"] for t in sent["tools"]} for sent in c.sent]
        self.assertIn("more_tools", kinds[0])
        self.assertFalse(any(k.startswith("web_search") for k in kinds[1]))
        self.assertTrue(any(k.startswith("web_search") for k in kinds[2]))
        self.assertNotIn("more_tools", kinds[2])
        told = c.sent[2]["messages"]
        self.assertEqual(len(told), 1)              # told again, nothing lost
        for part in ("capital of japan", "Tokyo, sir.", "latest version of kicad"):
            self.assertIn(part, str(told[0]["content"]))
        self.assertEqual(self.spoken()[-1], "Version ten, sir.")

    def test_the_cheapest_model_decides_who_was_meant(self):
        for answer, asked in (("No", 1), ("Yes", 2)):
            c = self.script(reply("end_turn", text(answer)), reply("end_turn", text("Paris, sir.")))
            by = self.brain.handle("and what about france", "", False)
            self.assertEqual((len(c.sent), by), (asked, "nobody" if asked == 1 else "claude"))
            self.assertEqual(c.sent[0]["model"], "claude-haiku-5-5")
        c = self.script(reply("end_turn", text("Paris, sir.")))
        self.brain.handle("what is the capital of france")      # named: no question
        self.assertEqual(len(c.sent), 1)

    def test_memory_reaches_the_next_conversation(self):
        self.script(reply("tool_use", tool("remember", fact="The user likes masala chai.")),
                    reply("end_turn", text("Noted.")))
        self.brain.handle("remember that I like masala chai")
        self.agent.last_used = 0
        c = self.script(reply("end_turn", text("Chai, sir?")))
        self.agent.run("what should I drink now")
        self.assertIn("masala chai", str(c.sent[0]["messages"]))
        self.assertEqual(memory.Memory().remove("the user likes masala chai.")[1], False)
        self.assertEqual(memory.Memory().facts(), [])

    def test_stop_ends_the_work(self):
        def during():
            self.brain.interrupt()
            return reply("tool_use", tool("run_powershell", command="echo x", reason="r"))
        ran = []
        self.agent._run_shell = lambda c: (ran.append(c) or "", False)
        self.script(during)
        self.agent.run("do a long thing for me")
        self.assertEqual((ran, self.agent.messages), ([], []))

    def test_routing(self):
        seen = []
        self.agent.run = lambda t, *a: seen.append(t) or True
        for t in ("open the invoice and tell me the total", "how does a battery work"):
            self.brain.handle(t)
        self.brain.handle("what is 15 percent of 2000")
        self.assertEqual(len(seen), 2)
        self.assertEqual(self.state.reply, "300.")


class ScreenControl(Base):
    """The display is a fake 1920x1080 picture and input goes into a list."""

    def setUp(self):
        super().setUp()
        from PIL import Image
        self.sent, self.at = [], [.5, .5]
        self.window = "Notepad"
        self.keep = (screen._send, screen.front_window_class, screen.SETTLE)

        def send(*events):
            for e in events:
                if e.type == 0 and e.u.mi.flags & screen.MOVE:
                    self.at[:] = [e.u.mi.dx / 65535, e.u.mi.dy / 65535]
                self.sent.append(e)
        screen._send, screen.SETTLE = send, 0
        screen.front_window_class = lambda: self.window
        s = self.s = self.agent.screen
        s._grab = lambda: Image.new("RGB", (1920, 1080), "#445566")
        s._cursor = lambda: tuple(self.at)

    def tearDown(self):
        screen._send, screen.front_window_class, screen.SETTLE = self.keep

    def keys(self):
        return [(e.u.ki.vk, bool(e.u.ki.flags & screen.KEY_UP)) for e in self.sent if e.type == 1]

    def test_picture_size_and_click_position(self):
        self.s.run("screenshot", {})
        w, h = self.s.size
        self.assertLessEqual(max(w, h), 1568)
        self.assertLessEqual(-(-w // 28) * -(-h // 28), 4784)
        self.s.run("left_click", {"coordinate": [w / 2, h / 4]})
        self.assertAlmostEqual(self.at[0], .5, delta=.001)
        self.assertAlmostEqual(self.at[1], .25, delta=.001)
        with self.assertRaises(ValueError):
            self.s.run("left_click", {"coordinate": [w + 5, 5]})
        zoomed = self.s.run("zoom", {"region": [0, 0, 100, 50]})
        self.assertEqual(zoomed[0]["type"], "image")

    def test_keys(self):
        self.assertEqual(screen.parse_keys("ctrl+shift+Escape"), [0x11, 0x10, 0x1B])
        self.assertEqual(screen.parse_keys("Page_Down"), [0x22])
        self.assertEqual(screen.parse_keys("F5"), [0x74])
        self.assertEqual(screen.parse_keys("ctrl+a"), [0x11, 0x41])
        with self.assertRaises(ValueError):
            screen.parse_keys("hyperdrive")
        self.s.run("key", {"text": "ctrl+s"})
        down = [(0x11, False), (0x53, False)]
        self.assertEqual(self.keys(), down + [(0x53, True), (0x11, True)])

    def test_typing_any_language(self):
        self.s.run("type", {"text": "चाय\n₹5"})
        codes = [e.u.ki.scan for e in self.sent if e.u.ki.flags & screen.KEY_UNICODE
                 and not e.u.ki.flags & screen.KEY_UP]
        self.assertEqual("".join(map(chr, codes)), "चाय₹5")
        self.assertIn((0x0D, False), self.keys())

    def test_moving_the_mouse_stops_him(self):
        def grab_mouse():
            self.at[:] = [.9, .9]
            return reply("tool_use", tool("type", _set="computer", text="secret"))
        self.script(reply("tool_use", tool("screenshot", "a", "computer"),
                          tool("left_click", "b", "computer", coordinate=[10, 10])), grab_mouse)
        self.agent.run("fill in the form for me")
        self.assertIn("The mouse is yours", self.spoken()[-1])
        self.assertEqual(self.keys(), [])
        self.assertFalse(self.state.work.active)

    def test_delete_key(self):
        self.window = "CabinetWClass"
        with self.assertRaises(screen.DeleteNotApproved):
            self.s.run("key", {"text": "Delete"})
        self.window = "Notepad"
        self.s.run("key", {"text": "Delete"})           # editing text is fine
        with self.assertRaises(screen.DeleteNotApproved):
            self.s.run("key", {"text": "shift+Delete"})
        self.s.allow_delete()
        self.s.run("key", {"text": "shift+Delete"})

    def test_confirm_delete_unlocks_it_after_two_yes(self):
        self.window = "CabinetWClass"
        self.script(reply("tool_use", tool("confirm_delete", what="the old invoice")),
                    reply("tool_use", tool("key", "k", "computer", text="Delete")),
                    reply("end_turn", text("Deleted, sir.")))
        self.agent.run("delete the old invoice on my desktop")
        self.assertIn("delete the old invoice", self.spoken()[-1])
        self.brain.handle("yes")
        self.assertEqual(self.keys(), [])
        self.brain.handle("yes")
        self.assertIn((0x2E, False), self.keys())

    def test_batch_rules(self):
        c = self.script(
            reply("tool_use", tool("screenshot", "a", "computer"),
                  tool("left_click", "b", "computer", coordinate=[9999, 1]),
                  tool("type", "c", "computer", text="never")),
            reply("tool_use", tool("left_click", "d", "computer", coordinate=[5, 5])),
            reply("end_turn", text("Done, sir.")))
        self.agent.run("click the button for me")
        first = c.sent[1]["messages"][-1]["content"]
        self.assertEqual([r["tool_use_id"] for r in first], ["a", "b", "c"])
        self.assertTrue(all(r["toolset_name"] == "computer" for r in first))
        self.assertTrue(first[1]["is_error"])
        self.assertEqual(first[2]["content"], agent.HALTED)
        self.assertEqual(self.keys(), [])
        second = c.sent[2]["messages"][-1]["content"]   # ends with a look
        self.assertEqual([p["type"] for p in second[0]["content"]], ["text", "image"])

    def test_the_ui_follows_the_work(self):
        during = []

        def step():
            during.append(holo.Hologram(self.state, self.brain).snapshot()["work"])
            return reply("end_turn", text("Done."))
        self.script(reply("tool_use", tool("screenshot", "a", "computer"),
                          tool("left_click", "b", "computer", coordinate=[10, 10])), step)
        self.agent.run("press that button for me")
        self.assertTrue(during[0]["active"])
        self.assertEqual(during[0]["steps"], ["Looking at the screen", "Click"])
        self.assertAlmostEqual(during[0]["mark"][0], 10.5 / self.s.size[0])
        self.assertTrue(self.state.work.picture.startswith(b"\xff\xd8"))
        self.assertFalse(self.state.work.active)
        json.dumps(during)

    def test_can_be_switched_off(self):
        config(agent_enabled=True, anthropic_api_key="t", screen_control=False)
        self.brain.reload_settings()
        names = [t.get("type") or t["name"] for t in self.brain.agent._tools()]
        self.assertNotIn("computer_toolset_20260801", names)


class Voice(Base):
    def test_speech_can_be_cut_off_and_never_goes_mute(self):
        from jarvis.voice import neural as neuralvoice
        written = []

        class Stream:
            def __init__(self, **k): self.aborted = False
            def start(self): pass
            def write(self, b): written.append(len(b)); time.sleep(.005)
            def stop(self): pass
            def abort(self): written.append("cut")
            def close(self): pass
        chunk = NS(sample_rate=1000, audio_int16_bytes=b"\0" * 20_000)
        model = NS(synthesize=lambda t, syn_config=None: iter([chunk, chunk]))
        fake = types.ModuleType("sounddevice")
        fake.RawOutputStream = Stream
        old, sys.modules["sounddevice"] = sys.modules.get("sounddevice"), fake
        try:
            v = neuralvoice.NeuralVoice(model)
            cut = threading.Event()
            threading.Timer(.05, cut.set).start()
            v.speak("One. Two.", "en", 172, cut)
            self.assertEqual(written[-1], "cut")
            self.assertLess(len(written), 60)
        finally:
            if old:
                sys.modules["sounddevice"] = old
            else:
                del sys.modules["sounddevice"]


class Network(Base):
    def setUp(self):
        super().setUp()
        config(agent_enabled=True, anthropic_api_key="t", bridge_enabled=True,
               bridge_host="127.0.0.1", bridge_port=0)
        real = bridge.ThreadingHTTPServer
        made = []
        bridge.ThreadingHTTPServer = lambda *a: made.append(real(*a)) or made[0]
        self.bridge = bridge.start(self.brain, self.state)
        bridge.ThreadingHTTPServer = real
        self.server = made[0]
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def call(self, path, body=None, **headers):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_phone(self):
        key = {"X-Jarvis-Token": self.bridge.token}
        self.assertEqual(self.call("/")[0], 200)
        self.assertEqual(self.call("/command", {"text": "x"}, **{"X-Jarvis-Token": "no"})[0], 401)
        # the other computers' token must not command this laptop
        self.assertEqual(self.call("/command", {"text": "x"},
                                   **{"X-Jarvis-Token": self.bridge.device_token})[0], 401)
        code, body = self.call("/command", {"text": "what is 15 percent of 2000"}, **key)
        self.assertEqual(json.loads(body)["replies"], ["300."])
        self.assertTrue(self.voice.q.empty())       # not spoken on the laptop
        ping = json.loads(self.call("/ping", **key)[1])
        self.assertEqual(ping["budget"]["limit"], 400)
        self.assertEqual(self.call("/screen")[0], 401)
        self.assertEqual(self.call("/screen", **key)[0], 404)
        self.state.work.picture = b"\xff\xd8jpeg"
        self.assertEqual(self.call("/screen", **key), (200, b"\xff\xd8jpeg"))

    def test_another_computer(self):
        """The real connector joins over HTTP and really runs a command."""
        connector.CONFIG = os.path.join(TMP, "connector.json")
        with open(connector.CONFIG, "w") as f:
            json.dump({"url": self.url, "token": self.bridge.device_token,
                       "name": "Office PC", "key": "k" * 40}, f)
        connector.print = lambda *a, **k: None
        threading.Thread(target=connector.main, daemon=True).start()
        end = time.time() + 10
        while "office pc" not in self.bridge.hub.online() and time.time() < end:
            time.sleep(.05)
        echo = "Write-Output hello-from-there" if os.name == "nt" else "echo hello-from-there"
        self.assertIs(self.agent.hub, self.bridge.hub)
        self.assertEqual(self.agent._run_device("Office PC", echo),
                         ("exit code 0\nhello-from-there", False))
        message, failed = self.agent._run_device("moon base", echo)
        self.assertTrue(failed)
        self.assertIn("office pc", message)

    def test_unanswered_job_is_withdrawn(self):
        hub = self.bridge.hub
        hub.poll("slow", "Linux", wait=0)
        with self.assertRaises(TimeoutError) as e:
            hub.run("slow", "echo x", timeout=-9.8)
        self.assertIn("was not run", str(e.exception))
        self.assertIsNone(hub.poll("slow", "Linux", wait=0))


class HologramServer(Base):
    def test_serves_only_its_own_files_to_this_pc(self):
        holo.MODELS = os.path.join(TMP, "models")
        os.makedirs(holo.MODELS, exist_ok=True)
        with open(os.path.join(holo.MODELS, "case.stl"), "wb") as f:
            f.write(b"solid")
        h = holo.Hologram(self.state, self.brain, port=0)
        h.start()

        def get(path, host="127.0.0.1"):
            req = urllib.request.Request(h.url.rstrip("/") + path, headers={"Host": host})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, b""
        state = json.loads(get("/state")[1])
        self.assertEqual(state["models"], ["case.stl"])
        self.assertEqual(state["budget"]["limit"], 400)
        self.assertEqual(get("/state", "evil.example")[0], 403)
        self.assertEqual(get("/models/case.stl")[0], 200)
        self.assertEqual(get("/hands.js")[0], 200)
        self.assertEqual(get("/film.js")[0], 200)
        for bad in ("/models/..%2f..%2fconfig.json", "/config.json",
                    "/vendor/..%2f..%2fholo.py", "/screen.jpg"):
            self.assertEqual(get(bad)[0], 404, bad)


class Setup(unittest.TestCase):
    def test_file_list(self):
        for name, url, digest, size in install.FILES + install.MODELS:
            self.assertTrue(url.startswith("https://"), name)
            self.assertIn(len(digest), (32, 64), name)
            self.assertGreater(size, 0)
        self.assertIn(holo.THREE, install.THREE)
        self.assertIn(holo.TASKS_VISION, install.VISION)

    def test_damaged_download_is_refused(self):
        source = os.path.join(TMP, "source.bin")
        with open(source, "wb") as f:
            f.write(b"not the file")
        target = os.path.join(TMP, "target.bin")
        with self.assertRaises(RuntimeError):
            install.fetch("file:///" + source.replace("\\", "/"), target, "0" * 64, 12)
        self.assertEqual([n for n in os.listdir(TMP) if n.startswith("target")], [])

    def test_unpack_drops_the_top_folder(self):
        import zipfile
        archive = os.path.join(TMP, "m.zip")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("vosk-model/conf/model.conf", "x")
        old, install.HERE = install.HERE, TMP
        try:
            install.unpack(archive, os.path.join(TMP, "unpacked"))
        finally:
            install.HERE = old
        self.assertTrue(os.path.exists(os.path.join(TMP, "unpacked", "conf", "model.conf")))


class SpokenAudio(unittest.TestCase):
    def test_wav(self):
        from jarvis.voice import neural as neuralvoice
        chunk = NS(sample_rate=22050, audio_int16_bytes=b"\0\0" * 100)
        v = neuralvoice.NeuralVoice(NS(synthesize=lambda t, syn_config=None: iter([chunk])))
        with wave.open(io.BytesIO(v.wav("x", "en", 172))) as w:
            self.assertEqual(w.getframerate(), 22050)


if __name__ == "__main__":
    unittest.main()
