# J.A.R.V.I.S.

Your own offline voice assistant for Windows. Speech recognition runs locally
(Vosk), it talks back with the Windows voice, and a small arc-reactor window
shows a live mic waveform, what you said, and what it replied. Optional Claude
AI brain answers anything the built-in skills don't know.

## Run it

Double-click **`run.bat`**. When the reactor pulses blue, it's listening. Say:

> **"Jarvis, open chrome"**

**Want a standalone app (no Python needed)?** Double-click **`build.bat`** to
build `dist\JARVIS\JARVIS.exe` — a portable folder you can zip and share. See
[DISTRIBUTION.md](DISTRIBUTION.md).

On launch you get a **cinematic boot sequence** — system checks light up, the
arc reactor charges, and JARVIS greets you ("All systems online, good
evening sir"). Press any key to skip it, or start with `--no-boot`.

After a command it stays awake for ~8 seconds (a green "conversation open"
dot shows), so you can chain follow-ups without repeating "Jarvis". Untick the
**wake word** checkbox to make it obey every sentence.

## What it can do

Each capability is a **skill** — fuzzy phrase matching means you don't have to
say the exact words below; natural sentences work too.

| Say "Jarvis, ..." | Does |
|---|---|
| `open chrome / notepad / vs code / spotify / <any installed app>` | Opens it — discovers apps from your Start Menu automatically |
| `open trackpad / magic / eye mouse` | Launches your hand-tracking projects |
| `search for <x>` / `youtube <x>` / `wikipedia <x>` | Web search |
| `volume up / down / mute`, `play / pause / next song` | Volume & media |
| `minimize / maximize / close window`, `switch app`, `show desktop` | Window control |
| `set a timer for 5 minutes` / `remind me in 10 minutes to <x>` | Timers & reminders — **survive restart**; "cancel timer" to clear |
| `what is 15 percent of 2000` / `calculate 25 times 4` | Maths & percentages |
| `take a note <x>` / `read my notes` | Notes (saved to `notes.txt`) |
| `what's the capital of japan` / any question | Looks it up online, reads back the answer (logs it too) |
| `what did i ask` / `my questions` | Reads your recent questions back |
| `how are you` / `good morning` / `who are you` | Natural chit-chat (English + Hindi) |
| `flip a coin` / `roll a dice` / `pick a number` | Quick games (bilingual) |
| `system status` / `battery` / `diagnostics` | Spoken CPU / RAM / battery report |
| `repeat that` / `say that again` | Repeats its last reply |
| `speak faster` / `speak slower` / `normal speed` | Adjusts its talking speed |
| `be quiet` / `talk to me` | Stop / resume JARVIS talking on its own |
| `magic mode` / `iron man` / `doctor strange` | **Fullscreen cinematic hand-magic** ✨ |
| `hand tracking` / `virtual mouse` | Hand becomes the mouse |
| `eye control` | Hands-free head/eye cursor |
| `speak hindi` / `speak english` | Switch JARVIS's language |
| `take a screenshot` | Saves to your Pictures folder |
| `type <words>` | Types wherever your cursor is |
| `what time is it` / `what's the date` / `weather` | Info |
| `tell me a joke` / `who are you` / `what can you do` | Chat |
| `lock the computer` / `shutdown` / `restart` | System (shutdown & restart ask you to say "yes") |
| `goodbye` | JARVIS powers down |

## Holographic HUD — the movie-style interface 🎬

Say **"Jarvis, show yourself"** (or "interface" / "hologram" / "full screen"),
or click **◈ HOLOGRAM** in the window. The whole screen becomes a sci-fi JARVIS
dashboard:

- a big **3D reactor** at the centre with a live voice spectrum
- **CHRONO** — live clock & date
- **SYSTEM** — real CPU / RAM / battery gauges
- **GEO-SCAN** — a rotating 3D wireframe globe
- **AUDIO** — your live voice waveform
- **COMMS** — scrolling log of what you said and JARVIS replied
- live transcript + reply under the reactor, all reacting to your voice

Everything keeps listening while the HUD is up. Press **Esc** or **F** to
return to the normal window.

## The gesture experiences — all launched by voice

JARVIS is now the hub for your hand-tracking apps. Just say:

- **"Jarvis, magic mode"** (or "iron man" / "doctor strange") → a **fullscreen,
  cinematic 3D** magic window opens. It starts **LOCKED** — perform your secret
  **key spell** (default: fist → open palm → horns 🤘) to unlock the powers.
  Then cast spells with real 3D depth: portals with receding tunnels, tilted
  shields, **lightning between your hands**, a **3D energy ball you grow and
  throw**, a **force-field dome**, and **time-freeze**. Sessions **auto-record
  privately** to `hand-trackpad/recordings/`. `Q` to close. Only your enrolled
  voice can launch it.
- **"Jarvis, hand tracking"** → your hand becomes the mouse.
- **"Jarvis, eye control"** → hands-free cursor; move your head, blink to click.

## Hindi + English — JARVIS speaks both

Say **"Jarvis, speak Hindi"** and it switches to Hinglish: *"Theek hai sir, ab
main Hindi mein baat karunga."* — and replies in Hindi from then on ("Awaaz
badha di", "Khol raha hoon Chrome"). Say **"Jarvis, speak English"** to switch
back. Your choice is remembered.

It also **understands** Hindi commands ("awaaz badhao", "chrome chalu karo",
"agla gaana", "kitne baje", "kaise ho", "sikka uchalo") — a Hindi speech model
runs alongside the English one. In Hindi mode JARVIS now replies in **natural,
native Hinglish** (not word-by-word translation) — *"Mera naam JARVIS hai, sir"*,
*"Abhi dopahar ke 3 baj rahe hain, sir"* — and even its self-initiated lines
(greetings, hourly chimes) switch to Hindi.

## JARVIS speaks like JARVIS

- **Voice**: picks the most JARVIS-like voice on your PC (a male British voice
  if you have one, otherwise British Hazel), at a measured pace.
- **Speaks every answer aloud** — and with a Claude API key set (see Settings),
  it answers *any* question in a warm, witty, two-sentence spoken reply, like
  the movie. Try *"Jarvis, what should I cook tonight?"*
- **Proactive** — it talks on its own too: greets you on launch, chimes the
  hour, and nudges you if you're up too late. Say **"Jarvis, be quiet"** to
  stop it talking unprompted, or **"talk to me"** to bring it back.

> Note: your PC currently has no Hindi system voice, so Hindi is spoken in
> Roman/Hinglish words using the English voice (still clear). To get a true
> Hindi accent, install a Hindi voice once: Windows Settings → Time & Language
> → Language & region → Add a language → **Hindi** → tick "Speech". JARVIS will
> use it automatically next launch.

## Face recognition — "Welcome back, sir" 👤

JARVIS can recognise your face and greet you by name. Run **`enroll_face.bat`**
once: it captures ~25 shots of your face (look at the camera, turn your head a
little) and learns you. After that:

- On launch it takes a quick ~3-second look and says *"Welcome back, Gauransh.
  Always a pleasure, sir."* — then the camera turns off (privacy-friendly).
- Any time, say **"Jarvis, who am I"** / **"scan my face"** to be identified.
- The HUD shows a **USER: <name> ✓** chip when you're recognised.

**Self-learning**: every time it confidently recognises you, it quietly keeps
that face shot and periodically retrains — so it gets better at knowing you in
different light and angles, automatically, over time.

Fully offline (OpenCV LBPH — no heavy libraries). Adjust strictness with
`face_threshold` in `config.json` (higher = more lenient; default 70). Delete
`face_model.yml` to make it forget you.

## Voice lock — JARVIS obeys only your voice

By default anyone can talk to JARVIS. To lock it to **only your voice**:

1. Double-click **`enroll.bat`** once.
2. It records you reading 5 short phrases (~4 seconds each) and builds your
   **voiceprint** — a digital fingerprint of your voice (pitch, tone, accent).
3. From then on, run JARVIS normally. Every command is checked against your
   voiceprint; anyone else's voice is silently ignored. The window shows
   "🔒 voice lock ON".

How it works: your voice becomes a 256-number vector. Each spoken command is
turned into the same kind of vector and compared by similarity — only a close
match (strict by default) is obeyed.

- **Your own voice getting rejected** (mic far away, cold/blocked nose)? Lower
  the strictness: open `config.json` and set `"voice_threshold": 0.65` (default
  is `0.75`). Or just re-run `enroll.bat` to retrain.
- **Turn voice lock off:** delete `voiceprint.npy` from this folder.
- Verified working: in testing, the owner's voice matched at 0.99 and a
  different voice scored 0.45 (rejected).

## Asking questions — JARVIS looks it up for you

Ask a real **question** it doesn't have a command for, and it answers like a
person would — *"let me look that up for you"* — then reads back a short answer
from the web. No API key needed.

> *"Jarvis, what's the capital of Japan?"* → "So, the capital of Japan is Tokyo..."
> *"Jarvis, who is Albert Einstein?"* · *"Jarvis, how tall is Mount Everest?"*

It only searches when you actually **ask a question** (starts with what/who/
where/why/how/kya/kaun…, or you say "search"/"explain"). Random chatter or
half-heard words are **never** searched — it just says "sorry, I didn't catch
that." Answers come from DuckDuckGo and Wikipedia; every question is saved to
`questions_log.txt` (ask *"what did I ask?"* to hear recent ones).

JARVIS also chats naturally — try *"how are you"*, *"good morning"*,
*"who are you"*, *"thank you"* — the replies vary and sound human.

## Settings & the AI brain — hidden behind a secret word 🔐

JARVIS has a **hidden Settings panel** for the API key and options. It stays
**locked** — there's no visible key box — until you **speak the secret word**.

1. Say **"Jarvis, override protocol"** (the default secret word).
2. JARVIS replies *"Access granted. Settings unlocked"* and the Settings panel
   opens (the button in the window also unlocks).
3. There you can paste your **Claude API key**, pick the model, switch language,
   and even change the secret word itself. Hit **Save** — it applies instantly,
   no restart.

With a key in, JARVIS uses **Claude** for questions (smarter, conversational,
latest info) instead of web look-up — and it now **remembers the conversation**,
so you can ask follow-ups: *"What's the capital of Japan?"* → *"And its
population?"* and it knows what "its" means. Context is kept for a few minutes,
then forgotten. Without it, the offline web answers work
fine. You can also set the key the old way (`anthropic_api_key` in
`config.json` or the `ANTHROPIC_API_KEY` env var) — but the voice-unlock panel
is the easy way, and keeps the key field hidden until you ask for it.

> Tip: change the secret word in the Settings panel to something only you'd
> say, so nobody else can open it.

## Add your own commands

Open `skills.py`. Each command is a small `Skill` class — copy one, set its
`triggers`, implement `run()`, and add it to `build_skills()` at the bottom.
That's the whole extension story. App aliases live in `appindex.py`.

## Tips & troubleshooting

- **Speak clearly, not too fast.** The model is tuned for Indian English.
- **Mic not working?** Settings → Privacy & security → Microphone, and check
  the right mic is the Windows default input device.
- It ignores its own voice while speaking, so it won't trigger itself.
- Settings persist in `config.json`; notes in `notes.txt`; the app list is
  cached in `appcache.json` (refreshed in the background each launch).

## Setup from scratch

**1. Install dependencies**

```
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. Download the speech models** (kept out of the repo because they're large)

| Language | Download | Extract into folder |
|----------|----------|---------------------|
| English  | [vosk-model-small-en-in-0.4](https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip) (~36 MB) | `model\` |
| Hindi    | [vosk-model-small-hi-0.22](https://alphacephei.com/vosk/models/vosk-model-small-hi-0.22.zip) (~42 MB) | `model-hi\` |

More models: https://alphacephei.com/vosk/models

**3. (Optional) Enable the AI brain** — run JARVIS, say *"override protocol"* to open
Settings, and paste your Anthropic API key (stored locally in `config.json`, which is
git-ignored). Or set the `ANTHROPIC_API_KEY` environment variable. JARVIS works fully
offline without this — the key only powers conversational answers.

**4. Run**

```
run.bat
```
