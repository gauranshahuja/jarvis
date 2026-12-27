"""
Screen control — runs the actions of Claude's computer use toolset
(computer_toolset_20260801) on this Windows PC: look, click, type, scroll.

Claude works on a scaled picture of the main display. Every position he gives
is in that picture's pixels, and is turned into a share of the display here, so
it lands right whatever the resolution or Windows scaling.

You always win: move the mouse yourself and he stops (TakenOver).

Deleting: Delete or Ctrl+D in Explorer or on the desktop, Shift+Delete anywhere,
a click on something called Delete, and a drop on the Recycle Bin are refused
until you have approved it (agent.py, confirm_delete). One yes, one deletion.

Commands: he may not type into a terminal or the Run box, where a command would
get past policy.py. A terminal inside another program (an editor) looks like
any other text field, so there he is only told not to.
"""

import base64
import ctypes
import io
import math
import os
import re
import shutil
import threading
import time
from ctypes import wintypes

from jarvis.core import Work

LONG_EDGE, PIXELS = 1568, 1_150_000     # keeps a picture at about 1,500 tokens
SETTLE = 0.6                            # seconds a program gets to react
TAKEOVER = 60                           # mouse moved this far by someone else
MAX_WAIT = 30

_user = ctypes.WinDLL("user32", use_last_error=True)
_user.WindowFromPoint.argtypes, _user.WindowFromPoint.restype = (wintypes.POINT,), wintypes.HWND
_user.GetAncestor.argtypes, _user.GetAncestor.restype = (wintypes.HWND, wintypes.UINT), wintypes.HWND


class TakenOver(Exception):
    """The user moved the mouse while JARVIS was working."""


class DeleteNotApproved(Exception):
    pass


class CommandNotAllowed(Exception):
    pass


# ---------------------------------------------------------------- Windows input

class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class _Either(ctypes.Union):
    _fields_ = [("mi", _Mouse), ("ki", _Key)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Either)]


MOVE, ABSOLUTE = 0x0001, 0x8000
BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010),
           "middle": (0x0020, 0x0040)}
WHEEL, HWHEEL = 0x0800, 0x1000
KEY_EXTENDED, KEY_UP, KEY_UNICODE = 0x0001, 0x0002, 0x0004

VKEYS = {
    "return": 0x0D, "enter": 0x0D, "kp_enter": 0x0D, "tab": 0x09,
    "escape": 0x1B, "esc": 0x1B, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "insert": 0x2D, "space": 0x20, "home": 0x24, "end": 0x23,
    "page_up": 0x21, "pageup": 0x21, "prior": 0x21,
    "page_down": 0x22, "pagedown": 0x22, "next": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "shift": 0x10, "shift_l": 0x10, "shift_r": 0x10,
    "ctrl": 0x11, "control": 0x11, "control_l": 0x11, "control_r": 0x11,
    "alt": 0x12, "alt_l": 0x12, "alt_r": 0x12, "option": 0x12,
    "super": 0x5B, "super_l": 0x5B, "win": 0x5B, "windows": 0x5B, "cmd": 0x5B,
    "command": 0x5B, "meta": 0x5B,
    "caps_lock": 0x14, "print": 0x2C, "printscreen": 0x2C, "menu": 0x5D,
    **{f"f{n}": 0x6F + n for n in range(1, 25)},
}
NAMED = {"minus": "-", "plus": "+", "equal": "=", "comma": ",", "period": ".",
         "slash": "/", "backslash": "\\", "semicolon": ";", "apostrophe": "'",
         "grave": "`", "bracketleft": "[", "bracketright": "]"}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D}


def _send(*events):
    batch = (_Input * len(events))(*events)
    if _user.SendInput(len(events), batch, ctypes.sizeof(_Input)) != len(events):
        raise RuntimeError(
            "Windows refused the input. The window in front may belong to a "
            "program running as administrator, or the screen may be locked.")


def _mouse(flags, dx=0, dy=0, data=0):
    return _Input(0, _Either(mi=_Mouse(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)))


def _key(vk, up=False):
    flags = (KEY_EXTENDED if vk in EXTENDED else 0) | (KEY_UP if up else 0)
    return _Input(1, _Either(ki=_Key(vk, 0, flags, 0, 0)))


def _unit(code, up=False):
    return _Input(1, _Either(ki=_Key(0, code, KEY_UNICODE | (KEY_UP if up else 0), 0, 0)))


def parse_keys(text):
    """'ctrl+shift+s' -> list of virtual key codes, in the order to press."""
    parts = [p.strip() for p in text.split("+")]
    if text.endswith("+"):          # "ctrl++" means Ctrl and the plus key
        parts = [p for p in parts if p] + ["plus"]
    codes = []
    for part in parts:
        vk = VKEYS.get(part.lower())
        if vk is None:
            char = NAMED.get(part.lower(), part)
            if len(char) != 1:
                raise ValueError(f"Unknown key: {part!r}")
            scan = _user.VkKeyScanW(ctypes.c_wchar(char))
            if scan == -1 or scan & 0xFF == 0xFF:
                raise ValueError(f"This keyboard has no key for {part!r}")
            vk = scan & 0xFF
            if scan >> 8 & 1 and 0x10 not in codes:
                codes.append(0x10)
        codes.append(vk)
    if not codes:
        raise ValueError("No key given")
    return codes


def front_window_class():
    name = ctypes.create_unicode_buffer(128)
    _user.GetClassNameW(_user.GetForegroundWindow(), name, 128)
    return name.value


FILE_WINDOWS = ("CabinetWClass", "ExploreWClass", "Progman", "WorkerW")
TERMINALS = ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow",
             "mintty", "PuTTY", "VirtualConsoleClass")
# where a typed line can start a program: Explorer's address bar, the Run box
# and other small dialogs, the Start menu and its search
LAUNCHERS = FILE_WINDOWS + ("#32770", "Windows.UI.Core.CoreWindow", "Shell_TrayWnd",
                            "XamlExplorerHostIslandWindow")
_STARTS = re.compile(r"\b(?:powershell|pwsh|cmd|wscript|cscript|mshta|rundll32|regsvr32|"
                     r"msiexec|certutil|bitsadmin|wmic|schtasks|reg|bash|wsl|python\w*|"
                     r"node|conhost|wt|curl|shutdown)(?:\.exe)?\b|\\\\|://|%|"
                     r"\.(?:bat|cmd|com|exe|pif|ps1|vbs|vbe|js|jse|wsf|hta|scr|msi|msc|cpl|lnk|url|jar)\b", re.IGNORECASE)
_DELETE_NAME = re.compile(r"\s*(?:permanently )?(?:delete|erase|empty recycle bin|"
                          r"empty trash|move to (?:trash|bin|recycle bin)|हटाएँ|हटाएं)(?!\w)",
                          re.IGNORECASE)
_BIN_NAME = re.compile(r"\s*(?:recycle bin|trash|रीसायकल बिन)(?!\w)", re.IGNORECASE)


def _automation():
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()
    module = comtypes.client.GetModule("UIAutomationCore.dll")
    return comtypes.client.CreateObject(
        "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=module.IUIAutomation)


def name_at(point=None):
    """What Windows calls the control at a share of the display, or the one
    with the keyboard when `point` is None. None when it can't tell."""
    try:
        ui = _automation()
        if point is None:
            return ui.GetFocusedElement().CurrentName or ""
        return ui.ElementFromPoint(wintypes.POINT(
            int(point[0] * _user.GetSystemMetrics(0)),
            int(point[1] * _user.GetSystemMetrics(1)))).CurrentName or ""
    except Exception as e:
        print("name of the control:", type(e).__name__, e)
        return None


def typed_text():
    """What stands in the text field with the keyboard: False when the keyboard
    is not in a text field, None when Windows can't tell."""
    try:
        import comtypes.client
        ui = _automation()
        field = ui.GetFocusedElement()
        if field.CurrentControlType not in (50003, 50004, 50030):   # list box with text, edit, document
            return False
        module = comtypes.client.GetModule("UIAutomationCore.dll")
        return field.GetCurrentPattern(10002).QueryInterface(
            module.IUIAutomationValuePattern).CurrentValue or ""
    except Exception as e:
        print("text of the field:", type(e).__name__, e)
        return None


def typed_field():
    """Which field that is, or None when Windows can't tell."""
    try:
        return tuple(_automation().GetFocusedElement().GetRuntimeId()) or None
    except Exception as e:
        print("id of the field:", type(e).__name__, e)
        return None


def _registered(word):
    """Does Windows start a program by this name although it is not on the PATH?"""
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            winreg.CloseKey(winreg.OpenKey(
                hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{word}.exe"))
            return True
        except OSError:
            pass
    return False


def starts_something(line):
    """Could this line, entered where programs are started, run a command? A
    folder, a file name and the bare name of a program can't."""
    line = line.strip()
    if line.replace("/", "\\").startswith("\\\\"):
        return True             # before touching it: only looking would sign in there
    if re.match(r"[A-Za-z]:[\\/]", line) and os.path.isdir(line):
        return False
    if _STARTS.search(line) or len(line) > 200 or re.search(r"[/|<>\"\n]", line):
        return True
    words = line.split()
    return len(words) > 1 and (any(re.match(r"-+\w", w) for w in words[1:])
                               or bool(shutil.which(words[0])) or _registered(words[0]))


def window_class_at(point):
    p = wintypes.POINT(int(point[0] * _user.GetSystemMetrics(0)), int(point[1] * _user.GetSystemMetrics(1)))
    name = ctypes.create_unicode_buffer(128)
    _user.GetClassNameW(_user.GetAncestor(_user.WindowFromPoint(p), 2), name, 128)
    return name.value


def menu_open():
    menu = _user.FindWindowW("#32768", None)
    return bool(menu and _user.IsWindowVisible(menu))


# ---------------------------------------------------------------- the toolset

class Screen:
    def __init__(self, work=None):
        self.work = work or Work()
        self.size = None            # of the pictures Claude sees
        self.delete_until = 0.0     # an approved deletion may be done until then
        self._answer_until = 0.0    # ...and its "Really delete?" answered
        self._loaded = set()        # (launcher window, field in it) that hold a command line
        self._typed = ""            # into a launcher, since the last Enter
        self._left_at = None        # where we last put the mouse, as shares
        self.cancelled = threading.Event()

    def start(self):
        self._left_at = None
        self.delete_until = self._answer_until = 0.0
        self._typed = ""
        self.cancelled.clear()

    # ----- looking ----------------------------------------------------------

    def _grab(self):
        from PIL import ImageGrab
        try:
            return ImageGrab.grab().convert("RGB")
        except OSError as e:
            raise RuntimeError("The screen could not be captured. It may be "
                               f"locked. ({e})") from e

    @staticmethod
    def fit(width, height):
        k = min(1.0, LONG_EDGE / max(width, height),
                math.sqrt(PIXELS / (width * height)))
        return max(1, int(width * k)), max(1, int(height * k))

    def _image(self, picture, keep=False):
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=85)
        if keep:
            self.work.picture, self.work.version = out.getvalue(), self.work.version + 1
        return {"type": "image", "source": {
            "type": "base64", "media_type": "image/jpeg",
            "data": base64.b64encode(out.getvalue()).decode("ascii")}}

    def screenshot(self):
        full = self._grab()
        self.size = self.fit(*full.size)
        return [self._image(full.resize(self.size), keep=True)]

    def _zoom(self, region):
        if self.size is None:
            raise ValueError("Take a screenshot first.")
        x0, y0, x1, y1 = (float(v) for v in region)
        w, h = self.size
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            raise ValueError(f"The region must lie inside the {w}x{h} screenshot.")
        full = self._grab()
        kx, ky = full.width / w, full.height / h
        part = full.crop((int(x0 * kx), int(y0 * ky),
                          max(int(x0 * kx) + 1, int(x1 * kx)),
                          max(int(y0 * ky) + 1, int(y1 * ky))))
        k = min(w / part.width, h / part.height)
        return [self._image(part.resize((max(1, int(part.width * k)),
                                         max(1, int(part.height * k)))))]

    # ----- the mouse --------------------------------------------------------

    @staticmethod
    def _cursor():
        """Where the mouse is, as shares of the main display."""
        p = wintypes.POINT()
        _user.GetCursorPos(ctypes.byref(p))
        return (p.x / max(1, _user.GetSystemMetrics(0)),
                p.y / max(1, _user.GetSystemMetrics(1)))

    def _check_hands(self):
        if self.cancelled.is_set():
            raise TakenOver("stopped by the user")
        if self._left_at is not None:
            x, y = self._cursor()
            moved = math.hypot((x - self._left_at[0]) * _user.GetSystemMetrics(0),
                               (y - self._left_at[1]) * _user.GetSystemMetrics(1))
            if moved > TAKEOVER:
                raise TakenOver("the user moved the mouse")

    def _share(self, coordinate):
        if self.size is None:
            raise ValueError("Take a screenshot first.")
        x, y = (float(v) for v in coordinate)
        w, h = self.size
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError(f"({x:.0f}, {y:.0f}) is outside the {w}x{h} screenshot.")
        return (x + .5) / w, (y + .5) / h

    def _move(self, coordinate):
        x, y = self._share(coordinate)
        _send(_mouse(MOVE | ABSOLUTE, round(x * 65535), round(y * 65535)))
        self._left_at = (x, y)
        time.sleep(.05)
        return x, y

    def _click(self, args, button, times=1):
        if args.get("coordinate") is not None:
            mark = self._move(args["coordinate"])
        else:
            mark = self._cursor()
        if button == "left":
            self._check_loaded(mark)
        if button == "left" and self._says_delete(mark):
            self._use_approval(asked_again=True)
        down, up = BUTTONS[button]
        with self._holding(args.get("text")):
            for _ in range(times):
                _send(_mouse(down), _mouse(up))
                time.sleep(.06)
        return mark

    # ----- the keyboard -----------------------------------------------------

    class _Hold:
        def __init__(self, codes):
            self.codes = codes

        def __enter__(self):
            if self.codes:
                _send(*[_key(c) for c in self.codes])

        def __exit__(self, *exc):
            if self.codes:
                _send(*[_key(c, up=True) for c in reversed(self.codes)])

    def _holding(self, text):
        """Keys held during a click, drag or scroll: Shift, Ctrl, Alt, Windows.
        Any other key would get past _check_delete."""
        codes = parse_keys(text) if text else []
        if any(c not in (0x10, 0x11, 0x12, 0x5B) for c in codes):
            raise ValueError("Only modifier keys can be held during a mouse action.")
        return self._Hold(codes)

    def _use_approval(self, asked_again=False):
        """Take the approval for one deletion, or refuse. A program may ask
        "Really delete?" after it: that button is part of the same deletion."""
        now = time.time()
        if now < self.delete_until:
            self.delete_until, self._answer_until = 0.0, now + 10
        elif asked_again and now < self._answer_until \
                and front_window_class() not in FILE_WINDOWS:
            self._answer_until = 0.0
        else:
            raise DeleteNotApproved(
                "Deleting needs the user's approval, once for each deletion. "
                "Call confirm_delete first.")

    @staticmethod
    def _says_delete(point=None):
        """Is the control there (or the one with the keyboard) called Delete? When
        Windows can't say, yes wherever files are deleted: that costs a question."""
        name = name_at(point)
        if name is not None:
            return bool(_DELETE_NAME.match(name))
        where = window_class_at(point) if point else front_window_class()
        return where in LAUNCHERS or menu_open()

    @staticmethod
    def _on_the_bin(point):
        name = name_at(point)
        return name is None or bool(_BIN_NAME.match(name))

    def _check_delete(self, codes):
        """Refuses keys that delete without approval. True when they delete."""
        held, front = set(codes), front_window_class()
        delete = 0x2E in held
        if delete and 0x10 in held or front in FILE_WINDOWS and (
                delete or {0x11, 0x44} <= held):
            self._use_approval()
            return True
        if codes[-1] in (0x0D, 0x20) and self._says_delete() \
                or codes == [0x44] and front in FILE_WINDOWS and menu_open():
            self._use_approval(asked_again=True)    # Enter on it, or D in the menu
            return True
        return False

    def _check_command(self, text="", codes=()):
        """Refuses input that would run a command behind policy.py's back."""
        front = front_window_class()
        if front in TERMINALS:
            raise CommandNotAllowed("Typing into a terminal is not allowed. Use "
                                    "run_powershell, which asks the user when needed.")
        if 0x5B in codes and (0x52 in codes or 0x58 in codes):
            raise CommandNotAllowed("The Run box is not allowed. Use jarvis_skill to "
                                    "open a program, or run_powershell.")
        if front not in LAUNCHERS:
            self._typed = ""
            return
        plain = [c for c in codes if c != 0x10]
        if len(plain) == 1 and (0x30 <= plain[0] <= 0x5A or plain[0] == 0x20):
            text = chr(plain[0]).lower()        # spelt out key by key
        self._typed = (self._typed + text)[-500:]
        if _STARTS.search(self._typed):
            raise CommandNotAllowed("Starting a command from here is not allowed. Use "
                                    "run_powershell, which asks the user when needed.")
        if self._still_loaded():    # Enter, Space or Alt and a letter on a button beside the line
            only = sorted(set(codes))
            if set(only) & {0x12, 0xA4, 0xA5} or only not in ([0x1B], [0x09], [0x09, 0x10]) \
                    and (set(only) & {0x1B, 0x09} or typed_text() is False):
                self._refuse_loaded()
        if 0x0D in codes:           # what is really there, pasted or typed out of order
            line = typed_text()
            if line is None or line and starts_something(line):
                raise CommandNotAllowed("Enter is not allowed here: the line could start a command, "
                                        "or can't be read. Use jarvis_skill to open a program, or "
                                        "run_powershell, which asks the user when needed.")
        if 0x0D in codes or 0x1B in codes:
            self._typed = ""

    # A command line that got into Explorer, a dialog or Start by any way (typed,
    # pasted, dragged) may not be sent off by any way either.
    def _look_at_line(self):
        """After each input: does this window hold a command line now?"""
        if front_window_class() not in LAUNCHERS:
            return
        time.sleep(.1)
        line = typed_text()
        if line is False:           # a button with the keyboard says nothing
            return
        field = typed_field()
        window = _user.GetForegroundWindow()
        if line is None or line and starts_something(line):
            self._loaded.add((window, field))
        elif field is not None:     # that very field was read, and is harmless now
            self._loaded.discard((window, field))

    def _still_loaded(self):
        self._loaded = {(w, f) for w, f in self._loaded if _user.IsWindowVisible(w)}
        return bool(self._loaded)

    @staticmethod
    def _refuse_loaded():
        raise CommandNotAllowed("The text field there holds something that could start a command. "
                                "Empty that field or close its window first, or use run_powershell.")

    def _check_loaded(self, point):
        if self._still_loaded() and window_class_at(point) in LAUNCHERS:
            self._refuse_loaded()

    def _type(self, text):
        for line_no, line in enumerate(re.split(r"\r\n|\r|\n", text)):
            if line_no:             # an Enter like any other: the window may have changed
                self._check_command(codes=[0x0D])
                self._check_delete([0x0D])
                _send(_key(0x0D), _key(0x0D, up=True))
            if line and menu_open():
                raise ValueError("A menu is open, where letters choose commands. Close it first.")
            if " " in line:
                self._check_delete([0x20])      # presses a button that has the keyboard
            for i in range(0, len(line), 20):
                self._check_hands()
                units = line[i:i + 20].encode("utf-16-le")
                events = []
                for j in range(0, len(units), 2):
                    code = units[j] | units[j + 1] << 8
                    events += [_unit(code), _unit(code, up=True)]
                _send(*events)
                time.sleep(.03)

    # ----- one action -------------------------------------------------------

    def allow_delete(self, seconds=60):
        """The user agreed to one deletion."""
        self.delete_until = time.time() + seconds

    def run(self, name, args):
        """Do one action. Returns the content for its tool_result."""
        self._check_hands()
        if name == "screenshot":
            self.work.step("Looking at the screen")
            return self.screenshot()
        if name == "zoom":
            self.work.step("Looking closer")
            return self._zoom(args["region"])
        if name == "cursor_position":
            if self.size is None:
                raise ValueError("Take a screenshot first.")
            x, y = self._cursor()
            return f"X={int(x * self.size[0])}, Y={int(y * self.size[1])}"
        if name == "wait":
            seconds = min(float(args["duration"]), MAX_WAIT)
            self.work.step("Waiting")
            self.cancelled.wait(seconds)
            return f"Waited {seconds:g} seconds."

        if name in ("left_click", "double_click", "triple_click"):
            mark = self._click(args, "left", {"left_click": 1, "double_click": 2,
                                              "triple_click": 3}[name])
            self.work.step({"left_click": "Click", "double_click": "Double click",
                            "triple_click": "Triple click"}[name], mark)
        elif name in ("right_click", "middle_click"):
            mark = self._click(args, name.split("_")[0])
            self.work.step(name.replace("_", " ").capitalize(), mark)
        elif name == "mouse_move":
            self.work.step("Move the mouse", self._move(args["coordinate"]))
        elif name in ("left_mouse_down", "left_mouse_up"):
            under = self._cursor()
            if name.endswith("up") and self._on_the_bin(under):
                self._use_approval()
            elif name.endswith("down"):
                self._check_loaded(under)
                if self._says_delete(under):
                    self._use_approval(asked_again=True)
            _send(_mouse(BUTTONS["left"][name.endswith("up")]))
            self.work.step("Hold the button" if name.endswith("down") else "Let go")
        elif name == "left_click_drag":
            ends = [self._share(args[k]) for k in ("start_coordinate", "coordinate")]
            self._check_loaded(ends[0])     # a drag that ends where it began is a click
            if self._on_the_bin(ends[1]):
                self._use_approval()
            elif any(self._says_delete(p) for p in ends):
                self._use_approval(asked_again=True)
            with self._holding(args.get("text")):
                self._move(args["start_coordinate"])
                _send(_mouse(BUTTONS["left"][0]))
                try:
                    time.sleep(.1)
                    mark = self._move(args["coordinate"])
                    time.sleep(.1)
                finally:
                    _send(_mouse(BUTTONS["left"][1]))
            self.work.step("Drag", mark)
        elif name == "scroll":
            if args.get("coordinate") is not None:
                self._move(args["coordinate"])
            way = args["scroll_direction"]
            clicks = max(1, min(50, int(args.get("scroll_amount", 3))))
            flag, sign = {"up": (WHEEL, 1), "down": (WHEEL, -1),
                          "right": (HWHEEL, 1), "left": (HWHEEL, -1)}[way]
            with self._holding(args.get("text")):
                for _ in range(clicks):
                    _send(_mouse(flag, data=120 * sign))
                    time.sleep(.02)
            self.work.step(f"Scroll {way}")
        elif name == "type":
            self._check_command(args["text"])
            self._type(args["text"])
            self.work.step("Type text")         # the text itself stays private
        elif name in ("key", "hold_key"):
            codes = parse_keys(args["text"])
            self._check_command(codes=codes)
            deletes = self._check_delete(codes)
            if name == "hold_key":
                with self._Hold(codes):
                    self.cancelled.wait(min(float(args["duration"]), MAX_WAIT))
            else:
                for _ in range(1 if deletes else max(1, min(100, int(args.get("repeat", 1))))):
                    self._check_hands()
                    with self._Hold(codes):
                        pass
                    time.sleep(.03)
            self.work.step(f"Press {args['text']}")
        else:
            raise ValueError(f"Unknown screen action: {name}")
        self._look_at_line()
        return "OK"
