"""The ears: which sounds become commands. Recognisers are stand-ins here."""

import time
import unittest

from tests.base import Base, reply, text

import numpy as np

from jarvis.ears import listen
from jarvis.ears.hindi import Hindi
from jarvis.ears.words import after_name


def sound(level, blocks=1):
    n = listen.BLOCK * blocks
    return (np.sin(np.arange(n) * .3) * level * 32768 * 1.414).astype("<i2").tobytes()


class Hearing(Base):
    def setUp(self):
        super().setUp()
        e = self.e = listen.Ears(self.brain, self.state)
        self.names, self.voice_there, self.text = [], [], "Jarvis, open Chrome."
        e.name = type("R", (), {"Reset": lambda s: None})()
        e.strict = e.name
        e._heard = lambda r, d: self.names.pop(0) if self.names else False
        e.speech = type("S", (), {"there": lambda s, r, level: level > .01})()
        e.words = type("W", (), {"hear": lambda s, pcm: self.text})()

    def play(self, *parts):
        for level, blocks in parts:
            for _ in range(blocks):
                self.e.block(sound(level))

    def phrase(self):
        self.e.understand(*self.e.phrases.get_nowait())

    def commands(self):
        out = []
        while not self.e.commands.empty():
            out.append(self.e.commands.get()[0])
        return out

    def test_a_command(self):
        self.play((.001, 20), (.1, 3))
        self.assertIsNone(self.e.phrase)                # no name yet, nothing recorded
        self.names = [True]
        self.play((.1, 8), (.001, 8))
        pcm, named, level = self.e.phrases.queue[0]
        self.assertTrue(named)
        self.assertGreater(len(pcm), listen.BLOCK * 2 * 20)     # includes the time before
        self.phrase()
        self.assertEqual(self.commands(), ["open chrome"])

    def test_false_alarm_is_dropped(self):
        self.text = "The service charge is ten percent."
        self.e.understand(sound(.1, 8), True, .1)
        self.assertEqual(self.commands(), [])

    def test_follow_up_needs_no_name_but_a_distant_voice_is_ignored(self):
        self.e.understand(sound(.1, 8), True, .1)       # you, close by
        self.text = "And turn the volume up."
        self.e.understand(sound(.1, 8), False, .1)
        self.text = "Dinner is ready."
        self.e.understand(sound(.02, 8), False, .02)    # somebody across the room
        self.assertEqual(self.commands(), ["open chrome", "and turn the volume up"])
        self.state.conv_until = time.time() - 1
        self.text = "Turn it off."
        self.e.understand(sound(.1, 8), False, .1)
        self.assertEqual(self.commands(), [])

    def test_a_phrase_ends_although_others_keep_talking(self):
        self.names = [True]
        self.play((.2, 10), (.03, 8))                   # you stop, the room does not
        self.assertEqual(self.e.phrases.qsize(), 1)

    def test_stop_and_only_the_name(self):
        stopped = []
        self.brain.interrupt = lambda: stopped.append(1)
        self.text = "Jarvis, stop."
        self.e.understand(sound(.1, 8), True, .1)
        self.assertEqual((stopped, self.commands()), ([1], []))
        self.text = "Jarvis?"
        self.e.understand(sound(.1, 8), True, .1)
        self.assertIn("sir", self.spoken()[-1])

    def test_talking_over_him(self):
        stopped = []
        self.voice.stop = lambda: stopped.append(1)
        self.state.speaking, self.state.reply = True, "The weather is fine, sir."
        self.names = [True, False, True, True, True, True]
        self.play((.1, 6))
        self.assertEqual(stopped, [1])                  # only when it lasts
        self.assertIsNotNone(self.e.phrase)             # and he listens on
        self.e.phrase, self.state.reply, self.names = None, "JARVIS online.", [True] * 6
        self.play((.1, 6))
        self.assertEqual(stopped, [1])

    def test_scraps_from_the_room_are_not_commands(self):
        self.e.words.sure = -.3
        def hear(text, sure=-.3):
            self.state.conversation = True
            self.state.conv_until, self.e.words.sure, self.text = time.time() + 5, sure, text
            self.e.understand(sound(.1, 8), False, .1)
            return self.commands()
        self.assertEqual(hear("2017."), [])                         # one stray word
        self.assertEqual(hear("A low-channel voice gain a little.", -1.1), [])     # a guess
        self.assertEqual(hear("And what about tomorrow?"), ["and what about tomorrow"])
        self.assertEqual(hear("Mute.", -1.1), ["mute"])             # a command is a command

    def test_a_reply_to_nobody_does_not_keep_him_listening(self):
        self.agent.enabled = True
        self.brain.agent.meant = lambda heard: True
        self.script(reply("end_turn", text("[silent]")))
        before = len(self.spoken())
        self.assertEqual(self.brain.handle("they said it on the news", "", False), "nobody")
        self.assertEqual(len(self.spoken()), before)

    def test_hindi_beside_english(self):
        said = {}
        self.e.hindi = object()
        self.e._in_hindi = lambda pcm, named: said["hindi"]
        def hear(english, hindi, roman, name=True):
            self.text, said["hindi"] = english, (hindi, roman, name)
            self.state.conv_until = 0
            self.e.understand(sound(.1, 8), True, .1)
            return self.e.commands.get_nowait() if not self.e.commands.empty() else None
        # a command in Hindi, although English made nonsense of it
        self.assertEqual(hear("Jarvis, a vas ba dao.", "अवाज बढ़ाओ", "awaaz badhao"), ("awaaz badhao", "", True))
        # a command in English wins over what Hindi made of it
        self.assertEqual(hear("Jarvis, turn the volume up.", "वॉल्यूम", "volume"), ("turn the volume up", "", True))
        # neither is a command: Claude gets both
        self.assertEqual(hear("Jarvis, muchhe neand nahe aragi.", "मुझे नींद नहीं आ रही", "mujhe neend nahi aa rahi"),
                         ("muchhe neand nahe aragi", "मुझे नींद नहीं आ रही", True))
        # his name, missed by Whisper but noticed in the sound
        self.assertEqual(hear("JavaScript.", "गाना बजाओ", "gaana bajao"), ("gaana bajao", "", True))
        self.assertIsNone(hear("JavaScript.", "गाना बजाओ", "gaana bajao", name=False))
        self.assertIsNone(hear("JavaScript.", "क्या बात है", "kya baat hai"))

    def test_no_stays_no_in_two_languages(self):
        self.brain.agent._pending = {"expires": time.time() + 60}
        self.e.hindi, self.text = object(), "No."
        self.e._in_hindi = lambda pcm, named: ("हां", "haan", False)
        self.e.understand(sound(.1, 8), False, .1)
        self.assertEqual(self.commands(), ["no"])
        self.brain.agent._pending = None

    def test_hindi_spelling(self):
        h = object.__new__(Hindi)
        h.learn(self.brain.vocabulary())
        for hindi, want in {"गाना बजाओ": "gaana bajao", "आवाज बढ़ाओ": "awaaz badhao", "अवाज कम": "awaaz kam",
                            "क्रोम खोलो": "chrome kholo", "कितने बजे हैं": "kitne baje hain", "दस मिनट का टाइमर लगाओ": "10 minute ka timer lagao",
                            "अगला गाना": "agla gaana", "हां": "haan", "नहीं": "nahin"}.items():
            self.assertEqual(h.roman(hindi), want)
        for s in self.brain.skills:
            if s.name == "open app":
                s.index = {"chrome": "chrome.lnk"}
        for t in ("gaana bajao", "awaaz badhao", "chrome kholo", "kitne baje hain", "abhi time kya hua hai", "10 minute ka timer lagao"):
            self.assertTrue(self.brain.knows(t), t)

    def test_the_name_in_text(self):
        for text, want in {"Jarvis, open the calculator.": "open the calculator", "Okay Garvis, gaana bajao": "gaana bajao",
                           "Charvis open it": "open it", "Jarvis": "", "service charge is ten": None,
                           "Harvest is late": None, "Travis, volume up": None}.items():
            self.assertEqual(after_name(text), want, text)


if __name__ == "__main__":
    unittest.main()
