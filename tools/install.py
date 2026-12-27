"""
Sets JARVIS up on a Windows PC. Run it through setup.bat, as often as you like:
finished steps are skipped, and a broken download is fetched again.

    setup.bat                 everything
    setup.bat --no-hindi      without the Hindi speech model (45 MB)
    setup.bat --no-chat       without the offline chat models (1.8 GB)
    setup.bat --voice-lock    also the voice lock (large: it needs PyTorch)

Every download is checked against the checksum its publisher lists, so a cut
off or altered file is never used.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON = os.path.join(HERE, ".venv", "Scripts", "python.exe")

VOSK = "https://alphacephei.com/vosk/models/"
PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alan/medium/"
THREE = "https://cdn.jsdelivr.net/npm/three@0.188.0/"          # same versions
VISION = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.5.0/"  # as holo.py

# speech models: (folder, address, md5, bytes)
MODELS = [
    ("assets/vosk-en", VOSK + "vosk-model-small-en-in-0.4.zip",
     "62fd085f33c8c5fc01a235030e2a1fe3", 37573330),
    ("assets/vosk-hi", VOSK + "vosk-model-small-hi-0.22.zip",
     "80f1265262c9a8a515f2707498e1b485", 44458845),
]
# single files: (path, address, checksum, bytes); 32 digits = md5, 64 = sha256
FILES = [
    ("assets/voices/en_GB-alan-medium.onnx", PIPER + "en_GB-alan-medium.onnx",
     "149984ff0aedb53d9d5a0051f5ce5d0532bca5237d7a8f16ec624d4d98904dd1", 63221984),
    ("assets/voices/en_GB-alan-medium.onnx.json", PIPER + "en_GB-alan-medium.onnx.json",
     "7031e69a78c5341023de991664157704abc5c2e1e8068cdf0e91c7338fcfe685", 6251),
    ("assets/web/three/three.module.js", THREE + "build/three.module.js",
     "39285d39d35cc2200d6f702a4ecdd72289ee905fdc47efee823b3b254221e25d", 675006),
    ("assets/web/three/three.core.js", THREE + "build/three.core.js",
     "d1b39908842386771ba74ea324af1e0e9778f9c3667a95fb2e4bef07038519a7", 1500994),
    ("assets/web/three/LICENSE", THREE + "LICENSE",
     "8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc", 1081),
    ("assets/web/tasks-vision/vision_bundle.mjs", VISION + "vision_bundle.mjs",
     "841243fae6e875aabc14ee1578edb8ca3eb718aaa2914685dedb9ad198a5e43e", 168229),
    ("assets/web/tasks-vision/wasm/vision_wasm_module_internal.js",
     VISION + "wasm/vision_wasm_module_internal.js",
     "359a23ccd39f2f4184bc5938d5788c859eff7f0760c36dc29b5facc3522210c8", 345266),
    ("assets/web/tasks-vision/wasm/vision_wasm_module_internal.wasm",
     VISION + "wasm/vision_wasm_module_internal.wasm",
     "9551169cf8ba633aef26ce709ec4fc9084540b119706440f66ce8f967418cf1a", 13793942),
    ("assets/web/tasks-vision/LICENSE", VISION + "LICENSE",
     "8707eef0533987efc5b155d64761eeb6e20793f50b9bd1a68dad1cf4719d0ed8", 12331),
    ("assets/web/hand_landmarker.task",
     "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
     "hand_landmarker/float16/1/hand_landmarker.task",
     "15318430ea3851670fe9914116a9cfad", 7819105),
    # speech to words (Whisper), and the two offline chat models
    ("assets/whisper-base/config.json",
     "https://huggingface.co/Systran/faster-whisper-base/resolve/"
     "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/config.json",
     "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a", 2309),
    ("assets/whisper-base/model.bin",
     "https://huggingface.co/Systran/faster-whisper-base/resolve/"
     "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/model.bin",
     "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9", 145217532),
    ("assets/whisper-base/tokenizer.json",
     "https://huggingface.co/Systran/faster-whisper-base/resolve/"
     "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/tokenizer.json",
     "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab", 2203239),
    ("assets/whisper-base/vocabulary.txt",
     "https://huggingface.co/Systran/faster-whisper-base/resolve/"
     "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/vocabulary.txt",
     "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913", 459861),
    ("assets/chat/Qwen3.5-0.8B-Q4_K_M.gguf",
     "https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/"
     "6ab461498e2023f6e3c1baea90a8f0fe38ab64d0/Qwen3.5-0.8B-Q4_K_M.gguf",
     "bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517", 532517120),
    ("assets/chat/Qwen3.5-2B-Q4_K_M.gguf",
     "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/"
     "f6d5376be1edb4d416d56da11e5397a961aca8ae/Qwen3.5-2B-Q4_K_M.gguf",
     "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223", 1280835840),
]
RUNNER = ("https://github.com/ggml-org/llama.cpp/releases/download/b13721/"
          "llama-b13721-bin-win-cpu-x64.zip",
          "70a96c31253011ed1950834ecb530e59a69054539a57d09ac87f83ca1ceea9a4", 27791359)
IMPORTS = ("vosk", "faster_whisper", "sounddevice", "piper_tts", "pyttsx3", "anthropic", "psutil",
           "PIL", "pynput", "cv2")


def checksum(path, like):
    h = hashlib.md5() if len(like) == 32 else hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def good(path, digest, size):
    return (os.path.isfile(path) and os.path.getsize(path) == size
            and checksum(path, digest) == digest)


def fetch(url, path, digest, size):
    """Download to a temporary name, check it, then move it into place."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + ".part"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    done = 0
    with urllib.request.urlopen(request, timeout=60) as r, open(part, "wb") as f:
        for block in iter(lambda: r.read(1 << 18), b""):
            f.write(block)
            done += len(block)
            if size > 1 << 20:
                print(f"\r    {done * 100 // size:3d}% of {size / 1e6:.0f} MB",
                      end="", flush=True)
    if size > 1 << 20:
        print()
    if not good(part, digest, size):
        os.remove(part)
        raise RuntimeError("the file did not match its checksum")
    os.replace(part, path)


def unpack(archive, folder):
    """Unzip a model into `folder`, dropping the archive's own top folder."""
    work = tempfile.mkdtemp(dir=HERE, prefix=".unpack-")
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(work)           # zipfile keeps names inside `work`
        inner = [os.path.join(work, n) for n in os.listdir(work)]
        source = inner[0] if len(inner) == 1 and os.path.isdir(inner[0]) else work
        os.rename(source, folder)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def pip(*args):
    env = dict(os.environ, PYTHONUTF8="1")
    subprocess.run([PYTHON, "-m", "pip", "install", "--disable-pip-version-check",
                    *args], check=True, env=env, cwd=HERE)


def works(python):
    """Does this Python start? One copied from another PC does not: it points to
    a Python that was installed there."""
    try:
        return subprocess.run([python, "-c", ""], capture_output=True).returncode == 0
    except OSError:
        return False


def main():
    ap = argparse.ArgumentParser(description="Set JARVIS up on this PC.")
    ap.add_argument("--no-hindi", action="store_true")
    ap.add_argument("--no-chat", action="store_true")
    ap.add_argument("--voice-lock", action="store_true")
    opts = ap.parse_args()
    if sys.version_info < (3, 10):
        sys.exit("JARVIS needs Python 3.10 or newer (3.13 is what it is tested on).")
    problems = []

    print("1. Python packages")
    if not works(PYTHON):
        folder = os.path.join(HERE, ".venv")
        if os.path.exists(folder):
            print("   .venv was made on another PC or is damaged: making it again")
        subprocess.run([sys.executable, "-m", "venv", "--clear", folder], check=True)
    pip("-q", "-r", "requirements.txt")
    if opts.voice_lock:
        print("   voice lock (this one takes a while)")
        # Resemblyzer asks for "webrtcvad", which has to be compiled. The
        # -wheels package is the same module, ready built.
        pip("-q", "webrtcvad-wheels", "librosa", "scipy", "torch")
        pip("-q", "--no-deps", "resemblyzer>=0.1.4")

    print("2. Speech models")
    for folder, url, digest, size in MODELS:
        target = os.path.join(HERE, *folder.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.isdir(target) or (folder.endswith("-hi") and opts.no_hindi):
            continue
        print("  ", folder)
        archive = target + ".zip"
        try:
            if not good(archive, digest, size):
                fetch(url, archive, digest, size)
            unpack(archive, target)
            os.remove(archive)
        except Exception as e:
            problems.append(f"{folder}: {e}")

    print("3. Voice and hologram files")
    for name, url, digest, size in FILES:
        path = os.path.join(HERE, *name.split("/"))
        if (opts.no_chat and "/chat/" in name) or good(path, digest, size):
            continue
        print("  ", name)
        try:
            fetch(url, path, digest, size)
        except Exception as e:
            problems.append(f"{name}: {e}")

    runner = os.path.join(HERE, "assets", "chat", "llama")
    if not opts.no_chat and not os.path.exists(os.path.join(runner, "llama-server.exe")):
        print("   llama.cpp, which runs the offline chat model")
        try:
            fetch(RUNNER[0], runner + ".zip", *RUNNER[1:])
            with zipfile.ZipFile(runner + ".zip") as z:
                z.extractall(runner)
            os.remove(runner + ".zip")
        except Exception as e:
            problems.append(f"llama.cpp: {e}")

    sys.path.insert(0, HERE)
    from jarvis import paths
    paths.adopt_old_files()

    print("4. Check")
    if os.name == "nt" and not os.path.exists(os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"), "System32", "msvcp140.dll")):
        problems.append("The Microsoft Visual C++ runtime is missing. Install it: "
                        "winget install Microsoft.VCRedist.2015+.x64")
    for module in IMPORTS + (("resemblyzer",) if opts.voice_lock else ()):
        r = subprocess.run([PYTHON, "-c", f"import {module}"], cwd=HERE,
                           capture_output=True, text=True)
        if r.returncode:
            last = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
            problems.append(f"{module} does not load: {last}")

    if os.name == "nt":       # writes a file that takes half a minute the first time
        subprocess.run([PYTHON, "-c", "from jarvis.hands.screen import name_at; name_at()"],
                       cwd=HERE, capture_output=True)

    if problems:
        print("\nNot finished yet:")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("\nReady. Start JARVIS with run.bat.")


if __name__ == "__main__":
    main()
