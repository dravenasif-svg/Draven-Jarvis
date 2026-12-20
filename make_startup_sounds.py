"""Writes the quiet sounds of the opening animation into sounds/. Run it again after changing the times in startup.py.
They belong to the same family as the sounds of the camera window (hand/make_sounds.py)."""
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "hand"))
from make_sounds import B5, B6, E5, E6, E7, FS6, R, air, mix, room, t, thump, tone  # noqa: E402
from startup import CHECKS, EACH, LETTERS, NAME, NEXT, OPEN, RINGS  # noqa: E402

LEVEL = -10  # loudest moment, in dB: quiet on its own, just heard under the song
rng = np.random.default_rng(5)


def hum(sec, up, down):
    """The projector: a low electric tone that swells up and dies away."""
    x = t(sec)
    y = sum(a * np.sin(2 * np.pi * f * x + 0.5 * np.sin(2 * np.pi * 0.8 * x)) for f, a in ((82.4, 1), (164.8, 0.5), (247.2, 0.22), (330.4, 0.10)))
    return y * np.clip(x / up, 0, 1) ** 1.5 * np.clip((sec - x) / down, 0, 1) ** 2


def opening():
    """The wave of light: a soft deep push, air running outwards and a glassy chord that hangs in the room."""
    return [(0.02, 1.0, thump(58, 0.55)), (0.0, 0.75, air(3800, 260, 0.95, 0.16, 0.8)),
            *[(0.03 + i * 0.012, g, tone(f, f, 1.1, 0.012, 0.30, 0.5), s) for i, (f, g, s) in
              enumerate(((E5 / 2, 0.26, 0), (B5 / 2, 0.20, -0.6), (E5, 0.16, 0.6), (B5, 0.09, -0.8), (E6, 0.06, 0.8)))]]


def building():
    parts = [(0.0, 0.55, air(900, 6500, 0.55, 0.35)), (0.04, 0.75, thump(66, 0.4)),            # the first light
             (0.05, 0.20, hum(OPEN + 0.25, 1.1, 0.5)),                                         # the projector
             (0.20, 0.42, air(260, 2600, 1.65, 0.78, 0.6))]                                    # the sparks rush in
    for _ in range(46):  # and glitter
        f = rng.choice((B5, E6, FS6, B6, E7))
        at = 0.3 + 1.4 * rng.beta(2.2, 2.0)
        parts.append((at, rng.uniform(0.02, 0.06), tone(f, f, 0.07, 0.003, 0.014, 0.4), rng.uniform(-1, 1)))
    for i, (at, f) in enumerate(zip(RINGS, (E5, B5, E6, FS6, B6))):  # each ring locks into place
        s = (-1) ** i * 0.6
        parts += [(at + 0.34, 0.24, tone(f, f, 0.12, 0.002, 0.026, 0.9), s), (at + 0.34, 0.30, thump(120 + 12 * i, 0.07), s),
                  (at + 0.10, 0.16, air(1200, 3600, 0.26, 0.85, 0.5), s)]
    for i in range(len(NAME)):  # his name
        parts.append((LETTERS + i * EACH + 0.22, 0.085, tone(B6, B6, 0.05, 0.002, 0.010, 0.5), i / 5 - 1))
    for i, f in enumerate((E6, FS6, B5 * 1.0, B6)):  # the four readings, left and right
        at, s = CHECKS + i * NEXT + 0.25, -0.8 if i % 2 == 0 else 0.8
        parts += [(at, 0.15, tone(f, f, 0.07, 0.002, 0.018, 0.6), s), (at + 0.05, 0.12, tone(f * 1.5, f * 1.5, 0.07, 0.002, 0.018, 0.6), s)]
    parts.append((OPEN - 0.55, 0.45, air(350, 4200, 0.60, 0.93, 0.7)))                         # it draws breath
    return [(at, g * 1.8, *rest) for at, g, *rest in parts]


def write(name, sec, parts, scale=None):
    y = room(mix(sec, *parts), 0.30, 0.34)
    y -= y.mean(0)
    scale = scale or 10 ** (LEVEL / 20) / np.abs(y).max()
    y *= scale
    y = y[:np.nonzero(np.abs(y).max(1) > 10 ** (-72 / 20))[0][-1] + 1]
    fade = int(0.05 * R)
    y[-fade:] *= np.linspace(1, 0, fade)[:, None]
    with wave.open(str(ROOT / "sounds" / name), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(R)
        w.writeframes((y * 32767 + rng.uniform(-0.5, 0.5, y.shape)).round().astype("<i2").tobytes())
    print(f"{name}: {len(y) / R:.2f} s, loudest {20 * np.log10(np.abs(y).max()):.1f} dB")
    return scale


if __name__ == "__main__":
    scale = write("startup.wav", OPEN + 1.6, building() + [(OPEN + at, *rest) for at, *rest in opening()])
    write("startup_end.wav", 1.6, opening(), scale)  # for when he hurries
