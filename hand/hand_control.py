"""Move the mouse with a finger in front of the webcam.

  point with the index finger      move the pointer
  thumb + index finger together    click; keep them together to drag
  thumb + middle finger together   right click
  spread the fingers wide          zoom in
  bring the finger tips together   zoom out
  index + middle finger up         scroll (move the hand up or down)
  open hand or fist                rest: nothing moves

Pictures are looked at in memory on this PC only; nothing is saved or sent.
Started by camera.py with the process id of Jarvis; it ends when Jarvis does.
"""
import ctypes
import math
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np

from panels import Spread, Touch

HERE = Path(__file__).resolve().parent
MUTEX, STOP = "JarvisHandControl", "JarvisHandStop"

# The part of the picture that stands for the whole screen (left, top, right, bottom).
AREA = (0.25, 0.15, 0.75, 0.62)
TOUCH, APART = 0.32, 0.46   # finger distance / hand size: when fingers count as together, and as apart again
STEADY = 22                 # a click may wobble this many pixels before it becomes a drag
SLOW, FAST = 90, 600        # pixels a second: a slow hand moves the pointer finely, a fast one fully
FINE = 0.55                 # how much of a slow movement reaches the pointer; lower is more precise
FINE_DRAG = 0.92            # the same while something is being dragged, so it gets where the hand takes it
EDGE = 0.55                 # from this far out (0 middle, 1 rim of AREA) the pointer makes sure to reach the screen edge
DARK = 55                   # below this brightness (0-255) the webcam is slow and the hand hard to see
LATE = 0.75                 # seconds: a second pinch up to then still counts, though Windows wants it sooner
TWICE = 1.0                 # a second pinch within this many seconds at the same spot lands exactly where the first did
RISE, AJAR = 0.09, 0.35     # fingers this much farther apart than in the pinch, and at least this far: it ended
AGAIN, DIP = 0.08, 0.10     # for the second pinch: this much more than TOUCH is enough, after closing this much
LOST = 0.30                 # seconds without a hand before the mouse button is let go


class Smooth:
    """One Euro filter: calm while the hand is still, quick when it moves."""

    def __init__(self, calm=1.3, quick=0.012):
        self.calm, self.quick, self.x, self.v, self.t = calm, quick, None, 0.0, 0.0

    @staticmethod
    def _a(cut, dt):
        r = 2 * math.pi * cut * dt
        return r / (r + 1)

    def __call__(self, x, t):
        if self.x is None or t - self.t > 0.4:
            self.x, self.v, self.t = x, 0.0, t
            return x
        dt, self.t = max(t - self.t, 1e-3), t
        self.v += self._a(1.0, dt) * ((x - self.x) / dt - self.v)
        self.x += self._a(self.calm + self.quick * abs(self.v), dt) * (x - self.x)
        return self.x


class Gestures:
    """Turns hand points into mouse actions. `mouse` needs move, down, up, right, wheel, zoom."""

    def __init__(self, mouse, width, height):
        self.mouse, self.W, self.H = mouse, width, height
        self.sx, self.sy = Smooth(), Smooth()
        self.mode = "NO HAND"
        self.held = self.right = False
        self.seen = self.first = 0.0
        self.pose, self.pose_since = "", 0.0
        self.pos = None           # where the pointer was last put
        self.at = None            # the same with fractions; runs ahead of `pos` while a click is held still
        self.track, self.grab, self.frozen = "", None, False
        self.last, self.slips, self.touch = None, 0, Touch()
        self.roll = None
        self.path = []            # last half second: (time, pointer, thumb distance)
        self.opening = 0.0        # until then the pointer waits for the fingers to open again
        self.last_click = (0.0, None)
        self.low = self.high = 0.0  # thumb to index finger: closest in this pinch, farthest since the last one
        self.spread, self.zoomed, self.way = Spread(), -9.0, "ZOOM"

    def _aim(self, now):
        """Where the pointer was before the fingers began to close (closing them moves the finger tip)."""
        when, where = self.last_click
        if where and now - when < TWICE and math.dist(where, self.pos) < 90:
            return where  # second half of a double click
        recent = [s for s in self.path if now - s[0] < 0.5]
        if not recent:
            return self.pos
        wide = max(s[2] for s in recent)
        return next((s[1] for s in reversed(recent) if s[2] > wide * 0.93), self.pos)

    def _hold(self, x, y, now):
        """Keep the pointer where it is, whatever the hand does."""
        self._follow("tip", x, y, now, still=True)

    @staticmethod
    def read(p):
        """Which fingers are up and which touch the thumb. `p`: 21 x 3 points in equal units."""
        def d(a, b):
            return float(np.linalg.norm(p[a] - p[b]))
        size = max(d(0, 9), d(0, 5), 1e-6)
        up = [d(tip, 0) > d(tip - 2, 0) * 1.12 for tip in (8, 12, 16, 20)]
        return up, d(4, 8) / size, d(4, 12) / size

    @staticmethod
    def openness(p):
        """For Spread: how many fingers are up, how far the five tips are from each other, index and middle finger to
        thumb, index finger to wrist, and all fingers to wrist. All divided by the size of the hand."""
        up, index, middle = Gestures.read(p)
        size = max(np.linalg.norm(p[0] - p[9]), np.linalg.norm(p[0] - p[5]), 1e-6)
        tips = p[[4, 8, 12, 16, 20]]
        wide = np.linalg.norm(tips - tips.mean(0), axis=1).mean() / size
        far = np.linalg.norm(tips[1:] - p[0], axis=1) / size
        return sum(up), float(wide), index, middle, float(far[0]), float(far.mean())

    def _screen(self, x, y):
        l, t, r, b = AREA
        return (x - l) / (r - l) * self.W, (y - t) / (b - t) * self.H

    def _follow(self, name, x, y, now, still=False):
        """Move with the tracked point, like a mouse: finely when slow, fully when fast."""
        if name != self.track:  # another point takes over: start from where the pointer is
            self.track, self.last = name, None
            self.sx.x = self.sy.x = None
        x, y = self._screen(x, y)
        x, y = self.sx(x, now), self.sy(y, now)
        inside = min(max(x, 0.0), self.W - 1.0), min(max(y, 0.0), self.H - 1.0)
        if self.at is None:
            self.at = inside
        elif self.last and not still:
            dx, dy = x - self.last[0], y - self.last[1]
            step = math.hypot(dx, dy)
            q = (step / max(now - self.last[2], 0.01) - SLOW) / (FAST - SLOW)
            q = min(max(q, 0.0), 1.0)
            fine = max(FINE, FINE_DRAG) if name == "grab" else FINE
            gain = fine + (1 - fine) * q * q * (3 - 2 * q)
            # While it moves quickly, the pointer drifts back to the spot the finger really points at.
            pull = min(0.3, step / 900) * q
            self.at = tuple(self._axis(*v, gain, pull) for v in (
                (self.at[0], x, dx, self.sx.v, inside[0], self.W), (self.at[1], y, dy, self.sy.v, inside[1], self.H)))
        self.last = x, y, now
        return self.at

    @staticmethod
    def _axis(at, x, d, v, inside, size, gain, pull):
        """One direction: where the pointer goes when the finger moved by `d` pixels, at a calmed speed `v`."""
        out = (x / size - 0.5) * 2            # -1 and 1: the finger is at the rim of AREA
        new = at + d * gain
        if d * out > 0 and v * out > 0:       # moving outwards: the closer to the rim, the surer it reaches the edge
            edge = size - 1.0 if out > 0 else 0.0
            near = min(max((abs(out) - EDGE) / (0.95 - EDGE), 0.0), 1.0)
            sure = near * min(max((abs(v) - 25) / 60, 0.0), 1.0)  # trembling is not moving
            left = abs(edge - x) if abs(out) < 1 else 0.0
            need = min(abs(edge - at) / max(left + abs(d), 1.0), 5.0)
            new = at + d * (gain + (max(need, gain) - gain) * sure)
        if abs(out) < 1 or d * out > 0:       # coming back from outside answers at once, without a dead stretch
            new += (inside - new) * pull
        return min(max(new, 0.0), size - 1.0)

    def _go(self, pos):
        self.pos = self.at = pos
        self.mouse.move(*pos)

    def lost(self, now):
        if now - self.seen > LOST and self.mode != "NO HAND":
            self.let_go()
            self.mode, self.track, self.roll, self.pos, self.path = "NO HAND", "", None, None, []
            self.at = None
            self.right = False

    def let_go(self):
        if self.held:
            self.held = False
            self.mouse.up()

    def hand(self, flat, solid, now):
        """`flat`: points in the picture (0..1), `solid`: the same points in 3D."""
        if self.mode == "NO HAND":
            self.mode, self.first = "REST", now
        self.seen = now
        up, index, middle = self.read(solid)
        thumb = flat[4]
        tip = flat[8] * 0.65 + flat[7] * 0.35  # the end of the finger together with its last joint is steadier
        both = (flat[8] + thumb)[:2] / 2
        shape = self.openness(solid)
        click, second = self.touch.update(index, middle, shape[4], now, TOUCH, shape[0])

        zoom = self.spread.update(shape, now, self.held or self.right)
        if zoom:
            self.zoomed, self.way = now, "ZOOM" if zoom == "in" else "ZOOM OUT"
            self.mouse.zoom(zoom == "in")
        if self.spread.closing and not (self.held or self.right):  # the whole hand: no pointing, scrolling or clicking
            self.mode, self.roll, self.track = self.way if now - self.zoomed < 0.7 else "REST", None, "rest"
            self.pose, self.path = "", []
            return

        # Between the two pinches of a double click the fingers open only a little and only for a moment. So as long
        # as nothing is dragged, opening a little ends the click, and right after it closing a little is the next.
        if self.held:
            self.low += 0.3 * (index - self.low) if index < self.low + RISE else 0.0  # what this pinch measures
            self.high = index
        else:
            self.high = max(self.high, index)
            if now - self.last_click[0] < TWICE and self.touch.held_out and not self.spread.closing:
                click = click or index < TOUCH + AGAIN and index < self.high - DIP
        ended = self.held and self.frozen and index > max(self.low + RISE, AJAR)

        # --- fingers together: click, drag
        if self.held:
            self.slips = self.slips + 1 if index > APART else 0
            if ended or self.slips > 1 or index > APART * 1.4:  # one odd picture does not drop what is being dragged
                self.let_go()
                self.touch.clicked(now)
                self.opening = now + 0.35
                click = second = False
                self.path = []
            else:
                pos = self._follow("grab", *both, now)
                if self.frozen and math.dist(pos, self.grab) < STEADY:
                    self.mode = "CLICK"
                    return
                if self.frozen:  # from here on it is a drag, starting where the pointer is
                    self.frozen, pos = False, self.grab
                self.mode = "DRAG"
                self._go(pos)
                return
        elif click and now - self.first > 0.25 and self.pos and not self.right:
            self._go(self._aim(now))
            self.held, self.frozen, self.grab, self.mode = True, True, self.pos, "CLICK"
            self.last_click = now, self.pos
            self.slips, self.track, self.low = 0, "aim", index
            self._follow("grab", *both, now)
            self.mouse.down()
            return

        if self.right:
            self.right = middle < APART
            if not self.right:
                self.touch.clicked(now)
            return
        if second and self.pos and now - self.first > 0.25:
            self.right, self.mode = True, "RIGHT CLICK"
            self.opening = now + 0.35
            self.mouse.right()
            return

        # --- no fingers together: the shape of the hand decides, once it is held for a moment
        pose = ("PALM" if sum(up) >= 3 else "SCROLL" if up[0] and up[1] else "POINT" if up[0] else "FIST")
        if pose != self.pose:
            self.pose, self.pose_since = pose, now
        settled = now - self.pose_since > 0.09
        if pose == "POINT":
            self.roll = None
            # Closing in on a click: hold the pointer still so the click lands where it was aimed.
            if self.pos and (index < APART or now < self.opening):
                self._hold(tip[0], tip[1], now)
                return
            if settled:
                self.mode = "POINT"
                self._go(self._follow("tip", tip[0], tip[1], now))
                self.path = [s for s in self.path if now - s[0] < 0.6] + [(now, self.pos, index)]
        elif pose == "SCROLL" and settled:
            self.mode = "SCROLL"
            y = (flat[8][1] + flat[12][1]) / 2
            if self.roll is None:
                self.roll = y
            turn = (self.roll - y) * 4200
            if abs(turn) > 20:
                self.roll = y
                self.mouse.wheel(int(turn))
            self.track = "scroll"
        elif settled:
            self.mode, self.roll, self.track = self.way if now - self.zoomed < 0.7 else "REST", None, "rest"


class Mouse:
    """The real mouse. Moving the normal mouse takes over for a moment."""

    class _In(ctypes.Structure):
        class _M(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_void_p)]
        _fields_ = [("type", wintypes.DWORD), ("m", _M)]

    def __init__(self):
        self.u = ctypes.WinDLL("user32")
        self.W, self.H = self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)
        self.put, self.away = None, 0.0
        self.pressed = (0.0, None)  # last press: when, where

    def _send(self, flags, x=0, y=0, data=0):
        i = self._In(0, self._In._M(x, y, data & 0xFFFFFFFF, flags, 0, None))
        self.u.SendInput(1, ctypes.byref(i), ctypes.sizeof(i))

    def taken(self):
        """Is the user moving the normal mouse right now?"""
        p = wintypes.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        if self.put and math.dist((p.x, p.y), self.put) > 6:
            self.away = time.time()
        self.put = (p.x, p.y)
        return time.time() - self.away < 1.0

    def where(self):
        p = wintypes.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def move(self, x, y):
        if self.taken():
            return
        self._send(0x8001, round(x * 65535 / (self.W - 1)), round(y * 65535 / (self.H - 1)))
        p = wintypes.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        self.put = (p.x, p.y)

    def down(self):
        """Two pinches often take longer than Windows allows for a double click. Then the second one is sent as a
        quick double click of its own."""
        now, at = time.time(), self.where()
        when, where = self.pressed
        second = where and now - when < LATE and math.dist(at, where) < 4
        self.pressed = (0.0, None) if second else (now, at)  # a third one starts anew
        if second and now - when > self.u.GetDoubleClickTime() / 1000 * 0.9:
            self._send(0x0002)
            self._send(0x0004)
        self._send(0x0002)

    def up(self):
        self._send(0x0004)

    def right(self):
        self._send(0x0008)
        self._send(0x0010)

    def wheel(self, amount):
        self._send(0x0800, data=amount)

    def zoom(self, closer=True):
        """Ctrl + wheel, the zoom of browsers, documents and pictures, where the pointer is."""
        self.u.keybd_event(0x11, 0x1D, 0, None)
        try:
            for _ in range(2):
                self.wheel(120 if closer else -120)
                time.sleep(0.02)
        finally:
            self.u.keybd_event(0x11, 0x1D, 2, None)


class Glide:
    """Between the mouse and the gestures: fills the gaps between two webcam pictures, so the pointer glides."""

    def __init__(self, mouse, clock=time.perf_counter):
        self.mouse, self.clock = mouse, clock
        self.goal = self.at = None
        self.v, self.gap = [0.0, 0.0], 0.035
        self.came = self.ticked = 0.0
        self.lock = threading.RLock()

    def move(self, x, y):
        with self.lock:
            now = self.clock()
            if 0.005 < now - self.came < 0.25:
                self.gap += 0.3 * (now - self.came - self.gap)
            self.came, self.goal = now, (x, y)
            if self.at is None:  # the hand has just appeared: glide over from where the pointer is
                self.at, self.ticked, self.v = self.mouse.where(), now, [0.0, 0.0]

    def tick(self):
        """A damped spring: no jumps, no overshoot, and it arrives as the next picture is due."""
        with self.lock:
            now = self.clock()
            dt, self.ticked = min(now - self.ticked, 0.05), now
            if self.goal is None or self.at is None or dt <= 0:
                return
            w = 2 / min(max(self.gap * 0.55, 0.018), 0.07)
            part = math.exp(-w * dt)
            new = []
            for i in (0, 1):
                off = self.at[i] - self.goal[i]
                push = (self.v[i] + w * off) * dt
                self.v[i] = (self.v[i] - w * push) * part
                new.append(self.goal[i] + (off + push) * part)
            if math.dist(new, self.goal) < 0.3:
                new, self.v, done = list(self.goal), [0.0, 0.0], True
            else:
                done = False
            self.at = tuple(new)
            self.mouse.move(*self.at)
            if done:
                self.goal = None

    def _arrive(self):
        """Clicks happen exactly at the spot that was aimed at."""
        if self.goal:
            self.at, self.v = self.goal, [0.0, 0.0]
            self.mouse.move(*self.at)
            self.goal = None

    def _do(self, action, *a):
        with self.lock:
            self._arrive()
            action(*a)

    def down(self):
        self._do(self.mouse.down)

    def up(self):
        self._do(self.mouse.up)

    def right(self):
        self._do(self.mouse.right)

    def wheel(self, amount):
        self.mouse.wheel(amount)

    def zoom(self, closer=True):
        self._do(self.mouse.zoom, closer)

    def rest(self):
        with self.lock:
            self.goal = self.at = None

    def run(self, done):
        ctypes.WinDLL("winmm").timeBeginPeriod(1)
        while not done.is_set():
            self.tick()
            time.sleep(0.008 if self.goal else 0.02)


def brighten(cv2, img, halve=True):
    """Returns the picture, lightened if the room is dark, and how bright it was."""
    light = float(img[::8, ::8].mean())
    if light > 75:
        return img, light
    if light > 30 or not halve:
        img = cv2.GaussianBlur(img, (3, 3), 0)  # takes the grain of a dark picture out
    else:  # very dark: four pixels become one, which halves the grain
        img = cv2.GaussianBlur(cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), (3, 3), 0)
    gain = min(95 / max(light, 4), 14.0)
    x = np.arange(256) / 255 * gain
    return cv2.LUT(img, (255 * (1 - np.exp(-1.25 * x))).clip(0, 255).astype(np.uint8)), light


def snapshot(cam):
    """The sharpest of the next few pictures as JPEG, the right way round so that writing can be read."""
    import cv2
    best, seen, end = (-1.0, None), -1, time.time() + 0.45
    while time.time() < end:
        if cam.number != seen and cam.frame is not None:
            seen, img = cam.number, cam.frame
            sharp = float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), cv2.CV_64F).var())
            best = max(best, (sharp, img), key=lambda b: b[0])
        time.sleep(0.01)
    if best[1] is None:
        return b""
    img = cv2.cvtColor(cv2.flip(best[1], 1), cv2.COLOR_RGB2BGR)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


BONES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13),
         (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))
COLORS = {"NO HAND": "#5d8089", "REST": "#5d8089", "POINT": "#5ee8ff", "CLICK": "#63dda9", "DRAG": "#63dda9",
          "RIGHT CLICK": "#ffc46b", "SCROLL": "#a77bf5", "ZOOM": "#ffffff", "ZOOM OUT": "#ffffff"}
HINTS = {"NO HAND": "Show your hand", "REST": "Resting. Point to move", "POINT": "Moving",
         "CLICK": "Click", "DRAG": "Dragging", "RIGHT CLICK": "Right click", "SCROLL": "Scrolling", "ZOOM": "Zooming in", "ZOOM OUT": "Zooming out"}


def tracker(hands=1):
    from mediapipe.tasks.python import BaseOptions, vision
    # The model is handed over as bytes: its reader does not get along with every folder name.
    return vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=(HERE / "hand_landmarker.task").read_bytes()),
        running_mode=vision.RunningMode.VIDEO, num_hands=hands, min_hand_detection_confidence=0.6,
        min_hand_presence_confidence=0.6, min_tracking_confidence=0.6))


class Camera(threading.Thread):
    def __init__(self, done):
        super().__init__(daemon=True)
        self.done, self.mode, self.error = done, "NO HAND", None
        self.light, self.view = 100.0, "mouse"
        self.frame, self.number, self.seen = None, 0, []  # picture, its number, and the hands in it
        self.ready = threading.Event()

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.error = self.error or f"{type(e).__name__}: {e}"
        finally:
            self.ready.set()
            self.done.set()

    def _run(self):
        import cv2
        import mediapipe as mp
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        try:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            cap.set(cv2.CAP_PROP_FPS, 30)
            ok = False
            for _ in range(20):
                ok = cap.isOpened() and cap.read()[0]
                if ok:
                    break
                time.sleep(0.1)
            if not ok:
                self.error = "The webcam is not available. Another program may be using it, or its cover is closed."
                return
            hands, real = {1: tracker(1), 2: tracker(2)}, Mouse()
            mouse = Glide(real)
            move = Gestures(mouse, real.W, real.H)
            threading.Thread(target=mouse.run, args=(self.done,), daemon=True).start()
            self.ready.set()
            start = last = time.time()
            stamp = fails = 0
            try:
                while not self.done.is_set():
                    ok, img = cap.read()
                    if not ok:
                        fails += 1
                        if fails > 60:
                            self.error = "The webcam stopped."
                            return
                        time.sleep(0.02)
                        continue
                    fails, now = 0, time.time()
                    if now - move.seen > 4 and now - last < 0.07 and now - start > 4:
                        continue  # nobody there: look ten times a second
                    last = now
                    img = cv2.cvtColor(cv2.flip(img, 1), cv2.COLOR_BGR2RGB)
                    small, light = img, 0.0
                    if img.shape[1] > 700:
                        small = cv2.resize(img, (640, round(640 * img.shape[0] / img.shape[1])), interpolation=cv2.INTER_AREA)
                    small, light = brighten(cv2, small, small is img)
                    self.light += 0.1 * (light - self.light)
                    stamp = max(stamp + 1, int((now - start) * 1000))
                    grab = self.view == "panels"  # there both hands count; the mouse needs one
                    found = hands[2 if grab else 1].detect_for_video(
                        mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(small)), stamp)
                    seen = []
                    for a, b in zip(found.hand_landmarks, found.hand_world_landmarks):
                        flat = np.array([(p.x, p.y, p.z) for p in a])
                        solid = np.array([(p.x, p.y, p.z) for p in b])
                        _, index, middle = Gestures.read(solid)
                        seen.append((flat, index, middle, Gestures.openness(solid)))
                        if not grab:
                            move.hand(flat, solid, now)
                    if grab:
                        move.let_go()
                        move.seen = now if seen else move.seen
                        move.mode, move.pos, move.at, move.track = "NO HAND", None, None, ""
                        mouse.rest()
                    elif not seen:
                        move.lost(now)
                        if move.mode == "NO HAND":
                            mouse.rest()
                    self.mode, self.seen = move.mode, seen
                    self.frame = brighten(cv2, img, False)[0]
                    self.number += 1
            finally:
                move.let_go()
        finally:
            cap.release()


def main():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    for f in (k.CreateMutexW, k.CreateEventW, k.OpenProcess):
        f.restype = ctypes.c_void_p
    ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    k.CreateMutexW(None, False, MUTEX)
    if ctypes.get_last_error() == 183:
        print("READY", flush=True)  # already on
        return
    stop = k.CreateEventW(None, True, False, STOP)
    parent = k.OpenProcess(0x00100000, False, int(sys.argv[1])) if len(sys.argv) > 1 else None
    done = threading.Event()

    def watch():
        handles = (ctypes.c_void_p * 2)(stop, parent) if parent else (ctypes.c_void_p * 1)(stop)
        k.WaitForMultipleObjects(len(handles), handles, False, 0xFFFFFFFF)
        done.set()
    threading.Thread(target=watch, daemon=True).start()
    cam = Camera(done)
    cam.start()
    cam.ready.wait()
    if cam.error:
        print(f"ERROR {cam.error}", flush=True)
        return
    print("READY", flush=True)
    try:
        # The drawing parts are the ones Jarvis himself uses. Last in line, so this program's own parts come first.
        sys.path.append(str(Path(sys.base_prefix) / "Lib" / "site-packages"))
        import hand_screen
        hand_screen.run(cam, done, sys.argv[2] if len(sys.argv) > 2 else None)
    finally:
        done.set()
        cam.join(3)  # lets go of the mouse button and the webcam
        os._exit(0)  # the tracker takes seconds to clean up after itself


if __name__ == "__main__":
    import hand_control  # so hand_screen and this program share one copy of the settings above
    hand_control.main()
