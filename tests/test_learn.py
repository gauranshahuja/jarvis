"""What he teaches himself, and what he must never be able to break."""

import os
import tempfile
import unittest

from tests.base import Base, reply, text, tool

from jarvis.core import tokens
from jarvis.mind.learn import SKELETON, Learned

GOOD = SKELETON.replace("coin flip", "tea time").replace('"flip a coin", "toss a coin"', '"chai time", "tea break"')


class Learning(Base):
    def setUp(self):
        super().setUp()
        self.brain.learned = Learned(tempfile.mkdtemp())

    def test_a_routine_taught_in_words(self):
        self.agent.enabled = False
        self.brain.handle("When I say movie time, turn the volume up and take a note film night")
        self.assertIn("Learned", self.spoken()[-1])
        ran = []
        self.brain._run = lambda skill, part: ran.append((skill.name, part))
        self.brain.handle("Jarvis movie time".split(" ", 1)[1])
        self.assertEqual(ran, [("volume & media", "turn the volume up"), ("notes", "take a note film night")])

    def test_a_correction_is_remembered(self):
        self.agent.enabled = False
        asked = []
        self.brain.chat.answer = asked.append
        self.brain.handle("system terrace")
        self.brain.handle("I said system status")
        self.assertEqual(self.brain.learned.hearing, {"system terrace": "system status"})
        self.brain.handle("system terrace")
        self.assertEqual(asked, ["system terrace"])     # only the first time

    def test_a_change_of_mind_is_not_a_correction(self):
        self.brain._run = lambda *a: None
        self.brain.handle("volume up")
        self.brain.handle("no, I meant volume down")
        self.assertEqual(self.brain.learned.hearing, {})

    def test_claude_writes_a_skill(self):
        self.script(reply("tool_use", tool("learn_skill", name="tea time", code=GOOD, examples=["chai time", "tea break"])),
                    reply("end_turn", text("Learned, sir.")))
        self.agent.run("learn to answer me when i say chai time")
        self.assertIn("called tea time", self.spoken()[-1])
        self.assertEqual(os.listdir(self.brain.learned.skill_folder), [])   # not before a yes
        self.brain.handle("yes")
        self.assertIn("tea time", [s.name for s in self.brain.skills])
        self.brain.handle("chai time")
        self.assertIn(self.spoken()[-1], ("Heads, sir.", "Tails, sir."))

    def test_a_skill_you_decline_is_never_run(self):
        tried = []
        self.brain.learned.add_skill = lambda *a: tried.append(a)
        self.script(reply("tool_use", tool("learn_skill", name="tea time", code=GOOD, examples=["chai time", "tea break"])),
                    reply("end_turn", text("Very well, sir.")))
        self.agent.run("learn to answer me when i say chai time")
        self.brain.handle("no")
        self.assertEqual(tried, [])

    def test_a_delete_beside_a_skill_still_needs_two(self):
        ran = []
        self.agent._run_shell = lambda c: (ran.append(c) or "", False)
        self.brain.learned.add_skill = lambda *a: (ran.append("skill") or "", False)
        self.script(reply("tool_use", tool("learn_skill", name="tea", code=GOOD, examples=["chai time", "tea break"]),
                          tool("run_powershell", "t2", command="del x", reason="r")),
                    reply("end_turn", text("Done.")))
        self.agent.run("do both of these for me")
        self.brain.handle("yes")
        self.assertEqual(ran, [])
        self.brain.handle("yes")
        self.assertEqual(ran, ["skill", "del x"])

    def test_bad_skills_are_refused(self):
        add = self.brain.learned.add_skill
        for code, why in ((GOOD.replace("def run", "def run("), "does not load"),
                          ("x = 1", "no class"),
                          (GOOD.replace('"tea break"', '"volume up"'), "take over"),
                          (GOOD.replace('help = "flip a coin"', "priority = 9"), "priority")):
            message, failed = add("tea", code, ["chai time", "chai time please"])
            self.assertTrue(failed, why)
            self.assertIn(why, message)
        self.assertTrue(add("tea", GOOD, ["chai time", "bake a cake"])[1])
        self.assertEqual(os.listdir(self.brain.learned.skill_folder), [])

    def test_a_skill_that_keeps_failing_is_switched_off(self):
        learned = self.brain.learned
        self.assertFalse(learned.add_skill("tea", GOOD.replace("import random", "1 / 0"), ["chai time", "tea break"])[1])
        self.brain.reload_skills()
        for _ in range(2):
            self.brain.handle("chai time")
        self.assertEqual(os.listdir(learned.skill_folder), ["tea.broken"])
        self.assertIn("ZeroDivisionError", learned.review())

    def test_unlearn(self):
        learned = self.brain.learned
        learned.add_routine("movie time", ["volume up"])
        self.assertFalse(learned.remove("movie time")[1])
        self.assertIsNone(learned.routine("movie time"))
        self.assertTrue(learned.remove("movie time")[1])

    def test_offline_when_claude_is_out_of_reach(self):
        class APIConnectionError(Exception):
            pass
        asked = []
        self.brain.chat.answer = asked.append
        self.script(APIConnectionError())
        self.brain.handle("tell me something interesting")
        self.assertEqual(asked, ["tell me something interesting"])
        self.assertEqual(self.agent.messages, [])
        self.assertTrue(tokens("x"))


if __name__ == "__main__":
    unittest.main()
