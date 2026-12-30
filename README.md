<div align="center">

# 🤖 J.A.R.V.I.S.

### A movie-style voice assistant for Windows — English + Hindi, offline skills, an optional Claude agent that can work on your screen, a 3D hologram you move by hand, and a phone remote.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![Whisper](https://img.shields.io/badge/Whisper_%2B_Vosk-Offline_STT-FF6F00?style=flat-square)
![OpenCV](https://img.shields.io/badge/OpenCV-Face_%26_Hand-5C3EE8?style=flat-square&logo=opencv&logoColor=white)
![Offline](https://img.shields.io/badge/Core-Offline-2ea44f?style=flat-square)
![Platform](https://img.shields.io/badge/Windows-0078D6?style=flat-square&logo=windows&logoColor=white)

*Speech recognition runs locally (Whisper and Vosk). It talks back, can recognize your face and obey only your voice, and with a Claude API key it gets things done.*

</div>

---

## ⚡ Highlights

| | |
|---|---|
| 🗣️ **Fully offline speech** | A light recogniser waits for the name, then Whisper and a Hindi model write down the phrase |
| 💬 **Talks without the internet** | A small language model on this PC chats when Claude is off or out of budget |
| 📈 **Learns** | New phrases, corrections and small skills, which you can review and undo |
| 🌐 **Bilingual** | Understands & replies in **English and Hindi** (native Hinglish, not translation) |
| 🧠 **Optional Claude agent** | Works through multi-step requests, searches the web, remembers you, uses your screen |
| 💵 **Monthly budget** | Claude calls stop before they can pass your limit (default $400) |
| 🔮 **Hologram screen** | 3D workspace in the browser, moved with your hands; shows your `.stl` models |
| 📱 **Phone + other PCs** | Talk to him from your phone; control your other computers |
| 👤 **Face recognition** | Greets you by name, self-learning, fully offline (OpenCV LBPH) |
| 🔒 **Voice lock** | Obeys *only* your enrolled voiceprint — ignores everyone else |
| ✋ **Hand & eye control** | Your hand becomes the mouse; or drive the cursor with your head/eyes |
| 🪄 **Hand magic** | Doctor-Strange / Iron-Man gesture spells — portals, lightning, energy balls |
| 🛠️ **26 voice skills** | Apps, web, media, timers, maths, notes, system reports & more |
| 📦 **Standalone build** | One click → a portable `.exe` you can share (no Python needed) |

## 🚀 Quick Start

1. Double-click **`setup.bat`**. It installs the Python packages and downloads the speech models, the voice and the hologram files (about 2.2 GB, of which 1.8 GB is the offline chat; `setup.bat --no-chat` leaves that out), and checks each one. Run it again any time; finished steps are skipped. Each PC needs its own setup: a `.venv` copied or synced from another PC does not work, and setup makes it again.
2. Double-click **`run.bat`**. The first time, one window asks what he may do: act on the PC, use the screen, your phone, the desktop, start with Windows. Everything new is off until you allow it.

Needs Windows 10 or 11 and Python 3.13. Linux and Mac can only be controlled from a Windows PC, with `tools\connector.py`. If setup says the Microsoft Visual C++ runtime is missing, run `winget install Microsoft.VCRedist.2015+.x64`.

When the window says *listening*:

> 🎙️ *"Jarvis, open chrome"* · *"Jarvis, system status"* · *"Jarvis, magic mode"* · *"Jarvis, speak Hindi"*

Talk over him with *"Jarvis"* and he stops to listen. *"Jarvis, stop"* also cancels what he is doing.

**Voices:** the default voice, `en_GB-alan-medium`, is **not licensed for commercial use**, so it is left out of the shareable build. To use another [Piper voice](https://huggingface.co/rhasspy/piper-voices), put it in `assets\voices\` and set `"voice_model"` in `data\config.json`. Without one, the Windows voice is used.

## 🎙️ Voice Skills

A skill answers only when the whole sentence is that command, so ordinary talk never sets one off. Two commands can be joined with *and*.

| Say "Jarvis, ..." | Does |
|---|---|
| `open chrome / vs code / <any installed app>` | Opens it (auto-discovers Start Menu apps) |
| `search for <x>` / `youtube <x>` / `wikipedia <x>` | Web search |
| `volume up / mute`, `play / pause / next song` | Volume & media |
| `minimize / close window`, `switch app`, `show desktop` | Window control |
| `set a timer for 5 minutes` / `remind me in 10 minutes` | Timers & reminders (**survive restart**) |
| `what is 15 percent of 2000` | Maths & percentages |
| `take a note <x>` / `read my notes` | Notes |
| `what's the capital of japan` / any question | Looks it up, reads the answer aloud |
| `system status` / `battery` / `diagnostics` | Spoken CPU / RAM / battery report |
| `open the hologram` | 3D screen you move with your hands |
| `live on the desktop` / `leave the desktop` | he and the PC's details as your wallpaper |
| `how much have I spent` | This month's Claude cost and limit |
| `magic mode` / `iron man` / `doctor strange` | **Fullscreen cinematic hand-magic** ✨ |
| `hand tracking` / `virtual mouse` | Hand becomes the mouse |
| `eye control` | Hands-free head/eye cursor |
| `speak hindi` / `speak english` | Switch language |
| `wake me up at 7` / `subah 7 baje jagana` | Alarm (**survives restart**) |
| `close chrome` / `chrome band karo` | Closes a common app |
| `weather in mumbai` / `mumbai ka mausam batao` | Weather of any city |
| `brightness up` / `brightness kam karo` | Laptop screen brightness |
| `daily briefing` / `aaj ka haal batao` | Time, date, weather, battery, reminders |
| `take a screenshot` / `type <words>` | Screenshot / dictation |
| `lock the computer` / `shutdown` / `restart` / `sign out` | System (all but lock ask first) |

*…and more — see the full list in the sections below.*

## 🪄 The gesture experiences

These need the separate `hand-trackpad` folder next to this one. All launched by voice:

- **"magic mode"** → a fullscreen, cinematic 3D magic window. Starts **LOCKED** — perform your secret **key spell** (default: fist → open palm → horns 🤘) to unlock. Then cast spells with real 3D depth: portals, tilted shields, **lightning between your hands**, a **3D energy ball you grow and throw**, a **force-field dome**, and **time-freeze**. Only your enrolled voice can launch it.
- **"hand tracking"** → your hand becomes the mouse (in-air and on-surface).
- **"eye control"** → hands-free cursor; move your head, blink to click.

## 🔮 Hologram screen

Say **"Jarvis, show yourself"** or press *Hologram*. A ball of light in seven turning layers around a small metal heart, in glowing vapour, with thousands of particles that move with his voice and make way for your hand, the time, and this month's Claude cost. When he works on your screen, you see it here. The page measures your graphics chip and picks the finest picture it can draw smoothly; on weak chips the vapour is left out. If the PC has two graphics cards, choose *High performance* for your browser in Windows *Graphics settings* for the best picture.

Press the hand button to use the webcam: pinch to grab, flick to throw, pinch with both hands to resize. The camera picture never leaves the browser. Put `.stl` files in `models\\` to look at them.

## 🖥️ On the desktop

Say **"Jarvis, live on the desktop"** (or *"desktop par aao"*), or switch on *He lives on the desktop* in Settings. He then stands where the wallpaper is, behind your icons, with the PC's details beside him: time, Windows, graphics, processor, memory, storage, network, battery, the busiest programs and this month's Claude cost. He rests small until you say **"Jarvis"**; if a window is in the way, his small window comes up in the corner and leaves again. While a window covers the desktop he draws nothing. Your own wallpaper is not changed: *"leave the desktop"* (*"desktop se hato"*) brings it back.

The picture is drawn by Microsoft Edge or Chrome in a profile of its own (about 500 MB of memory). *Start with Windows* in Settings starts him when you sign in.

## 🔐 Security

- **Voice lock** — install it with `setup.bat --voice-lock` (large: it needs PyTorch), then run `tools\enroll.bat` once; JARVIS builds a 256-number voiceprint and from then on obeys *only* your voice (in testing: owner matched 0.99, others rejected at 0.45).
- **Face recognition** — run `tools\enroll_face.bat`; greets you by name, self-learns over time, fully offline (OpenCV LBPH). *(Your enrolled face/voice data stays local and is git-ignored.)*
- **Hidden settings** — the API-key panel stays invisible until you speak a secret word (*"override protocol"*).

## 🌐 English + Hindi

Say **"speak Hindi"** → JARVIS switches to natural Hinglish (*"Mera naam JARVIS hai, sir"*, *"Abhi 3 baj rahe hain"*) — replies, greetings, and hourly chimes all switch. It also **understands** Hindi commands (*"awaaz badhao"*, *"chrome chalu karo"*, *"agla gaana"*) via a Hindi speech model that hears each phrase beside Whisper. If neither makes a command of it, Claude gets both versions.

## 🧠 Claude: brain, agent and budget

Say **"override protocol"** to open Settings and paste a **Claude API key**. Without a key everything offline still works. *(The key is stored in `data\config.json`, which is git-ignored.)*

**Agent mode** (a switch in Settings) lets Claude act instead of only answer: *"open notepad and type my shopping list"*, *"find out why my disk is full"*. He can use the voice skills, PowerShell, web search, your other computers, and the screen itself.

- **He uses the screen** like a person: he takes screenshots, clicks and types. An amber frame shows when he is doing it, and the hologram and phone page show what he sees. **Move the mouse and he stops.** Screenshots are sent to the Claude API. Only the main display is used, and programs running as administrator can't be clicked.
- **Commands** run by themselves only when they are known to do nothing but read (`Get-Process`, `Get-ChildItem`, ...). Every other command needs one "yes", and so does reading files that usually hold passwords or keys, or files the command does not name plainly (`*.json`). A window (and the phone page) shows the exact command, because Claude's own description of it could be wrong. The rule is `decide()` in `jarvis\mind\policy.py`.
- **Deleting** needs your "yes" twice, and that covers one deletion. It is recognised from the command (`Remove-Item`, `rm`, `drop table`, ...), the Delete key or Ctrl+D in Explorer, a button or menu item called *Delete*, and a drop on the Recycle Bin. A program or script that deletes under another name asks once, like any command; on the screen, a delete button with only a picture may not be recognised.
- **On the screen** he can't type into a terminal or the Run box, or enter a line in Explorer or Start that could start a command. Other clicks and typing do not ask, so watch him the first few times.
- **What he keeps:** a new skill always needs a "yes". A fact or phrase needs one when he has read a page, file or screen in that conversation, since the idea may have come from there.
- **The budget** (`jarvis\mind\budget.py`): before each call, the most it could cost is added to what was spent. If that passes the monthly limit, the call is not made. One request that reaches $3 asks before it carries on. This counts JARVIS's own calls only, so set the same limit in the [Claude Console](https://platform.claude.com/spending/spend-limits) as a second lock.

| `data\config.json` | Default | |
|---|---|---|
| `ai_model` | `claude-opus-5-6` | any model in Settings |
| `monthly_budget_usd` | `400` | hard stop |
| `task_budget_usd` | `3` | one request asks after this much; `0` = never |
| `screen_control` | `true` | may use the screen in agent mode |
| `agent_web_search` | `true` | $10 per 1,000 searches |
| `barge_in` | `true` | saying "Jarvis" interrupts him |

## 📱 Phone and other computers

Switch on *Phone and other PCs can connect* in Settings and restart. JARVIS then answers on this PC and on its [Tailscale](https://tailscale.com) address, not on the ordinary Wi-Fi address, where others could read the token. So install Tailscale on this PC and on the phone or other computer first. (`"bridge_host": "0.0.0.0"` in `data\config.json` opens it to the whole network, unencrypted. Not advised.)

- **Phone:** open the address shown in Settings and enter the phone token. Whoever has that token controls this PC. Browsers allow the microphone only on `https` pages; on the plain address, use the keyboard's dictation key. `tailscale serve 8765` gives the laptop an `https` address.
- **Another computer** (Windows, Linux, Mac): copy `tools\connector.py` there and run `python connector.py`. It asks for the address and the *device* token, shows every command it runs, and stops when you close it. It connects only over `https`: run `tailscale serve --bg 8765` on the laptop and use the address that shows. The first computer to use a name keeps it; to free a name, remove it from `data\devices.json`. Then: *"Jarvis, restart nginx on ubuntu"*.

### Your Android phone, controlled from this PC

Run `tools\phone.bat` once: it uses Google's `adb` (`winget install Google.PlatformTools`) and connects by cable or Wi-Fi. Then say *"open WhatsApp on my phone and write to Mom that I'm late"*. Claude sees the phone's screen, taps, swipes and types.

- **He asks before** anything is sent, called, installed or allowed, before buttons without a name, and twice before anything is paid or deleted. The question shows the button, the app and the text that would go out; a yes covers that one step. He goes by the name Android gives a button, so an app that names its buttons oddly can slip past: watch him the first few times.
- **He never types** into fields marked as password, PIN, one-time code or card.
- It needs this PC switched on, Claude, and USB debugging on the phone. USB debugging gives this PC wide access to the phone, so switch it off when you no longer use this. iPhones can't be controlled this way.

### JARVIS as an app on the Android phone itself

`android/` is a separate app (Android 11 or newer) that needs no PC. Press the round button, say what you want, and Claude reads the screen, taps, swipes, types and opens apps. It has its own API key, kept encrypted on the phone, and its own monthly limit (10 dollars at first).

**Install:** build the APK (below), copy it to the phone, open it there and allow the installation. The app then explains each permission it needs. Android blocks the last one, *accessibility*, for apps from outside the Play Store: open *Settings → Apps → JARVIS → ⋮ → Allow restricted settings* first.

- **He asks before** anything is sent, called, paid, deleted, installed or allowed, before buttons he doesn't know, and twice for money and deleting. The question lies over the app and shows everything that would be sent. He can't press it himself. The words he knows are English and Hindi; in other languages he asks more often.
- **He never types** into fields for passwords, PINs, codes or cards, and sends no picture of the screen while one is shown.
- **Stop** is on the screen and in the notification while he works. He listens only after you press the button.
- **What leaves the phone:** your words, and while he works the pictures and texts of the screen, go to Anthropic. The phone's own speech service, usually Google's, turns your voice into text.
- He can still make mistakes. Watch him, above all in banking and shopping apps.

**Build:** needs a JDK 17 and the Android SDK (platform 34). In `android/`: `gradlew assembleDebug` → `app/build/outputs/apk/debug/app-debug.apk`. `gradlew testDebugUnitTest` checks the rules without a phone.

## 🌙 Without Claude

Commands work as always. A question is looked up on the web and read out as found. For talk, a small model (Qwen 3.5) runs on this PC; it is started when needed and stopped after ten quiet minutes. It uses the 2B model when about 2.3 GB of memory is free, else the 0.8B one. It is simple company, in English only, and is never asked for facts, because it makes them up.

## 📈 Learning

- *"When I say movie time, turn the volume up and open Chrome"* → a new phrase.
- *"I said system status"* right after a mishearing → he remembers the correction.
- *"Jarvis, learn to …"* → Claude writes a small skill and asks for your "yes" before it is run or kept; the code is shown in a window. A skill file that was changed afterwards is not run. It is tried in a separate process and refused if it fails, or if it would take over an existing command. One that fails twice is switched off.
- *"Improve yourself"* → he reviews what went wrong lately.

Everything learned is in `data\learned\` as plain files. He is told never to change his own program, settings, budget or rules. That is an instruction to Claude, not a lock.

## 🧩 Architecture

```
main.py            → start here (run.bat)
jarvis/app.py      → makes every part and connects them
jarvis/core.py     → shared state, voice queue, the Skill class     paths.py → where files are
jarvis/ears/       → listen (name, phrase), words (Whisper), hindi, voicelock, face
jarvis/voice/      → neural (offline British voice)
jarvis/mind/       → brain (who answers), router (is it a command?), agent + claude_api (Claude),
                     chat (offline talk), answers (web), learn, memory, policy, budget
jarvis/skills/     → builtin (all voice skills), apps, reminders, proactive
jarvis/hands/      → screen (sees, clicks, types), devices (other computers)
jarvis/ui/         → window, hologram, phone, overlay, web/
android/           → the app for Android phones (Kotlin)
tools/             → install (setup.bat), connector (runs on other PCs), enrolment
tests/             → checks, no key or microphone needed
data/              → yours: settings, key, spending, memory, learned (git-ignored)
assets/            → downloaded models (git-ignored)     models/ → your .stl files
```

Run the checks with `.venv\Scripts\python.exe -m unittest discover -s tests -t .`

**Add your own command:** open `jarvis\skills\builtin.py`, copy a `Skill` class, set its `triggers`, implement `run()`, register it in `build_skills()`, and add an example to `jarvis\mind\examples.py`.

## 📦 Standalone build

Double-click **`build.bat`** → `dist\JARVIS\JARVIS.exe`, a portable folder you can zip and share (no Python needed). See [DISTRIBUTION.md](DISTRIBUTION.md).

---

<div align="center">
<sub>Built by <a href="https://github.com/gauranshahuja">Gauransh Ahuja</a> · Python · Vosk · OpenCV · Claude</sub>
</div>
