"""
J.A.R.V.I.S. — offline voice assistant for Windows (modular edition).

Say  "Jarvis, <command>"  out loud. Fully offline (Vosk speech recognition +
Windows TTS). After a command it stays awake briefly so you can chain
follow-ups without repeating "Jarvis". Optional Claude AI brain for anything
the built-in skills don't know (set a key in config.json — see README).

The arc-reactor window shows a live mic waveform, what you said, JARVIS's
reply, and recent history. Tick/untick the wake-word requirement live.

Run:  double-click run.bat   (or  .venv\\Scripts\\python.exe jarvis.py)
"""

import json
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk

from core import HERE, State, Voice
from paths import res
from brain import Brain


def rms_level(pcm_bytes):
    """Mic loudness 0..1 from 16-bit PCM (audioop was removed in Py3.13)."""
    n = len(pcm_bytes) // 2
    if n == 0:
        return 0.0
    import array
    samples = array.array("h")
    samples.frombytes(pcm_bytes)
    total = sum(s * s for s in samples)
    return min((total / n) ** 0.5 / 3000.0, 1.0)


# ---------------------------------------------------------------------------
# Pseudo-3D UI helpers — depth on a flat tkinter canvas via perspective tricks
# ---------------------------------------------------------------------------

import random as _rnd


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


def _blend3(a, b, k):
    """Blend two (r,g,b) by k in 0..1 -> (r,g,b) tuple."""
    k = max(0.0, min(1.0, k))
    return tuple(a[i] + (b[i] - a[i]) * k for i in range(3))


def _lerp_color(a, b, k):
    """Blend two (r,g,b) by k in 0..1 -> hex string."""
    return _hex(_blend3(a, b, k))


def _ring(cv, cx, cy, rx, ry, deg, **kw):
    """An ellipse (oval) — ry < rx fakes a ring tilted away in 3D."""
    cv.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, **kw)


class Starfield:
    """Parallax dot field behind the reactor for a sense of depth."""
    def __init__(self, w, h, n=70):
        self.w, self.h = w, h
        self.stars = []
        for _ in range(n):
            z = _rnd.uniform(0.25, 1.0)          # depth: 1 = near
            self.stars.append([_rnd.uniform(0, w), _rnd.uniform(0, h), z])

    def step(self, cv, speed, color):
        for s in self.stars:
            s[0] -= speed * s[2]                 # nearer stars drift faster
            if s[0] < 0:
                s[0] = self.w
                s[1] = _rnd.uniform(0, self.h)
            r = 0.5 + s[2] * 1.8
            shade = int(40 + s[2] * 90)
            cv.create_oval(s[0] - r, s[1] - r, s[0] + r, s[1] + r,
                           fill=_lerp_color((20, 30, 45), color, s[2] * 0.5),
                           outline="")


# colour anchors used across the HUD
COL_IDLE = (39, 196, 255)     # cyan
COL_SPEAK = (255, 140, 43)    # amber
COL_CONV = (79, 209, 107)     # green
COL_WHITE = (235, 245, 255)

MODEL_DIR = res("model")
MODEL_HI_DIR = res("model-hi")  # optional Hindi model
SAMPLE_RATE = 16000
WAKE_WORDS = ("jarvis", "jervis", "javis", "jervice", "service")
CONV_WINDOW = 8.0  # seconds JARVIS keeps listening for follow-ups after a reply


# ---------------------------------------------------------------------------
# Ears — Vosk recognition with live partials, mic level, conversation mode
# ---------------------------------------------------------------------------

def listen_loop(brain, state, auth=None):
    import sounddevice as sd
    from vosk import Model, KaldiRecognizer, SetLogLevel
    SetLogLevel(-1)
    model = Model(MODEL_DIR)
    rec = KaldiRecognizer(model, SAMPLE_RATE)

    # optional Hindi recognizer — runs in parallel so Hindi speech is also
    # understood. The English-India model handles Hinglish command words well,
    # so we prefer its result and only fall back to Hindi when it's empty.
    rec_hi = None
    if os.path.isdir(MODEL_HI_DIR):
        try:
            rec_hi = KaldiRecognizer(Model(MODEL_HI_DIR), SAMPLE_RATE)
        except Exception as e:
            print("Hindi model failed to load:", e)
    audio_q = queue.Queue()

    def cb(indata, frames, t, status):
        audio_q.put(bytes(indata))

    utterance = bytearray()  # raw audio of the phrase currently being spoken
    state.status = "listening"
    with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=4000,
                           dtype="int16", channels=1, callback=cb):
        while True:
            data = audio_q.get()

            # live mic level for the waveform (skip our own TTS)
            if state.speaking:
                state.level = 0.0
                rec.Reset()
                if rec_hi:
                    rec_hi.Reset()
                state.partial = ""
                utterance.clear()
                continue
            state.level = rms_level(data)
            utterance.extend(data)

            done = rec.AcceptWaveform(data)
            if rec_hi:
                rec_hi.AcceptWaveform(data)  # keep the Hindi stream in sync
            if done:
                text = json.loads(rec.Result()).get("text", "").strip().lower()
                if not text and rec_hi:  # English heard nothing -> try Hindi
                    text = json.loads(rec_hi.Result()).get("text", "").strip().lower()
                elif rec_hi:
                    rec_hi.Result()  # consume to reset its segment
                state.partial = ""
                audio = bytes(utterance)
                utterance.clear()
                if text:
                    state.heard = text
                    _dispatch(brain, state, text, audio, auth)
            else:
                part = json.loads(rec.PartialResult()).get("partial", "")
                state.partial = part


def _dispatch(brain, state, text, audio, auth):
    woke = next((w for w in WAKE_WORDS if w in text), None)
    in_conversation = state.conversation and time.time() < state.conv_until
    if not (woke or in_conversation or not state.need_wake):
        return  # ambient speech, not addressed to JARVIS

    # voice lock: only the enrolled owner's voice is obeyed
    if auth is not None and auth.enabled:
        score = auth.score(audio)
        state.voice_score = score
        if score < auth.threshold:
            state.heard = f"(ignored — not your voice: {score:.2f})"
            return

    if woke:
        command = text.split(woke, 1)[1].strip()
        if command:
            brain.handle(command)
        else:
            brain.voice.say("Yes, sir?")
        _open_conversation(state)
    else:
        brain.handle(text)
        _open_conversation(state)


def _open_conversation(state):
    state.conversation = True
    state.conv_until = time.time() + CONV_WINDOW


# ---------------------------------------------------------------------------
# Face — arc-reactor window with waveform + history
# ---------------------------------------------------------------------------

def _open_settings_window(root, state, brain):
    """The hidden settings panel — only reachable once the secret word is
    spoken. Lets you paste the Claude API key, pick the model, language, and
    change the secret word. Saves to config.json and hot-reloads the AI brain."""
    from core import load_config, save_config
    cfg = load_config()

    win = tk.Toplevel(root)
    win.title("JARVIS — Settings  (unlocked)")
    win.configure(bg="#0b1017")
    win.geometry("460x430")
    win.attributes("-topmost", True)

    def label(text, **kw):
        tk.Label(win, text=text, fg="#7fdcff", bg="#0b1017",
                 font=("Consolas", 10, "bold"), anchor="w", **kw).pack(
            fill="x", padx=16, pady=(12, 2))

    def hint(text):
        tk.Label(win, text=text, fg="#789", bg="#0b1017",
                 font=("Consolas", 8), anchor="w", justify="left",
                 wraplength=420).pack(fill="x", padx=16)

    # --- API key ---
    label("Claude API key")
    hint("Optional. With a key, JARVIS gives smarter, more conversational "
         "answers. Without it, everything still works offline.")
    key_var = tk.StringVar(value=cfg.get("anthropic_api_key", ""))
    key_entry = tk.Entry(win, textvariable=key_var, show="•", width=52,
                         bg="#161d28", fg="#dfe", insertbackground="#dfe",
                         font=("Consolas", 10), relief="flat")
    key_entry.pack(padx=16, pady=(2, 0), ipady=4)
    show_var = tk.BooleanVar(value=False)
    tk.Checkbutton(win, text="show key", variable=show_var, fg="#9ab",
                   bg="#0b1017", selectcolor="#0b1017",
                   activebackground="#0b1017", font=("Consolas", 8),
                   command=lambda: key_entry.config(
                       show="" if show_var.get() else "•")).pack(anchor="w",
                                                                 padx=14)

    # --- model ---
    label("AI model")
    model_var = tk.StringVar(value=cfg.get("ai_model", "claude-fable-5"))
    tk.OptionMenu(win, model_var, "claude-fable-5", "claude-opus-4-8",
                  "claude-sonnet-4-6", "claude-haiku-4-5").pack(
        anchor="w", padx=14)

    # --- language ---
    label("Language")
    lang_var = tk.StringVar(value=cfg.get("lang", "en"))
    lrow = tk.Frame(win, bg="#0b1017"); lrow.pack(anchor="w", padx=14)
    for val, txt in (("en", "English"), ("hi", "Hindi / Hinglish")):
        tk.Radiobutton(lrow, text=txt, variable=lang_var, value=val,
                       fg="#9ab", bg="#0b1017", selectcolor="#0b1017",
                       activebackground="#0b1017",
                       font=("Consolas", 9)).pack(side="left", padx=4)

    # --- secret word ---
    label("Secret unlock word")
    hint("Speak this to open Settings. Keep it memorable but private.")
    secret_var = tk.StringVar(value=cfg.get("secret_word", "override protocol"))
    tk.Entry(win, textvariable=secret_var, width=52, bg="#161d28", fg="#dfe",
             insertbackground="#dfe", font=("Consolas", 10),
             relief="flat").pack(padx=16, pady=(2, 0), ipady=4)

    status = tk.Label(win, text="", fg="#4fd16b", bg="#0b1017",
                      font=("Consolas", 9))
    status.pack(pady=(10, 0))

    def save():
        cfg = load_config()
        cfg["anthropic_api_key"] = key_var.get().strip()
        cfg["ai_model"] = model_var.get()
        cfg["lang"] = lang_var.get()
        cfg["secret_word"] = secret_var.get().strip().lower() or "override protocol"
        save_config(cfg)
        state.lang = cfg["lang"]
        brain.reload_settings()  # hot-reload AI brain + secret word
        on = "on" if brain.ai.available else "off (no key)"
        status.config(text=f"✅ Saved. AI brain: {on}")

    btns = tk.Frame(win, bg="#0b1017"); btns.pack(pady=12)
    tk.Button(btns, text="Save", command=save, bg="#1f6f43", fg="white",
              font=("Consolas", 10, "bold"), relief="flat",
              padx=20, pady=4).pack(side="left", padx=6)
    tk.Button(btns, text="Close", command=win.destroy, bg="#33404f",
              fg="white", font=("Consolas", 10), relief="flat",
              padx=20, pady=4).pack(side="left", padx=6)


def run_ui(state, brain, auth=None):
    root = tk.Tk()
    root.title("J.A.R.V.I.S.")
    BG = "#05080e"
    root.configure(bg=BG)
    root.geometry("480x620")
    root.attributes("-topmost", True)

    CW, CH = 480, 300
    cv = tk.Canvas(root, width=CW, height=CH, bg=BG, highlightthickness=0)
    cv.pack()
    stars = Starfield(CW, CH)

    heard_var = tk.StringVar(value="loading speech model...")
    reply_var = tk.StringVar(value="")
    tk.Label(root, textvariable=heard_var, fg="#7fdcff", bg=BG,
             font=("Consolas", 11), wraplength=390).pack(pady=(2, 0))
    tk.Label(root, textvariable=reply_var, fg="#ffb347", bg=BG,
             font=("Consolas", 11, "bold"), wraplength=390).pack(pady=(1, 4))

    locked = auth is not None and auth.enabled
    lock_var = tk.StringVar(
        value=("🔒 voice lock ON — only your voice" if locked
               else "🔓 voice lock OFF — run enroll.bat to lock"))
    tk.Label(root, textvariable=lock_var,
             fg=("#4fd16b" if locked else "#c98"), bg=BG,
             font=("Consolas", 9)).pack()

    wake_var = tk.BooleanVar(value=True)
    conv_var = tk.StringVar(value="")
    row = tk.Frame(root, bg=BG); row.pack()
    tk.Checkbutton(row, text='wake word "Jarvis"', variable=wake_var,
                   fg="#9ab", bg=BG, selectcolor="#070b12",
                   activebackground="#070b12", font=("Consolas", 9),
                   command=lambda: setattr(state, "need_wake", wake_var.get())
                   ).pack(side="left")
    tk.Label(row, textvariable=conv_var, fg="#4fd16b", bg=BG,
             font=("Consolas", 9)).pack(side="left", padx=8)

    btnrow = tk.Frame(root, bg=BG); btnrow.pack(pady=(6, 0))
    # Holographic HUD button — the movie-style fullscreen interface
    tk.Button(btnrow, text="◈ HOLOGRAM", bg="#10324a", fg="#7fdcff",
              font=("Consolas", 9, "bold"), relief="flat", padx=10,
              command=lambda: setattr(state, "open_hud", True)).pack(side="left", padx=4)
    # Settings button — stays locked until the secret word is spoken
    settings_btn = tk.Button(
        btnrow, text="🔒 Settings (locked)", state="disabled",
        bg="#1a2230", fg="#667", font=("Consolas", 9), relief="flat",
        command=lambda: _open_settings_window(root, state, brain))
    settings_btn.pack(side="left", padx=4)

    hist = tk.Text(root, height=8, width=50, bg="#0b1017", fg="#8aa",
                   font=("Consolas", 9), bd=0, highlightthickness=0)
    hist.pack(pady=(6, 0), padx=10, fill="both")
    hist.configure(state="disabled")

    t0 = time.time()
    smooth_level = [0.0]

    def tick():
        cv.delete("all")
        cx, cy = CW // 2, 132
        t = time.time() - t0
        speaking = state.speaking
        conv = state.conversation and time.time() < state.conv_until

        # smooth the mic level so the whole HUD "breathes" without jitter
        smooth_level[0] += (state.level - smooth_level[0]) * 0.25
        lvl = smooth_level[0]

        # colour: cyan idle -> amber speaking -> green conversation
        if speaking:
            col = COL_SPEAK
        elif conv:
            col = _blend3(COL_IDLE, COL_CONV, 0.6)
        else:
            col = COL_IDLE
        c_hex = _hex(col)
        dim_hex = _lerp_color((10, 18, 30), col, 0.5)

        # --- parallax starfield background ---
        stars.step(cv, speed=0.5 + lvl * 2.0, color=col)

        # --- faint perspective grid (floor receding to a horizon) ---
        for i in range(1, 7):
            y = cy + 70 + i * i * 2.2
            if y < CH:
                cv.create_line(0, y, CW, y,
                               fill=_lerp_color((8, 14, 22), col, 0.10), width=1)

        # --- 3D reactor: concentric rings tilting in space ---
        pulse = 1.0 + (0.10 if speaking else 0.05) * math.sin(t * (9 if speaking else 3))
        R = (74 + lvl * 22) * pulse
        tilt = 0.55 + 0.25 * math.sin(t * 0.8)   # vertical squash = 3D tilt
        for k, (rf, wd, glow) in enumerate(((1.0, 3, 0), (0.82, 2, 0),
                                            (0.62, 2, 0), (0.40, 2, 1))):
            ry = R * rf * tilt
            shade = _lerp_color((12, 22, 36), col, 0.4 + 0.15 * k)
            _ring(cv, cx, cy, R * rf, ry, 0, outline=shade, width=wd)
        # rotating segmented arc-reactor ring (gear look) on a tilted ellipse
        rot = math.degrees(t * 1.1)
        for i in range(14):
            a = rot + i * (360 / 14)
            cv.create_arc(cx - R * 0.7, cy - R * 0.7 * tilt,
                          cx + R * 0.7, cy + R * 0.7 * tilt,
                          start=a, extent=14, style=tk.ARC,
                          outline=c_hex, width=4)
        # counter-rotating inner triangle (energy core lattice)
        rin = R * 0.34
        for d in (1, -1):
            pts = []
            for j in range(3):
                ang = math.radians(rot * d * 1.6 + j * 120)
                pts += [cx + rin * math.cos(ang),
                        cy + rin * tilt * math.sin(ang)]
            cv.create_polygon(pts, outline=c_hex, fill="", width=1)
        # white-hot core with stacked fake-bloom halos
        for rr, kk in ((22, 0.15), (15, 0.4), (9, 0.75), (5, 1.0)):
            cv.create_oval(cx - rr, cy - rr * tilt - 0, cx + rr, cy + rr * tilt,
                           fill=_lerp_color(col, COL_WHITE, kk), outline="")

        # --- animated corner brackets (HUD frame) ---
        b, m = 16, 10
        for (ox, oy, sx, sy) in ((m, m, 1, 1), (CW - m, m, -1, 1),
                                 (m, CH - m, 1, -1), (CW - m, CH - m, -1, -1)):
            cv.create_line(ox, oy, ox + b * sx, oy, fill=dim_hex, width=2)
            cv.create_line(ox, oy, ox, oy + b * sy, fill=dim_hex, width=2)

        # --- sweeping scan line ---
        sy = (t * 60) % CH
        cv.create_line(0, sy, CW, sy, fill=_lerp_color((8, 14, 22), col, 0.18),
                       width=1)

        # --- circular spectrum: bars radiating from the reactor by mic level ---
        for i in range(48):
            a = math.radians(i * (360 / 48) - 90)
            amp = lvl * 38 * (0.5 + 0.5 * math.sin(t * 6 + i))
            r0 = R * 1.08
            x0 = cx + r0 * math.cos(a); y0 = cy + r0 * tilt * math.sin(a)
            x1 = cx + (r0 + amp) * math.cos(a)
            y1 = cy + (r0 + amp) * tilt * math.sin(a)
            cv.create_line(x0, y0, x1, y1,
                           fill=c_hex if amp > 2 else dim_hex, width=2)

        if state.status == "loading":
            heard_var.set("loading speech model...")
        elif state.partial:
            heard_var.set("... " + state.partial)
        else:
            heard_var.set(("you: " + state.heard) if state.heard
                          else 'listening...  say  "Jarvis, ..."')
        reply_var.set(("jarvis: " + state.reply) if state.reply else "")

        active = state.conversation and time.time() < state.conv_until
        conv_var.set("● conversation open" if active else "")

        # secret word spoken -> unlock + reveal the settings panel
        if state.settings_unlocked and settings_btn["state"] == "disabled":
            settings_btn.config(state="normal", text="⚙ Settings (unlocked)",
                                bg="#1f6f43", fg="white")
        if state.open_settings:
            state.open_settings = False
            _open_settings_window(root, state, brain)
        if state.open_hud:
            state.open_hud = False
            try:
                import hud
                hud.run_hud(state, brain)
            except Exception as e:
                print("HUD failed:", e)

        # refresh history pane only when it changed
        if getattr(tick, "n", -1) != len(state.history):
            tick.n = len(state.history)
            hist.configure(state="normal")
            hist.delete("1.0", "end")
            for who, txt in state.history[-7:]:
                hist.insert("end", f"{'>' if who=='you' else 'J'}  {txt}\n")
            hist.configure(state="disabled")
            hist.see("end")

        root.after(33, tick)

    tick()
    root.protocol("WM_DELETE_WINDOW", lambda: os._exit(0))
    root.mainloop()


def main():
    if not os.path.isdir(MODEL_DIR):
        raise SystemExit("Speech model folder 'model' missing — see README.md")
    state = State()
    voice = Voice(state)
    brain = Brain(voice, state)

    # voice lock — load the owner's voiceprint if enrolled
    auth = None
    try:
        from voiceauth import VoiceAuth
        auth = VoiceAuth()
        auth.load()
    except Exception as e:
        print("voice lock unavailable:", e)

    # start listening immediately so the model loads during the boot animation
    threading.Thread(target=listen_loop, args=(brain, state, auth),
                     daemon=True).start()

    # persistent timers/reminders — survive restarts
    try:
        from reminders import Reminders
        rem = Reminders(voice)
        brain.ctx.reminders = rem
        rem.start()
    except Exception as e:
        print("reminders unavailable:", e)

    # proactive voice — JARVIS speaks on its own (greetings, hourly, reminders)
    try:
        from proactive import Proactive
        proactive = Proactive(voice, state)
        brain.ctx.proactive = proactive
        proactive.start()
    except Exception as e:
        print("proactive voice unavailable:", e)

    # face recognition — greet the owner by name at startup, then camera off
    try:
        from faceauth import FaceAuth
        face = FaceAuth()
        face.load()
        brain.ctx.face = face
        if face.enabled:
            def face_greet():
                time.sleep(7)  # let the boot sequence + its greeting land first
                if not state.speaking:
                    name = face.scan(seconds=3)
                    if name:
                        voice.say(f"Welcome back, {name}. Always a pleasure, sir.")
            threading.Thread(target=face_greet, daemon=True).start()
    except Exception as e:
        print("face recognition unavailable:", e)

    no_boot = "--no-boot" in sys.argv

    def start_ui():
        # one-line spoken status once the window is up (boot already greeted)
        def greet():
            time.sleep(1.0)
            extra = " AI brain online." if brain.ai.available else ""
            lock = " Voice lock active." if (auth and auth.enabled) else ""
            msg = ("Standing by." + extra + lock) if not no_boot else \
                  ("JARVIS online. All systems operational." + extra + lock)
            voice.say(msg)
        threading.Thread(target=greet, daemon=True).start()
        run_ui(state, brain, auth)

    if not no_boot:
        # cinematic boot first (its own Tk root); returns when finished/skipped
        try:
            import boot
            boot.run_boot(voice=voice)
        except Exception as e:
            print("boot sequence skipped:", e)
    start_ui()


if __name__ == "__main__":
    main()
