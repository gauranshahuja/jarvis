# JARVIS — Standalone App

You built a standalone Windows app. The folder **`dist\JARVIS\`** contains
everything — Python, all libraries, and the speech models are inside it. No
Python install needed on the target PC.

## How to give it to someone (or move it)

1. Build once: double-click **`build.bat`** (or run `build.bat` from a terminal).
   Wait a few minutes. Output: `dist\JARVIS\`.
2. **Zip the whole `dist\JARVIS` folder** and send it. The recipient unzips it
   anywhere and double-clicks **`JARVIS.exe`** inside.
3. That's it — it runs offline. First launch loads the speech model (a few
   seconds), then the arc-reactor window appears.

> Keep the folder together — `JARVIS.exe` needs the files next to it. Don't
> pull the exe out of the folder on its own.

## What the app writes (stays in the folder)

- `config.json` — settings + (optional) API key
- `voiceprint.npy` — created if the user enrolls their voice
- `recordings\` — magic-mode videos
- `notes.txt`, `questions_log.txt`, `appcache.json`

These appear next to `JARVIS.exe` the first time they're needed, so the whole
app stays portable — copy the folder, keep your data.

## Voice enrollment & magic in the packaged app

- Voice lock: the app looks for `voiceprint.npy` next to the exe. To enroll on a
  machine without Python, you can build a second small exe from
  `enroll_voice.py` the same way, or run enrollment once from source and copy
  the resulting `voiceprint.npy` into the `dist\JARVIS` folder.
- Magic / hand-tracking / eye-control are **separate apps** in the
  `hand-trackpad` folder. Package those the same way (their own PyInstaller
  build) and place the resulting exes next to `JARVIS.exe`, or ship the
  `hand-trackpad` source folder beside it — JARVIS looks for both.

## Rebuilding after code changes

Just run `build.bat` again — it overwrites `dist\JARVIS`.

## Notes

- **Antivirus**: unsigned PyInstaller exes sometimes get a false-positive
  warning on first run. It's safe; the user can allow it. Code-signing removes
  this but needs a paid certificate.
- **Size**: ~400–600 MB unzipped (torch + mediapipe + 134 MB of speech models).
  That's normal for an offline AI app. Zipped it's smaller.
- A true single-file `JARVIS.exe` is possible (`--onefile`) but starts slowly
  (it unpacks 130 MB+ to a temp dir each launch) — the one-folder build here is
  the better experience.
