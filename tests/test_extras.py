"""Alarms, closing programs, city weather, brightness and the briefing."""

import datetime
import unittest

from tests.base import Base  # sets up a throw-away data folder first

from jarvis.mind import router
from jarvis.skills.extras import Alarm

SAID = {
    "wake me up at seven": "alarm", "set an alarm for 6:30 pm": "alarm", "shaam ko saadhe 6 baje ka alarm lagao": "alarm",
    "kal subah 7 baje mujhe utha dena": "alarm", "alarm band karo": "timer",
    "notepad band karo": "close app", "gaana band karo": "volume & media", "computer band karo": "system",
    "pune ka mausam kaisa hai": "city weather", "aaj ka mausam kaisa hai": "weather",
    "brightness 50 karo": "brightness", "roshni badhao": "brightness", "aaj ka haal batao": "briefing",
}
NOT_COMMANDS = ("light band karo", "kal ka mausam kaisa hai", "close the deal", "what is the alarm for",
                "weather in mumbai tomorrow")


class Extras(Base):
    def steps(self, text):
        return router.plan(self.brain.skills, router.clean(text))

    def test_commands(self):
        got = {t: [s.name for s, _ in self.steps(t)] for t in SAID}
        self.assertEqual({t: n for t, n in got.items() if n != [SAID[t]]}, {})

    def test_left_alone(self):
        self.assertEqual({t: [s.name for s, _ in self.steps(t)] for t in NOT_COMMANDS if self.steps(t)}, {})

    def test_alarm_time(self):
        now = datetime.datetime(2026, 1, 1, 12, 0)

        def at(text):
            skill, part = self.steps(text)[0]
            return Alarm.when(skill.match(part), now)

        self.assertEqual(at("wake me up at seven"), datetime.datetime(2026, 1, 2, 7, 0))
        self.assertEqual(at("set alarm for 7"), datetime.datetime(2026, 1, 1, 19, 0))
        self.assertEqual(at("shaam ko saadhe 6 baje ka alarm lagao"), datetime.datetime(2026, 1, 1, 18, 30))
        self.assertEqual(at("raat 12 baje ka alarm lagao"), datetime.datetime(2026, 1, 2, 0, 0))


if __name__ == "__main__":
    unittest.main()
