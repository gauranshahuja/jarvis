"""
Face recognition for JARVIS — greets the enrolled owner by name.

Uses OpenCV's LBPH face recogniser (offline, light, no dlib). You enrol once
(a few seconds of your face); after that JARVIS can recognise you and say
"Welcome back, <name> sir".

Self-learning: every confident recognition quietly stashes that face crop, and
once enough fresh samples pile up the recogniser retrains on them — so it keeps
getting better at recognising you over time, in different light / angles, with
no extra effort from you.

All optional: if opencv-contrib isn't installed or no face is enrolled, every
method no-ops and recognition just stays off (backward compatible).
"""

import os
import threading
import time

import numpy as np

from jarvis.core import load_config, save_config
from jarvis.paths import data

MODEL_PATH = data("face_model.yml")
NAME_PATH = data("face_name.txt")
SAMPLES_DIR = data("face_samples")      # stored crops, used for retraining
SAMPLE_SIZE = (200, 200)
DEFAULT_THRESHOLD = 70.0                # LBPH distance: lower = better match
LEARN_EVERY = 12                        # retrain after this many new good crops


def _cv2():
    try:
        import cv2
        if hasattr(cv2, "face"):
            return cv2
    except Exception:
        pass
    return None


class FaceAuth:
    def __init__(self):
        self.cv2 = _cv2()
        self.recognizer = None
        self.cascade = None
        self.name = None
        self.enabled = False
        self.threshold = float(load_config().get("face_threshold", DEFAULT_THRESHOLD))
        self._learn_buffer = []          # (gray_crop) awaiting retrain
        self._lock = threading.Lock()
        if self.cv2:
            cascade_path = os.path.join(self.cv2.data.haarcascades,
                                        "haarcascade_frontalface_default.xml")
            self.cascade = self.cv2.CascadeClassifier(cascade_path)

    # ---------- detection ----------
    def detect(self, gray):
        if self.cascade is None:
            return []
        return self.cascade.detectMultiScale(gray, 1.2, 5, minSize=(80, 80))

    def _largest_crop(self, gray):
        faces = self.detect(gray)
        if len(faces) == 0:
            return None
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        crop = gray[y:y + h, x:x + w]
        return self.cv2.resize(crop, SAMPLE_SIZE)

    # ---------- enrollment / persistence ----------
    def is_enrolled(self):
        return os.path.exists(MODEL_PATH)

    def load(self):
        if not (self.cv2 and self.is_enrolled()):
            return False
        try:
            self.recognizer = self.cv2.face.LBPHFaceRecognizer_create()
            self.recognizer.read(MODEL_PATH)
            if os.path.exists(NAME_PATH):
                with open(NAME_PATH, encoding="utf-8") as f:
                    self.name = f.read().strip() or "sir"
            self.enabled = True
        except Exception:
            self.enabled = False
        return self.enabled

    def enroll(self, crops, name):
        """Train on a list of greyscale face crops (already SAMPLE_SIZE)."""
        if not self.cv2 or len(crops) < 3:
            return False
        labels = np.zeros(len(crops), dtype=np.int32)  # single owner = label 0
        rec = self.cv2.face.LBPHFaceRecognizer_create()
        rec.train(crops, labels)
        rec.write(MODEL_PATH)
        with open(NAME_PATH, "w", encoding="utf-8") as f:
            f.write(name or "sir")
        # keep the originals so self-learning can retrain from scratch later
        os.makedirs(SAMPLES_DIR, exist_ok=True)
        for i, c in enumerate(crops):
            self.cv2.imwrite(os.path.join(SAMPLES_DIR, f"e{i:03d}.png"), c)
        self.recognizer, self.name, self.enabled = rec, (name or "sir"), True
        cfg = load_config(); cfg["owner_name"] = name or "sir"; save_config(cfg)
        return True

    def reset(self):
        for p in (MODEL_PATH, NAME_PATH):
            if os.path.exists(p):
                os.remove(p)
        self.enabled = False

    # ---------- recognition ----------
    def identify(self, gray):
        """Return the owner's name if this frame's largest face matches, else None.
        Also feeds the self-learning buffer on confident matches."""
        if not (self.enabled and self.recognizer is not None):
            return None
        crop = self._largest_crop(gray)
        if crop is None:
            return None
        label, dist = self.recognizer.predict(crop)
        if label == 0 and dist <= self.threshold:
            self._remember(crop, dist)
            return self.name
        return None

    # ---------- self-learning ----------
    def _remember(self, crop, dist):
        """Stash a strong-match crop; retrain once enough accumulate."""
        if dist > self.threshold * 0.7:   # only learn from *very* confident hits
            return
        buf = None
        with self._lock:
            self._learn_buffer.append(crop)
            if len(self._learn_buffer) >= LEARN_EVERY:
                buf = self._learn_buffer
                self._learn_buffer = []
        if buf:  # enough new confident crops -> retrain in the background
            threading.Thread(target=self._retrain, args=(buf,), daemon=True).start()

    def _retrain(self, new_crops):
        """Rebuild the model from saved originals + the new confident crops, so
        it adapts to new lighting/angles without forgetting the enrollment."""
        try:
            crops = list(new_crops)
            if os.path.isdir(SAMPLES_DIR):
                for fn in sorted(os.listdir(SAMPLES_DIR))[:200]:
                    img = self.cv2.imread(os.path.join(SAMPLES_DIR, fn),
                                          self.cv2.IMREAD_GRAYSCALE)
                    if img is not None:
                        crops.append(self.cv2.resize(img, SAMPLE_SIZE))
            if len(crops) < 5:
                return
            rec = self.cv2.face.LBPHFaceRecognizer_create()
            rec.train(crops, np.zeros(len(crops), dtype=np.int32))
            rec.write(MODEL_PATH)
            # save a few of the new crops so future retrains keep the adaptation
            os.makedirs(SAMPLES_DIR, exist_ok=True)
            existing = len(os.listdir(SAMPLES_DIR))
            for i, c in enumerate(new_crops[:6]):
                self.cv2.imwrite(os.path.join(SAMPLES_DIR,
                                 f"l{existing + i:03d}.png"), c)
            self.recognizer = rec
        except Exception:
            pass

    # ---------- live camera scan ----------
    def scan(self, seconds=3.0, camera=0):
        """Open the camera for a few seconds; return the owner's name if seen on
        a majority of frames, else None. Releases the camera afterwards."""
        if not self.enabled or not self.cv2:
            return None
        cap = self.cv2.VideoCapture(camera, self.cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = self.cv2.VideoCapture(camera)
        if not cap.isOpened():
            return None
        hits = seen = 0
        t0 = time.time()
        try:
            while time.time() - t0 < seconds:
                ok, frame = cap.read()
                if not ok:
                    continue
                gray = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2GRAY)
                if len(self.detect(gray)) == 0:
                    continue
                seen += 1
                if self.identify(gray):
                    hits += 1
        finally:
            cap.release()
        if seen >= 3 and hits >= max(2, seen // 2):
            return self.name
        return None
