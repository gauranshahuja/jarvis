"""
Alarms, closing a program, the weather of any city, screen brightness and the
day's briefing. Each fits only when the whole sentence is that command; Hindi
ones arrive here already in English (mind/hinglish.py).
"""

import datetime
import re
import subprocess
import urllib.parse
import urllib.request

from jarvis.core import Skill, parse_number, reply2

_POLITE = re.compile(r"^(?:(?:please|jarvis|hey|ok|okay|can you|could you) )+|(?: (?:please|jarvis|sir))+$")
_NO_WINDOW = 0x08000000


class _Sentence(Skill):
    """A skill that is one pattern over the whole sentence."""
    pattern = None

    def match(self, text):
        return self.pattern.fullmatch(_POLITE.sub("", text))

    def fits(self, text, toks):
        return 5.0 if self.match(text) else 0.0


class Alarm(_Sentence):
    name = "alarm"
    help = "wake me up at 7 am / set an alarm for 6:30 pm"
    pattern = re.compile(
        r"(?P<what>wake me(?: up)?|(?:set )?(?:an |the )?alarm) (?:at|for) "
        r"(?P<h>\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
        r"(?:[:. ](?P<m>[0-5]\d))?(?: o'?clock)?"
        r"(?: (?P<part>a\.? ?m|p\.? ?m|in the morning|in the afternoon|in the evening|at night))?")

    def fits(self, text, toks):
        m = self.match(text)
        return 5.0 if m and parse_number(m["h"]) <= 23 else 0.0

    @staticmethod
    def when(m, now):
        """The next time the clock shows what was said."""
        hour, minute = int(parse_number(m["h"])), int(m["m"] or 0)
        part = (m["part"] or "").replace(".", "").replace(" ", "")
        if not part and m["what"].startswith("wake"):
            part = "am"
        if part and hour <= 12:
            late = part in ("pm", "intheafternoon", "intheevening") or (part == "atnight" and 6 <= hour < 12)
            hour = hour % 12 + (12 if late else 0)
            hours = [hour]
        else:       # "alarm at 7": whichever 7 comes first
            hours = [hour, (hour + 12) % 24] if 1 <= hour <= 12 else [hour]
        times = []
        for h in hours:
            at = now.replace(hour=h, minute=minute, second=0, microsecond=0)
            times.append(at if at > now else at + datetime.timedelta(days=1))
        return min(times)

    def run(self, text, toks):
        now = datetime.datetime.now()
        at = self.when(self.match(text), now)
        store = getattr(self.ctx, "reminders", None)
        if not store:
            return reply2("I can't set alarms right now, sir.", "Abhi alarm nahi laga sakta, sir.")
        said = at.strftime("%I:%M %p").lstrip("0")
        today = at.date() == now.date()
        store.add((at - now).total_seconds(), "", said + " alarm")
        return reply2(f"Alarm set for {said} {'today' if today else 'tomorrow'}, sir.",
                      f"{'Aaj' if today else 'Kal'} {said} ka alarm laga diya, sir.")


# only these: a name is never guessed when something is to be closed
PROGRAMS = {
    "chrome": "chrome.exe", "google chrome": "chrome.exe", "edge": "msedge.exe", "firefox": "firefox.exe",
    "notepad": "notepad.exe", "calculator": "CalculatorApp.exe", "paint": "mspaint.exe", "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE", "powerpoint": "POWERPNT.EXE", "spotify": "Spotify.exe", "discord": "Discord.exe",
    "vlc": "vlc.exe", "vs code": "Code.exe", "whatsapp": "WhatsApp.exe", "telegram": "Telegram.exe",
}


class CloseProgram(_Sentence):
    name = "close app"
    help = "close chrome / close notepad"
    pattern = re.compile(rf"(?:close|quit) (?:the )?(?P<app>{'|'.join(PROGRAMS)})(?: app)?")

    def run(self, text, toks):
        app = self.match(text)["app"]
        # without /F the program is asked to close, so it can offer to save
        done = subprocess.run(["taskkill", "/IM", PROGRAMS[app]], capture_output=True,
                              creationflags=_NO_WINDOW).returncode == 0
        if done:
            return reply2(f"Closing {app}.", f"{app} band kar raha hoon.")
        return reply2(f"I couldn't close {app}. It may not be open.", f"{app} band nahi hua. Shayad khula nahi hai.")


class CityWeather(_Sentence):
    name = "city weather"
    help = "weather in <city> (needs internet)"
    pattern = re.compile(r"(?:what(?:'s| is) the )?(?:weather|temperature) (?:in|of) "
                         r"(?P<city>(?!the\b)[a-z]+(?: (?!today\b|tomorrow\b|now\b)[a-z]+)?)(?: today| now)?")

    def run(self, text, toks):
        city = self.match(text)["city"]
        try:
            url = f"https://wttr.in/{urllib.parse.quote(city)}?format=%C,+%t"
            with urllib.request.urlopen(url, timeout=6) as r:
                found = r.read().decode().strip()
        except Exception:
            return reply2(f"I couldn't get the weather for {city}.", f"{city} ka mausam nahi mil paaya.")
        return reply2(f"Weather in {city}: {found}", f"{city} ka mausam: {found}")


class Brightness(_Sentence):
    name = "brightness"
    help = "brightness up / down / set brightness to 50 (laptop screens)"
    pattern = re.compile(r"(?:turn (?:the )?)?brightness (?P<way>up|down)|(?P<verb>increase|decrease) (?:the )?brightness"
                         r"|(?:set )?(?:the )?brightness (?:to )?(?P<n>\d{1,3})(?: percent)?")

    @staticmethod
    def _shell(command):
        return subprocess.run(["powershell", "-NoProfile", "-Command", "$ErrorActionPreference='Stop';" + command],
                              capture_output=True, text=True, timeout=15, check=True,
                              creationflags=_NO_WINDOW).stdout

    def run(self, text, toks):
        m = self.match(text)
        try:
            if m["n"]:
                level = int(m["n"])
            else:
                now = int(self._shell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness)"
                                      ".CurrentBrightness").split()[0])
                level = now + (20 if m["way"] == "up" or m["verb"] == "increase" else -20)
            level = max(10, min(level, 100))        # never a black screen
            self._shell("Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
                        "Invoke-CimMethod -MethodName WmiSetBrightness -Arguments "
                        f"@{{Timeout=1;Brightness={level}}} | Out-Null")
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            return reply2("I can't change the brightness of this screen, sir.",
                          "Is screen ki brightness main nahi badal sakta, sir.")
        return reply2(f"Brightness at {level} percent.", f"Brightness {level} percent kar di.")


class Briefing(_Sentence):
    name = "briefing"
    help = "daily briefing: time, date, weather, battery and reminders"
    pattern = re.compile(r"(?:give me )?(?:my |the |a )?(?:daily |morning )?briefing|brief me")

    def run(self, text, toks):
        from jarvis.skills.builtin import SystemInfo, TimeDate, Weather
        parts = [TimeDate(self.ctx).run("time", ["time"]), TimeDate(self.ctx).run("date", ["date"]),
                 Weather(self.ctx).run("weather", ["weather"]), SystemInfo(self.ctx).run("battery", ["battery"])]
        store = getattr(self.ctx, "reminders", None)
        waiting = store.pending_count() if store else 0
        parts.append(reply2(f"Reminders and alarms waiting: {waiting}.", f"{waiting} reminder aur alarm baaki hain."))
        return reply2(" ".join(str(p) for p in parts), " ".join(getattr(p, "hi", str(p)) for p in parts))


EXTRAS = (Alarm, CloseProgram, CityWeather, Brightness, Briefing)
