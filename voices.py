"""Jarvis's voices. The one in use is kept in config/voice.txt; "default" is the voice he came with."""
from pathlib import Path

import numpy as np

_FILE = Path(__file__).resolve().parent / "config" / "voice.txt"
_MANNER = ("calm and composed, precise diction, quietly confident, with a trace of dry amusement. "
           "Never excited, never theatrical, never slow.")

# id: Google voice name. accent: language code or None. speed: below 1 plays him lower and a little slower,
# which makes him sound deeper and older. style: added to his instructions. effect: computer sound, 0 to 1.
VOICES = {
    "default": dict(id="Charon", accent=None, speed=1.0, style=""),
    "butler": dict(id="en-gb-advisor-8", accent="en-GB", speed=0.90, style=(
        "Speak as a highly refined, older British AI butler in his sixties: polished received pronunciation, "
        "deep, rich and smooth, " + _MANNER)),
    "american": dict(id="en-us-knox", accent="en-US", speed=1.0, style=(
        "Speak with a natural General American accent, never British. You are a refined, older AI butler: "
        "deep, smooth voice, " + _MANNER)),
}

# The butler with the computer sound, saved for the user on 2026-12-19.
VOICES["computer"] = dict(VOICES["butler"], effect=1.0)
VOICES["light computer"] = dict(VOICES["butler"], effect=0.6)


def current() -> str:
    try:
        name = _FILE.read_text(encoding="utf-8").strip()
    except OSError:
        name = ""
    return name if name in VOICES else "default"


def in_use() -> str:
    """Vengeance may have a voice of his own (a setting); otherwise both speak with the chosen one."""
    import appstate
    import theme
    own = theme.me()["voice"]
    return own if own in VOICES and appstate.get("identity_voice") else current()


def choose(name: str) -> bool:
    if name not in VOICES:
        return False
    _FILE.write_text(name, encoding="utf-8")
    set_effect(VOICES[name].get("effect", 0.0))
    return True


# --- the electronic "computer" sound ---------------------------------------------------------------
_EFFECT_FILE = _FILE.with_name("voice_effect.txt")
STRENGTH = 1.0  # used when the user turns the effect on; 0 = none, 1 = strong


def effect_strength() -> float:
    """0 when the effect is off."""
    try:
        return min(1.0, max(0.0, float(_EFFECT_FILE.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        return VOICES[current()].get("effect", 0.0)


def set_effect(strength: float) -> None:
    _EFFECT_FILE.write_text(str(strength), encoding="utf-8")


class Effect:
    """Very short metallic reflections plus a faint electronic hum on the voice, piece by piece as it
    plays. It only looks back, so it adds no delay."""

    TAPS = ((0.0047, 0.55), (0.0091, -0.40), (0.0146, 0.30), (0.0213, -0.20))  # seconds, loudness
    HUM = 70.0  # Hz

    def __init__(self, rate: int, strength: float = STRENGTH):
        self.rate, self.k = rate, strength
        self.taps = [(int(s * rate), g) for s, g in self.TAPS]
        self.keep = max(d for d, _ in self.taps)
        self.reset()

    def reset(self):
        self.past = np.zeros(self.keep, np.float32)
        self.n = 0

    def __call__(self, pcm: bytes) -> bytes:
        x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        if not len(x):
            return pcm
        line = np.concatenate([self.past, x])
        wet = sum(g * line[self.keep - d:len(line) - d] for d, g in self.taps)
        hum = np.sin(2 * np.pi * self.HUM * (self.n + np.arange(len(x))) / self.rate)
        y = x * (1 + 0.22 * self.k * hum) + self.k * wet
        self.past = line[-self.keep:]
        self.n += len(x)
        y = np.tanh(y / (1 + 0.35 * self.k) * 1.32) / 1.1  # same loudness, no harsh clipping
        return (np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes()
