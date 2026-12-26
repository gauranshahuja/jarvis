"""
JARVIS holographic HUD — a fullscreen, movie-style interface.

A dark fullscreen canvas with a big 3D reactor at the centre and floating
translucent panels around it: live clock/date, CPU/RAM/battery gauges, a
rotating 3D wireframe globe, a voice waveform, system status, and a scrolling
conversation log. Everything animates and reacts to your voice (state.level).

Driven by the same `State` object as the main window, so what JARVIS hears and
says appears here live. Press F or Esc to leave fullscreen / close the HUD.
"""

import math
import time
import datetime
import tkinter as tk

from core import load_config

try:
    import psutil
except Exception:
    psutil = None


# palette
CYAN = "#d9853b"
CYAN_DIM = "#6b4325"
AMBER = "#f5ba60"
GREEN = "#7fb0a6"
GRID = "#2a1e15"
INK = "#14100d"
WHITE = "#f3e6d2"


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


def _blend(a, b, k):
    k = max(0.0, min(1.0, k))
    return _hex(tuple(a[i] + (b[i] - a[i]) * k for i in range(3)))


C_IDLE = (217, 133, 59)
C_SPEAK = (255, 214, 150)
C_CONV = (127, 176, 166)


# 12 edges of a cube for the wireframe globe/box hologram
_CUBE = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
_CUBE_EDGES = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
               (0, 4), (1, 5), (2, 6), (3, 7)]


def run_hud(state, brain=None):
    root = tk.Toplevel() if tk._default_root else tk.Tk()
    root.title("JARVIS")
    root.configure(bg=INK)
    root.attributes("-fullscreen", True)
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    W = root.winfo_screenwidth()
    H = root.winfo_screenheight()
    cv = tk.Canvas(root, width=W, height=H, bg=INK, highlightthickness=0)
    cv.pack(fill="both", expand=True)

    cx, cy = W // 2, H // 2
    t0 = time.time()
    lvl = [0.0]
    wave = [0.0] * 120
    stats = {"cpu": 0.0, "ram": 0.0, "batt": None, "ts": 0.0}
    INK_RGB = (20, 16, 13)

    def color(rgb_a=C_IDLE):
        if state.speaking:
            return C_SPEAK
        if state.conversation and time.time() < state.conv_until:
            return C_CONV
        return rgb_a

    # ---- panel frame helper (translucent-looking bracketed box) ----
    def panel(x, y, w, h, title, col):
        cv.create_rectangle(x, y, x + w, y + h, outline=_blend((30, 23, 18), col, 0.4),
                            fill="")
        cv.create_rectangle(x, y, x + w, y + h, outline=_blend(INK_RGB, col, 0.10))
        b = 14
        for (ox, oy, sx, sy) in ((x, y, 1, 1), (x + w, y, -1, 1),
                                 (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
            cv.create_line(ox, oy, ox + b * sx, oy, fill=_hex(col), width=2)
            cv.create_line(ox, oy, ox, oy + b * sy, fill=_hex(col), width=2)
        if title:
            cv.create_text(x + 10, y + 12, text=title, anchor="w",
                           fill=_hex(col), font=("Consolas", 9, "bold"))

    # ---- project a 3D point (rotating) to 2D ----
    def proj(p, rx, ry, scale, ox, oy):
        x, y, z = p
        # rotate Y then X
        x, z = x * math.cos(ry) - z * math.sin(ry), x * math.sin(ry) + z * math.cos(ry)
        y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
        f = 2.6 / (2.6 + z)  # perspective
        return ox + x * scale * f, oy + y * scale * f

    def refresh_stats():
        if psutil and time.time() - stats["ts"] > 1.0:
            try:
                stats["cpu"] = psutil.cpu_percent()
                stats["ram"] = psutil.virtual_memory().percent
                b = psutil.sensors_battery()
                stats["batt"] = b.percent if b else None
            except Exception:
                pass
            stats["ts"] = time.time()

    def gauge(x, y, r, frac, label, col):
        """A circular arc gauge 0..1."""
        cv.create_oval(x - r, y - r, x + r, y + r, outline=_blend(INK_RGB, col, 0.15))
        cv.create_arc(x - r, y - r, x + r, y + r, start=90,
                      extent=-int(360 * frac), style=tk.ARC,
                      outline=_hex(col), width=4)
        cv.create_text(x, y - 4, text=f"{int(frac*100)}%", fill=WHITE,
                       font=("Consolas", 13, "bold"))
        cv.create_text(x, y + 14, text=label, fill=_hex(col),
                       font=("Consolas", 8))

    def tick():
        cv.delete("all")
        t = time.time() - t0
        col = color()
        ch = _hex(col)
        dim = _blend(INK_RGB, col, 0.35)
        lvl[0] += (state.level - lvl[0]) * 0.3
        L = lvl[0]
        refresh_stats()

        # ---- background grid (perspective floor + faint full grid) ----
        for gx in range(0, W, 60):
            cv.create_line(gx, 0, gx, H, fill=_blend(INK_RGB, col, 0.05))
        for gy in range(0, H, 60):
            cv.create_line(0, gy, W, gy, fill=_blend(INK_RGB, col, 0.05))
        # sweeping scan line
        sy = int((t * 90) % H)
        cv.create_line(0, sy, W, sy, fill=_blend(INK_RGB, col, 0.16))

        # ============ CENTRE: big 3D reactor ============
        R = min(W, H) * 0.20 * (1 + L * 0.12)
        tilt = 0.5 + 0.22 * math.sin(t * 0.7)
        for rf, wd in ((1.0, 3), (0.84, 2), (0.66, 2), (0.46, 2)):
            cv.create_oval(cx - R * rf, cy - R * rf * tilt,
                           cx + R * rf, cy + R * rf * tilt,
                           outline=_blend(INK_RGB, col, 0.5 + 0.1), width=wd)
        rot = math.degrees(t * 40)
        for i in range(18):
            a = rot + i * 20
            cv.create_arc(cx - R * 0.74, cy - R * 0.74 * tilt,
                          cx + R * 0.74, cy + R * 0.74 * tilt,
                          start=a, extent=12, style=tk.ARC, outline=ch, width=4)
        # counter-rotating triangles
        for d in (1, -1):
            pts = []
            for j in range(3):
                ang = math.radians(rot * d * 1.4 + j * 120)
                pts += [cx + R * 0.32 * math.cos(ang),
                        cy + R * 0.32 * tilt * math.sin(ang)]
            cv.create_polygon(pts, outline=ch, fill="", width=1)
        for rr, kk in ((R * 0.20, 0.2), (R * 0.12, 0.5), (R * 0.06, 1.0)):
            cv.create_oval(cx - rr, cy - rr * tilt, cx + rr, cy + rr * tilt,
                           fill=_blend(col, (255, 244, 226), kk), outline="")
        # radiating voice spectrum
        for i in range(60):
            a = math.radians(i * 6 - 90)
            amp = L * R * 0.4 * (0.5 + 0.5 * math.sin(t * 6 + i))
            r0 = R * 1.05
            x0 = cx + r0 * math.cos(a); y0 = cy + r0 * tilt * math.sin(a)
            x1 = cx + (r0 + amp) * math.cos(a); y1 = cy + (r0 + amp) * tilt * math.sin(a)
            cv.create_line(x0, y0, x1, y1, fill=ch if amp > 2 else dim, width=2)

        # ============ TOP-LEFT: clock / date ============
        panel(40, 40, 300, 110, "CHRONO", col)
        now = datetime.datetime.now()
        cv.create_text(60, 95, text=now.strftime("%H:%M:%S"), anchor="w",
                       fill=WHITE, font=("Consolas", 34, "bold"))
        cv.create_text(60, 130, text=now.strftime("%A, %d %B %Y"), anchor="w",
                       fill=ch, font=("Consolas", 11))

        # ============ TOP-RIGHT: system gauges ============
        panel(W - 340, 40, 300, 150, "SYSTEM", col)
        if psutil:
            gauge(W - 270, 130, 38, stats["cpu"] / 100, "CPU", col)
            gauge(W - 190, 130, 38, stats["ram"] / 100, "MEM", col)
            if stats["batt"] is not None:
                gauge(W - 110, 130, 38, stats["batt"] / 100, "BATT", col)
        else:
            cv.create_text(W - 190, 130, text="stats n/a", fill=dim,
                           font=("Consolas", 10))

        # ============ BOTTOM-LEFT: 3D wireframe globe ============
        gx, gy, gs = 140, H - 150, 70
        panel(40, H - 250, 220, 210, "GEO-SCAN", col)
        for a, b in _CUBE_EDGES:
            p0 = proj(_CUBE[a], t * 0.5, t * 0.8, gs, gx, gy)
            p1 = proj(_CUBE[b], t * 0.5, t * 0.8, gs, gx, gy)
            cv.create_line(*p0, *p1, fill=ch, width=1)
        # latitude rings to make it read as a globe
        for k in range(-2, 3):
            pts = []
            for d in range(0, 361, 20):
                a = math.radians(d)
                pts.append(proj((math.cos(a), k * 0.4, math.sin(a)),
                                t * 0.5, t * 0.8, gs, gx, gy))
            for i in range(1, len(pts)):
                cv.create_line(*pts[i - 1], *pts[i], fill=dim)

        # ============ BOTTOM-CENTRE: waveform ============
        wave.append(L); del wave[0]
        wx, ww = cx - 300, 600
        wy = H - 70
        panel(wx - 20, wy - 60, ww + 40, 100, "AUDIO", col)
        step = ww / len(wave)
        for i, v in enumerate(wave):
            x = wx + i * step
            cv.create_line(x, wy - v * 45, x, wy + v * 45,
                           fill=ch if v > 0.05 else dim, width=2)

        # ============ BOTTOM-RIGHT: conversation log ============
        px, py, pw, ph = W - 360, H - 250, 320, 210
        panel(px, py, pw, ph, "COMMS", col)
        y = py + 30
        for who, txt in state.history[-6:]:
            tag = "YOU" if who == "you" else "JVS"
            c = WHITE if who == "you" else ch
            cv.create_text(px + 12, y, text=f"{tag}", anchor="w", fill=ch,
                           font=("Consolas", 8, "bold"))
            cv.create_text(px + 48, y, text=txt[:34], anchor="w", fill=c,
                           font=("Consolas", 9))
            y += 28

        # ============ TOP-CENTRE: status + live transcript ============
        status = ("SPEAKING" if state.speaking else
                  "LISTENING" if state.status != "loading" else "BOOTING")
        cv.create_text(cx, 50, text="J . A . R . V . I . S .", fill=ch,
                       font=("Consolas", 22, "bold"))
        user = load_config().get("owner_name")
        utxt = f"  ·  USER: {user} ✓" if user else ""
        cv.create_text(cx, 80,
                       text=f"[ {status} ]  ·  lang {state.lang.upper()}{utxt}",
                       fill=dim, font=("Consolas", 11))
        heard = state.partial or state.heard
        if heard:
            cv.create_text(cx, H - 300, text=heard[:70], fill=WHITE,
                           font=("Consolas", 14))
        if state.reply:
            cv.create_text(cx, H - 275, text=state.reply[:70], fill=AMBER,
                           font=("Consolas", 13, "bold"))

        cv.create_text(W - 20, H - 14, text="F = window   Esc = exit HUD",
                       anchor="e", fill=dim, font=("Consolas", 8))

        root.after(33, tick)

    def leave(_=None):
        try:
            root.destroy()
        except Exception:
            pass

    root.bind("<Escape>", leave)
    root.bind("f", leave)
    root.bind("F", leave)
    tick()
    return root
