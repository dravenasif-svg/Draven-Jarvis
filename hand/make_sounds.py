"""Writes the computer sounds of the camera window into hand/sounds. Run it again after changing something here.
Everything is computed: short electronic tones in one key (E), a little air, and one small room for all of them."""
import sys
import wave
from pathlib import Path

import numpy as np

R = 48000
OUT = Path(__file__).resolve().parent / "sounds"
rng = np.random.default_rng(39)
E5, G5, B5, D6, E6, FS6, B6, E7 = 659.3, 784.0, 987.8, 1174.7, 1318.5, 1480.0, 1975.5, 2637.0


def t(sec):
    return np.arange(int(sec * R)) / R


def env(n, attack, decay):
    x = np.arange(n) / R
    return np.minimum(x / attack, 1) * np.exp(-np.maximum(x - attack, 0) / decay) * np.minimum((n - np.arange(n)) / (0.004 * R), 1)


def tone(f0, f1, sec, attack=0.002, decay=0.05, metal=1.2, ratio=2.0, buzz=0.0):
    """A glassy electronic tone gliding from f0 to f1; `buzz` makes it sound like a small motor."""
    x = t(sec)
    f = f0 * (f1 / f0) ** (x / sec)
    ph = 2 * np.pi * np.cumsum(f) / R
    e = env(len(x), attack, decay)
    y = np.sin(ph + metal * e * np.sin(ratio * ph)) + 0.25 * np.sin(2 * ph)
    return y * e * (1 - buzz * 0.5 * (1 + np.sign(np.sin(2 * np.pi * 63 * x))) * 0.8)


def air(f0, f1, sec, peak=0.5, width=0.5):
    """Filtered noise whose colour moves from f0 to f1."""
    n, y = int(sec * R), np.zeros(int(sec * R) + 2048)
    noise, win = rng.normal(0, 1, n + 2048), np.hanning(1024)
    fr = np.fft.rfftfreq(1024, 1 / R)
    for i in range(0, n, 256):
        c = f0 * (f1 / f0) ** (i / n)
        band = np.exp(-0.5 * (np.log2(np.maximum(fr, 20) / c) / width) ** 2)
        y[i:i + 1024] += np.fft.irfft(np.fft.rfft(noise[i:i + 1024] * win) * band) * win
    x = np.arange(n) / n
    return y[:n] * np.where(x < peak, (x / peak) ** 2, ((1 - x) / (1 - peak)) ** 1.5) * 1.3


def thump(f, sec=0.12):
    x = t(sec)
    return np.sin(2 * np.pi * f * (x + 0.012 * (1 - np.exp(-x / 0.012)))) * env(len(x), 0.002, sec / 4)


def mix(sec, *parts):
    """parts: (start, loudness, sound, side -1..1)"""
    y = np.zeros((int(sec * R), 2))
    for at, g, s, *side in parts:
        p, i = (side or [0])[0], int(at * R)
        s = s[:len(y) - i]
        y[i:i + len(s)] += np.stack([s * (1 - 0.45 * max(p, 0)), s * (1 + 0.45 * min(p, 0))], 1) * g
    return y


def room(y, wet, tail=0.22):
    n = int(tail * 3 * R)
    ir = rng.normal(0, 1, (n, 2)) * np.exp(-np.arange(n) / (tail * R / 2.3))[:, None]
    F = np.fft.rfft(ir, axis=0)
    fr = np.fft.rfftfreq(n, 1 / R)
    ir = np.fft.irfft(F * ((fr > 500) * np.exp(-fr / 6000))[:, None], n, axis=0)
    ir /= np.sqrt((ir ** 2).sum(0))
    m = len(y) + n
    w = np.fft.irfft(np.fft.rfft(y, m, axis=0) * np.fft.rfft(ir, m, axis=0), m, axis=0)
    w[:len(y)] = w[:len(y)] * wet + y
    w[len(y):] *= wet
    return w


def steps(notes, gap, **k):
    return [(i * gap, 0.6, tone(f, f * 1.01, 0.09, decay=0.022, **k), (-1) ** i * 0.7) for i, f in enumerate(notes)]


SOUNDS = {  # name: (peak level in dB, how much room, sound)
    "hover": (-27, 0.10, lambda: mix(0.05, (0, 1, tone(B6, B6, 0.04, decay=0.007, metal=0.4)))),
    "click": (-15, 0.16, lambda: mix(0.12, (0, 0.8, tone(E6, E6, 0.07, decay=0.014), -0.3), (0.028, 1, tone(B6, B6, 0.09, decay=0.02), 0.3),
                                     (0, 0.35, air(5000, 5000, 0.012, 0.1)), (0, 0.35, thump(150, 0.06)))),
    "menu": (-16, 0.20, lambda: mix(0.22, *steps((B5, FS6, B6), 0.042), (0, 0.18, air(1500, 5000, 0.16, 0.6)))),
    "grab": (-14, 0.14, lambda: mix(0.22, (0, 0.8, tone(330, E5, 0.17, 0.004, 0.07, 1.6, 1.5, buzz=0.6)), (0.0, 0.7, thump(110)),
                                    (0.045, 0.5, tone(E6, E6, 0.10, decay=0.022), 0.4))),
    "drop": (-14, 0.16, lambda: mix(0.22, (0, 0.6, tone(E5, 300, 0.14, 0.003, 0.05, 1.6, 1.5, buzz=0.6)), (0.055, 0.9, thump(88, 0.15)),
                                    (0.05, 0.4, tone(B5, B5, 0.10, decay=0.022), -0.4))),
    "open": (-15, 0.24, lambda: mix(0.36, *steps((E5, B5, D6, E6, B6), 0.036), (0, 0.45, air(500, 4200, 0.28, 0.7)),
                                    (0.18, 0.55, tone(E7, E7, 0.16, decay=0.035, metal=0.5)))),
    "close": (-16, 0.20, lambda: mix(0.30, *steps((B6, E6, B5, E5), 0.034), (0, 0.4, air(3800, 450, 0.24, 0.25)), (0.13, 0.5, thump(95)))),
    "zoom_in": (-14, 0.22, lambda: mix(0.42, (0, 0.55, tone(260, E6, 0.30, 0.06, 0.16, 0.9, 1.0)), (0, 0.8, air(400, 5200, 0.34, 0.78)),
                                       (0.29, 0.5, tone(B6, B6, 0.12, decay=0.03)))),
    "zoom_out": (-14, 0.22, lambda: mix(0.42, (0, 0.55, tone(E6, 240, 0.30, 0.01, 0.16, 0.9, 1.0)), (0, 0.8, air(5200, 380, 0.34, 0.22)),
                                        (0.27, 0.6, thump(82, 0.15)))),
    "lock": (-19, 0.22, lambda: mix(0.20, (0, 0.7, tone(B5, B5, 0.05, 0.003, 0.03, 0.6), -0.4), (0.075, 1, tone(E6, E6, 0.09, 0.003, 0.03, 0.6), 0.4))),
    "on": (-13, 0.30, lambda: mix(1.35, (0, 0.6, air(180, 3800, 0.85, 0.85)), (0, 0.5, tone(82.4, 329.6, 0.85, 0.5, 0.25, 1.4, 1.0)),
                                  *[(0.30 + i * 0.047, 0.16 + i * 0.015, tone(f, f, 0.06, decay=0.014), (-1) ** i)
                                    for i, f in enumerate((B5, E6, D6, B5, FS6, E6, B6, D6, E6, B6))],
                                  (0.82, 0.9, thump(73, 0.3)), (0.82, 0.42, tone(E5, E5, 0.5, 0.004, 0.16, 0.8)),
                                  (0.82, 0.36, tone(B5, B5, 0.5, 0.004, 0.16, 0.8), -0.7), (0.86, 0.32, tone(E6, E6, 0.48, 0.004, 0.15, 0.8), 0.7))),
    "off": (-15, 0.28, lambda: mix(0.75, *steps((B6, E6, B5), 0.06), (0.05, 0.6, tone(E5, 82.4, 0.6, 0.02, 0.2, 1.4, 1.0)),
                                   (0, 0.5, air(3600, 160, 0.6, 0.15)), (0.42, 0.6, thump(62, 0.28)))),
}


def main():
    OUT.mkdir(exist_ok=True)
    for name, (level, wet, make) in SOUNDS.items():
        y = room(make(), wet)
        y -= y.mean(0)
        y *= 10 ** (level / 20) / np.abs(y).max()
        loud = np.nonzero(np.abs(y).max(1) > 10 ** (-72 / 20))[0]
        y = y[:loud[-1] + 1]
        fade = min(len(y), int(0.02 * R))
        y[-fade:] *= np.linspace(1, 0, fade)[:, None]
        with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(R)
            w.writeframes((y * 32767 + rng.uniform(-0.5, 0.5, y.shape)).round().astype("<i2").tobytes())
        print(f"{name:9} {len(y) / R:.2f} s", file=sys.stdout)


if __name__ == "__main__":
    main()
