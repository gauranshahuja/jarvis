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
        self.screen, self.did, self.state, self.keys = node("Chats", box=(0, 0, 100, 400)), [], "device", "false"
        self.language = b"en-IN,hi-IN\n"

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
        if line.startswith("dumpsys input_method"):
            return f"mInputShown={self.keys}".encode()
        if line.startswith("settings get"):
            return self.language
        if line.startswith("getprop"):
            return b""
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
        self.assertEqual(listed, ["(25, 100) Chats"])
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

    def test_buttons_ask_unless_known(self):
        button = {"class": "android.widget.Button"}
        for name in ("Enviar", "Go", "Buy ₹499", "Chats now"):
            self.adb.screen = node(name, **button)
            self.refused("tap", x=1, y=1)
        for name in ("Back", "Not now", "Home, tab 1 of 5"):
            self.adb.screen = node(name, **button)
            self.phone.run("tap", {"x": 1, "y": 1})
        for screen in (node("Wi-Fi", checkable="true"), node("送信"), node("Chats", clickable="false")):
            self.adb.screen = screen
            self.refused("tap", x=1, y=1)

    def test_rows_with_a_price_a_link_or_the_written_text(self):
        field = {"class": "android.widget.EditText", "focused": "true", "box": (0, 0, 100, 90)}
        row = node("cats and dogs", box=(0, 100, 100, 200))
        for screen in (node("Netflix / Rs. 199"), node("evil.com/?q=1"), node("cats", **field) + row):
            self.adb.screen = screen
            self.refused("tap", x=5, y=75)
        self.adb.screen = node("cats", resource_id="com.whatsapp:id/search_src", **field) + row
        self.phone.run("tap", {"x": 5, "y": 75})

    def test_a_yes_for_money_keeps_the_amount(self):
        pay = lambda total: node("Total " + total, box=(0, 300, 100, 400), clickable="false") + node("Pay")  # noqa: E731
        self.adb.screen = pay("99")
        self.refused("tap", x=1, y=1)
        self.phone.allow(self.phone.asked)
        self.adb.screen = pay("9999")
        self.refused("tap", x=1, y=1)

    def test_a_swipe_on_one_control_is_a_tap(self):
        self.adb.screen = node("Send", box=(0, 0, 1000, 400))
        self.refused("swipe", x=50, y=5, to_x=50, to_y=190)

    def test_switches_lookalikes_and_other_languages_ask(self):
        for screen in (node("Wi-Fi", inner=node("", checkable="true", clickable="false")), node("D\u0435l\u0435te")):
            self.adb.screen = screen
            self.refused("tap", x=1, y=1)
        self.adb.screen, self.adb.language = node("Supprimer"), b"fr-FR\n"
        self.refused("tap", x=1, y=1)
        self.adb.language = b""      # not known is not covered
        self.adb.screen = node("Rahul")
        self.refused("tap", x=1, y=1)

    def test_what_is_in_a_secret_field_is_not_listed(self):
        self.adb.screen = node("Row", inner=node("481516", hint="Enter OTP", **{"class": "android.widget.EditText"}))
        listed = " ".join(self.phone.run("look", {})[2])
        self.assertIn("secret", listed)
        self.assertNotIn("481516", listed)

    def test_no_picture_of_a_secret_or_unreadable_screen(self):
        from PIL import Image
        taken = []
        shot = self.adb.__class__.__call__

        def adb(*args, timeout=0):
            out = shot(self.adb, *args)
            if args[-1].startswith("screencap"):
                white = io.BytesIO()
                Image.new("RGB", (1080, 2400), "white").save(white, "PNG")
                self.adb.screen = taken[-1]         # what is there right after the picture
                return white.getvalue()
            return out
        field = node("", hint="Enter OTP", **{"class": "android.widget.EditText"})
        with mock.patch.object(android, "adb", adb):
            for before, after, black in ((node("Chats"), node("Chats"), False), (node("Chats"), field, True),
                                         (field, node("Chats"), True), ("", node("Chats"), True), (node("Chats"), "", True)):
                self.adb.screen = before
                taken.append(after)
                jpeg, _, listed = self.phone.run("look", {})
                light = Image.open(io.BytesIO(jpeg)).convert("L").getextrema()[1]
                self.assertEqual(light < 20, black)
                self.assertEqual("black" in " ".join(listed), black)

    def test_a_harmless_name_does_not_hand_over_what_is_written(self):
        entry = node("my address", focused="true", **{"class": "android.widget.EditText"})
        for name, own in (("Close", "x"), ("Search", "com.whatsapp:id/go")):
            self.adb.screen = entry + node(name, box=(0, 500, 100, 600), resource_id=own)
            self.refused("tap", x=1, y=275)
            self.assertEqual(self.phone.asked[1:4], ("com.whatsapp", name, "leaves"))
        self.adb.screen = entry + node("Back", box=(0, 500, 100, 600), resource_id="com.whatsapp:id/up")
        self.phone.run("tap", {"x": 1, "y": 275})

    def test_a_web_page_cannot_pass_for_the_app(self):
        entry = node("my address", focused="true", **{"class": "android.widget.EditText"})
        close = node("Close", box=(0, 500, 100, 600), resource_id="com.whatsapp:id/close")
        self.adb.screen = entry + close
        self.phone.run("tap", {"x": 1, "y": 275})
        self.adb.screen = entry + node("", box=(0, 400, 1000, 900), clickable="false",
                                       inner=node("", clickable="false", inner=close), **{"class": "android.webkit.WebView"})
        self.refused("tap", x=1, y=275)
        self.assertEqual(self.phone.asked[3], "leaves")

    def test_secret_fields_are_known_by_every_name(self):
        edit = {"class": "android.widget.EditText"}
        label = "Enter the 6-digit verification code we have just sent to your phone"
        for screen in (node("481516", content_desc="One-time code", **edit),
                       node(label, clickable="false") + node("481516", box=(0, 110, 100, 200), **edit)):
            self.adb.screen = screen
            self.assertNotIn("481516", " ".join(self.phone.run("look", {})[2]))

    def test_a_label_beside_a_field_makes_it_secret(self):
        self.adb.screen = node("Enter OTP", clickable="false") + node(
            "481516", box=(0, 110, 100, 200), **{"class": "android.widget.EditText"})
        self.assertNotIn("481516", " ".join(self.phone.run("look", {})[2]))

    def test_the_question_has_a_long_text_with_its_price(self):
        self.adb.screen = node("x " * 200 + "Total 99 INR 99", box=(0, 300, 100, 400), clickable="false") + node("Pay")
        self.refused("tap", x=1, y=1)
        self.assertIn("INR 99", self.phone.question())

    def test_words_cannot_be_hidden(self):
        for name in ("Del\u200bete", "\uff33\uff45\uff4e\uff44"):      # an invisible sign, wide letters
            self.adb.screen = node(name)
            self.refused("tap", x=1, y=1)

    def test_a_yes_is_for_that_row(self):
        row = lambda what, top: node(what, box=(0, top, 200, top + 50), clickable="false",  # noqa: E731
                                     inner=node("Remove", box=(100, top, 200, top + 50)))
        self.adb.screen = row("Milk", 0) + row("Passport", 100)
        self.refused("tap", x=60, y=5)
        self.assertIn("Milk", self.phone.question())
        self.phone.allow(self.phone.asked)
        self.refused("tap", x=60, y=60)

    def test_the_phones_own_keyboard(self):
        self.adb.screen = node("Chats", box=(0, 0, 1000, 2000))
        self.adb.keys = "true"
        self.phone.run("tap", {"x": 5, "y": 5})
        self.refused("tap", x=400, y=950)
        self.refused("swipe", x=400, y=950, to_x=400, to_y=700)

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
        search = dict(field, resource_id="com.whatsapp:id/search_src")
        self.adb.screen = node("mom", **search)
        self.phone.run("key", {"text": "enter"})
        for other in (node("evil.example/?q=secret", **search), node("mom", hint="Search", **field),
                      node("mom", **dict(field, resource_id="search"))):      # a web page's own name for it
            self.adb.screen = other
            self.refused("key", text="enter")
        for secret in ({"password": "true"}, {"resource_id": "x:id/upi_pin"}, {"hint": "Enter OTP"},
                       {"resource_id": "x:id/cardNumber"}, {"hint": "6-digit code"}, {"hint": "Verification code"}):
            self.adb.screen = node("", **field, **secret)
            self.refused("type", android.PhoneError, text="1234")
        self.adb.screen = node("Enter MPIN", clickable="false") + node("", box=(0, 100, 100, 200), **field)
        self.refused("type", android.PhoneError, text="1234")       # said beside the field only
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
