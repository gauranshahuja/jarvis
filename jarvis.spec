# PyInstaller spec for JARVIS — builds a one-folder app (dist/JARVIS/).
# Build with:  .venv\Scripts\pyinstaller.exe jarvis.spec  (or run build.bat)
#
# One-folder (not one-file) on purpose: the speech models are ~134 MB; a single
# .exe would be huge and slow to start. The folder ships JARVIS.exe plus its
# dependencies and the model folders, and starts fast.

import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

block_cipher = None
HERE = os.getcwd()

# --- collect data/binaries for the ML libs that ship non-Python assets ---
datas = []
binaries = []
hiddenimports = [
    "sounddevice", "vosk", "resemblyzer", "psutil", "cv2", "faster_whisper",
    "numpy", "scipy", "scipy.special", "scipy.signal",
    "sklearn.utils._typedefs",
]

for pkg in ("mediapipe", "vosk", "resemblyzer", "librosa", "sklearn",
            "sounddevice", "scipy", "cv2", "piper_tts", "onnxruntime", "faster_whisper", "ctranslate2"):
    try:
        datas += collect_data_files(pkg)
        binaries += collect_dynamic_libs(pkg)
    except Exception:
        pass

# --- ship the speech models + hand model as data folders ---
# (PyInstaller puts them in _internal; paths.shipped() looks next to JARVIS.exe
# first, then there)
# assets/voices is left out on purpose: en_GB-alan-medium is not licensed for
# commercial use, so it must not ride along in a build that gets shared. For
# your own copy, copy assets/voices next to JARVIS.exe by hand.
for folder in ("assets/vosk-en", "assets/vosk-hi", "assets/web", "assets/whisper-base"):
    if os.path.isdir(os.path.join(HERE, folder)):
        datas.append((folder, folder))
datas.append(("jarvis/ui/web", "ui/web"))
for f in ("config.json.example",):
    if os.path.exists(os.path.join(HERE, f)):
        datas.append((f, "."))

a = Analysis(
    ["main.py"],
    pathex=[HERE],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "PyQt5", "PySide2", "IPython", "pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="JARVIS",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,            # no black console window; it's a GUI app
    icon=None,
)
coll = COLLECT(
    exe, a.binaries, a.zipfiles, a.datas,
    strip=False, upx=False, name="JARVIS",
)
