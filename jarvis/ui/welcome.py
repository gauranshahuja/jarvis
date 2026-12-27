"""The first start on a PC: one window that asks for every permission at once.
Nothing in it is on before you switch it on, and Settings can change it later."""

import os
import tkinter as tk

from jarvis import autostart
from jarvis.core import load_config, save_config

ASKS = (    # name in config.json, what is asked, what it means
    ("agent_enabled", "Act on this PC",
     "With Claude. Commands that only read run at once; any other shows itself and waits for your yes."),
    ("screen_control", "See and use the screen",
     "Claude gets screenshots, clicks and types. Move the mouse and he stops."),
    ("phone_control", "Use my Android phone",
     "Connect it with tools\\phone.bat. He asks before anything is sent, paid or deleted."),
    ("desktop_mode", "Live on the desktop", "He takes the place of your wallpaper, behind the icons."),
    ("start", "Start with Windows", "The microphone then listens for his name whenever you are signed in."),
)


def microphone_allowed():
    """Does Windows let desktop programs hear? True when it doesn't say."""
    import winreg
    place = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for hive, path in ((winreg.HKEY_LOCAL_MACHINE, place), (winreg.HKEY_CURRENT_USER, place),
                       (winreg.HKEY_CURRENT_USER, place + r"\NonPackaged")):
        try:
            with winreg.OpenKey(hive, path) as k:
                if winreg.QueryValueEx(k, "Value")[0] == "Deny":
                    return False
        except OSError:
            pass
    return True


def wanted():
    return not load_config().get("welcomed")


def show(root, state, brain, kit):
    from jarvis.ui.window import DIM, GOLD, INK, TEXT, WARN, _dark_title_bar
    px, cfg = kit.px, load_config()
    win = tk.Toplevel(root, bg=INK)
    win.title("JARVIS: what may he do?")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    _dark_title_bar(win)
    page = tk.Frame(win, bg=INK)
    page.pack(fill="both", expand=True, padx=px(32), pady=px(26))
    kit.label(page, "What may he do?", 24, TEXT, light=True, anchor="w").pack(fill="x")

    def explain(text, colour=DIM):
        kit.label(page, text, 13, colour, anchor="w", justify="left", wraplength=px(330)) \
            .pack(fill="x", pady=(0, px(12)))

    explain("Choose now. You can change all of it later in Settings.")
    if microphone_allowed():
        kit.label(page, "Hear you", 14, TEXT, anchor="w").pack(fill="x")
        explain("Windows allows the microphone. Recordings stay on this PC; with Claude on, your words go to Anthropic.")
    else:
        kit.label(page, "Hear you", 14, TEXT, anchor="w").pack(fill="x")
        explain("Windows blocks the microphone for desktop apps, so he can't hear you yet.", WARN)
        kit.link(page, "Open the Windows setting", lambda: os.startfile("ms-settings:privacy-microphone"), GOLD) \
            .pack(anchor="w", pady=(0, px(8)))

    # an earlier version let him use the screen unless told otherwise
    now = {"screen_control": bool(cfg.get("agent_enabled")), **cfg, "start": autostart.enabled()}
    answers = {}
    for name, ask, means in ASKS:
        answers[name] = tk.BooleanVar(win, value=bool(now.get(name, False)))
        kit.switch(page, ask, answers[name]).pack(fill="x")
        explain(means)

    kit.label(page, "Claude API key", 13, DIM, anchor="w").pack(fill="x")
    key = tk.StringVar(win, value=cfg.get("anthropic_api_key", ""))
    kit.field(page, key, secret=True).pack(fill="x")

    end = tk.Frame(page, bg=INK)
    end.pack(fill="x", pady=(px(20), 0))
    status = kit.label(end, "", 13, WARN, anchor="w", justify="left", wraplength=px(190))
    status.pack(side="left")

    def everything():
        for v in answers.values():
            v.set(True)

    def begin():
        chosen = {n: v.get() for n, v in answers.items()}
        start = chosen.pop("start")
        if chosen["agent_enabled"] and not key.get().strip() and not status["text"]:
            status.config(text="Acting on the PC needs the key. Press Begin again to go on without it.")
            return
        save_config({**load_config(), **chosen, "anthropic_api_key": key.get().strip(), "welcomed": True})
        brain.reload_settings()
        problem = ""
        try:
            if start != autostart.enabled():
                autostart.set_enabled(start)
            from jarvis.ui.hologram import of
            of(brain).on_desktop(chosen["desktop_mode"])
        except Exception as e:
            problem = f"Saved, but: {e}"
        if problem:
            status.config(text=problem)
        else:
            win.destroy()

    kit.link(end, "Begin", begin, GOLD).pack(side="right")
    kit.link(end, "Allow everything", everything).pack(side="right", padx=px(22))
    win.answers, win.everything, win.begin, win.key = answers, everything, begin, key
    return win
