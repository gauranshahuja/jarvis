"""Mistakes that were made once: each has a test, so that it stays fixed."""

import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from tests.base import TMP, Base, install, reply, screen, text, tool

from jarvis import paths
from jarvis.core import parse_duration, parse_number, tokens
from jarvis.ears import listen
from jarvis.mind import brain as brain_module
from jarvis.mind import router
from jarvis.mind.agent import agreed


class Power(Base):
    """Shutting down needs a real yes, soon after the question."""

    def setUp(self):
        super().setUp()
        self.agent.enabled = False
        self.brain.chat.answer = lambda t: None
        self.ran = []
        patch = mock.patch.object(brain_module, "subprocess",
                                  NS(Popen=lambda a, **k: self.ran.append(a)))
        patch.start()
        self.addCleanup(patch.stop)

    def test_yes(self):
        for ask, args in (("shutdown", ["/s", "/t", "5"]), ("restart", ["/r", "/t", "5"]),
                          ("sign out", ["/l"]), ("log off", ["/l"])):
            self.ran.clear()
            self.brain.handle(ask)
            self.assertEqual(self.ran, [], ask)
            self.brain.handle("yes please")
            self.assertEqual(self.ran, [["shutdown", *args]], ask)

    def test_anything_else_is_no(self):
        for answer in ("no", "no i am not sure", "i'm not sure", "yeah that was a great match"):
            self.brain.handle("shutdown")
            self.brain.handle(answer)
            self.assertEqual((self.ran, self.brain.ctx.pending), ([], None), answer)

    def test_cancel_and_stop_close_the_question(self):
        ears = listen.Ears(self.brain, self.state)
        for word in ("cancel", "stop"):
            self.brain.handle("shutdown")
            ears.words = NS(hear=lambda pcm: "Jarvis, " + word, sure=0)
            ears.understand(b"\1\0" * 4000, True, .1)
            while not ears.commands.empty():
                self.brain.handle(*ears.commands.get())
            self.assertIsNone(self.brain.ctx.pending, word)
            self.brain.handle("yes")
        self.brain.handle("shutdown")
        self.brain.interrupt()
        self.assertIsNone(self.brain.ctx.pending)
        self.assertEqual(self.ran, [])

    def test_the_question_runs_out(self):
        self.brain.handle("shutdown")
        self.assertTrue(self.brain.asking)
        late = time.time() + brain_module.CONFIRM_SECONDS + 1
        with mock.patch.object(brain_module.time, "time", lambda: late):
            self.assertFalse(self.brain.asking)
        self.assertEqual(self.ran, [])

    def test_what_a_yes_is(self):
        for t in ("yes", "yeah sure", "haan", "yes shut down the computer", "yes delete the old file"):
            self.assertTrue(agreed(tokens(t)), t)
        for t in ("", "no", "yes no wait", "not sure", "don't", "sure don't", "yeah that was a great match"):
            self.assertFalse(agreed(tokens(t)), t)


class Approval(Base):
    def test_not_sure_does_not_delete(self):
        ran = []
        self.agent._run_shell = lambda c: (ran.append(c) or "", False)
        self.script(reply("tool_use", tool("run_powershell", command="del x", reason="r")),
                    reply("end_turn", text("Left alone.")))
        self.agent.run("clean that up please")
        self.brain.handle("no i am not sure")
        self.assertEqual(ran, [])
        self.assertFalse(self.agent.pending)

    def test_english_again_after_hindi(self):
        c = self.script(*[reply("end_turn", text("ok"))] * 3)
        self.state.lang = "hi"
        self.agent.run("a")
        self.state.lang = "en"
        self.agent.run("b")
        self.agent.run("c")
        told = ["Hinglish" in s["system"][0]["text"] for s in c.sent]
        self.assertEqual(told, [True, False, False])
        self.assertEqual(len(c.sent[2]["messages"]), 3)     # the talk itself carries on


class Skills(Base):
    def setUp(self):
        super().setUp()
        self.agent.enabled = False
        self.brain.chat.answer = lambda t: None
        self.set, self.cleared = [], []
        self.brain.ctx.reminders = NS(add=lambda s, label, human: self.set.append((s, label)),
                                      pending_count=lambda: 2,
                                      clear=lambda: self.cleared.append(1))

    def test_timers(self):
        for t, want in {
                "set a timer for ten minutes": (600, ""), "set a timer for 10 minutes": (600, ""),
                "set a timer for forty minutes": (2400, ""), "30 sec timer": (30, ""),
                "1 ghante ka timer lagao": (3600, ""), "set a timer for half an hour": (1800, ""),
                "set a timer for twenty five minutes": (1500, ""),
                "set a timer for an hour and a half": (5400, ""),
                "set a timer for 5 minutes and 30 seconds": (330, ""),
                "set a second timer for 5 minutes": (300, ""),
                "remind me to call mom in ten minutes": (600, "call mom"),
                "remind me in 10 minutes to call mom": (600, "call mom"),
                "remind me in 10 minutes to cancel the order": (600, "cancel the order")}.items():
            self.set.clear()
            self.brain.handle(t)
            self.assertEqual(self.set, [want], t)
        self.assertEqual(self.cleared, [])

    def test_cancelling_timers(self):
        for n, t in enumerate(("cancel timer", "clear reminders", "cancel the 5 minute timer"), 1):
            self.brain.handle(t)
            self.assertEqual((len(self.cleared), self.set), (n, []), t)

    def test_lengths_and_numbers(self):
        self.assertEqual(parse_duration("1 hour 30 minutes")[:2], (5400, "1 hour 30 minutes"))
        self.assertEqual(parse_duration("one and a half hours")[0], 5400)
        self.assertEqual(parse_duration("remind me to take a 5 minute break in 1 hour")[0], 3600)
        self.assertIsNone(parse_duration("wake me up at seven"))
        self.assertEqual([parse_number(t) for t in ("forty", "one hundred twenty five", "2.5", "to a")],
                         [40, 125, 2.5, None])

    def test_notes_about_reading_are_kept(self):
        path = os.path.join(TMP, "notes.txt")
        for t in ("buy bread", "read chapter five"):
            self.brain.handle("take a note " + t)
            with open(path, encoding="utf-8") as f:
                self.assertIn(t, f.read())
        self.brain.handle("read my notes")
        self.assertIn("buy bread", self.spoken()[-1])
        os.remove(path)

    def test_the_time_today_is_a_time(self):
        for t, start in {"what time is it today": "It is", "what day is it today": "Today is",
                         "what is today's date": "Today is"}.items():
            self.brain.handle(t)
            self.assertTrue(self.spoken()[-1].startswith(start), t)

    def test_a_missing_hand_trackpad_is_explained(self):
        with mock.patch("jarvis.skills.builtin._launch_project", lambda *a: False):
            self.brain.handle("open trackpad")
        self.assertIn("isn't installed", self.spoken()[-1])

    def test_sign_out_is_a_command(self):
        for t in ("sign out", "log off"):
            self.assertEqual(router.plan(self.brain.skills, t)[0][0].name, "system")


class Surroundings(Base):
    def test_no_microphone_is_said(self):
        import sounddevice
        ears = listen.Ears(self.brain, self.state)
        ears.load = lambda: None

        def missing(**k):
            raise sounddevice.PortAudioError("Error querying device -1")
        with mock.patch.object(sounddevice, "RawInputStream", missing):
            ears.run()
        self.assertIn("microphone", self.state.problem)
        self.assertNotEqual(self.state.status, "loading")
        self.assertIn("microphone", self.spoken()[-1])

    def test_ctrl_d_deletes_in_explorer_only(self):
        s = screen.Screen()
        with mock.patch.object(screen, "front_window_class", lambda: "CabinetWClass"):
            with self.assertRaises(screen.DeleteNotApproved):
                s._check_delete(screen.parse_keys("ctrl+d"))
            s.allow_delete()
            s._check_delete(screen.parse_keys("ctrl+d"))
        with mock.patch.object(screen, "front_window_class", lambda: "Chrome_WidgetWin_1"):
            screen.Screen()._check_delete(screen.parse_keys("ctrl+d"))

    def test_no_delete_key_during_a_click(self):
        sent, s = [], screen.Screen()
        with mock.patch.object(screen, "_send", lambda *e: sent.append(e)):
            for keys in ("Delete", "shift+Delete", "ctrl+d"):
                with self.assertRaises(ValueError):
                    s.run("left_click", {"text": keys})
            self.assertEqual(sent, [])
            s.run("left_click", {"text": "ctrl+shift"})
        self.assertEqual(len(sent), 3)          # keys down, click, keys up

    def test_packaged_files_are_found(self):
        root, inside = tempfile.mkdtemp(), tempfile.mkdtemp()
        os.makedirs(os.path.join(inside, "assets", "vosk-en"))
        with mock.patch.object(paths, "ROOT", root), \
                mock.patch.object(sys, "_MEIPASS", inside, create=True):
            self.assertEqual(paths.asset("vosk-en"), os.path.join(inside, "assets", "vosk-en"))
            own = os.path.join(root, "assets", "vosk-en")
            os.makedirs(own)
            self.assertEqual(paths.asset("vosk-en"), own)       # your own copy wins

    def test_a_python_from_another_pc_is_noticed(self):
        self.assertTrue(install.works(sys.executable))
        self.assertFalse(install.works(os.path.join(TMP, "nothing.exe")))


if __name__ == "__main__":
    unittest.main()
