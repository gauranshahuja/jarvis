"""Every command, said in Hindi."""

import unittest

from tests.base import Base  # sets up a throw-away data folder first

from jarvis.ears.hindi import Hindi
from jarvis.mind import router

HINDI = {
    "chrome kholo": "open app", "chrome chalu karo": "open app", "calculator khol do": "open app",
    "awaaz badhao": "volume & media", "volume kam karo": "volume & media", "awaaz band karo": "volume & media",
    "gaana chalao": "volume & media", "agla gaana": "volume & media", "gaana roko": "volume & media",
    "computer band karo": "system", "laptop restart karo": "system", "screen lock karo": "system",
    "window band karo": "window control", "window badi karo": "window control", "desktop dikhao": "window control",
    "screenshot lo": "screenshot", "do minute ka timer lagao": "timer", "10 minute baad chai yaad dilana": "timer",
    "timer band karo": "timer", "paanch aur teen kitna hota hai": "calculator", "2000 ka 15 percent": "calculator",
    "50 mein se 20 ghatao": "calculator", "doodh aur anda note karo": "notes", "mere notes padho": "notes",
    "youtube par arijit ke gaane chalao": "web search", "sasti flight search karo": "web search",
    "namaste type karo": "dictation", "time kya hua hai": "time & date", "aaj kaun sa din hai": "time & date",
    "aaj ka mausam kaisa hai": "weather", "battery kitni hai": "system report", "system ka haal batao": "system report",
    "sikka uchalo": "games", "phir se bolo": "repeat", "thoda dheere bolo": "voice speed", "chup raho": "proactivity",
    "english mein baat karo": "language", "hindi mein baat karo": "language", "mujhe pehchano": "face id",
    "maine kya poocha tha": "question history", "kitna kharcha hua": "budget", "hologram dikhao": "hologram",
    "jadoo dikhao": "powers", "tum kya kar sakte ho": "chat", "स्क्रीनशॉट लो": "screenshot", "आवाज़ बढ़ाओ": "volume & media",
}


class Hinglish(Base):
    def setUp(self):
        super().setUp()
        for s in self.brain.skills:
            if s.name == "open app":
                s.index = {"google chrome": "x.lnk", "chrome": "x.lnk", "calculator": "calc"}

    def steps(self, text):
        return router.plan(self.brain.skills, router.clean(text))

    def test_every_command(self):
        got = {t: [s.name for s, _ in self.steps(t)] for t in HINDI}
        self.assertEqual({t: n for t, n in got.items() if n != [HINDI[t]]}, {})

    def test_two_commands(self):
        self.assertEqual([t for _, t in self.steps("chrome kholo aur awaaz badhao")], ["open chrome", "volume up"])

    def test_spoken_do_is_not_two(self):
        hindi = Hindi.__new__(Hindi)
        hindi.learn(self.brain.vocabulary())
        self.assertEqual(hindi.roman("क्रोम खोल दो"), "chrome khol do")
        self.assertEqual(hindi.roman("दो मिनट"), "2 minute")


if __name__ == "__main__":
    unittest.main()
