"""Which sentences are commands, and which are conversation."""

import unittest

from tests.base import Base  # sets up a throw-away data folder first

from jarvis.mind import router
from jarvis.mind.examples import COMMANDS, CONVERSATION

class Routing(Base):
    def setUp(self):
        super().setUp()
        for s in self.brain.skills:         # not whatever this PC has installed
            if s.name == "open app":
                s.index = {"google chrome": "x.lnk", "chrome": "x.lnk", "calculator": "calc", "notepad": "notepad"}

    def name(self, text):
        steps = router.plan(self.brain.skills, router.clean(text))
        return steps[0][0].name if steps else None

    def test_commands(self):
        wrong = {t: self.name(t) for t, want in COMMANDS.items() if self.name(t) != want}
        self.assertEqual(wrong, {})

    def test_conversation_is_left_alone(self):
        wrong = {t: self.name(t) for t in CONVERSATION if self.name(t)}
        self.assertEqual(wrong, {})

    def test_two_commands_in_one_breath(self):
        steps = router.plan(self.brain.skills, router.clean("Open Chrome and turn the volume up."))
        self.assertEqual([(s.name, t) for s, t in steps], [("open app", "open chrome"), ("volume & media", "turn the volume up")])
        self.assertEqual(router.plan(self.brain.skills, "take a note buy milk and eggs")[0][1], "take a note buy milk and eggs")
        self.assertEqual(router.plan(self.brain.skills, "open chrome and book me a flight"), [])

    def test_speech_as_whisper_writes_it(self):
        self.assertEqual(self.name("What's 15% of 2,000?"), "calculator")
        self.assertEqual(self.name("What time is it?"), "time & date")
        self.assertEqual(self.name("Set a timer for 5 minutes."), "timer")

    def test_every_volume_phrase_presses_a_key(self):
        from jarvis.core import VK, tokens
        from jarvis.skills import builtin
        skill = next(s for s in self.brain.skills if s.name == "volume & media")
        pressed, real = [], builtin.press
        builtin.press = pressed.append
        try:
            for phrase in skill.triggers:
                pressed.clear()
                skill.run(phrase, tokens(phrase))
                self.assertTrue(pressed, phrase)
            for phrase, key in {"awaaz badhao": "vol_up", "awaaz kam karo": "vol_down", "turn the volume up": "vol_up",
                                "agla gaana": "next", "gaana bajao": "play", "previous song": "prev"}.items():
                pressed.clear()
                skill.run(phrase, tokens(phrase))
                self.assertEqual(set(pressed), {VK[key]}, phrase)
        finally:
            builtin.press = real


if __name__ == "__main__":
    unittest.main()
