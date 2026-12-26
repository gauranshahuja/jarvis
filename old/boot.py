"""
JARVIS cinematic boot sequence — the movie-style power-up.

A fullscreen black screen where init lines type out, system checks light up
green one by one, and an arc-reactor charges from a spark to full glow. Runs
once at startup, then hands off to the main interface. Skippable with any key.
"""

import datetime
import math
import time
import tkinter as tk

CYAN = "#d9853b"
GREEN = "#7fb0a6"
AMBER = "#f5ba60"
WHITE = "#f3e6d2"
DIM = "#6b4325"
INK = "#14100d"


BOOT_LINES = [
    ("Initializing J.A.R.V.I.S. core", 0.15),
    ("Loading neural speech engine", 0.25),
    ("Mounting knowledge modules", 0.20),
    ("Calibrating voice signature", 0.20),
    ("Establishing audio link", 0.18),
    ("Activating arc reactor", 0.30),
]

CHECKS = ["SPEECH", "AUDIO", "VOICE-LOCK", "AI-CORE", "INTERFACE", "REACTOR"]


def _greeting():
    h = datetime.datetime.now().hour
    if h < 12:
        return "Good morning, sir."
    if h < 17:
        return "Good afternoon, sir."
    if h < 21:
        return "Good evening, sir."
    return "Working late, sir?"


def run_boot(voice=None, on_done=None, duration=5.0):
    """Play the boot animation fullscreen. Calls on_done() when finished.
    If `voice` is given, JARVIS speaks during the sequence."""
    root = tk.Tk()
    root.title("JARVIS")
    root.configure(bg=INK)
    root.attributes("-fullscreen", True)
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    W, H = root.winfo_screenwidth(), root.winfo_screenheight()
    cv = tk.Canvas(root, width=W, height=H, bg=INK, highlightthickness=0)
    cv.pack(fill="both", expand=True)
    cx, cy = W // 2, int(H * 0.42)

    t0 = time.time()
    spoke = {"hello": False, "online": False}
    done = {"v": False}

    def finish(_=None):
        if done["v"]:
            return
        done["v"] = True
        try:
            root.destroy()
        except Exception:
            pass
        if on_done:
            on_done()

    root.bind("<Key>", finish)
    root.bind("<Button-1>", finish)

    if voice:
        # a beat in, JARVIS announces itself
        import threading
        def speak_intro():
            time.sleep(0.5)
            voice.say("Initializing.")
            time.sleep(duration * 0.62)
            voice.say(f"All systems online. {_greeting()}")
        threading.Thread(target=speak_intro, daemon=True).start()

    def tick():
        if done["v"]:
            return
        cv.delete("all")
        t = time.time() - t0
        prog = min(t / duration, 1.0)

        # faint grid
        for gx in range(0, W, 70):
            cv.create_line(gx, 0, gx, H, fill="#211a15")
        for gy in range(0, H, 70):
            cv.create_line(0, gy, W, gy, fill="#211a15")

        # ---- charging arc reactor ----
        charge = min(t / (duration * 0.85), 1.0)
        R = 30 + 90 * charge
        pulse = 1 + 0.06 * math.sin(t * 8)
        R *= pulse
        tilt = 0.55
        # rings fade in as charge rises
        for k, rf in enumerate((1.0, 0.8, 0.58, 0.4)):
            if charge > k * 0.18:
                cv.create_oval(cx - R*rf, cy - R*rf*tilt, cx + R*rf, cy + R*rf*tilt,
                               outline=CYAN if k % 2 else DIM, width=2)
        rot = math.degrees(t * 60)
        if charge > 0.3:
            for i in range(14):
                a = rot + i * (360/14)
                cv.create_arc(cx - R*0.7, cy - R*0.7*tilt, cx + R*0.7, cy + R*0.7*tilt,
                              start=a, extent=12, style=tk.ARC, outline=CYAN, width=3)
        # core brightens with charge
        cr = int(6 + 16 * charge)
        for rr, col in ((cr, WHITE), (int(cr*1.8), CYAN)):
            cv.create_oval(cx - rr, cy - rr*tilt, cx + rr, cy + rr*tilt,
                           fill=col if rr == cr else "", outline=col, width=2)
        # spark burst at full charge
        if charge >= 1.0 and t < duration * 0.9:
            for i in range(24):
                a = i * math.tau / 24
                rr = R * (1.1 + 0.3 * math.sin(t * 10 + i))
                cv.create_line(cx, cy, cx + rr*math.cos(a), cy + rr*tilt*math.sin(a),
                               fill=CYAN, width=1)

        # ---- title ----
        cv.create_text(cx, int(H*0.12), text="J . A . R . V . I . S .",
                       fill=CYAN, font=("Consolas", 32, "bold"))
        cv.create_text(cx, int(H*0.17), text="Just A Rather Very Intelligent System",
                       fill=DIM, font=("Consolas", 11))

        # ---- typed boot log (left) ----
        lx, ly = int(W*0.08), int(H*0.62)
        shown = int(prog * len(BOOT_LINES) * 1.15)
        for i, (line, _) in enumerate(BOOT_LINES):
            if i > shown:
                break
            ok = i < shown
            # typewriter effect on the current line
            if i == shown:
                frac = (prog * len(BOOT_LINES) * 1.15) - shown
                txt = line[:max(1, int(len(line) * min(frac*2, 1)))]
            else:
                txt = line
            cv.create_text(lx, ly + i*26, text=f"> {txt}", anchor="w",
                           fill=WHITE if not ok else "#b5a594",
                           font=("Consolas", 12))
            if ok:
                cv.create_text(lx + int(W*0.34), ly + i*26, text="[ OK ]",
                               anchor="w", fill=GREEN, font=("Consolas", 11, "bold"))

        # ---- system check chips (right) ----
        rx, ry = int(W*0.60), int(H*0.62)
        for i, name in enumerate(CHECKS):
            lit = prog > (i + 1) / (len(CHECKS) + 1)
            col = GREEN if lit else "#3a2e25"
            cv.create_rectangle(rx, ry + i*26 - 9, rx + 14, ry + i*26 + 5,
                                outline=col, fill=col if lit else "")
            cv.create_text(rx + 24, ry + i*26, text=name, anchor="w",
                           fill=WHITE if lit else "#6b5d50",
                           font=("Consolas", 12))

        # ---- progress bar ----
        bw = int(W*0.5); bx = cx - bw//2; by = int(H*0.92)
        cv.create_rectangle(bx, by, bx+bw, by+10, outline=DIM)
        cv.create_rectangle(bx, by, bx + int(bw*prog), by+10, outline="", fill=CYAN)
        cv.create_text(cx, by - 18, text=f"SYSTEM BOOT  {int(prog*100)}%",
                       fill=CYAN, font=("Consolas", 11, "bold"))

        if prog >= 1.0:
            cv.create_text(cx, by + 34, text=f"ALL SYSTEMS ONLINE — {_greeting()}",
                           fill=AMBER, font=("Consolas", 15, "bold"))
            # hold the final frame briefly, then hand off
            if t > duration + 1.1:
                finish()
                return
        cv.create_text(W - 16, H - 12, text="press any key to skip",
                       anchor="e", fill="#6b5d50", font=("Consolas", 9))
        root.after(33, tick)

    tick()
    root.mainloop()
