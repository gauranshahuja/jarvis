"""
Neural voice — a natural British male voice for JARVIS, fully offline (Piper).

Optional. Without the package or the voice file, core.Voice falls back to the
built-in Windows voice exactly as before.

    pip install piper-tts
    assets/voices/en_GB-alan-medium.onnx        (~63 MB)
    assets/voices/en_GB-alan-medium.onnx.json

Optional config.json keys (file names inside assets/voices/, without ".onnx"):

    "voice_model":    "en_GB-alan-medium"
    "voice_model_hi": ""     # separate voice for Hindi mode; empty = same voice
"""

import io
import os
import threading
import wave

from jarvis.core import load_config
from jarvis.paths import asset

DEFAULT_MODEL = "en_GB-alan-medium"
BASE_RATE = 172           # config "voice_rate" that means "normal speed"
SENTENCE_GAP = 0.15       # seconds of silence between sentences


def _load_model(name):
    path = asset("voices", name + ".onnx")
    if not os.path.exists(path):
        return None
    try:
        from piper_tts import PiperVoice
    except ImportError:            # package name before piper-tts 1.9
        from piper import PiperVoice
    return PiperVoice.load(path)


class NeuralVoice:
    def __init__(self, model, model_hi=None):
        self.model = model
        self.model_hi = model_hi
        self.lock = threading.Lock()   # speaker thread + phone bridge share it

    @classmethod
    def load(cls):
        """The configured voice, or None when it is not installed."""
        cfg = load_config()
        model = _load_model(cfg.get("voice_model") or DEFAULT_MODEL)
        if model is None:
            return None
        name_hi = cfg.get("voice_model_hi")
        return cls(model, _load_model(name_hi) if name_hi else None)

    def _chunks(self, text, lang, rate):
        """Yield (sample_rate, pcm16_mono_bytes), one item per sentence."""
        try:
            from piper_tts import SynthesisConfig
        except ImportError:
            from piper import SynthesisConfig
        model = self.model_hi if (lang == "hi" and self.model_hi) else self.model
        config = SynthesisConfig(length_scale=BASE_RATE / max(rate, 1))
        for chunk in model.synthesize(text, syn_config=config):
            gap = b"\x00\x00" * int(chunk.sample_rate * SENTENCE_GAP)
            yield chunk.sample_rate, chunk.audio_int16_bytes + gap

    def speak(self, text, lang, rate, cut=None):
        """Say it on the default speaker/earphone; returns when finished.
        Plays sentence by sentence, so a long reply starts without a wait.
        Setting the `cut` event silences him within about a tenth of a second."""
        import sounddevice as sd
        stream = None
        chunks = self._chunks(text, lang, rate)
        try:
            while not (cut and cut.is_set()):
                with self.lock:        # held to synthesize, not while playing
                    sample_rate, pcm = next(chunks, (0, b""))
                if not pcm:
                    break
                if stream is None:
                    stream = sd.RawOutputStream(samplerate=sample_rate,
                                                channels=1, dtype="int16")
                    stream.start()
                step = sample_rate // 10 * 2       # 0.1 s of 16-bit samples
                for i in range(0, len(pcm), step):
                    if cut and cut.is_set():
                        break
                    stream.write(pcm[i:i + step])
        finally:
            if stream is not None:
                if cut and cut.is_set():
                    stream.abort()     # drop what is still buffered
                else:
                    stream.stop()      # let the buffered audio play out
                stream.close()

    def wav(self, text, lang, rate):
        """The same speech as WAV bytes, for the phone bridge."""
        out = io.BytesIO()
        with self.lock, wave.open(out, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(22050)      # replaced by the voice's own rate below
            for i, (sample_rate, pcm) in enumerate(self._chunks(text, lang, rate)):
                if i == 0:
                    f.setframerate(sample_rate)
                f.writeframes(pcm)
        return out.getvalue()
