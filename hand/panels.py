"""The floating panels over the camera picture: what they are and how hands move them. No drawing here.

Sizes are in units: the view is always 720 units high. Every hand (and the normal mouse) is a "slot" that
can press, move and let go, so two hands can do two things at once, or stretch one panel together.
"""
import json
import math
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STORE = HERE.parent / "config" / "hand_screen.json"
TAP_MOVE, TAP_TIME = 26, 0.8  # a pinch that moves less and is shorter is a click
TOP = 66                       # height of the bar with the tabs

APPS = [("YouTube", "https://www.youtube.com"), ("Google", "https://www.google.com"),
        ("Gmail", "https://mail.google.com"), ("WhatsApp", "whatsapp:"), ("Files", "explorer.exe"),
        ("Calculator", "calc.exe")]

#        id: title, width, height, where it appears (share of the view)
PANELS = {"core": ("JARVIS", 270, 250, 0.50, 0.42), "system": ("SYSTEM", 270, 214, 0.17, 0.33),
          "clock": ("CLOCK", 250, 128, 0.17, 0.66), "weather": ("WEATHER", 250, 160, 0.83, 0.28),
          "plan": ("SCHEDULE", 300, 208, 0.82, 0.62), "apps": ("OPEN", 300, 214, 0.50, 0.74),
          "setup": ("SETUP", 330, 366, 0.50, 0.50)}
FIRST = ("core", "system", "clock")  # open the very first time


class Panel:
    def __init__(self, name):
        self.name = name
        self.title, self.w, self.h, self.fx, self.fy = PANELS[name]
        self.scale, self.open = 1.0, name in FIRST
        self.glow = 0.0  # for the picture: lights up while held
        self.show = 0.0  # for the picture: 0 put away, 1 fully there

    def keep(self):
        return dict(fx=round(self.fx, 4), fy=round(self.fy, 4), scale=round(self.scale, 3), open=self.open)

    def buttons(self, state):
        """(key, label, x, y, w, h, lit) inside the panel, in its own units."""
        out = [("away:" + self.name, "×", self.w - 42, 4, 38, 36, False)]
        if self.name == "core":
            out.append(("mute", "UNMUTE" if state.get("muted") else "MUTE", 20, 196, 110, 40, bool(state.get("muted"))))
            out.append(("mouse", "MOUSE MODE", 140, 196, 110, 40, False))
        elif self.name == "apps":
            for i, (name, _) in enumerate(APPS):
                out.append((f"app:{i}", name, 16 + (i % 2) * 138, 50 + (i // 2) * 52, 130, 44, False))
        elif self.name == "setup":
            screen = state.get("screen", "")
            for i, v in enumerate(("v1", "v2", "v3")):
                out.append((f"screen:{v}", f"SCREEN {i + 1}", 16 + i * 101, 52, 94, 40, screen == v))
            out.append(("song", f"INTRO SONG {'ON' if state.get('song') else 'OFF'}", 16, 102, 145, 40, bool(state.get("song"))))
            out.append(("effect", f"VOICE EFFECT {'ON' if state.get('effect') else 'OFF'}", 171, 102, 145, 40,
                        bool(state.get("effect"))))
            on = bool(state.get("sounds", True))
            out.append(("sounds", f"CAMERA SOUNDS {'ON' if on else 'OFF'}", 16, 152, 300, 40, on))
            out.append(("tidy", "PUT PANELS BACK IN PLACE", 16, 312, 300, 40, False))
        return out

    def sliders(self):
        """(key, label, x, y, w) inside the panel."""
        return [("speed", "MOUSE SPEED", 22, 232, 286), ("pinch", "PINCH SENSITIVITY", 22, 286, 286)] if self.name == "setup" else []


class World:
    def __init__(self, do, store=STORE):
        self.do = do            # called with what a button should do
        self.noise = lambda name: None  # called with the sound that belongs to what happened
        self.store = store
        self.W, self.H = 1280.0, 720.0
        self.panels = {n: Panel(n) for n in PANELS}
        self.order = list(PANELS)  # the last one lies on top
        self.state, self.values = {}, {"speed": 0.55, "pinch": 0.32}
        self.hands = {}         # slot -> dict(x, y, hold)
        self.menu = None        # dict(x, y, rows)
        self.growing = {}       # panel name -> the size it is growing to
        self.flash = []         # (x, y, time, kind), shown where something was clicked
        self.going = {}         # panel name -> where it is gliding to
        self.load()

    # --- remembering -----------------------------------------------------------------------------------
    def load(self):
        try:
            d = json.loads(Path(self.store).read_text(encoding="utf-8"))
            for n, s in d.get("panels", {}).items():
                if n in self.panels:
                    p = self.panels[n]
                    p.fx, p.fy, p.scale, p.open = float(s["fx"]), float(s["fy"]), float(s["scale"]), bool(s["open"])
            self.values.update({k: float(v) for k, v in d.get("values", {}).items() if k in self.values})
            self.extra = d.get("window", {})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.extra = {}

    def save(self):
        try:
            Path(self.store).write_text(json.dumps({"panels": {n: p.keep() for n, p in self.panels.items()},
                                                    "values": self.values, "window": self.extra}, indent=1), encoding="utf-8")
        except OSError:
            pass

    # --- where things are ------------------------------------------------------------------------------
    def resize(self, w, h):
        self.W, self.H = 720.0 * w / max(h, 1), 720.0

    def rect(self, p):
        w, h = p.w * p.scale, p.h * p.scale
        return p.fx * self.W - w / 2, p.fy * self.H - h / 2, w, h

    def tabs(self):
        """(name, x, y, w, h) of the tabs, and of the three window buttons at the right."""
        right = [("win:mouse", 92), ("win:full", 60), ("win:close", 46)]
        room = self.W - sum(w + 8 for _, w in right) - 40
        w = min(122.0, room / len(PANELS) - 8)
        out = [(n, 16 + i * (w + 8), 12, w, 42) for i, n in enumerate(PANELS)]
        x = self.W - 12
        for name, bw in reversed(right):
            x -= bw
            out.append((name, x, 12, bw, 42))
            x -= 8
        return out

    @staticmethod
    def _in(x, y, r, more=0.0):
        return r[0] - more <= x <= r[0] + r[2] + more and r[1] - more <= y <= r[1] + r[3] + more

    def find(self, x, y):
        """What is under this point: (kind, panel or None, key)."""
        if self.menu:
            for i, (_, key) in enumerate(self.menu["rows"]):
                if self._in(x, y, self.menu_row(i)):
                    return "menu", None, key
        for n, *r in self.tabs():
            if self._in(x, y, r, 3):
                return ("button" if n.startswith("win:") else "tab"), None, n
        for n in reversed(self.order):
            p = self.panels[n]
            if not p.open:
                continue
            r = self.rect(p)
            if not self._in(x, y, r, 5):
                continue
            lx, ly = (x - r[0]) / p.scale, (y - r[1]) / p.scale
            for key, _, bx, by, bw, bh, _ in p.buttons(self.state):
                if self._in(lx, ly, (bx, by, bw, bh), 3):
                    return "button", p, key
            for key, _, sx, sy, sw in p.sliders():
                if self._in(lx, ly, (sx - 10, sy - 20, sw + 20, 40)):
                    return "slider", p, key
            if lx > p.w - 34 and ly > p.h - 34:
                return "corner", p, None
            return "panel", p, None
        return "air", None, None

    def menu_row(self, i):
        return self.menu["x"], self.menu["y"] + i * 46, 210, 44

    # --- hands -----------------------------------------------------------------------------------------
    def move(self, slot, x, y, now=None):
        now = now or time.time()
        h = self.hands.setdefault(slot, {"hold": None})
        h["x"], h["y"], h["t"] = x, y, now
        k = h["hold"]
        if not k:
            was, h["over"] = h.get("over", (0, 0, None))[2], self.find(x, y)
            if h["over"][2] and h["over"][2] != was:
                self.noise("hover")
            return
        far = math.dist((x, y), k["from"])
        k["far"] = max(k["far"], far)
        if k["kind"] == "slide":
            self._slide(k["panel"], k["key"], x)
        elif k["kind"] == "tab" and far > 34:  # pulled out of the bar: the panel comes along
            p = self.panels[k["key"]]
            p.open = True
            self._front(p)
            k.update(kind="move", panel=p, dx=0.0, dy=0.0, key=None, moved=True)
            self.noise("open")
        if k["kind"] in ("move", "corner", "slide") and k["far"] > TAP_MOVE and not k.get("moved"):
            k["moved"] = True
            self.noise("grab")
        if k["kind"] == "move":
            other = self._partner(slot, k["panel"])
            if other:
                self._stretch(slot, other)
            elif k["far"] > TAP_MOVE:
                self._place(k["panel"], x - k["dx"], y - k["dy"])
        elif k["kind"] == "corner":
            p = k["panel"]
            size = math.hypot(x - k["left"], y - k["top"]) / math.hypot(p.w, p.h)
            p.scale = min(max(size, 0.6), 2.6)
            p.fx, p.fy = (k["left"] + p.w * p.scale / 2) / self.W, (k["top"] + p.h * p.scale / 2) / self.H

    def _partner(self, slot, panel):
        return next((s for s, h in self.hands.items() if s != slot and h["hold"] and h["hold"]["kind"] == "move"
                     and h["hold"]["panel"] is panel), None)

    def _stretch(self, a, b):
        """Two hands hold one panel: their distance is its size, their middle is its place."""
        A, B = self.hands[a], self.hands[b]
        p = A["hold"]["panel"]
        dist, mid = math.dist((A["x"], A["y"]), (B["x"], B["y"])), ((A["x"] + B["x"]) / 2, (A["y"] + B["y"]) / 2)
        pair = A["hold"].get("pair")
        if not pair or B["hold"].get("pair") is not pair:
            pair = dict(dist=max(dist, 40.0), scale=p.scale, dx=mid[0] - p.fx * self.W, dy=mid[1] - p.fy * self.H)
            A["hold"]["pair"] = B["hold"]["pair"] = pair
        new = min(max(pair["scale"] * dist / pair["dist"], 0.6), 2.6)
        grown = new / pair["scale"]
        p.scale = new
        self._place(p, mid[0] - pair["dx"] * grown, mid[1] - pair["dy"] * grown)
        for h in (A, B):
            h["hold"]["far"] = 999

    def _place(self, p, x, y):
        p.fx = min(max(x, 30), self.W - 30) / self.W
        p.fy = min(max(y, 30), self.H - 10) / self.H

    def send(self, name, px, py):
        """Glide a panel to a place; px, py: share of the free room, 0.5 is the middle."""
        p = self.panels.get(name)
        if not p:
            return
        p.open = True
        self._front(p)
        _, _, w, h = self.rect(p)
        top = TOP + 8
        self.going[name] = ((12 + w / 2 + (self.W - 24 - w) * px) / self.W,
                            (self.H / 2 if py == 0.5 else top + h / 2 + (self.H - 50 - top - h) * py) / self.H)

    def glide(self):
        """One step, per drawn picture."""
        for name, size in list(self.growing.items()):
            p = self.panels[name]
            if any(h["hold"] and h["hold"].get("panel") is p for h in self.hands.values()):
                del self.growing[name]
                continue
            p.scale += (size - p.scale) * 0.18
            if abs(size - p.scale) < 0.004:
                p.scale = size
                del self.growing[name]
                self.save()
        for name, (fx, fy) in list(self.going.items()):
            p = self.panels[name]
            if any(h["hold"] and h["hold"].get("panel") is p for h in self.hands.values()):
                del self.going[name]  # a hand took it
                continue
            p.fx, p.fy = p.fx + (fx - p.fx) * 0.18, p.fy + (fy - p.fy) * 0.18
            if abs(fx - p.fx) + abs(fy - p.fy) < 0.001:
                p.fx, p.fy = fx, fy
                del self.going[name]
                self.save()

    def _front(self, p):
        self.order.remove(p.name)
        self.order.append(p.name)

    def _slide(self, p, key, x):
        sx, sw = next((s[2], s[4]) for s in p.sliders() if s[0] == key)
        part = min(max(((x - self.rect(p)[0]) / p.scale - sx) / sw, 0.0), 1.0)
        lo, hi = LIMITS[key]
        self.values[key] = lo + (hi - lo) * part
        self.do("value", key, self.values[key])

    def press(self, slot, x, y, now=None, aim=None):
        """Thumb and index finger came together (or the left mouse button went down).
        `aim`: where the hand pointed before the fingers began to close; what was lit up there is meant."""
        now = now or time.time()
        self.move(slot, x, y, now)
        h = self.hands[slot]
        kind, p, key = self.find(x, y)
        if aim:
            meant = self.find(*aim)
            if meant[0] not in ("air", "panel") or kind == "air":
                kind, p, key = meant
        if self.menu and kind != "menu":
            self.menu = None
        hold = dict(kind=kind, panel=p, key=key, at=now, far=0.0)
        hold["from"] = (x, y)
        if p:
            self._front(p)
        if kind in ("panel", "button") and p:  # a button can also be used to drag its panel
            hold.update(kind="move", dx=x - p.fx * self.W, dy=y - p.fy * self.H)
        elif kind == "corner":
            hold["left"], hold["top"] = self.rect(p)[:2]
        elif kind == "slider":
            hold["kind"] = "slide"
        h["hold"] = hold
        if hold["kind"] == "slide":
            self._slide(p, key, x)
        elif hold["kind"] == "move" and (other := self._partner(slot, p)):
            self._stretch(slot, other)

    def release(self, slot, now=None):
        now = now or time.time()
        h = self.hands.get(slot)
        if not h or not h["hold"]:
            return
        k, h["hold"] = h["hold"], None
        other = self._other_holder(k.get("panel"))
        if other:  # the other hand goes on holding it from where it is now
            o, p = self.hands[other], k["panel"]
            o["hold"].update(dx=o["x"] - p.fx * self.W, dy=o["y"] - p.fy * self.H, pair=None)
            return
        tap = k["far"] < TAP_MOVE and now - k["at"] < TAP_TIME
        if tap and k["key"] and k["kind"] in ("move", "button", "menu"):
            self.flash.append((h["x"], h["y"], now, "left"))
            self.act(k["key"])
        elif tap and k["kind"] == "tab":
            self.flash.append((h["x"], h["y"], now, "left"))
            self.toggle(k["key"])
        elif k["kind"] == "move" and not tap and h["y"] < TOP - 8:
            k["panel"].open = False  # dropped on the bar: put away
            k["panel"].fy = max(k["panel"].fy, 0.3)
            self.noise("close")
        elif k.get("moved"):
            self.noise("drop")
        self.save()

    def _other_holder(self, panel):
        return panel and next((s for s, h in self.hands.items() if h["hold"] and h["hold"]["kind"] == "move"
                               and h["hold"]["panel"] is panel), None)

    def right(self, slot, x, y, now=None):
        """Thumb and middle finger came together (or the right mouse button): a menu."""
        now = now or time.time()
        self.flash.append((x, y, now, "right"))
        self.noise("menu")
        kind, p, key = self.find(x, y)
        if kind == "tab":
            p = self.panels[key]
        if p:
            n = p.name
            rows = [("TO THE CENTER", f"center:{n}"), ("BIGGER", f"bigger:{n}"), ("SMALLER", f"smaller:{n}"), ("NORMAL SIZE", f"normal:{n}"),
                    ("PUT AWAY", f"away:{n}")] if p.open else [("OPEN", f"show:{n}")]
        else:
            rows = [("OPEN ALL PANELS", "all"), ("PUT ALL AWAY", "none"), ("BACK IN PLACE", "tidy"),
                    ("MOUSE MODE", "mouse"), ("CAMERA OFF", "win:close")]
        tall = len(rows) * 46
        self.menu = dict(rows=rows, x=min(max(x + 14, 8), self.W - 218), y=min(max(y - 10, TOP), self.H - tall - 8))

    def zoom(self, pts, now=None, by=1.3):
        """The whole hand opened or closed: the panel under it grows or shrinks, or else the one in front."""
        shown = [self.panels[n] for n in reversed(self.order) if self.panels[n].open]
        under = [sum(self._in(x, y, self.rect(p)) for x, y in pts) for p in shown]
        if not shown:
            return
        p = shown[under.index(max(under))]
        self._front(p)
        self.noise("zoom_in" if by > 1 else "zoom_out")
        self.growing[p.name] = min(max(self.growing.get(p.name, p.scale) * by, 0.6), 2.6)
        x, y, w, h = self.rect(p)
        self.flash.append((x + w / 2, y + h / 2, now or time.time(), "zoom"))

    def gone(self, slot):
        """The hand left the picture: whatever it held stays where it is."""
        h = self.hands.get(slot)
        if h and h["hold"]:
            h["hold"]["far"] = 999  # never a click
            h["y"] = max(h["y"], TOP)
            self.release(slot)
        self.hands.pop(slot, None)

    # --- what buttons do -------------------------------------------------------------------------------
    def toggle(self, name):
        p = self.panels[name]
        p.open = not p.open
        self.noise("open" if p.open else "close")
        if p.open:
            self._front(p)

    def act(self, key):
        what, _, name = key.partition(":")
        self.menu = None
        p = self.panels.get(name)
        if what != "show":
            self.noise({"away": "close", "none": "close", "all": "open", "tidy": "open", "center": "open",
                        "bigger": "zoom_in", "smaller": "zoom_out"}.get(what, "click"))
        if what in ("bigger", "smaller", "normal", "tidy"):
            self.growing.clear()
        if what == "away":
            p.open = False
        elif what == "center":
            self.send(name, 0.5, 0.5)
        elif what == "show":
            self.toggle(name)
        elif what in ("bigger", "smaller", "normal"):
            p.scale = 1.0 if what == "normal" else min(max(p.scale * (1.25 if what == "bigger" else 0.8), 0.6), 2.6)
        elif what in ("all", "none", "tidy"):
            for q in self.panels.values():
                if what == "tidy":
                    _, _, _, q.fx, q.fy = PANELS[q.name]
                    q.scale = 1.0
                else:
                    q.open = what == "all"
        elif what == "sounds":
            self.do("sounds")
        elif what == "app":
            self.do("open", *APPS[int(name)])
        elif what == "mouse" or key == "win:mouse":
            self.do("mouse")
        elif key == "win:full":
            self.do("full")
        elif key == "win:close":
            self.do("close")
        else:
            self.do("jarvis", what, name)
        self.save()


LIMITS = {"speed": (0.22, 0.95), "pinch": (0.22, 0.46)}


class Spring:
    """Glides from one webcam picture to the next."""

    def __init__(self, x, y, now):
        self.at, self.goal, self.v = [x, y], (x, y), [0.0, 0.0]
        self.gap, self.came, self.ticked = 0.06, now, now

    def aim(self, x, y, now):
        if 0.005 < now - self.came < 0.25:
            self.gap += 0.3 * (now - self.came - self.gap)
        self.came, self.goal = now, (x, y)

    def tick(self, now):
        dt, self.ticked = min(max(now - self.ticked, 0.0), 0.05), now
        w = 2 / min(max(self.gap * 0.55, 0.018), 0.07)
        part = math.exp(-w * dt)
        for i in (0, 1):
            off = self.at[i] - self.goal[i]
            push = (self.v[i] + w * off) * dt
            self.v[i] = (self.v[i] - w * push) * part
            self.at[i] = self.goal[i] + (off + push) * part
        return tuple(self.at)


class Touch:
    """Is the thumb on the index finger (left click) or on the middle finger (right click)? Not in a fist."""
    REACH = 1.12  # index finger tip to wrist / hand size; in a fist it is less
    DROP, SURE = 0.55, 0.40  # when it shrinks by this much within 0.4 s, the finger is curling into a fist

    def __init__(self):
        self.point = self.since = self.until = 0.0
        self.past = []  # (time, thumb to middle finger) of the last 0.8 seconds
        self.far = []   # (time, reach) of the last 0.4 seconds
        self.open, self.near, self.held_out = False, 0.0, False

    def update(self, index, middle, reach, now, touch, up=1):
        """`index`, `middle`: distance to the thumb; `reach`: index finger tip to wrist, `up`: how
        many fingers are up. Returns (left, right)."""
        if up >= 3:
            self.open = True
        elif up <= 1 and self.open:  # from an open hand to pointing the thumb also moves to the middle finger
            self.open = False
            self.clicked(now)
        self.far = [f for f in self.far if now - f[0] < 0.4] + [(now, reach)]
        held_out = self.held_out = reach > self.REACH and reach > max(f[1] for f in self.far) - self.DROP
        left = index < touch and middle > index + 0.10 and held_out
        # Pointing with the thumb resting on the curled middle finger: then the index finger comes down to it.
        if index > 0.5 and reach > 1.2:
            self.point = now
        if not left and index < touch * 0.9 and held_out and now - self.point < 0.5:
            left = True
        # A finger that also curls may be on its way into a fist: then a second picture has to confirm it.
        near, self.near = self.near, now if left else 0.0
        if left and not near and reach < max(f[1] for f in self.far) - self.SURE:
            left = False
        # While pointing the thumb often just rests on the middle finger, so for a right click it has to move there
        # and stay for two pictures: on its way elsewhere it may pass by.
        self.past = [p for p in self.past if now - p[0] < 0.8]
        right = False
        if now > self.until:
            still = bool(self.past) and abs(self.past[-1][1] - middle) < 0.06
            self.past.append((now, middle))
            if middle < touch and index > middle + 0.10 and reach > self.REACH:
                self.since = self.since or now
                right = still and now - self.since > 0.09 and max(p[1] for p in self.past) > middle + 0.14
            else:
                self.since = 0.0
        return left, right

    def clicked(self, now):
        """After a click the thumb goes back to where it rests; that is not another one."""
        self.past, self.since, self.until = [], 0.0, now + 0.35


class Pinch:
    """Notices thumb+index (left) and thumb+middle (right) of one hand."""

    def __init__(self):
        self.left = self.right = False
        self.slips, self.first, self.touch = 0, None, Touch()

    def update(self, index, middle, now, touch, reach=1.4, whole=False, up=1):
        """Returns "press", "release", "right" or None. `whole`: the whole hand is zooming."""
        loose = touch + 0.14
        self.first = self.first or now
        left, right = self.touch.update(index, middle, reach, now, touch, up)
        if self.left:
            self.slips = self.slips + 1 if index > loose else 0
            if self.slips > 1 or index > loose * 1.4:
                self.left = False
                self.touch.clicked(now)
                return "release"
            return None
        if self.right:
            self.right = middle < loose
            if not self.right:
                self.touch.clicked(now)
            return None
        if whole or now - self.first < 0.2:
            return None
        if left:
            self.left, self.slips = True, 0
            return "press"
        if right:
            self.right = True
            return "right"
        return None


class Spread:
    """Zooming with the whole hand, once per movement: the fingers spread wide is "in", the finger tips brought
    together is "out". A loosely open hand and a fist do nothing. The limits were measured on real hands in videos."""
    WIDE, LOOSE, TIGHT = 0.54, 0.34, 0.23  # how far the five finger tips are from each other / hand size
    REACH = 1.0                            # in a fist the tips are nearer to the wrist than this
    BACK = 1.0                             # seconds a movement may take

    def __init__(self):
        self.past, self.blocked = [], 0.0  # (time, spread, open?) of the last second
        self.state, self.since, self.fired = "", 0.0, ""
        self.closing = False  # the whole hand is closing: two fingers that touch on the way are not a click

    def update(self, shape, now, busy=False):
        """`shape`: see Gestures.openness. `busy`: the hand is holding something. Returns "in", "out" or None."""
        up, wide, index, middle, far, reach = shape
        self.closing = False
        if busy:
            self.past, self.state, self.fired, self.blocked = [], "", "", now + 0.4  # letting go is not a zoom
            return None
        self.past = [p for p in self.past if now - p[0] < self.BACK]
        opened = [p for p in self.past if p[2]]
        tight = wide < self.TIGHT and reach > self.REACH
        three = index < 0.34 and middle < 0.34 and far > 1.08 and wide < 0.32  # ring finger and pinky folded away
        state = "in" if up >= 3 and wide > self.WIDE else "out" if opened and (tight or three) else ""
        if state != self.state:
            self.state, self.since = state, now
        if now > self.blocked:
            self.past.append((now, wide, up >= 3 and wide > self.LOOSE))
        if not state:
            if self.fired == "in" and wide < self.WIDE - 0.07 or self.fired == "out" and wide > self.TIGHT + 0.07:
                self.fired = ""
            self.closing = bool(opened) and wide < self.LOOSE and index < 0.6 and middle < 0.6
            return None
        self.closing = state == "out"
        if state == self.fired or now - self.since < 0.05:  # seen in two pictures: one misread picture does nothing
            return None
        before = [p[1] for p in self.past if p[0] < self.since]
        if state == "in" and before and wide - min(before) > 0.13 or state == "out":
            self.fired = state
            return state
        return None


class Hands:
    """Connects the hands the camera sees to the panels. `see` runs per webcam picture, `tick` per drawn picture."""

    def __init__(self, world):
        self.world, self.slots = world, {}
        self.count = 0

    def see(self, hands, now, touch):
        """`hands`: list of (points in view units 21x2, index, middle, spread)."""
        free = dict(self.slots)
        for pts, index, middle, spread in hands:
            wrist = pts[9]
            slot = min(free, key=lambda s: math.dist(free[s]["wrist"], wrist), default=None)
            if slot is None or math.dist(free[slot]["wrist"], wrist) > 330:
                self.count += 1
                slot = f"hand{self.count}"
                self.slots[slot] = dict(pinch=Pinch(), spread=Spread(), spring=None)
            else:
                free.pop(slot)
            s = self.slots[slot]
            # Pointing: the finger tip. Closing: the spot between thumb and index finger, where things are held.
            q = min(max((1.0 - index) / 0.62, 0.0), 1.0)
            q = q * q * (3 - 2 * q)
            x, y = (pts[8][i] + ((pts[4][i] + pts[8][i]) / 2 - pts[8][i]) * q for i in (0, 1))
            s.update(wrist=wrist, pts=pts, seen=now, near=index, near2=middle)
            if s["spring"] is None:
                s["spring"] = Spring(x, y, now)
            pinch = s["pinch"]
            zoom = s["spread"].update(spread, now, pinch.left or pinch.right)
            whole = s["spread"].closing and not (pinch.left or pinch.right)
            event = pinch.update(index, middle, now, touch, spread[4], whole, spread[0])
            if not s["pinch"].slips:  # fingers that begin to open would drag things along
                s["spring"].aim(x, y, now)
            s["path"] = [a for a in s.get("path", []) if now - a[0] < 0.6] + [(now, (x, y), min(index, middle))]
            wide = max(a[2] for a in s["path"])
            aim = next(a[1] for a in reversed(s["path"]) if a[2] >= wide * 0.9)
            if event == "press":
                s["spring"].at, s["spring"].v = [x, y], [0.0, 0.0]
                self.world.press(slot, x, y, now, aim)
            elif event == "release":
                self.world.release(slot, now)
            elif event == "right":
                self.world.right(slot, *aim, now)
            if zoom:
                self.world.zoom(pts, now, 1.3 if zoom == "in" else 1 / 1.3)
        for slot in [n for n, s in self.slots.items() if now - s["seen"] > 0.45]:
            self.world.gone(slot)
            del self.slots[slot]

    def tick(self, now):
        for slot, s in self.slots.items():
            self.world.move(slot, *s["spring"].tick(now), now)

    def clear(self):
        for slot in list(self.slots):
            self.world.gone(slot)
        self.slots.clear()
