# Jarvis

A voice assistant for Windows that talks, sees, and controls the PC.

Based on **[MARK XXXIX-OR by FatihMakes](https://github.com/FatihMakes/Mark-XXXIX-OR)**, with many changes (listed below).

## What he does

- Opens when you say **"Wake up Jarvis"** (listened for on your own PC, nothing is sent)
- Talks with you and does what you say: open and close apps, play videos, search, write messages, move windows, set reminders
- Looks at your screen, or at things you hold up to the webcam: "What is this?", "Read this for me"
- Finger control: move the mouse, click, drag, scroll and zoom with your hand in front of the webcam
- Three screens (F1, F2, F3), each with an opening animation

## Install (Windows 10 or 11)

1. Install [Python 3.13](https://www.python.org/downloads/).
2. On this page click **Code > Download ZIP** and unpack it.
3. Double-click **Install.bat** and wait until it says Done.
4. Double-click **Start Jarvis.bat**.
5. He asks for two free keys of your own:
   - Gemini: <https://aistudio.google.com/apikey>
   - OpenRouter: <https://openrouter.ai/keys>

To open him by voice, double-click `wake/Start wake word.cmd`, then say "Wake up Jarvis".
To have that after every restart, put a shortcut to it in the folder that `shell:startup` opens (Windows key + R).

## Good to know

- **Your keys** are kept in `config/api_keys.json` on your PC. Never share that file. Git ignores it.
- **Privacy:** your voice, and pictures of the screen or webcam when you ask about them, go to Google Gemini. Some other requests go to OpenRouter.
- **He controls your PC.** He asks before sending messages, deleting, or shutting down, but keep an eye on him.
- **Intro songs are not included**, because of copyright. Add your own as `sounds/intro.wav`, and `sounds/intro_v3.wav` for version 3 (16-bit WAV).
- A microphone is needed. A webcam is only needed for seeing and finger control.

## Changed from the original

Wake word and hidden standby copy, faster answers, new voices and personality, screens 2 and 3, opening animations and sounds,
finger control with camera panels, seeing through the webcam, operating apps on screen, asking Claude, moving windows and icons, and many fixes.

## License

The original is licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal, **non-commercial** use only,
with credit to FatihMakes. The same applies here. Its own page is kept in [ORIGINAL_README.md](ORIGINAL_README.md).
Also included: the Vosk small English model and Google's MediaPipe hand model (both Apache 2.0), and the fonts Cousine and Space Mono (licenses in `fonts`).
