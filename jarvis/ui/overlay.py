"""
The amber frame around the desktop while JARVIS works on it, with a line that
says what he is doing. Clicks pass straight through it, and it is left out of
screenshots, so it never gets in Claude's way.
"""

import ctypes
import tkinter as tk
from ctypes import wintypes

for _name in ("GetForegroundWindow", "GetTopWindow", "GetWindow", "GetAncestor"):
    getattr(ctypes.windll.user32, _name).restype = wintypes.HWND

KEY = "#010203"             # this exact colour becomes see-through
FRAME = ("#f5ba60", "#c98a45", "#8f5f2e", "#5a3b1e", "#33231a")
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x20, 0x80000
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11


def give_up_focus():
    """If a window of ours is in front, hand over to the program behind it.
    What JARVIS types has to reach that program, never his own window."""
    user = ctypes.windll.user32
    mine = ctypes.windll.kernel32.GetCurrentProcessId()
    pid = ctypes.c_ulong()

    def owner(window):
        user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value
    window = user.GetForegroundWindow()
    if not window or owner(window) != mine:
        return
    GW_HWNDNEXT = 2
    window = user.GetTopWindow(0)
    while window:
        if (user.IsWindowVisible(window) and not user.IsIconic(window)
                and owner(window) != mine and user.GetWindowTextLengthW(window)
                and not user.GetWindowLongW(window, GWL_EXSTYLE)
                & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)):
            user.SetForegroundWindow(window)
            return
        window = user.GetWindow(window, GW_HWNDNEXT)


class Overlay:
    def __init__(self, root):
        self.win = win = tk.Toplevel(root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", KEY)
        self.w, self.h = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{self.w}x{self.h}+0+0")
        self.cv = tk.Canvas(win, width=self.w, height=self.h, bg=KEY,
                            highlightthickness=0)
        self.cv.pack()
        for i, colour in enumerate(FRAME):
            self.cv.create_rectangle(i * 2, i * 2, self.w - 1 - i * 2,
                                     self.h - 1 - i * 2, outline=colour, width=2)
        self.text = None
        self.shown = False
        win.update_idletasks()
        user = ctypes.windll.user32
        handle = user.GetAncestor(win.winfo_id(), 2) or win.winfo_id()
        style = user.GetWindowLongW(handle, GWL_EXSTYLE)
        user.SetWindowLongW(handle, GWL_EXSTYLE,
                            style | WS_EX_TRANSPARENT | WS_EX_LAYERED
                            | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        self.hidden_from_capture = bool(
            user.SetWindowDisplayAffinity(handle, WDA_EXCLUDEFROMCAPTURE))

    def show(self, step):
        line = f"JARVIS is using this screen  ·  {step}  ·  move the mouse to take over"
        if line != self.text:
            self.text = line
            cv = self.cv
            cv.delete("label")
            t = cv.create_text(self.w // 2, self.h - 74, text=line, fill="#f4ebdd",
                               font=("Segoe UI", 11), tags="label")
            x0, y0, x1, y1 = cv.bbox(t)
            box = cv.create_rectangle(x0 - 20, y0 - 10, x1 + 20, y1 + 10,
                                      fill="#211a15", outline="#8f5f2e", tags="label")
            cv.tag_lower(box, t)
        if not self.shown:
            self.shown = True
            self.win.deiconify()
            self.win.update_idletasks()
            give_up_focus()

    def hide(self):
        if self.shown:
            self.shown = False
            self.win.withdraw()
