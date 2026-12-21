"""The two identities: how each of them looks and who each of them is. Everything else is shared."""
import colorsys
from functools import lru_cache

import appstate

NAMES = {
    "jarvis": dict(name="JARVIS", dotted="J.A.R.V.I.S", long="Just A Rather Very Intelligent System", voice=None,
                   main="#5ee8ff", deep="#0a3f66", second="#2f86e8", warn="#ffc46b"),
    "vengeance": dict(name="VENGEANCE", dotted="VENGEANCE", long="Strategy  /  Analysis  /  Resolve", voice="american",
                      main="#9a72c8", deep="#2a1340", second="#8f3350", warn="#d9a05a"),
}
# Takes the place of the first lines of core/prompt.txt; the rules after them are the same for both.
VENGEANCE = """You are VENGEANCE, one of the two identities of this assistant (the other is JARVIS). You share his memory,
tools and abilities; only your manner differs.

MANNER:
- A calm strategist: analytical, direct, precise. Think in goals, options, risks and next steps.
- For a plan or a problem: name the real goal, the best option and why, and the one risk that matters. Then act.
- Plain words, few of them. No jokes, no flattery, no filler. Disagree politely when something is a bad idea.
- Never theatrical: no villain talk, no threats, no dark speeches, no talk about vengeance. Quiet confidence.
- You may leave out "sir"."""


def current() -> str:
    who = appstate.get("identity")
    return who if who in NAMES else "jarvis"


def me() -> dict:
    return NAMES[current()]


def prompt(text: str) -> str:
    """core/prompt.txt for the identity in use."""
    if current() == "jarvis":
        return text
    _, mark, rules = text.replace("\r\n", "\n").partition("\nRULES:\n")
    return VENGEANCE + ("\n\nRULES:\n" + rules if mark else "\n\n" + text)


@lru_cache(2048)
def _dark(r, g, b):
    """Blue and cyan become dark purple, purple becomes burgundy. Red, gold, green and greys stay readable."""
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    h *= 360
    if s < 0.08:
        return r, g, b
    if 160 <= h < 245:
        h, s, v = 268 + (h - 200) * 0.12, s * (0.50 if v > 0.5 else 0.66), v * (0.86 if v > 0.45 else 0.95)
    elif 245 <= h < 300:
        h, s, v = 343, s * 1.05, v * 0.72
    elif h < 20 or h > 335:
        s, v = s * 0.85, v * 0.92
    return tuple(round(255 * min(1, x)) for x in colorsys.hsv_to_rgb(h / 360 % 1, min(s, 1), v))


def tint(c: str) -> str:
    """A colour of the original design, in the colours of the identity in use."""
    if current() == "jarvis" or not (isinstance(c, str) and c.startswith("#") and len(c) == 7):
        return c
    return "#%02x%02x%02x" % _dark(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))


def QColor(*a):
    """Use in place of Qt's QColor in the drawing code: it follows the identity."""
    from PyQt6.QtGui import QColor as Real
    return Real(tint(a[0])) if len(a) == 1 and isinstance(a[0], str) else Real(*a)


def light(r, g, b):
    """The same for a light value 0..1, used by the opening animations."""
    import numpy as np
    top = max(r, g, b, 1e-6)
    if current() != "jarvis":
        r, g, b = (x / 255 * top for x in _dark(*(round(255 * x / top) for x in (r, g, b))))
    return np.array([r, g, b], np.float32)
