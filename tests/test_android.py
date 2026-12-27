"""The Android phone, with a made-up adb: no phone is needed or touched."""

import io
import unittest
from unittest import mock

from tests.base import Base, config, reply, text, tool  # first: it sets the data folder
from jarvis.hands import android


def node(name="", box=(0, 0, 100, 100), inner="", **kw):
    kw = {"clickable": "true", "package": "com.whatsapp", **kw}
    a, b, c, d = box
    return (f'<node text="{name}" bounds="[{a},{b}][{c},{d}]" '
            + " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in kw.items()) + f">{inner}</node>")


class Fake:
    """Stands for adb."""

    def __init__(self):
        self.screen, self.did, self.state = node("Chats"), [], "device"

    def __call__(self, *args, timeout=0):
        if args[0] == "devices":
            return f"List of devices attached\nabc\t{self.state}\n".encode()
        line = args[-1]
        if line.startswith("uiautomator"):
            return f"<?xml version='1.0'?><hierarchy>{self.screen}</hierarchy>UI hierchary dumped".encode() \
                if self.screen else b"ERROR: could not get idle state."
        if line.startswith("screencap"):
            from PIL import Image
            out = io.BytesIO()
            Image.new("RGB", (1080, 2400)).save(out, "PNG")
            return out.getvalue()
        if line.startswith("cmd package"):
            return b"  com.whatsapp/.Main\n  com.android.settings/.Settings\n"
        self.did.append(line)
        return b""


class Phone(Base):
    def setUp(self):
        super().setUp()
        self.adb = Fake()
        patch = mock.patch.object(android, "adb", self.adb)
        patch.start()
        self.addCleanup(patch.stop)
        self.phone = android.Phone(self.state.work)
        self.phone.scale = 2

    def refused(self, action, kind=android.NeedsYes, **args):
        before = list(self.adb.did)
        with self.assertRaises(kind):
            self.phone.run(action, args)
        self.assertEqual(self.adb.did, before)

    def test_a_look_and_a_plain_tap(self):
        picture, size, listed = self.phone.run("look", {})
        self.assertEqual(size, (540, 1200))
        self.assertEqual(listed, ["(25, 25) Chats"])
        self.phone.run("tap", {"x": 25, "y": 25})
        self.assertEqual(self.adb.did, ["input tap 50 50"])
        self.assertEqual(self.state.work.where, "phone")

    def test_what_needs_a_yes(self):
        for name in ("Send", "Pay ₹500", "Delete", "Voice call", "Install", "Allow", "Approve", "Log in", "Answer", "Withdraw", "हटाएं", ""):
            self.adb.screen = node(name)
            self.refused("tap", x=1, y=1)
            self.refused("hold", x=1, y=1)
            self.refused("swipe", x=1, y=1, to_x=2, to_y=2)
        self.adb.screen = node("", resource_id="com.x:id/sendButton")
        self.refused("tap", x=1, y=1)
        self.adb.screen = node("", inner=node("Delete chat", clickable="false"))    # its label is inside it
        self.refused("tap", x=1, y=1)
        self.adb.screen = node("", resource_id="com.x:id/fab")      # an icon without a name
        self.refused("tap", x=1, y=1)
        self.adb.screen = ""                    # Android can't say what is there
        self.refused("tap", x=1, y=1)
        self.adb.screen = node("Slide to pay")
        self.refused("swipe", x=1, y=1, to_x=400, to_y=1)
        for name in ("Chats", "Sender names", "Payal", "Bookmarks"):
            self.adb.screen = node(name)
            self.phone.run("tap", {"x": 1, "y": 1})

    def test_swipes(self):
        down, aside = dict(x=1, y=1, to_x=1, to_y=400), dict(x=1, y=1, to_x=400, to_y=1)
        self.phone.run("swipe", down)                       # scrolling asks nothing
        self.refused("swipe", **aside)                      # a row pushed aside may be deleted
        self.adb.screen = node("", clickable="false", box=(0, 0, 2000, 2000))
        self.refused("swipe", x=1, y=1, to_x=5, to_y=5)
        self.adb.screen += node("Slide to pay", box=(100, 0, 300, 100))    # begins beside it
        self.refused("swipe", **aside)
        self.adb.screen = ""
        self.refused("swipe", **down)

    def test_nothing_is_hidden_in_a_question(self):
        field = {"class": "android.widget.EditText", "clickable": "true"}
        long = "a" * 900
        self.adb.screen = node(long + " end", box=(0, 200, 9, 209), **field) + node("x " * 200 + "Send")
        self.refused("tap", x=1, y=1)
        self.assertIn(long + " end", self.phone.question())
        self.phone.allow(self.phone.asked)
        self.adb.screen = self.adb.screen.replace(" end", " END")
        self.refused("tap", x=1, y=1)

    def test_a_yes_is_for_the_same_step_and_the_next_one_only(self):
        field = node("hello", box=(0, 200, 100, 300), **{"class": "android.widget.EditText"})
        self.adb.screen = node("Mom", clickable="false", box=(0, 400, 9, 409)) + field + node("Send")
        self.refused("tap", x=1, y=1)
        asked = self.phone.asked
        self.assertIn("Mom", self.phone.question())
        self.assertIn("hello", self.phone.question())
        self.phone.allow(asked)
        self.phone.run("tap", {"x": 1, "y": 1})
        self.refused("tap", x=1, y=1)                       # used up
        self.phone.allow(self.phone.asked)
        self.adb.screen = self.adb.screen.replace("hello", "goodbye")
        self.refused("tap", x=1, y=1)                       # another text
        self.phone.allow(self.phone.asked)
        self.phone.run("key", {"text": "back"})             # another step in between
        self.refused("tap", x=1, y=1)
        self.phone.run("key", {"text": "home"})
        self.assertIsNone(self.phone.asked)                 # a question goes stale as well

    def test_typing(self):
        field = {"class": "android.widget.EditText", "focused": "true"}
        self.adb.screen = node("", **field)
        self.phone.run("type", {"text": "it's $(reboot); ok"})
        self.assertEqual(self.adb.did, ["input text 'it'\"'\"'s%s$(reboot);%sok'"])
        self.refused("type", android.PhoneError, text="नमस्ते")
        self.refused("type", android.PhoneError, text="a\nb")
        self.refused("key", text="enter")
        self.adb.screen = node("", hint="Search", **field)
        self.phone.run("key", {"text": "enter"})
        for secret in ({"password": "true"}, {"resource_id": "x:id/upi_pin"}, {"hint": "Enter OTP"}):
            self.adb.screen = node("", **field, **secret)
            self.refused("type", android.PhoneError, text="1234")
        self.adb.screen = node("Chats")
        self.refused("type", android.PhoneError, text="x")
        self.adb.screen = node("Send", focused="true")      # a space would press it
        self.refused("type", android.PhoneError, text=" ")
        self.adb.screen = node("", inner=node("Send", focused="true"), **field)
        self.refused("type", android.PhoneError, text=" ")

    def test_apps_and_states(self):
        self.assertEqual(self.phone.run("open_app", {"text": "WhatsApp"}), "Opened com.whatsapp.")
        self.refused("open_app", android.PhoneError, text="nothing; reboot")
        self.adb.state = "unauthorized"
        with self.assertRaisesRegex(android.PhoneError, "allow USB debugging"):
            self.phone.run("look", {})

    def test_a_planted_description_is_not_read(self):
        for bad in (b'<!DOCTYPE x [<!ENTITY a "b">]><hierarchy/>', b"<!DOCTYPE x><a/>", b"<a>" * 90000):
            with mock.patch.object(self.phone, "shell", lambda *a, **k: bad):
                self.assertIsNone(self.phone.controls())

    def test_claude_sends_a_message_only_after_a_yes(self):
        config(anthropic_api_key="k", agent_enabled=True, phone_control=True)
        self.brain.reload_settings()
        agent = self.agent = self.brain.agent
        agent.phone, agent._everything = self.phone, True
        agent.web_search = False
        self.adb.screen = node("Send")
        tap = {"action": "tap", "x": 1, "y": 1}
        self.script(reply("tool_use", tool("phone", **tap), tool("confirm_phone")),   # too early: nothing asked yet
                    reply("tool_use", tool("confirm_phone")),
                    reply("tool_use", tool("phone", **tap)),
                    reply("end_turn", text("Sent, sir.")))
        agent._rules = lambda: "rules"
        agent.messages = [{"role": "user", "content": "x"}]
        agent._told = "rules"
        agent.last_used = 9e12
        agent.run("send it")
        self.assertEqual(self.adb.did, [])
        self.assertIn("Send", agent.question)
        self.brain.handle("yes")
        self.assertEqual(self.adb.did, ["input tap 2 2"])

    def test_paying_takes_two(self):
        from jarvis.mind import policy
        self.assertEqual([policy.times(policy.AGENT_PHONE, k) for k in ("money", "gone", "leaves")], [2, 2, 1])


if __name__ == "__main__":
    unittest.main()
