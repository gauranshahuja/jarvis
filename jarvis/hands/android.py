"""
Your Android phone, controlled from this PC through Google's adb: look, tap,
swipe, type, press keys, open apps. tools/phone.bat connects it once, by cable or
Wi-Fi; Android itself then asks you on the phone whether to trust this PC.

Before every tap he reads what Android calls the control there. On anything that
sends, pays, deletes, calls, installs or grants something, and on anything without
a name, he is refused until you have said yes to exactly that control in that app
(agent.py, confirm_phone). Fields for passwords and PINs are never typed into.
"""

import io
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
import xml.etree.ElementTree as ET

from jarvis.paths import asset

LONG_EDGE = 1200
KEYS = {"home": 3, "back": 4, "recent_apps": 187, "enter": 66, "backspace": 67, "wake": 224,
        "sleep": 223, "volume_up": 24, "volume_down": 25, "play_pause": 85, "next_track": 87,
        "previous_track": 88}
APPS = {"chrome": "com.android.chrome", "youtube": "com.google.android.youtube", "whatsapp": "com.whatsapp",
        "gmail": "com.google.android.gm", "maps": "com.google.android.apps.maps",
        "google maps": "com.google.android.apps.maps", "play store": "com.android.vending",
        "settings": "com.android.settings", "photos": "com.google.android.apps.photos",
        "phone": "com.google.android.dialer", "messages": "com.google.android.apps.messaging",
        "instagram": "com.instagram.android", "facebook": "com.facebook.katana", "telegram": "org.telegram.messenger",
        "spotify": "com.spotify.music", "calendar": "com.google.android.calendar", "drive": "com.google.android.apps.docs"}

# buttons whose effect leaves the phone, costs money or can't be undone
_ENDS = r"(?:e?s|ed|ing)?(?![a-z])"
_GONE = re.compile(r"(?<![a-z])(?:delete|remove|erase|uninstall|reset|wipe|clear|discard|trash|format|hatao|मिटाएं|हटाएं|हटाएँ)"
                   + _ENDS, re.IGNORECASE)
_MONEY = re.compile(r"(?<![a-z])(?:pay|buy|purchase|checkout|order|withdraw|deposit|redeem|bid|invest|sell|transfer|subscribe|donate|recharge|book|upi|भुगतान|पेमेंट)"
                    + _ENDS, re.IGNORECASE)
_LEAVES = re.compile(r"(?<![a-z])(?:send|submit|post|share|publish|reply|forward|call|dial|record|install|update|allow|"
                     r"accept|agree|grant|permit|confirm|continue|approve|authori[sz]e|answer|connect|pair|link|unlock|sign.?in|log.?in|sign.?up|register|apply|follow|unfollow|request|invit|upload|start|activate|switch on|next|like|react|vote|comment|swipe|slide|ok|yes|done|proceed|turn on|enable|disable|"
                     r"sign out|log out|block|report|join|invite|save|भेजें|कॉल|अनुमति दें|ठीक है|हाँ|हां)" + _ENDS, re.IGNORECASE)
_SEARCH = re.compile(r"search|find|url|address.?bar|omnibox|query|खोज", re.IGNORECASE)


class PhoneError(Exception):
    """A message for the model and for the user."""


class NeedsYes(PhoneError):
    pass


def adb_path():
    for path in (shutil.which("adb"), asset("platform-tools", "adb.exe"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk", "platform-tools", "adb.exe")):
        if path and os.path.isfile(path):
            return path
    return None


def adb(*args, timeout=20):
    """Output of one adb call, as bytes."""
    exe = adb_path()
    if not exe:
        raise PhoneError("adb is not installed. Run tools\\phone.bat on the PC once.")
    try:
        done = subprocess.run([exe, *args], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise PhoneError("The phone did not answer in time.") from None
    if done.returncode:
        raise PhoneError("The phone refused: " + (done.stderr or done.stdout).decode("utf-8", "replace").strip()[:300])
    return done.stdout


def phones():
    """[(serial, state)]; the state is "device" when it can be used."""
    lines = adb("devices").decode("utf-8", "replace").splitlines()[1:]
    return [tuple(x.split("\t")[:2]) for x in lines if "\t" in x]


class Control:
    """One thing on the phone's screen."""

    def __init__(self, node, box, inside=()):
        self.box, self.package = box, node.get("package", "")
        self.password = node.get("password") == "true"
        self.focused = node.get("focused") == "true"
        self.field = "EditText" in node.get("class", "")
        self.clickable = node.get("clickable") == "true" or node.get("long-clickable") == "true"
        words = [node.get("text"), node.get("content-desc"), *inside]
        self.full = " / ".join(dict.fromkeys(w.strip() for w in words if w and w.strip()))
        self.name = self.full[:160]     # for lists; every check and question takes all of it
        self.id = node.get("resource-id", "").rsplit("/", 1)[-1]
        self.about = node.get("hint", "")       # not what is written in it: that is his own text
        self.hint = " ".join((self.about, self.id, self.name))

    def holds(self, x, y):
        a, b, c, d = self.box
        return a <= x < c and b <= y < d

    @property
    def middle(self):
        a, b, c, d = self.box
        return (a + c) // 2, (b + d) // 2


def read_controls(xml):
    """The controls in Android's own description of the screen, in drawing order."""
    if len(xml) > 5_000_000:
        raise PhoneError("The phone's description of its screen is too long.")
    xml = xml.decode("utf-8")       # one encoding only, so the next line sees everything
    if "<!" in xml.replace("<!--", ""):     # entities, the way to blow up a parser
        raise PhoneError("The phone's description of its screen makes no sense.")
    found = []

    def walk(node):
        inside = []
        place = len(found)
        found.append(None)
        for child in node:
            inside += walk(child)
        m = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", node.get("bounds", ""))
        if m:
            found[place] = Control(node, tuple(map(int, m.groups())), inside)
        own = [w for w in (node.get("text"), node.get("content-desc")) if w]
        # what is inside a control that can be tapped belongs to that one only
        return [] if node.get("clickable") == "true" else own + inside

    walk(ET.fromstring(xml[xml.index("<"):xml.rindex(">") + 1]))
    return [c for c in found if c]


def effect(control):
    """"gone", "money", "leaves" or "unknown" when a tap there needs a yes, else ""."""
    if control is None:
        return "unknown"
    words = control.full + " / " + re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", control.id)
    for kind, pattern in (("gone", _GONE), ("money", _MONEY), ("leaves", _LEAVES)):
        if pattern.search(words):
            return kind
    return "" if control.name or control.field else "unknown"     # an icon that says nothing


class Phone:
    def __init__(self, work=None):
        self.work = work
        self.serial = None
        self.scale = None               # phone pixels for one pixel of Claude's picture
        self.asked = None               # what was refused: (what, app, control's name, effect,
                                        # text on the screen, text in its fields)
        self._yes = None                # ...and approved: (that, until)
        self.cancelled = threading.Event()

    def start(self):
        self.cancelled.clear()
        self._yes = self.asked = None

    # ----- the line to the phone --------------------------------------------

    def connect(self):
        found = phones()
        ready = [s for s, state in found if state == "device"]
        if self.serial in ready:
            return
        self.serial = None
        if not ready:
            if any(state == "unauthorized" for _, state in found):
                raise PhoneError("The phone is waiting: unlock it and allow USB debugging for this PC.")
            raise PhoneError("No phone is connected. Run tools\\phone.bat on the PC, or plug the phone in.")
        if len(ready) > 1:
            raise PhoneError("More than one phone is connected. Leave only one.")
        self.serial = ready[0]

    def shell(self, *words, timeout=20):
        """Each word reaches the phone as one word, whatever it contains."""
        return adb("-s", self.serial, "exec-out", " ".join(shlex.quote(str(w)) for w in words), timeout=timeout)

    def controls(self):
        """What is on the screen, or None when Android can't say."""
        try:
            return read_controls(self.shell("uiautomator", "dump", "/dev/tty", timeout=15))
        except (PhoneError, ET.ParseError, ValueError, RecursionError):
            return None

    # ----- what needs a yes -------------------------------------------------

    def _check(self, what, control, kind, controls=()):
        """Refuse unless the user has agreed to exactly this."""
        if not kind:
            return
        app = control.package if control else ""
        name = (control.full or control.id) if control else ""
        there = [c.name for c in controls or () if c.name and not c.field and not c.password][:4]
        written = [c.full for c in controls or () if c.full and c.field and not c.password]
        this = (what, app, name, kind, " | ".join(there), " | ".join(written))
        yes, self._yes = self._yes, None
        # what stands around it may change ("online", a clock), the rest may not
        if yes and yes[0][:4] + yes[0][5:] == this[:4] + this[5:] and time.time() < yes[1]:
            return
        self.asked = this
        raise NeedsYes(f"{self.question()} needs the user's yes. Call confirm_phone, then do the same step again.")

    def question(self):
        if not self.asked:
            return ""
        what, app, name, _, there, written = self.asked
        return (f"On the phone: {what} {'“' + name + '”' if name else 'something without a name'}"
                + (f" in {app}" if app else "") + (f"\nOn the screen: {there}" if there else "")
                + (f"\nWritten there: {written}" if written else ""))

    def allow(self, asked, seconds=60):
        """The user said yes to `asked`. It holds for the very next step only."""
        self._yes, self.asked = (asked, time.time() + seconds), None

    @staticmethod
    def _at(controls, x, y):
        """The control a tap there would reach."""
        here = [c for c in controls if c.holds(x, y)]
        return next((c for c in reversed(here) if c.clickable), here[-1] if here else None)

    def _keyboard(self):
        """(the controls, those with the keyboard, the text field that gets it or None)."""
        controls = self.controls() or []
        focused = [c for c in controls if c.focused]
        return controls, focused, focused[-1] if focused and focused[-1].field else None

    # ----- actions ----------------------------------------------------------

    def look(self):
        from PIL import Image
        picture = Image.open(io.BytesIO(self.shell("screencap", "-p", timeout=25)))
        picture.load()
        shrink = min(1.0, LONG_EDGE / max(picture.size))
        self.scale = 1 / shrink
        small = picture.convert("RGB").resize([max(1, round(n * shrink)) for n in picture.size])
        out = io.BytesIO()
        small.save(out, "JPEG", quality=80)
        if self.work:
            self.work.picture, self.work.version = out.getvalue(), self.work.version + 1
        listed = []
        for c in self.controls() or ():
            if (c.name or c.id) and c.clickable and len(listed) < 80:
                x, y = c.middle
                listed.append(f"({round(x * shrink)}, {round(y * shrink)}) {c.name or c.id}")
        return out.getvalue(), small.size, listed

    def _point(self, args, x="x", y="y"):
        if self.scale is None:
            raise PhoneError("Look at the phone first.")
        return round(float(args[x]) * self.scale), round(float(args[y]) * self.scale)

    def _touch(self, what, x, y):
        controls = self.controls()
        control = self._at(controls, x, y) if controls else None
        self._check(what, control, effect(control), controls)

    def open_app(self, name):
        name = re.sub(r"[^a-z0-9 .]", "", name.lower()).strip()
        listed = self.shell("cmd", "package", "query-activities", "--brief", "-a", "android.intent.action.MAIN",
                            "-c", "android.intent.category.LAUNCHER").decode("utf-8", "replace")
        there = list(dict.fromkeys(re.findall(r"^\s*([\w.]+)/", listed, re.M)))
        wanted = APPS.get(name, name)
        found = [p for p in there if p == wanted] or [p for p in there if name and name.replace(" ", "") in p.lower().split(".")] \
            or [p for p in there if len(name) > 2 and name.replace(" ", "") in p.lower()]
        if not found:
            raise PhoneError(f"No app called {name!r}. Installed: " + ", ".join(there)[:1500])
        self.shell("monkey", "-p", found[0], "-c", "android.intent.category.LAUNCHER", "1")
        return f"Opened {found[0]}."

    def run(self, action, args):
        """Do one thing. Text for the model, or (picture, size, controls) for a look."""
        if self.cancelled.is_set():
            raise PhoneError("Stopped by the user.")
        self.connect()
        if action != "look":            # a yes or a question is about the next step, not a later one
            self.asked = None
            if action not in ("tap", "hold", "swipe", "key"):
                self._yes = None
        if self.work:
            self.work.begin("phone")
            self.work.step({"look": "Looking at the phone", "open_app": "Open " + str(args.get("text", ""))}
                           .get(action, action.replace("_", " ").capitalize()))
        if action == "look":
            return self.look()
        if action == "open_app":
            return self.open_app(str(args["text"]))
        if action in ("tap", "hold"):
            x, y = self._point(args)
            self._touch(action, x, y)
            self.shell(*(("input", "tap", x, y) if action == "tap" else ("input", "swipe", x, y, x, y, 800)))
        elif action == "swipe":
            x, y = self._point(args)
            to_x, to_y = self._point(args, "to_x", "to_y")
            # a swipe that hardly moves is a tap; "slide to pay" is a button too
            controls = self.controls()
            control = self._at(controls, x, y) if controls else None
            wide, high = abs(to_x - x), abs(to_y - y)
            under = [c for c in controls or () if any(
                c.holds(x + (to_x - x) * k // 8, y + (to_y - y) * k // 8) for k in range(9))]
            slider = any(re.search(r"slide|swipe|slider", c.full + " " + c.id, re.I) for c in under)
            aside = wide > high and control is not None and control.clickable     # archives or deletes in lists
            if control is None or slider or aside or wide + high < 80:
                self._check("swipe", control, effect(control) or ("leaves" if slider or aside else ""), controls)
            self.shell("input", "swipe", x, y, to_x, to_y, 300)
        elif action == "type":
            text = str(args["text"])
            if not text.isascii() or not text.isprintable():
                raise PhoneError("Only Latin letters on one line can be typed. Press enter as a step of its own.")
            _, focused, field = self._keyboard()
            if field is None:           # a space "typed" on a button presses it
                raise PhoneError("No text field is active, or it can't be read. Tap one first.")
            if any(c.password or re.search(r"(?<![a-z])(?:pin|password|passcode|otp|cvv|card number)(?![a-z])",
                                           c.hint.replace("_", " "), re.I) for c in focused):
                raise PhoneError("That field is for a password, PIN or card. Ask the user to type it on the phone.")
            for i in range(0, len(text), 80):
                self.shell("input", "text", text[i:i + 80].replace(" ", "%s"))
        elif action == "key":
            name = str(args["text"]).lower().strip().replace(" ", "_")
            if name not in KEYS:
                raise PhoneError("Keys: " + ", ".join(KEYS))
            if name == "enter":             # sends the message in many apps
                controls, focused, field = self._keyboard()
                if field is None or not _SEARCH.search(field.id + " " + field.about):
                    self._check("press Enter in", focused[-1] if focused else None, "leaves", controls)
            self.shell("input", "keyevent", KEYS[name])
        else:
            raise PhoneError(f"Unknown action {action!r}.")
        self._yes = None                # used or not, it is over with this step
        return "OK"

    def battery(self):
        self.connect()
        m = re.search(r"^\s*level: (\d+)", self.shell("dumpsys", "battery").decode("utf-8", "replace"), re.M)
        return int(m[1]) if m else None
