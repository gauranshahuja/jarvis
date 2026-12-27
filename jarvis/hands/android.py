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
import unicodedata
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
_GONE = re.compile(r"(?<![a-z])(?:delete|remove|erase|uninstall|bin|empty|archive|leave|exit group|turn off|reset|wipe|clear|discard|trash|format|hatao|मिटाएं|हटाएं|हटाएँ)"
                   + _ENDS, re.IGNORECASE)
_MONEY = re.compile(r"(?<![a-z])(?:pay|buy|purchase|checkout|order|withdraw|deposit|redeem|bid|invest|sell|transfer|subscribe|donate|recharge|book|upi|भुगतान|पेमेंट)"
                    + _ENDS, re.IGNORECASE)
_LEAVES = re.compile(r"(?<![a-z])(?:send|submit|post|repost|share|publish|reply|forward|call|dial|record|install|update|allow|"
                     r"accept|agree|grant|permit|confirm|continue|approve|authori[sz]e|answer|connect|pair|link|unlock|sign.?in|log.?in|sign.?up|register|apply|follow|unfollow|request|invit|upload|start|activate|switch on|next|like|react|vote|comment|swipe|slide|ok|yes|done|proceed|turn on|enable|disable|"
                     r"sign out|log out|block|report|join|invite|save|भेजें|कॉल|अनुमति दें|ठीक है|हाँ|हां)" + _ENDS, re.IGNORECASE)
_PRICE = re.compile(r"[₹$€£¥]\s?\d|\d\s?[₹€]|(?<![a-z])(?:rs\.?|inr|usd|eur)\s?\d", re.IGNORECASE)
_LINK = re.compile(r"://|www\.|(?<![\w@])[\w-]+\.(?:com|org|net|in|io|co|app|me|info|xyz|link|ly|gl)(?!\w)", re.IGNORECASE)
_SEARCH = re.compile(r"search|find|query", re.IGNORECASE)
# the whole label of buttons that only move about
_HARMLESS = re.compile(r"(?:back|navigate up|go back|close|cancel|dismiss|no|no,? thanks|not now|later|skip|got it|home|search|"
                       r"menu|open (?:navigation )?(?:menu|drawer)|more(?: options)?|show (?:more|less)|see (?:more|all)|"
                       r"expand|collapse|all|chats|updates|status|communities|settings|profile|library|explore|shorts|"
                       r"play|pause|mute|unmute|full ?screen|zoom (?:in|out)|refresh|scroll \w+|previous|"
                       r"वापस|खोजें|बंद करें)(?:,? tab(?: \d+ of \d+)?)?", re.IGNORECASE)
_SECRET = re.compile(r"(?<![a-z])(?:[mt]?pin|password|passwd|passcode|otp|cv[vc]2?|card (?:number|no)|expiry|expiration|"
                     r"(?:verification|security|one.?time|login|sms|auth\w*) code|\d.?digit (?:code|pin|number)|"
                     r"account (?:number|no)|aadhaa?r|ssn|पासवर्ड|पिन)(?![a-z])", re.IGNORECASE)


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

    def __init__(self, node, box, inside=(), web=False):
        self.box, self.package = box, node.get("package", "")
        self.password = node.get("password") == "true"
        self.focused = node.get("focused") == "true"
        kind = node.get("class", "")
        self.field = "EditText" in kind
        self.button = bool(re.search(r"Button|Switch|Check|Toggle|Image|Chip|FloatingAction|SeekBar", kind)) \
            or any(n.get("checkable") == "true" for n in node.iter())   # a row with a switch in it is a switch
        self.switch = self.button and any(n.get("checkable") == "true" for n in node.iter())
        self.clickable = node.get("clickable") == "true" or node.get("long-clickable") == "true"
        words = [node.get("text"), node.get("content-desc"), *inside]
        self.full = " / ".join(dict.fromkeys(w.strip() for w in words if w and w.strip()))
        self.name = self.full[:160]     # for lists; every check and question takes all of it
        self.id = node.get("resource-id", "").rsplit("/", 1)[-1]
        # named by the app itself; a web page can give its things any id, the app's own too
        self.own_id = self.id if not web and node.get("resource-id", "").startswith(self.package + ":id/") else ""
        self.about = " / ".join(w for w in (node.get("hint"), node.get("content-desc")) if w)    # not what is written in it: that is his own text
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

    def walk(node, web=False):
        web = web or "WebView" in node.get("class", "")
        inside = []
        place = len(found)
        found.append(None)
        for child in node:
            inside += walk(child, web)
        m = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", node.get("bounds", ""))
        if m:
            found[place] = Control(node, tuple(map(int, m.groups())), inside, web)
        own = [w for w in (node.get("text"), node.get("content-desc")) if w]
        # what is inside a control that can be tapped belongs to that one only, and
        # what is written in a field to the field
        return [] if node.get("clickable") == "true" or node.get("password") == "true" \
            or "EditText" in node.get("class", "") else own + inside

    walk(ET.fromstring(xml[xml.index("<"):xml.rindex(">") + 1]))
    return [c for c in found if c]


def plain(text):
    """What a person would read: look-alike letters and invisible ones don't hide a word."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) not in ("Cf", "Cc"))


def odd(text):
    """Any letter but plain Latin and Devanagari may pass for another one."""
    return any(unicodedata.category(c)[0] in "LM" and not c.isascii() and not "\u0900" <= c <= "\u097f" for c in text)


def words_of(text):
    """cardNumber, card_number: the words in a name made for programs."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", plain(text))


def effect(control, covered=True):
    """"gone", "money", "leaves" or "unknown" when a tap there needs a yes, else "".
    Buttons ask unless they are known to be harmless; of the rest (rows, tabs),
    those with a telling word ask, and those whose words we can't read. All ask
    when the phone's language is not `covered` by the lists above."""
    if control is None:
        return "unknown"
    if control.field:
        return "" if control.clickable else "unknown"       # it only gets the keyboard
    words = plain(control.full) + " / " + words_of(control.id)
    for kind, pattern in (("gone", _GONE), ("money", _MONEY), ("leaves", _LEAVES)):
        if pattern.search(words):
            return kind
    if not control.clickable or not control.full:
        return "unknown"
    if _PRICE.search(words):
        return "money"
    if _LINK.search(control.full):
        return "leaves"
    if (control.button or not covered) and not control.switch:
        return "" if all(_HARMLESS.fullmatch(w) for w in plain(control.full).split(" / ")) else "unknown"
    return "unknown" if control.switch or odd(plain(control.full)) \
        or not re.search(r"[A-Za-z\u0900-\u097F]", control.full) else ""


def stays(control):
    """Does it surely leave alone what is written? A web page may call its button
    "Close"; only the app's own controls are believed, and never a "Search"."""
    return bool(control.own_id) and all(
        _HARMLESS.fullmatch(w) and not re.match(r"(?:skip|got it|search|more|all|खोजें)(?![a-z])", w, re.I)
        for w in plain(control.full).split(" / "))


def secret(controls, field):
    """Is that field for a password, PIN, code or card, by its own names or its label?"""
    own = [c for c in controls if c.focused or c is field]
    # a long text counts too, but not the tall box that holds half the screen
    near = [c.full for c in controls if not c.field and (len(c.full) <= 40 or c.box[3] - c.box[1] <= 400)
            and c.box[1] < field.box[3] + 60 and c.box[3] > field.box[1] - 200]
    return any(c.password for c in own) or bool(_SECRET.search(
        words_of(" / ".join([w for c in own for w in (c.about, c.id)] + near))))


def searches(field):
    """The app's own search field; an address would carry text to a stranger."""
    return bool(_SEARCH.search(field.own_id)) and not re.search(r"://|\w\.\w|/|url", field.full + field.own_id)


class Phone:
    def __init__(self, work=None):
        self.work = work
        self.serial = None
        self.scale = None               # phone pixels for one pixel of Claude's picture
        self.asked = None               # what was refused: (what, app, control's name, effect,
                                        # where, text on the screen, text in its fields)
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

    def _check(self, what, control, kind, controls=(), where=()):
        """Refuse unless the user has agreed to exactly this."""
        if not kind:
            return
        app = control.package if control else ""
        name = (control.full or control.id) if control else ""
        there = [c.full for c in controls or () if c.full and not c.field and not c.password]
        there = [t for i, t in enumerate(there) if i < 4 or _PRICE.search(t)]
        written = [c.full for c in controls or () if c.full and c.field and not c.password]
        place = (tuple(where), control and control.box, control and control.id, self._row(control, controls))
        this = (what, app, name, kind, place, " | ".join(there), " | ".join(written))
        yes, self._yes = self._yes, None

        def same(asked):        # a clock or "online" may change meanwhile, nothing at all for money or deleting
            return asked if kind in ("money", "gone") else asked[:5] + (re.sub(
                r"(?<!\d)\d{1,2}:\d{2}(?!\d)(?:\s?[ap]m)?|online|typing\W*|"
                r"last seen(?: (?:today|yesterday|at|on|recently))*|\s+", "", asked[5], flags=re.I),) + asked[6:]
        if yes and same(yes[0]) == same(this) and time.time() < yes[1]:
            return
        self.asked = this
        raise NeedsYes(f"{self.question()} needs the user's yes. Call confirm_phone, then do the same step again.")

    @staticmethod
    def _row(control, controls):
        """The text beside a control: which of ten "Remove" buttons is it?"""
        if control is None:
            return ""
        a, b, c, d = control.box
        around = [o for o in controls or () if o is not control and o.full and not o.password
                  and o.box[0] <= a and o.box[1] <= b and o.box[2] >= c and o.box[3] >= d]
        return min(around, key=lambda o: (o.box[2] - o.box[0]) * (o.box[3] - o.box[1])).full if around else ""

    def question(self):
        if not self.asked:
            return ""
        what, app, name, _, place, there, written = self.asked
        return (f"On the phone: {what} {'“' + name + '”' if name else 'something without a name'}"
                + (f" in {app}" if app else "") + (f"\nBeside it: {place[3]}" if place[3] else "")
                + (f"\nOn the screen: {there}" if there else "")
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
        before = self.controls() or self.controls()     # a moving screen can fail once
        picture = Image.open(io.BytesIO(self.shell("screencap", "-p", timeout=25)))
        picture.load()
        after = self.controls()         # it may have changed while the picture was taken
        controls = after or []
        hidden = [c for c in controls if c.password or c.field and secret(controls, c)]
        listed = []
        # no picture of a screen with something secret on it, or that can't be read
        if not before or not after or hidden or any(c.password or c.field and secret(before, c) for c in before):
            picture = Image.new("RGB", picture.size)
            listed.append("The picture is black: there is something secret on the screen, or Android can't read it now.")
        shrink = min(1.0, LONG_EDGE / max(picture.size))
        self.scale = 1 / shrink
        small = picture.convert("RGB").resize([max(1, round(n * shrink)) for n in picture.size])
        out = io.BytesIO()
        small.save(out, "JPEG", quality=80)
        if self.work:
            self.work.picture, self.work.version = out.getvalue(), self.work.version + 1
        for c in controls:
            if (c.name or c.id) and c.clickable and len(listed) < 80:
                x, y = c.middle
                listed.append(f"({round(x * shrink)}, {round(y * shrink)}) {"(secret, not shown)" if c in hidden else c.name or c.id}")
        return out.getvalue(), small.size, listed

    def _point(self, args, x="x", y="y"):
        if self.scale is None:
            raise PhoneError("Look at the phone first.")
        return round(float(args[x]) * self.scale), round(float(args[y]) * self.scale)

    def _on_keyboard(self, controls, y):
        """May the phone's own keyboard lie there? Android doesn't list its keys."""
        if y < max((c.box[3] for c in controls or ()), default=0) * .5:
            return False
        shown = re.search(rb"mInputShown=(true|false)", self.shell("dumpsys", "input_method"))
        return shown is None or shown[1] == b"true"

    def _covered(self):
        """Is the phone in a language whose words we know? It may change at any time."""
        for ask in (("settings", "get", "system", "system_locales"), ("getprop", "persist.sys.locale"),
                    ("getprop", "ro.product.locale")):
            language = self.shell(*ask).strip().lower()
            if language and language != b"null":
                return re.match(rb"(?:en|hi)(?![a-z])", language) is not None
        return False

    def _touched(self, control, controls, y):
        """What a touch there does: effect(), and what only the rest of the screen tells."""
        kind = effect(control) or effect(control, self._covered()) or ("unknown" if self._on_keyboard(controls, y) else "")
        # a row below a field that is being written in (an address, a recipient) may send that text off
        field = next((c for c in reversed(controls or ()) if c.focused), None)
        if not kind and field and field.field and field.full and not control.field and not searches(field) \
                and not stays(control):
            kind = "leaves"
        return kind

    def _touch(self, what, x, y):
        controls = self.controls()
        control = self._at(controls, x, y) if controls else None
        kind = self._touched(control, controls, y)
        self._check(what, control, kind, controls, (x, y) if control is None or kind == "unknown" else ())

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
            # one that hardly moves, or ends on the control where it began, is a tap; "slide to pay" is a button too
            controls = self.controls()
            control = self._at(controls, x, y) if controls else None
            wide, high = abs(to_x - x), abs(to_y - y)
            under = [c for c in controls or () if any(
                c.holds(x + (to_x - x) * k // 8, y + (to_y - y) * k // 8) for k in range(9))]
            slider = any(re.search(r"slide|swipe|slider", plain(c.full) + " " + c.id, re.I) for c in under)
            aside = wide > high and control is not None and control.clickable     # archives or deletes in lists
            tap = wide + high < 80
            if control is not None and control.clickable:
                a, b, c, d = control.box
                tap = tap or a - 30 <= to_x < c + 30 and b - 30 <= to_y < d + 30
            if control is None or slider or aside or tap:
                self._check("swipe", control, self._touched(control, controls, y) or ("leaves" if slider or aside else ""), controls,
                            (x, y, to_x, to_y))
            elif self._on_keyboard(controls, y):        # some keyboards write by swiping
                self._check("swipe", None, "unknown", controls, (x, y, to_x, to_y))
            self.shell("input", "swipe", x, y, to_x, to_y, 300)
        elif action == "type":
            text = str(args["text"])
            if not text.isascii() or not text.isprintable():
                raise PhoneError("Only Latin letters on one line can be typed. Press enter as a step of its own.")
            controls, focused, field = self._keyboard()
            if field is None:           # a space "typed" on a button presses it
                raise PhoneError("No text field is active, or it can't be read. Tap one first.")
            if secret(controls, field) or any(_SECRET.search(words_of(c.hint)) for c in focused):
                raise PhoneError("That field is for a password, PIN or card. Ask the user to type it on the phone.")
            for i in range(0, len(text), 80):
                self.shell("input", "text", text[i:i + 80].replace(" ", "%s"))
        elif action == "key":
            name = str(args["text"]).lower().strip().replace(" ", "_")
            if name not in KEYS:
                raise PhoneError("Keys: " + ", ".join(KEYS))
            if name == "enter":             # sends the message in many apps
                controls, focused, field = self._keyboard()
                if field is None or not searches(field):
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
