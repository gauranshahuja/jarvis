"""Start-up: makes every part and connects them."""

import os
import threading
import time

from jarvis import paths
from jarvis.core import State, Voice, load_config
from jarvis.ears import listen
from jarvis.mind.brain import Brain
from jarvis.ui import hologram, window


def main():
    paths.adopt_old_files()
    if not os.path.isdir(paths.asset("vosk-en")):
        raise SystemExit("The speech model is missing. Run setup.bat first.")
    window.crisp()
    state = State()
    voice = Voice(state)
    brain = Brain(voice, state)

    # voice lock — load the owner's voiceprint if enrolled
    auth = None
    try:
        from jarvis.ears.voicelock import VoiceAuth
        auth = VoiceAuth()
        auth.load()
    except Exception as e:
        print("voice lock unavailable:", e)

    threading.Thread(target=listen.Ears(brain, state, auth).run, daemon=True).start()

    # persistent timers/reminders — survive restarts
    try:
        from jarvis.skills.reminders import Reminders
        rem = Reminders(voice)
        brain.ctx.reminders = rem
        rem.start()
    except Exception as e:
        print("reminders unavailable:", e)

    # proactive voice — JARVIS speaks on its own (greetings, hourly, reminders)
    try:
        from jarvis.skills.proactive import Proactive
        proactive = Proactive(voice, state)
        brain.ctx.proactive = proactive
        proactive.start()
    except Exception as e:
        print("proactive voice unavailable:", e)

    # face recognition — greet the owner by name at startup, then camera off
    try:
        from jarvis.ears.face import FaceAuth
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

    # remote bridge — phone/other devices send commands over the network
    # (off unless "bridge_enabled": true in config.json)
    try:
        from jarvis.ui import phone as bridge
        bridge.start(brain, state)
    except Exception as e:
        print("remote bridge unavailable:", e)

    # his place behind the desktop icons ("desktop_mode": true in config.json)
    if load_config().get("desktop_mode"):
        try:
            hologram.of(brain).on_desktop(True)
        except Exception as e:
            print("desktop unavailable:", e)

    def greet():
        time.sleep(1.5)
        voice.say(greeting() + (" Everything is in order." if brain.agent
                                and brain.agent.enabled else " I'm listening."))
    threading.Thread(target=greet, daemon=True).start()
    window.run(state, brain, auth)


def greeting(hour=None):
    hour = time.localtime().tm_hour if hour is None else hour
    if 5 <= hour < 12:
        return "Good morning, sir."
    if 12 <= hour < 17:
        return "Good afternoon, sir."
    if 17 <= hour < 22:
        return "Good evening, sir."
    return "Working late, sir?"
