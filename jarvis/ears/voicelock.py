"""
Voice authentication — JARVIS only obeys the enrolled owner's voice.

On first run you record a few seconds of your speech ("enrollment"); this is
turned into a 256-number voiceprint (a speaker embedding) and saved. After
that, every spoken command is embedded the same way and compared to your
voiceprint by cosine similarity. Below the threshold → ignored.

Fully offline (Resemblyzer / a small pretrained speaker encoder).
"""

import os
import threading

import numpy as np

from jarvis.core import load_config, save_config
from jarvis.paths import data

VOICEPRINT_PATH = data("voiceprint.npy")
SAMPLE_RATE = 16000

# Strict by default — only the owner's voice. Lower it in config.json
# ("voice_threshold") if your own voice gets rejected too often.
DEFAULT_THRESHOLD = 0.75


class VoiceAuth:
    def __init__(self):
        self.encoder = None
        self.voiceprint = None
        self.enabled = False
        self.threshold = float(load_config().get("voice_threshold", DEFAULT_THRESHOLD))
        self._load_lock = threading.Lock()

    # ---- lazy model load (it's ~50MB and a couple seconds to spin up) ----
    def _ensure_encoder(self):
        with self._load_lock:
            if self.encoder is None:
                from resemblyzer import VoiceEncoder
                self.encoder = VoiceEncoder(verbose=False)
        return self.encoder

    def embed(self, pcm_int16):
        """Voiceprint for a chunk of 16-bit-PCM speech (numpy int16 or bytes)."""
        if isinstance(pcm_int16, (bytes, bytearray)):
            pcm_int16 = np.frombuffer(pcm_int16, dtype=np.int16)
        wav = pcm_int16.astype(np.float32) / 32768.0
        return self._ensure_encoder().embed_utterance(wav)

    # ---- enrollment ----
    def is_enrolled(self):
        return os.path.exists(VOICEPRINT_PATH)

    def load(self):
        if self.is_enrolled():
            self.voiceprint = np.load(VOICEPRINT_PATH)
            self.enabled = True
        return self.enabled

    def enroll(self, samples):
        """samples: list of int16 PCM arrays of your speech. Averaged into one
        robust voiceprint."""
        embeds = [self.embed(s) for s in samples if len(s) > SAMPLE_RATE // 2]
        if not embeds:
            return False
        vp = np.mean(embeds, axis=0)
        vp = vp / (np.linalg.norm(vp) + 1e-9)
        np.save(VOICEPRINT_PATH, vp)
        self.voiceprint = vp
        self.enabled = True
        return True

    def reset(self):
        if os.path.exists(VOICEPRINT_PATH):
            os.remove(VOICEPRINT_PATH)
        self.voiceprint = None
        self.enabled = False

    # ---- verification ----
    def score(self, pcm_int16):
        """Cosine similarity (−1..1) of this audio to the owner's voiceprint."""
        if self.voiceprint is None:
            return 1.0  # not enrolled -> accept everything
        emb = self.embed(pcm_int16)
        emb = emb / (np.linalg.norm(emb) + 1e-9)
        return float(np.dot(emb, self.voiceprint))

    def verify(self, pcm_int16):
        return self.score(pcm_int16) >= self.threshold

    def set_threshold(self, value):
        self.threshold = max(0.4, min(value, 0.95))
        cfg = load_config()
        cfg["voice_threshold"] = round(self.threshold, 2)
        save_config(cfg)
