"""
Enrol your face — run once so JARVIS recognises you and greets you by name.

It opens the webcam, captures ~25 shots of your face (look at the camera and
turn your head slowly left/right/up/down for variety), then trains and saves.
After this, launch JARVIS normally — it'll say "Welcome back, <name> sir".

Run:  enroll_face.bat   (or  .venv\\Scripts\\python.exe enroll_face.py)
Re-run any time to re-train.
"""

import sys
import time

import cv2

from jarvis.ears.face import FaceAuth, SAMPLE_SIZE

TARGET = 25  # how many face crops to capture


def main():
    print("\n=== JARVIS face enrollment ===")
    name = input("What should JARVIS call you? (e.g. Gauransh): ").strip() or "sir"

    fa = FaceAuth()
    if fa.cv2 is None:
        print("OpenCV face module not available. Install opencv-contrib-python.")
        sys.exit(1)

    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Could not open the camera. Check it's connected and allowed.")
        sys.exit(1)

    print("\nLook at the camera. Slowly turn your head left, right, up, down.")
    print("Capturing... (press Q to stop early)\n")

    crops = []
    last = 0.0
    while len(crops) < TARGET:
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.flip(frame, 1)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = fa.detect(gray)
        for (x, y, w, h) in faces:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 220, 255), 2)
        # capture one crop ~every 0.25s when a face is present
        if len(faces) and time.time() - last > 0.25:
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            crops.append(cv2.resize(gray[y:y + h, x:x + w], SAMPLE_SIZE))
            last = time.time()
        cv2.putText(frame, f"captured {len(crops)}/{TARGET}", (12, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 220, 255), 2)
        cv2.imshow("JARVIS face enrollment  (Q to stop)", frame)
        if cv2.waitKey(1) & 0xFF in (ord('q'), 27):
            break

    cap.release()
    cv2.destroyAllWindows()

    print(f"\nCaptured {len(crops)} samples. Training...")
    if fa.enroll(crops, name):
        print(f"\n✅ Done! JARVIS will now recognise you, {name}.")
        print("   It learns and improves every time it sees you.")
        print("   Too strict/lenient? Adjust 'face_threshold' in config.json")
        print("   (higher = more lenient; default 70).")
    else:
        print("\n❌ Enrollment failed — not enough clear face shots. Try again "
              "with better lighting.")
        sys.exit(1)
    import os
    os._exit(0)


if __name__ == "__main__":
    main()
