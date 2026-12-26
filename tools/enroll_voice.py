"""
Enroll your voice — run this once so JARVIS learns to recognise only you.

It records you reading 5 short phrases, builds your voiceprint, and saves it.
After this, run JARVIS normally (run.bat) and it will obey only your voice.

Run:  enroll.bat   (or  .venv\\Scripts\\python.exe enroll_voice.py)
Re-run any time to re-train (e.g. if your mic changed).
"""

import queue
import sys
import time

import numpy as np
import sounddevice as sd

from jarvis.ears.voicelock import VoiceAuth, SAMPLE_RATE

PHRASES = [
    "Jarvis, are all systems operational?",
    "Jarvis, open my project and search the web.",
    "Jarvis, what's the time and the weather today?",
    "Jarvis, set a timer and take a screenshot.",
    "Jarvis, this is my voice, remember it well.",
]
SECONDS = 4.0  # recording window per phrase


def record(seconds):
    q = queue.Queue()
    with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=4000,
                           dtype="int16", channels=1,
                           callback=lambda i, f, t, s: q.put(bytes(i))):
        frames = bytearray()
        t0 = time.time()
        while time.time() - t0 < seconds:
            frames.extend(q.get())
    return np.frombuffer(bytes(frames), dtype=np.int16)


def main():
    print("\n=== JARVIS voice enrollment ===")
    print("Speak naturally, at your normal distance from the mic.")
    print("You'll read 5 short phrases. Loading voice model...\n")

    auth = VoiceAuth()
    auth._ensure_encoder()  # warm up (downloads/loads the encoder once)

    samples = []
    for i, phrase in enumerate(PHRASES, 1):
        input(f"[{i}/{len(PHRASES)}] Press ENTER, then say:\n      \"{phrase}\"\n   > ")
        print("   recording... speak now")
        clip = record(SECONDS)
        level = float(np.abs(clip).mean())
        if level < 50:
            print("   (very quiet — make sure your mic works; recorded anyway)")
        samples.append(clip)
        print("   got it.\n")

    print("Building your voiceprint...")
    if auth.enroll(samples):
        print("\n✅ Done! Your voiceprint is saved.")
        print(f"   Voice lock threshold: {auth.threshold} (strict).")
        print("   Now run JARVIS (run.bat) — it will obey only your voice.")
        print("   Too strict? Lower 'voice_threshold' in config.json (e.g. 0.65).")
    else:
        print("\n❌ Enrollment failed — recordings were too short or silent.")
        print("   Check your microphone and try again.")
        sys.exit(1)


if __name__ == "__main__":
    main()
