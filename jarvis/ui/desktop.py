"""
JARVIS as part of the desktop: the hologram and the PC's details stand where the
wallpaper is, behind the icons, and he wakes up when he hears his name.

The picture is the hologram page (/?desk) in a Microsoft Edge or Chrome window
that belongs to JARVIS alone (own profile, nothing of yours in it). Windows keeps
a window behind the icons for wallpaper that fades; the page is put inside it.
The browser is tied to this process, so it can never be left behind.
"""

import ctypes
import os
import struct
import subprocess
import threading
import time
from ctypes import wintypes

TITLE = "JARVIS Desktop"
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_H, _I, _U = wintypes.HWND, ctypes.c_int, wintypes.UINT
for _name, _result, _args in (
        ("FindWindowW", _H, (wintypes.LPCWSTR, wintypes.LPCWSTR)),
        ("FindWindowExW", _H, (_H, _H, wintypes.LPCWSTR, wintypes.LPCWSTR)),
        ("SetParent", _H, (_H, _H)), ("IsWindow", wintypes.BOOL, (_H,)),
        ("GetForegroundWindow", _H, ()), ("IsZoomed", wintypes.BOOL, (_H,)),
        ("GetWindowLongW", ctypes.c_long, (_H, _I)),
        ("SetWindowLongW", ctypes.c_long, (_H, _I, ctypes.c_long)),
        ("SetWindowPos", wintypes.BOOL, (_H, _H, _I, _I, _I, _I, _U)),
        ("ShowWindow", wintypes.BOOL, (_H, _I)),
        ("GetWindowTextW", _I, (_H, wintypes.LPWSTR, _I)),
        ("GetClassNameW", _I, (_H, wintypes.LPWSTR, _I)),
        ("GetWindowRect", wintypes.BOOL, (_H, ctypes.POINTER(wintypes.RECT))),
        ("GetCursorPos", wintypes.BOOL, (ctypes.POINTER(wintypes.POINT),)),
        ("RedrawWindow", wintypes.BOOL, (_H, ctypes.c_void_p, ctypes.c_void_p, _U)),
        ("EnumWindows", wintypes.BOOL, (_CALLBACK, wintypes.LPARAM)),
        ("SendMessageTimeoutW", ctypes.c_ssize_t,
         (_H, _U, ctypes.c_size_t, ctypes.c_ssize_t, _U, _U, ctypes.c_void_p))):
    _f = getattr(user32, _name)
    _f.restype, _f.argtypes = _result, _args
kernel32.CreateJobObjectW.restype = wintypes.HANDLE
kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, _I, ctypes.c_void_p, wintypes.DWORD)
kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def browser():
    """Edge comes with Windows; Chrome does as well."""
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        for rest in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            path = os.path.join(os.environ.get(base, ""), rest)
            if os.path.isabs(path) and os.path.isfile(path):
                return path
    return None


def _name(hwnd):
    words = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, words, 64)
    return words.value


def _windows():
    found = []
    user32.EnumWindows(_CALLBACK(lambda h, _: found.append(h) or True), 0)
    return found


def _titled(title):
    words = ctypes.create_unicode_buffer(128)
    for h in _windows():
        if _name(h).startswith("Chrome_WidgetWin") and user32.GetWindowTextW(h, words, 128) \
                and words.value.startswith(title):
            return h
    return None


def behind_icons():
    """The window between the wallpaper and the icons, made on request."""
    progman = user32.FindWindowW("Progman", None)
    if not progman:
        return None
    user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 1, 0, 1000, None)
    for h in _windows():
        if user32.FindWindowExW(h, None, "SHELLDLL_DefView", None):
            place = user32.FindWindowExW(None, h, "WorkerW", None) if h != progman else None
            return place or user32.FindWindowExW(progman, None, "WorkerW", None)
    return None


def covered():
    """Is a window over the whole desktop, so that nobody can see him there?"""
    h = user32.GetForegroundWindow()
    if not h or _name(h) in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return False
    if user32.IsZoomed(h):
        return True
    r = wintypes.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return r.left <= 0 and r.top <= 0 and r.right >= user32.GetSystemMetrics(0) \
        and r.bottom >= user32.GetSystemMetrics(1)


def in_front():
    """Is the desktop itself what you are looking at?"""
    return _name(user32.GetForegroundWindow()) in ("Progman", "WorkerW")


def pointer():
    """The mouse as shares of the screen, -1 to 1: a page behind the icons is
    never told where it is."""
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    w, h = user32.GetSystemMetrics(0) or 1, user32.GetSystemMetrics(1) or 1
    return [round(p.x / w * 2 - 1, 3), round(1 - p.y / h * 2, 3)]


class Desktop:
    def __init__(self, url, state=None):
        self.url, self.state = url, state
        self.hwnd = self._process = self._job = None
        self.wanted = False
        self.problem = ""
        self._lock = threading.Lock()

    @property
    def shown(self):
        return bool(self.wanted and self.hwnd and user32.IsWindow(self.hwnd))

    def show(self):
        """Returns at once; he appears a few seconds later."""
        if not self.wanted:
            self.wanted, self.problem = True, ""
            threading.Thread(target=self._keep, daemon=True).start()

    def hide(self):
        self.wanted = False
        with self._lock:
            self._close()

    def _keep(self):
        """Put him there, and again when Explorer restarts or the browser ends."""
        tries = 0
        while self.wanted and tries < 3:
            began = time.time()
            with self._lock:
                ready = self.wanted and self._place()
            while ready and self.shown:
                time.sleep(2)
            tries = 0 if time.time() - began > 300 else tries + 1
            with self._lock:
                self._close()
        if self.wanted:
            self.wanted = False
            self.problem = self.problem or "the desktop picture kept closing"
            print("desktop:", self.problem)

    def _place(self):
        exe = browser()
        if not exe:
            self.problem = "neither Edge nor Chrome was found"
            return False
        w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        home = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "JARVIS", "desktop")
        self._process = subprocess.Popen([
            exe, "--app=" + self.url, "--user-data-dir=" + home, "--kiosk",
            "--window-position=-32000,-32000", f"--window-size={w},{h}",
            "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
            "--disable-background-networking", "--disable-component-update", "--mute-audio",
            "--disable-features=CalculateNativeWinOcclusion,Translate,msEdgeSidebarV2",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows", "--force_high_performance_gpu"])
        self._tie()
        end = time.time() + 40
        while time.time() < end and self.wanted:
            self.hwnd = _titled(TITLE)
            if self.hwnd:
                break
            time.sleep(.05)
        place = self.hwnd and behind_icons()
        if not place:
            self.problem = "Windows gave no place behind the icons" if self.hwnd else "the browser did not open"
            return False
        user32.ShowWindow(self.hwnd, 0)
        style = user32.GetWindowLongW(self.hwnd, -16) & 0xFFFFFFFF
        style = (style & ~0x80CF0000) | 0x40000000          # no frame; a child from now on
        user32.SetWindowLongW(self.hwnd, -16, ctypes.c_long(style).value)
        user32.SetParent(self.hwnd, place)
        user32.SetWindowPos(self.hwnd, None, 0, 0, w, h, 0x0074)     # shown, not activated
        self.place = place
        if self.state:
            self.state.on_desktop = True
        return True

    def _tie(self):
        """End the browser whenever this process ends, however that happens."""
        self._job = kernel32.CreateJobObjectW(None, None)
        limits = bytearray(144)
        struct.pack_into("<I", limits, 16, 0x2000)          # kill on job close
        kernel32.SetInformationJobObject(
            self._job, 9, (ctypes.c_char * 144).from_buffer(limits), 144)
        kernel32.AssignProcessToJobObject(self._job, int(self._process._handle))

    def _close(self):
        if self.state:
            self.state.on_desktop = False
        if self._job:
            kernel32.CloseHandle(self._job)
        elif self._process:
            self._process.terminate()
        self.hwnd = self._process = self._job = None
        if getattr(self, "place", None):                    # let the wallpaper show again
            user32.RedrawWindow(self.place, None, None, 0x0185)
            user32.ShowWindow(self.place, 0)
            self.place = None
