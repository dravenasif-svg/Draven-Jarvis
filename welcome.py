"""What happens when Jarvis opens: the intro song and his welcoming line."""
import random
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import sounddevice as sd

ROOT = Path(__file__).resolve().parent
SONG = ROOT / "sounds" / "intro.wav"
_SWITCH = ROOT / "config" / "intro_song.txt"
_LAST = ROOT / "config" / "last_welcome.txt"

VOLUME = 0.6     # song on its own
QUIET = 0.12     # song while Jarvis speaks
ALONE = 3.5      # seconds of song before he speaks
OWN = {  # screens with a song of their own: file, the same three numbers
    "v3": (ROOT / "sounds" / "intro_v3.wav", 0.9, 0.35, 3.9),
}
playing = None   # the song of this opening; the animation of version 3 follows it

DADDY = [
    "Welcome home, sir. The house was dreadfully well behaved without you.",
    "Welcome home, sir. All systems are online, and suitably relieved.",
    "Daddy's home indeed. Welcome back, boss. Everything is ready for you.",
    "Welcome home, boss. I kept the lights on and my opinions to myself.",
]
USUAL = [
    "Good {time}, sir. All systems are online and at your service.",
    "Welcome back, boss. Everything is up and running. Shall we begin?",
    "Good {time}, boss. Systems are fully operational. What are we building today?",
    "At your service, sir. All systems ready, and so am I.",
    "Welcome back, sir. I was beginning to enjoy the quiet. What do you need?",
]


def line(daddy: bool) -> str:
    h = datetime.now().hour
    now = "morning" if 4 <= h < 12 else "afternoon" if 12 <= h < 17 else "evening"
    try:
        last = _LAST.read_text(encoding="utf-8")
    except OSError:
        last = ""
    pick = random.choice([s for s in (DADDY if daddy else USUAL) if s != last])
    try:
        _LAST.write_text(pick, encoding="utf-8")
    except OSError:
        pass
    return pick.format(time=now)


def song_on() -> bool:
    try:
        return SONG.exists() and _SWITCH.read_text(encoding="utf-8").strip() != "off"
    except OSError:
        return SONG.exists()


def set_song(on: bool) -> None:
    _SWITCH.write_text("on" if on else "off", encoding="utf-8")


def choice():
    """The song for the screen Jarvis opens with, and its volumes."""
    import hud_data
    own = OWN.get(hud_data.settings().get("screen") or "v3")
    return own if own and own[0].exists() else (SONG, VOLUME, QUIET, ALONE)


class Song:
    """Plays the intro in the background; its volume can glide while it plays."""

    def __init__(self):
        global playing
        song, volume, self.quiet, self.alone = choice()
        with wave.open(str(song)) as w:
            self.rate = w.getframerate()
            self.data = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, w.getnchannels())
        self.pos, self.gain, self.goal, self.step = 0, volume, volume, 1.0
        self.started = time.time()
        self.stream = sd.OutputStream(samplerate=self.rate, channels=self.data.shape[1], dtype="int16",
                                      latency=0.5,  # enough in store that a busy moment is never heard
                                      callback=self._fill)
        self.stream.start()
        self.heard = time.time() + self.stream.latency  # when its first sound leaves the speaker
        playing = self

    def _fill(self, out, frames, *_):
        part = self.data[self.pos:self.pos + frames]
        change = np.clip(self.goal - self.gain, -self.step * frames, self.step * frames)
        ramp = np.linspace(self.gain, self.gain + change, frames, dtype=np.float32)[:, None]
        self.gain += change
        out[:] = 0
        out[:len(part)] = part * ramp[:len(part)]
        self.pos += frames
        if self.pos >= len(self.data) or (self.goal == 0 and self.gain <= 0):
            raise sd.CallbackStop

    def glide(self, volume: float, seconds: float):
        self.step = max(abs(volume - self.gain), 1e-4) / (seconds * self.rate)
        self.goal = volume

    def close(self):
        try:
            self.stream.close()
        except Exception:
            pass
