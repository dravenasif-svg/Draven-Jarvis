# Jarvis

A voice assistant for Windows that talks, sees, and controls the PC.

Based on **[MARK XXXIX-OR by FatihMakes](https://github.com/FatihMakes/Mark-XXXIX-OR)**, with many changes (listed below).

## What he does

- Opens when you say **"Wake up Jarvis"** (listened for on your own PC, nothing is sent)
- Talks with you and does what you say: open and close apps, play videos, search, write messages, move windows, set reminders
- Looks at your screen, or at things you hold up to the webcam: "What is this?", "Read this for me"
- Finger control: move the mouse, click, drag, scroll and zoom with your hand in front of the webcam
- Three screens (F1, F2, F3), each with an opening animation

### New in version 2

- **Orb** (F7): a small glowing ball on the desktop instead of the full screen. Drag it, turn the wheel to resize it, click it for the full screen
- **Two identities** (F10), one assistant: **Jarvis** (dry humor, blue) and **Vengeance** (calm strategist, purple). Same memory, tools and files
- **Memory graph** (F8): everything he remembers as a map with search, filters, timeline, and connections you can add or remove
- **Missions**: "Make a mission: ..." He shows a checklist, starts after your yes, and asks again before a sensitive step. Pause, resume, skip, cancel
- **Workflows**: "Save a workflow called morning start: open Chrome, then my downloads folder." Then: "Run morning start"
- **Files**: "Create a folder Orders and write these orders into it." Create, read, change, search, summarize, organize, in the folders you allow
- **He knows himself**: "Switch to Vengeance", "Open settings", "Show the logs", "How much RAM are you using?", "Run a full diagnosis", "Enter standby"
- **Better wake phrase**: hears both microphones, two claps help a half-heard phrase, sensitivity and calibration in the settings
- **Lighter**: see the numbers below
- **File Workspace** (F5): look through drives and folders without Windows Explorer: sizes, biggest files, search, preview of text and pictures.
  "Inspect drive I", "Find my videos", "Show the largest files". Looking never changes anything; every change shows its target and asks
- **AI agents** (F12, the Workshop): "Build me a music player called ONYX." He makes a plan, and after your yes several agents write, test and repair it.
  You can keep talking to him. Finished programs are put in `JarvisProjects` on the desktop
- **New abilities**: "Learn how to convert units." The ability is built and tested in a copy, and added only after your yes. Take it out or put it back at any time
- **Scan for new features**: looks at public GitHub projects for assistants and lists what he cannot do yet, with source, license and effort. Choose one to build it
- **Three AI services** (Settings, Brain): primary, secondary and fallback. Only free models are used unless you allow others

## Install (Windows 10 or 11)

1. Install [Python 3.13](https://www.python.org/downloads/).
2. On this page click **Code > Download ZIP** and unpack it.
3. Double-click **Install.bat** and wait until it says Done.
4. Double-click **Start Jarvis.bat**.
5. He asks for two free keys of your own:
   - Gemini: <https://aistudio.google.com/apikey>
   - OpenRouter: <https://openrouter.ai/keys>

To open him by voice, open **Settings (F9) > Startup** and choose "Wait for the wake phrase". Then say "Wake up Jarvis" or "Wake up Vengeance".
If he does not hear you well: **Settings > Voice > Calibrate**.

### Update from version 1

1. Close Jarvis and double-click `wake/Stop wake word.cmd`.
2. Make a copy of your whole Jarvis folder. That is your way back.
3. Unpack version 2 over the old folder and replace the files. Your keys, memory and songs are not in the download, so they stay.
4. Start Jarvis. Nothing new has to be installed.

### Back to version 1

1. Close Jarvis and double-click `wake/Stop wake word.cmd`.
2. Rename the folder and put your copy in its place, under the old name. Version 1 is also always on the `main` branch of this page.
3. What he learned meanwhile: copy `memory/long_term.json` back. Version 1 reads it, but it keeps only a small memory and drops old entries when it is full.

### The Rust part

The microphone check and the file search are written in Rust (`rust/`). The finished file is `bin/jarvis_engine.dll`, so Rust is not needed.
Without that file the same functions run in Python. To build it yourself, install Rust and run `rust/build.bat`.

## Good to know

- **Your keys** are kept in `config/api_keys.json` on your PC. Never share that file. Git ignores it.
- **Privacy:** your voice, and pictures of the screen or webcam when you ask about them, go to Google Gemini. Some other requests go to OpenRouter.
- **He controls your PC.** He asks before sending messages, deleting, replacing files, or shutting down, but keep an eye on him.
- **Added abilities** run in a separate process that cannot write to your files unless you agree to that. It can still read files and use the
  internet, so read what an ability wants before you say yes. They never change his own program files.
- **What AI agents build is not always right.** He says whether the tests passed. Free models are often busy, so a build can take several minutes.
- **Your goals and the code** the agents work on go to the AI services you set up. Their keys are stored encrypted for your Windows account.
- **Intro songs are not included**, because of copyright. Add your own as `sounds/intro.wav`, and `sounds/intro_v3.wav` for version 3 (16-bit WAV).
- A microphone is needed. A webcam is only needed for seeing and finger control.

## Numbers

Measured on one laptop with 12 cores, both versions side by side, Jarvis closed and waiting for the wake phrase:

| | Version 1 | Version 2 |
|---|---|---|
| Memory in use while waiting, both programs | 199 MB | 36 MB |
| Memory reserved while waiting | 1818 MB | 527 MB |
| Listener in a quiet room | 7.5 % of one core | 0.8 % of one core |
| Listener with sounds in the room | 4.2 % of one core | 4.0 % of one core |
| Loading the program | 1.65 s | 1.45 s |
| Wake phrases heard (27 test recordings, microphone with gaps) | 16 | 27 |

The disk space is the same: Python, the speech model and finger control need it.

## Changed from the original

Wake word and hidden standby copy, faster answers, new voices and personality, screens 2 and 3, opening animations and sounds,
finger control with camera panels, seeing through the webcam, operating apps on screen, asking Claude, moving windows and icons, and many fixes.

## License

The original is licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal, **non-commercial** use only,
with credit to FatihMakes. The same applies here. Its own page is kept in [ORIGINAL_README.md](ORIGINAL_README.md).
Also included: the Vosk small English model and Google's MediaPipe hand model (both Apache 2.0), and the fonts Cousine and Space Mono (licenses in `fonts`).
