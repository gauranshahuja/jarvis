"""His place on the desktop, the PC's details and starting with Windows."""

from tests.base import TMP, Base, config, core, holo  # first

import json
import os
import time
import unittest
import urllib.request
from unittest import mock

from jarvis import autostart
from jarvis.core import tokens
from jarvis.skills.builtin import OnDesktop
from jarvis.ui import desktop, system


class Awake(unittest.TestCase):
    def test_he_wakes_when_called_and_rests_again(self):
        s = core.State()
        s.status = "listening"
        self.assertFalse(s.awake)
        s.partial = "\u2026"                # his name was heard, the sentence goes on
        self.assertTrue(s.awake)
        s.partial = ""
        s.conversation, s.conv_until = True, time.time() + 5
        self.assertTrue(s.awake)
        s.conv_until = time.time() - 1
        self.assertFalse(s.awake)


class Panel(unittest.TestCase):
    def test_details(self):
        first = system.details()
        self.assertTrue(0 <= first["cpu"] <= 100)
        self.assertEqual(len(first["cores"]), first["about"]["threads"])
        self.assertTrue(0 < first["memory"]["used"] < first["memory"]["total"])
        self.assertTrue(first["disks"] and first["processes"] and first["uptime"] > 0)
        json.dumps(first)

    def test_load_is_measured_across_threads(self):
        with mock.patch.object(system, "_before", {"cores": [(10, 90), (0, 100)]}), \
                mock.patch.object(system.psutil, "cpu_times", lambda percpu: [Times(60, 140), Times(0, 200)]):
            self.assertEqual(system._cores(), [50.0, 0.0])

    def test_one_missing_counter_does_not_empty_it(self):
        with mock.patch.object(system, "_seen", {}), \
                mock.patch.object(system, "_disks", side_effect=OSError("gone")):
            self.assertEqual(system.details()["disks"], [])


class Times(tuple):
    """psutil's (user, system, idle, interrupt, dpc)"""
    def __new__(cls, busy, idle):
        t = super().__new__(cls, (busy, idle, 0))
        t.idle = idle
        return t

    def __getitem__(self, part):
        return (self.busy,) if isinstance(part, slice) else super().__getitem__(part)

    @property
    def busy(self):
        return super().__getitem__(0)


class OnTheDesktop(Base):
    def test_the_page_gets_what_it_needs(self):
        h = holo.Hologram(self.state, self.brain, port=0)
        h.start()
        get = lambda path: json.load(urllib.request.urlopen(h.url + path, timeout=20))  # noqa: E731
        self.assertNotIn("pointer", get("state"))
        self.assertEqual(len(get("state?desk")["pointer"]), 2)
        self.assertIn("memory", get("system"))

    def test_by_voice(self):
        config(lang="en")
        shown = []
        self.brain.ctx.holo = mock.Mock(on_desktop=shown.append)
        skill = OnDesktop(self.brain.ctx)
        for said in ("live on the desktop", "leave the desktop", "desktop par aao", "desktop se hato"):
            skill.run(said, tokens(said))
        self.assertEqual(shown, [True, False, True, False])
        self.assertIs(core.load_config()["desktop_mode"], False)

    def test_without_a_browser_he_says_why(self):
        with mock.patch.object(desktop, "browser", lambda: None), mock.patch("builtins.print"):
            d = desktop.Desktop("http://127.0.0.1:1/", self.state)
            d.wanted = True
            d._keep()
        self.assertIn("neither Edge nor Chrome", d.problem)
        self.assertFalse(d.wanted or self.state.on_desktop)


class Start(unittest.TestCase):
    def test_one_entry_that_goes_away_again(self):
        entries = {}
        key = mock.MagicMock()
        with mock.patch.multiple(
                autostart.winreg, CreateKey=lambda *a: key, OpenKey=lambda *a: key,
                SetValueEx=lambda k, name, z, kind, value: entries.update({name: value}),
                DeleteValue=lambda k, name: entries.pop(name),
                QueryValueEx=lambda k, name: (entries[name], 1) if name in entries else self.missing()), \
                mock.patch.dict(os.environ, LOCALAPPDATA=TMP):
            self.assertFalse(autostart.enabled())
            autostart.set_enabled(True)
            self.assertTrue(autostart.enabled())
            self.assertIn("start.pyw", entries["JARVIS"])
            with open(autostart.starter(), encoding="utf-8") as f:
                compile(f.read(), "start.pyw", "exec")
            autostart.set_enabled(False)
            self.assertFalse(autostart.enabled())

    @staticmethod
    def missing():
        raise FileNotFoundError


if __name__ == "__main__":
    unittest.main()
