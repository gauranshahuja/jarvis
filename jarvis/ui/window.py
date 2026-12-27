"""
The JARVIS window: a slowly turning sphere of light, what was said, and very
little else. "More" opens the history and the switches; Settings appears once
the unlock phrase has been spoken.
"""

import ctypes
import math
import os
import threading
import time
import tkinter as tk

from jarvis.core import State  # noqa: F401  (the type of `state` below)

INK, RAISED = "#100e0c", "#1b1815"
TEXT, DIM, FAINT = "#f5f0e8", "#978d82", "#4a433c"
GOLD, WARN = "#e3bd84", "#e59a82"
IDLE, SPEAK, TALKING = (232, 149, 74), (255, 207, 146), (150, 190, 180)

W, H, MORE = 380, 560, 210          # logical pixels, before display scaling
FRAMES, FPS = 150, 20               # one turn of the sphere


def crisp():
    """Draw at the display's real resolution. Without this Windows stretches
    the window on a scaled display, and all text goes soft."""
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


# ---------------------------------------------------------------- the sphere

class Sphere:
    """The turning sphere, drawn once into grey pictures at double size and
    then only recoloured, which costs next to nothing while it runs."""

    def __init__(self, size):
        self.size = size
        self.frames = [None] * FRAMES
        threading.Thread(target=self._draw_all, daemon=True).start()

    def _draw_all(self):
        import numpy as np
        from PIL import Image, ImageDraw
        big, r = self.size * 2, self.size * .8
        rng = np.random.default_rng(5)
        rings = []
        for radius, count, tx, tz in ((1.0, 13, .5, .35), (.93, 11, -.75, .2),
                                      (.82, 9, .15, -.95)):
            cx, sx, cz, sz = math.cos(tx), math.sin(tx), math.cos(tz), math.sin(tz)
            turn = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ \
                np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
            a = np.linspace(0, 2 * math.pi, 73)
            for i in range(count):
                y = math.sin(((i + .5) / count - .5) * math.pi * .92)
                q = math.sqrt(1 - y * y)
                p = np.stack([np.cos(a) * q, np.full_like(a, y), np.sin(a) * q])
                rings.append(((turn @ p) * radius, rng.random(), 1 + i % 2))
        yy, xx = np.mgrid[0:big, 0:big]
        d = np.hypot(xx - big / 2, yy - big / 2) / r
        heart = 235 * np.exp(-(d / .045) ** 2) + 95 * np.exp(-(d / .2) ** 1.3)
        for n in range(FRAMES):
            t = n / FRAMES
            c, s = math.cos(2 * math.pi * t), math.sin(2 * math.pi * t)
            picture = Image.new("L", (big, big))
            draw = ImageDraw.Draw(picture)
            for p, phase, laps in rings:
                x, z = p[0] * c + p[2] * s, p[2] * c - p[0] * s
                px, py = big / 2 + x * r, big / 2 - p[1] * r
                along = (np.linspace(0, 1, 72, endpoint=False) - t * laps - phase) % 1
                light = (34 + 26 * z[:-1]) + 175 * along ** 16 * (.6 + .4 * z[:-1])
                for k in range(72):
                    draw.line((px[k], py[k], px[k + 1], py[k + 1]),
                              fill=int(max(8, light[k])), width=2)
            grey = np.asarray(picture, dtype=np.float32) + heart
            self.frames[n] = Image.fromarray(np.clip(grey, 0, 255).astype("uint8")) \
                .resize((self.size, self.size), Image.LANCZOS)
            time.sleep(.02)         # let the speech model load alongside

    def picture(self, moment, colour, strength):
        """The frame for a moment in time, or None while it is being drawn."""
        frame = self.frames[int(moment * FPS) % FRAMES] or self.frames[0]
        if frame is None:
            return None
        ink = [int(INK[i:i + 2], 16) for i in (1, 3, 5)]
        palette = []
        for v in range(256):
            k = min(1.0, v / 255 * strength)
            white = max(0.0, k - .6) / .4
            for base, tint in zip(ink, colour):
                lit = base + (tint - base) * min(1.0, k * 1.25)
                palette.append(int(lit + (255 - lit) * white * .75))
        shown = frame.copy()
        shown.putpalette(palette)
        return shown.convert("RGB")


# ---------------------------------------------------------------- small parts

class Kit:
    """Fonts and plain controls, all scaled to the display."""

    def __init__(self, root):
        self.k = root.winfo_fpixels("1i") / 96

    def px(self, n):
        return round(n * self.k)

    def font(self, size, light=False):
        return ("Segoe UI Light" if light else "Segoe UI", -self.px(size))

    def label(self, parent, text="", size=13, colour=DIM, light=False, **kw):
        return tk.Label(parent, text=text, fg=colour, bg=parent["bg"], bd=0,
                        padx=0, font=self.font(size, light), **kw)

    def link(self, parent, text, action, colour=DIM):
        """A button that is just its word."""
        b = tk.Button(parent, text=text, command=action, fg=colour, bg=parent["bg"],
                      activeforeground=TEXT, activebackground=parent["bg"], bd=0,
                      relief="flat", highlightthickness=0, cursor="hand2",
                      font=self.font(13), padx=0, pady=self.px(6))
        b.bind("<Enter>", lambda e: b.config(fg=TEXT))
        b.bind("<Leave>", lambda e: b.config(fg=colour))
        b.bind("<FocusIn>", lambda e: b.config(fg=TEXT))
        b.bind("<FocusOut>", lambda e: b.config(fg=colour))
        return b

    def switch(self, parent, text, variable, action=None):
        """A row with an on/off switch at its right end."""
        from PIL import Image, ImageDraw, ImageTk
        row = tk.Frame(parent, bg=parent["bg"])
        self.label(row, text, 14, TEXT).pack(side="left")
        w, h = self.px(38), self.px(22)
        pictures = {}
        for on in (False, True):
            im = Image.new("RGB", (w * 4, h * 4), parent["bg"])
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), h * 2,
                                fill=GOLD if on else "#3a342e")
            r, x = h * 1.5, (w * 4 - h * 2) if on else h * 2
            d.ellipse((x - r, h * 2 - r, x + r, h * 2 + r),
                      fill="#1a1612" if on else "#978d82")
            pictures[on] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS),
                                              master=row)

        def flip(_=None):
            variable.set(not variable.get())
            if action:
                action()
        b = tk.Button(row, command=flip, bd=0, relief="flat", bg=parent["bg"],
                      activebackground=parent["bg"], highlightthickness=self.px(1),
                      highlightbackground=parent["bg"], highlightcolor=GOLD,
                      cursor="hand2", padx=0, pady=0)
        b.pictures = pictures
        show = lambda *_: b.winfo_exists() and b.config(image=pictures[bool(variable.get())])  # noqa: E731
        variable.trace_add("write", show)
        show()
        b.pack(side="right")
        row.switch = b
        return row

    def field(self, parent, variable, secret=False, width=None):
        """A text field with a single line under it."""
        box = tk.Frame(parent, bg=parent["bg"])
        e = tk.Entry(box, textvariable=variable, fg=TEXT, bg=parent["bg"], bd=0,
                     insertbackground=GOLD, relief="flat", highlightthickness=0,
                     selectbackground="#5a4a35", font=self.font(15),
                     show="•" if secret else "", **({"width": width} if width else {}))
        e.pack(fill="x", ipady=self.px(5))
        line = tk.Frame(box, height=max(1, self.px(1)), bg=FAINT)
        line.pack(fill="x")
        e.bind("<FocusIn>", lambda _: line.config(bg=GOLD))
        e.bind("<FocusOut>", lambda _: line.config(bg=FAINT))
        box.entry = e
        return box


# ---------------------------------------------------------------- settings

def open_settings(root, state, brain, kit):
    from jarvis.mind.budget import BUDGET
    from jarvis.mind.claude_api import DEFAULT_MODEL, MODELS
    from jarvis.core import load_config, save_config
    cfg, px = load_config(), kit.px

    win = tk.Toplevel(root, bg=INK)
    win.title("JARVIS Settings")
    win.attributes("-topmost", True)
    win.minsize(px(440), 0)
    win.resizable(False, False)
    _dark_title_bar(win)
    page = tk.Frame(win, bg=INK)
    page.pack(fill="both", expand=True, padx=px(32), pady=px(26))

    def title(text, top=22):
        kit.label(page, text, 13, DIM, anchor="w").pack(fill="x", pady=(px(top), px(2)))

    def switch(text, name, default):
        v = tk.BooleanVar(win, value=bool(cfg.get(name, default)))
        kit.switch(page, text, v).pack(fill="x", pady=px(5))
        return v

    def choice(variable, options):
        shown = tk.StringVar(win, value=variable.get() + "  ▾")
        variable.trace_add("write", lambda *_: shown.set(variable.get() + "  ▾"))
        m = tk.OptionMenu(page, variable, *options)
        m.shown = shown
        m.config(indicatoron=False, fg=TEXT, bg=INK, activeforeground=TEXT, activebackground=RAISED,
                 bd=0, relief="flat", highlightthickness=0, anchor="w",
                 font=kit.font(15), padx=0, cursor="hand2",
                 textvariable=shown)
        m["menu"].config(fg=TEXT, bg=RAISED, activeforeground="#1a1612",
                         activebackground=GOLD, bd=0, font=kit.font(14))
        m.pack(fill="x")

    title("Claude API key", 0)
    key_var = tk.StringVar(win, value=cfg.get("anthropic_api_key", ""))
    key_box = kit.field(page, key_var, secret=True)
    key_box.pack(fill="x")

    title("Model")
    model_var = tk.StringVar(win, value=cfg.get("ai_model") or DEFAULT_MODEL)
    choice(model_var, MODELS)

    title("Monthly limit, US dollars")
    limit_var = tk.StringVar(win, value=f"{BUDGET.limit():g}")
    kit.field(page, limit_var).pack(fill="x")

    tk.Frame(page, bg=INK, height=px(18)).pack()
    agent_var = switch("Claude can act on this PC", "agent_enabled", False)
    screen_var = switch("He can see and use the screen", "screen_control", True)
    phone_var = switch("He can use my Android phone", "phone_control", False)
    hindi_var = tk.BooleanVar(win, value=cfg.get("lang", "en") == "hi")
    kit.switch(page, "Reply in Hinglish", hindi_var).pack(fill="x", pady=px(5))
    bridge_var = switch("Phone and other PCs can connect", "bridge_enabled", False)
    desk_var = switch("He lives on the desktop", "desktop_mode", False)
    from jarvis import autostart
    start_var = tk.BooleanVar(win, value=autostart.enabled())
    kit.switch(page, "Start with Windows", start_var).pack(fill="x", pady=px(5))

    if bridge_var.get():
        from jarvis.ui import phone as bridge

        def copy(name):
            win.clipboard_clear()
            win.clipboard_append(bridge.ensure_token(name))
            status.config(text="Copied.", fg=DIM)
        kit.label(page, bridge.address(), 13, DIM, anchor="w", justify="left",
                  wraplength=px(370)).pack(fill="x", pady=(px(6), 0))
        row = tk.Frame(page, bg=INK)
        row.pack(fill="x")
        kit.link(row, "Copy phone token", lambda: copy("bridge_token"), GOLD).pack(side="left")
        kit.link(row, "Copy device token", lambda: copy("device_token"), GOLD) \
            .pack(side="left", padx=px(22))

    title("Phrase that opens Settings")
    secret_var = tk.StringVar(win, value=cfg.get("secret_word", "override protocol"))
    kit.field(page, secret_var).pack(fill="x")

    end = tk.Frame(page, bg=INK)
    end.pack(fill="x", pady=(px(24), 0))
    status = kit.label(end, "", 13, DIM, anchor="w", justify="left", wraplength=px(230))
    status.pack(side="left")

    def save():
        try:
            limit = max(0.0, float(limit_var.get()))
        except ValueError:
            status.config(text="The monthly limit has to be a number.", fg=WARN)
            return
        new = load_config()
        restart = bool(new.get("bridge_enabled", False)) != bridge_var.get()
        new.update(
            anthropic_api_key=key_var.get().strip(), ai_model=model_var.get(),
            monthly_budget_usd=limit, agent_enabled=agent_var.get(),
            screen_control=screen_var.get(), phone_control=phone_var.get(), bridge_enabled=bridge_var.get(),
            lang="hi" if hindi_var.get() else "en", desktop_mode=desk_var.get(),
            secret_word=secret_var.get().strip().lower() or "override protocol")
        save_config(new)
        state.lang = new["lang"]
        brain.reload_settings()
        from jarvis.ui.hologram import of
        try:
            if start_var.get() != autostart.enabled():
                autostart.set_enabled(start_var.get())
            of(brain).on_desktop(desk_var.get())
        except OSError as e:
            status.config(text=f"Saved, but: {e}", fg=WARN)
            return
        if agent_var.get() and not new["anthropic_api_key"]:
            status.config(text="Saved. Claude still needs an API key.", fg=WARN)
        elif restart:
            status.config(text="Saved. Restart JARVIS to change the connection.", fg=DIM)
        else:
            status.config(text="Saved.", fg=DIM)

    kit.link(end, "Save", save, GOLD).pack(side="right")
    kit.link(end, "Close", win.destroy).pack(side="right", padx=px(22))
    win.bind("<Escape>", lambda _: win.destroy())
    win.save = save
    return win


# ---------------------------------------------------------------- the window

def run(state, brain, auth=None):
    root = tk.Tk()
    root.withdraw()
    root.title("JARVIS")
    root.configure(bg=INK)
    kit = Kit(root)
    px = kit.px
    root.geometry(f"{px(W)}x{px(H)}")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    _dark_title_bar(root)
    _icon(root)

    size = px(270)
    sphere = Sphere(size)
    canvas = tk.Canvas(root, width=px(W), height=px(312), bg=INK, highlightthickness=0)
    canvas.pack()
    spot = canvas.create_image(px(W) // 2, px(164))

    heard = kit.label(root, "Loading the speech model", 13, wraplength=px(316))
    heard.pack(pady=(px(4), 0))
    said = kit.label(root, "", 20, TEXT, light=True, wraplength=px(324), justify="center")
    said.pack(pady=(px(8), 0))

    # ----- the panel behind "More" -----
    more = tk.Frame(root, bg=INK, height=px(MORE))
    more.pack_propagate(False)
    history = tk.Text(more, bg=INK, fg=DIM, bd=0, highlightthickness=0, height=6,
                      font=kit.font(13), wrap="word", state="disabled", cursor="arrow",
                      spacing3=px(5))
    history.tag_configure("jarvis", foreground=TEXT)
    history.pack(fill="both", expand=True, padx=px(28))
    wake = tk.BooleanVar(root, value=state.need_wake)
    kit.switch(more, "Wait for “Jarvis”", wake,
               lambda: setattr(state, "need_wake", wake.get())) \
        .pack(fill="x", padx=px(28), pady=(px(8), 0))
    locked = auth is not None and auth.enabled
    kit.label(more, "Only your voice is obeyed" if locked
              else "Any voice is obeyed. The README explains the voice lock.",
              12, anchor="w").pack(fill="x", padx=px(28), pady=(px(4), px(6)))

    # ----- the foot -----
    foot = tk.Frame(root, bg=INK)
    foot.pack(side="bottom", fill="x", padx=px(28), pady=px(16))
    spent = kit.label(foot, "", 13)
    spent.pack(side="left")

    def toggle_more():
        if more.winfo_ismapped():
            more.pack_forget()
            root.geometry(f"{px(W)}x{px(H)}")
            more_link.config(text="More")
        else:
            root.geometry(f"{px(W)}x{px(H + MORE)}")
            more.pack(side="bottom", fill="x")
            more_link.config(text="Less")

    def hologram():         # not on this thread: he may be busy with something
        threading.Thread(target=brain.handle, args=("open the hologram",),
                         daemon=True).start()
    more_link = kit.link(foot, "More", toggle_more)
    more_link.pack(side="right")
    kit.link(foot, "Hologram", hologram).pack(side="right", padx=px(20))
    settings_link = kit.link(foot, "Settings",
                             lambda: open_settings(root, state, brain, kit), GOLD)

    corner = f"+{root.winfo_screenwidth() - px(W + 24)}+{root.winfo_screenheight() - px(H + 90)}"
    began = time.time()
    see = {"level": 0.0, "colour": IDLE, "history": None, "budget": 0.0,
           "working": False, "overlay": None, "needed": time.time(), "aside": False, "question": "", "ask": None}

    def ask(question):
        """Show word for word what a yes would allow; "" takes it away."""
        if see["ask"] is not None:
            see["ask"].destroy()
            see["ask"] = None
        if not question:
            return
        w = see["ask"] = tk.Toplevel(root, bg=INK)
        w.title("JARVIS: say yes to allow this")
        w.attributes("-topmost", True)
        _dark_title_bar(w)
        lines = sum(1 + len(x) // 78 for x in question.split("\n"))
        if lines > 24:
            kit.label(w, f"{lines} lines. Scroll to read all of it before you say yes.", 14, WARN,
                      anchor="w").pack(fill="x", padx=px(18), pady=(px(12), 0))
        words = tk.Text(w, bg=INK, fg=TEXT, bd=0, highlightthickness=0, wrap="word", width=78,
                        height=min(26, 2 + lines),
                        font=("Consolas", -px(13)), padx=px(18), pady=px(14))
        words.insert("1.0", question)
        words.config(state="disabled")
        if lines > 24:
            slide = tk.Scrollbar(w, command=words.yview)
            slide.pack(side="right", fill="y")
            words.config(yscrollcommand=slide.set)
        words.pack(fill="both", expand=True)

    def tick():
        now = time.time()
        question = brain.agent.question
        if question != see["question"]:
            see["question"] = question
            ask(question)
        talking = state.conversation and now < state.conv_until
        # ----- sphere -----
        goal = SPEAK if state.speaking else TALKING if talking else IDLE
        see["colour"] = tuple(a + (b - a) * .15 for a, b in zip(see["colour"], goal))
        level = .35 + .3 * math.sin(now * 9) * math.sin(now * 23) if state.speaking \
            else state.level
        see["level"] += (level - see["level"]) * .25
        picture = sphere.picture(now - began, see["colour"], .95 + see["level"] * 1.1)
        if picture is not None and root.state() == "normal":
            from PIL import ImageTk
            see["image"] = ImageTk.PhotoImage(picture, master=root)
            canvas.itemconfig(spot, image=see["image"])
        # ----- words -----
        heard.config(text=state.problem or "Loading the speech model"
                     if state.problem or state.status == "loading"
                     else state.partial or state.heard or "Say “Jarvis”")
        said.config(text=_shorten(state.reply))
        # ----- he is using the screen: step aside, show the frame -----
        at_work = state.work.active and state.work.where == "screen"
        if at_work != see["working"]:
            see["working"] = at_work
            try:
                if see["working"]:
                    if see["overlay"] is None:
                        from jarvis.ui.overlay import Overlay
                        see["overlay"] = Overlay(root)
                    root.withdraw()
                else:
                    see["overlay"].hide()
                    root.deiconify()
            except Exception as e:
                print("screen frame:", e)
        if see["working"] and see["overlay"]:
            see["overlay"].show((state.work.steps or ["Starting"])[-1])
        # ----- he lives on the desktop: this window only comes when it is needed -----
        if state.on_desktop and not see["working"]:
            from jarvis.ui import desktop
            x, y = root.winfo_pointerxy()
            over = not see["aside"] and 0 <= x - root.winfo_rootx() < root.winfo_width() \
                and -px(32) <= y - root.winfo_rooty() < root.winfo_height()
            if state.problem or state.status == "loading" or over or more.winfo_ismapped() \
                    or (state.awake and not desktop.in_front()):
                see["needed"] = now
            if see["aside"] and see["needed"] == now:
                see["aside"] = False
                root.geometry(corner)
            elif not see["aside"] and now - see["needed"] > 4:
                see["aside"] = True         # out of sight, not hidden: coming back from
                root.geometry("+-9000+-9000")   # that would take the keyboard from you
        elif see["aside"] and not see["working"]:
            see["aside"] = False
            root.geometry(corner)
        # ----- now and then -----
        if now - see["budget"] > 3:
            see["budget"] = now
            from jarvis.mind.budget import BUDGET
            s = BUDGET.status()
            low = s["spent"] is None or s["spent"] >= s["limit"] * .95
            spent.config(fg=WARN if low else DIM, text="Spending record unreadable"
                         if s["spent"] is None else f"${s['spent']:.2f} of ${s['limit']:g}")
        if state.settings_unlocked and not settings_link.winfo_ismapped():
            settings_link.pack(side="right", padx=(px(20), 0))
        if state.open_settings:
            state.open_settings = False
            open_settings(root, state, brain, kit)
        if see["history"] != state.history:
            see["history"] = list(state.history)
            history.config(state="normal")
            history.delete("1.0", "end")
            for who, words in state.history:
                history.insert("end", words + "\n", "jarvis" if who == "jarvis" else "")
            history.config(state="disabled")
            history.see("end")
        root.after(1000 // FPS, tick)

    root.protocol("WM_DELETE_WINDOW", lambda: os._exit(0))
    root.attributes("-alpha", 0.0)
    root.deiconify()

    def fade(step=0):
        root.attributes("-alpha", min(1.0, step / 14))
        if step < 14:
            root.after(30, fade, step + 1)
    tick()
    fade()
    from jarvis.ui import welcome
    if welcome.wanted():
        root.after(900, welcome.show, root, state, brain, kit)
    root.mainloop()


def _shorten(text, most=170):
    """Long answers are heard in full; the window shows how they begin."""
    if len(text) <= most:
        return text
    return text[:most].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def _icon(root):
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
    im = Image.new("RGBA", (256, 256))
    d = ImageDraw.Draw(im)
    d.ellipse((20, 20, 236, 236), outline=GOLD, width=9)
    d.ellipse((74, 20, 182, 236), outline=GOLD, width=6)
    d.ellipse((20, 74, 236, 182), outline=GOLD, width=6)
    glow = Image.new("RGBA", im.size)
    ImageDraw.Draw(glow).ellipse((92, 92, 164, 164), fill="#fff1d8")
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(9)))
    root.icon = [ImageTk.PhotoImage(im.resize((n, n), Image.LANCZOS), master=root)
                 for n in (64, 32, 16)]
    root.iconphoto(True, *root.icon)


def _dark_title_bar(root):
    try:
        root.update_idletasks()
        handle = ctypes.windll.user32.GetParent(root.winfo_id())
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(on), 4)
        colour = ctypes.c_int(int(INK[5:7] + INK[3:5] + INK[1:3], 16))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 35, ctypes.byref(colour), 4)
    except (AttributeError, OSError):
        pass
