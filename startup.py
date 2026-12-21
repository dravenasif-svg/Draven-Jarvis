"""The animation when Jarvis opens: a hologram that is projected from the floor, builds itself and opens up the screen.

It lies over whichever screen is used. It never holds Jarvis up: he connects meanwhile, and it hurries to its end
when he starts to speak, or on a click. Its sounds are written by make_startup_sounds.py, which uses the times here."""
import ctypes
import math
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QWidget

import theme
from theme import QColor, light

CYAN, ICE, TEAL, BLUE, WHITE, GREEN = "#5ee8ff", "#dff8ff", "#35b4c8", "#2f86e8", "#ffffff", "#63dda9"
OPEN = 2.9      # seconds until the screen opens up; the song plays alone for 3.5 s
OPENING = 0.95  # how long that takes
LETTERS, EACH = 1.45, 0.06               # when his name begins, and the time between letters
CHECKS, NEXT = 1.60, 0.17                # the same for the four readings
RINGS = (0.60, 0.78, 0.96, 1.14, 1.32)   # when each ring appears
SOUNDS = Path(__file__).resolve().parent / "sounds"
Plus = QPainter.CompositionMode.CompositionMode_Plus


def col(c, a=1.0):
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


def part(t, start, long):
    """0 before `start`, 1 after it has lasted `long`, gliding to a stop in between."""
    x = min(max((t - start) / long, 0.0), 1.0)
    return 1 - (1 - x) ** 4


def soft(x):
    """0 to 1 with a gentle start and a gentle stop."""
    x = np.clip(x, 0, 1)
    return x * x * x * (x * (6 * x - 15) + 10)


def sound(name):
    try:
        import winsound
        winsound.PlaySound(str(SOUNDS / name), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception as e:
        print(f"[UI] intro sound: {e}")


def picture(rgb, alpha=None):
    """A QImage from light values 0..1; a little noise keeps soft glows free of bands."""
    h, w = rgb.shape[:2]
    noise = np.random.default_rng(1).uniform(0, 1, (h, w, 1))
    out = np.empty((h, w, 4), np.uint8)
    out[..., :3] = np.clip(rgb[..., ::-1] * 255 + noise, 0, 255)
    out[..., 3] = 255 if alpha is None else np.clip(alpha * 255 + noise[..., 0], 0, 255)
    if alpha is not None:
        out[..., :3] = np.minimum(out[..., :3], out[..., 3:])
    return QImage(out.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()


def blob(n, fall, colour):
    """A round light that fades out softly, white-hot in the middle."""
    y, x = np.mgrid[-1:1:n * 1j, -1:1:n * 1j]
    d = np.sqrt(x * x + y * y)
    a = (np.exp(-(d * fall) ** 1.25) * np.clip(1 - d, 0, 1) ** 0.8)
    hot = np.clip(a * 1.5 - 0.35, 0, 1)[..., None]
    c = np.array([QColor(colour).redF(), QColor(colour).greenF(), QColor(colour).blueF()])
    return QPixmap.fromImage(picture((c * (1 - hot) + hot) * a[..., None], a))


def ring_points(n, a0=0.0, a1=math.tau):
    a = np.linspace(a0, a1, n)
    return np.stack([np.sin(a), -np.cos(a), np.zeros(n)], 1)


def turn(x=0.0, y=0.0, z=0.0):
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    return (np.array([[cz, sz, 0], [-sz, cz, 0], [0, 0, 1]]) @ np.array([[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]])
            @ np.array([[1, 0, 0], [0, cx, sx], [0, -sx, cx]]))


class Intro(QWidget):
    OPEN, OPENING = OPEN, OPENING

    def __init__(self, win, centre, radius, checks):
        """centre, radius: where this screen has its own core. checks: gives (label, value, ready) to show."""
        super().__init__(win)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)  # the screen below rests meanwhile
        self.win, self.centre, self.radius, self.checks = win, centre, radius, checks
        self.back = self.shot = self.layer = None
        self.began = self.hurried = self.said = None
        self.drawn = 0.0
        self.silent = False
        self.fonts = {}
        rng = np.random.default_rng(39)
        n = 520
        v = rng.normal(size=(n, 3))
        v /= np.linalg.norm(v, axis=1)[:, None]
        self.to = v * np.where(rng.random(n) < 0.6, 0.84, 0.84 * rng.uniform(0.2, 1, n) ** 0.5)[:, None]
        self.far, self.twist = rng.uniform(1.3, 3.6, n), rng.uniform(1.6, 3.0, n)
        self.late, self.kind = rng.uniform(0, 0.60, n), rng.choice(3, n, p=[0.6, 0.3, 0.1])
        self.dust = rng.uniform(0, 1, (70, 4))
        # the globe: lines of latitude and longitude
        globe = []
        for lat in (-0.9, -0.45, 0, 0.45, 0.9):
            a = np.linspace(0, math.tau, 33)
            globe.append(np.stack([np.cos(a) * math.cos(lat), np.full(33, math.sin(lat)), np.sin(a) * math.cos(lat)], 1))
        for lon in np.arange(6) * math.pi / 6:
            a = np.linspace(0, math.tau, 33)
            globe.append(np.stack([np.cos(a) * math.cos(lon), np.sin(a), np.cos(a) * math.sin(lon)], 1))
        self.globe_a = np.concatenate([g[:-1] for g in globe]) * 0.60
        self.globe_b = np.concatenate([g[1:] for g in globe]) * 0.60
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.setGeometry(win.rect())
        self.hide()

    # --- life ----------------------------------------------------------------------------------------------
    def prepare(self):
        """Draw everything that does not move ahead of time."""
        self.setGeometry(self.win.rect())
        size = (self.width(), self.height(), self.devicePixelRatioF())
        if self.back is not None and self.said == size:
            return
        self.said = size
        W, H, z = size
        x, y, r = self.place()
        self.base = base = min(y + r * 2.12, H - r * 0.22)
        # the dark room: light on the floor, a grid that fades away, darker corners
        w, h = round(W * z), round(H * z)
        X, Y = np.meshgrid((np.arange(w, dtype=np.float32) / z - x) / r, np.arange(h, dtype=np.float32) / z)
        up, down = (Y - y) / r, (Y - (y + r * 1.05)) / r
        light = 0.75 * np.exp(-(X * X + up * up) / 9) + 0.15
        pool = np.exp(-(X / 2.6) ** 2 - ((Y - base) / r / 0.55) ** 2)
        deep = 1 / np.maximum(down, 0.02)
        with np.errstate(over="ignore"):
            gx, gz = X * deep * 0.9, deep * 2.2
            lines = sum(np.exp(-(np.abs(g - np.round(g)) / np.maximum(0.018 * deep, 0.012)) ** 2) for g in (gx, gz))
        floor = np.where(down > 0.12, lines * np.exp(-(X / 3.4) ** 2) * np.clip((down - 0.12) * 1.6, 0, 1) * 0.10, 0)
        rgb = (light[..., None] * light(0.010, 0.060, 0.088) + pool[..., None] * light(0.015, 0.11, 0.15)
               + floor[..., None] * light(0.25, 0.85, 1.0) + light(0.002, 0.010, 0.016))
        self.back = QPixmap.fromImage(picture(rgb))
        self.back.setDevicePixelRatio(z)
        # the beam of the projector, with faint rays in it
        v, u = np.mgrid[1:0:200j, -1:1:300j]
        wide = 0.16 + 0.80 * v
        q = u / wide
        rays = 1 + 0.22 * np.sin(q * 23) + 0.16 * np.sin(q * 41 + 1) + 0.10 * np.sin(q * 9 + 2)
        a = np.exp(-(q * 1.35) ** 4) * rays * ((1 - v) ** 1.15 * 0.34 + 0.02 * (1 - v)) * np.clip(v * 25, 0, 1)
        a *= np.clip((1 - np.abs(u)) * 8, 0, 1)
        self.beam = QPixmap.fromImage(picture(light(0.30, 0.85, 1.0) * a[..., None], a))
        self.spot, self.wide_spot = blob(256, 3.2, "#52dcff"), blob(256, 1.9, "#1c9fd0")
        # the sheet the hologram is drawn on, and the fine lines that run through it; a little coarser than the
        # screen, as that lets every picture be ready in time
        z = self.fine = min(z, 1.0)
        self.lw, self.lh = round(min(r * 5.9, 2 * max(x, W - x)) * z / 8) * 8, round(r * 4.4 * z / 8) * 8
        self.layer = QImage(self.lw, self.lh, QImage.Format.Format_ARGB32_Premultiplied)
        self.mask = np.zeros(self.lw * self.lh, np.uint8)
        a = np.arange(256) / 255  # brightness to colour: blue, then cyan, then white-hot
        steps = [light(*rgb) for rgb in ((0.20, 0.62, 1), (0.38, 0.90, 1), (0.80, 0.98, 1), (1, 1, 1))]
        c = [np.interp(a, (0, 0.35, 0.75, 1), v) * a for v in np.array(steps).T]
        r8, g8, b8 = (np.round(v * 255).astype(np.uint32) for v in c)
        self.heat = (np.arange(256, dtype=np.uint32) << 24) | (r8 << 16) | (g8 << 8) | b8
        tile = QPixmap(64, max(3, round(3 * z)))
        tile.fill(Qt.GlobalColor.transparent)
        p = QPainter(tile)
        p.fillRect(0, 0, 64, max(1, round(1.2 * z)), col("#000000", 0.34))
        p.end()
        self.scan, self.name = tile, None
        for size_ in (r * 0.25, r * 0.072, r * 0.108):  # load the letters now, not in the middle of it
            self.font_(size_)

    def place(self):
        x, y = self.centre()
        return x, y, self.radius()

    def play(self):
        self.prepare()
        self.show()
        self.raise_()
        self.began = 0.0  # it starts with its first picture
        self.timer.start(4)

    def hurry(self):
        """Go to the opening now."""
        if self.began and self.hurried is None and time.perf_counter() - self.began < self.OPEN - 0.1:
            self.hurried = time.perf_counter()
            if not self.silent:
                sound("startup_end.wav")

    @property
    def now(self):
        """Seconds into the animation."""
        if not self.began:
            return 0.0
        return time.perf_counter() - self.began if self.hurried is None else self.OPEN + time.perf_counter() - self.hurried

    def stop(self):
        self.timer.stop()
        self.hide()
        self.back = self.shot = self.layer = None
        self.deleteLater()
        if getattr(self.win, "intro", None) is self:
            self.win.intro = None

    def mousePressEvent(self, e):
        self.hurry()
        e.accept()

    def _tick(self):
        if self.now > self.OPEN + self.OPENING:
            self.stop()
            return
        if self.size() != self.win.size():
            self.setGeometry(self.win.rect())
            self.shot = None
        if time.perf_counter() - self.drawn < 0.011:  # no more than a screen can show
            return
        try:
            ctypes.windll.dwmapi.DwmFlush()  # wait for the screen's own beat: evenly spaced pictures
        except Exception:
            pass
        self.repaint()

    # --- drawing -------------------------------------------------------------------------------------------
    def font_(self, size, gap=0.0, name="Bahnschrift"):
        key = (round(size, 1), round(gap, 2), name)
        if key not in self.fonts:
            f = QFont(name)
            f.setPixelSize(max(1, round(size)))
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, gap)
            f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            self.fonts[key] = f, QFontMetricsF(f)
        return self.fonts[key]

    @staticmethod
    def light(p, pic, x, y, w, h, a):
        """Add a soft light to the picture."""
        if a > 0.004:
            was = p.opacity()
            p.setOpacity(was * min(a, 1))
            p.drawPixmap(QRectF(x - w, y - h, 2 * w, 2 * h), pic, QRectF(pic.rect()))
            p.setOpacity(was)

    def paintEvent(self, _):
        self.drawn = time.perf_counter()
        if self.back is None or self.said != (self.width(), self.height(), self.devicePixelRatioF()):
            self.back = None
            self.prepare()
        if self.began == 0.0:
            self.began = time.perf_counter()
            if not self.silent:
                sound("startup.wav")
        t = self.now
        if t >= OPEN and self.shot is None:
            a = time.perf_counter()
            self.shot = self._look_below()
            a = time.perf_counter() - a  # the clock rests meanwhile, so nothing jumps
            if self.hurried is None:
                self.began += a
            else:
                self.hurried += a
            t = self.now
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(0, 0, self.back)
        x, y, r = self.place()
        q = min(max((t - OPEN) / OPENING, 0.0), 1.0)
        here = 1 - float(soft(q / 0.55))
        if here > 0:
            self._hologram(p, t, x, y, r, here, q)
        if t >= OPEN:
            self._open(p, q, x, y, r)
        p.end()

    def _look_below(self):
        """A picture of the finished screen, without this animation on it."""
        z = self.devicePixelRatioF()
        pm = QPixmap(round(self.width() * z), round(self.height() * z))
        pm.setDevicePixelRatio(z)
        pm.fill(QColor("#01060a"))
        self.win.render(pm, flags=QWidget.RenderFlag.DrawWindowBackground)  # without DrawChildren, so not this widget
        for child in self.win.children():
            if isinstance(child, QWidget) and child is not self and child.isVisible():
                child.render(pm, child.pos())
        return pm

    def _open(self, p, q, x, y, r):
        """A wave of light runs out from the core; behind it is the real screen."""
        far = max(math.hypot(a - x, b - y) for a in (0, self.width()) for b in (0, self.height()))
        wide = (far + 60) * float(soft(0.06 + 0.94 * q) - soft(0.06)) / float(1 - soft(0.06))
        left = 1 - q
        brush = QBrush(self.shot)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawEllipse(QPointF(x, y), wide, wide)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setCompositionMode(Plus)
        a = min(1.0, left * 2.2)
        for pen, k in ((46, 0.035), (30, 0.05), (17, 0.08), (8, 0.16), (2.2, 0.85)):
            p.setPen(QPen(col(CYAN if pen > 3 else ICE, k * a), pen))
            p.drawEllipse(QPointF(x, y), wide, wide)
        p.setPen(QPen(col(CYAN, 0.22 * a), 1.2))
        p.drawEllipse(QPointF(x, y), wide * 0.9, wide * 0.9)
        glow = min(q / 0.10, 1.0) * (1 - float(soft((q - 0.10) / 0.6)))  # swells up, then melts away
        self.light(p, self.spot, x, y, r * (2.2 + 3 * q), r * (2.2 + 3 * q), 0.95 * glow)
        self.light(p, self.spot, x, y, r * (5 + 4 * q), r * 0.16, 0.8 * glow)

    def _hologram(self, p, t, x, y, r, here, q):
        z = self.fine
        on = float(soft(t / 0.9))
        shiver = 1 - 0.05 * (math.sin(t * 47) * math.sin(t * 13.7)) ** 2 - 0.10 * (1 - on)  # light is never quite still
        p.setCompositionMode(Plus)
        p.setOpacity(here)
        # the projector on the floor and its beam
        base, high = self.base, self.base - (y - r * 1.15)
        self.light(p, self.wide_spot, x, base, r * 2.0, r * 0.46, 0.75 * on * shiver)
        self.light(p, self.spot, x, base, r * 0.62, r * 0.10, 0.9 * min(1, t * 5) * shiver)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k, a in ((0.34, 0.8), (0.52, 0.45), (0.80, 0.22)):
            grow = part(t, 0.05 + k * 0.4, 0.8)
            p.setPen(QPen(col(CYAN, a * grow), 1.3))
            p.drawEllipse(QPointF(x, base), r * k * grow, r * k * 0.17 * grow)
        self_h = high * float(soft((t - 0.05) / 0.75))
        if self_h > 2:
            p.setOpacity(here * shiver)
            p.drawPixmap(QRectF(x - r * 1.75, base - self_h, r * 3.5, self_h), self.beam, QRectF(self.beam.rect()))
            p.setOpacity(here)
        # the hologram itself, on its own sheet
        self.layer.setDevicePixelRatio(1)
        self.layer.fill(0)
        cx, cy = self.lw / 2 / z, self.lh * 0.44 / z
        bits = self.layer.bits()
        bits.setsize(self.layer.sizeInBytes())
        sheet, used = np.frombuffer(bits, np.uint32), list(self._sparks(t, cx, cy, r, z))
        for where in used:
            sheet[where] = self.heat[self.mask[where]]
        for where in used:
            self.mask[where] = 0
        L = QPainter(self.layer)
        L.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        L.scale(z, z)
        self._body(p, L, t, x - cx, y - cy, cx, cy, r)
        self._words(L, t, cx, cy, r)
        L.resetTransform()
        # a bright band glides through it, and fine lines cut it
        L.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        at = ((t * 0.42) % 1.3 - 0.15) * self.lh
        g = QLinearGradient(0, at - self.lh * 0.10, 0, at + self.lh * 0.03)
        for s, a in ((0, 0), (0.85, 0.38), (1, 0)):
            g.setColorAt(s, col(ICE, a))
        L.fillRect(QRectF(0, at - self.lh * 0.10, self.lw, self.lh * 0.13), g)
        L.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        L.drawTiledPixmap(QRectF(0, 0, self.lw, self.lh), self.scan, QPointF(0, (-t * 14 * z) % self.scan.height()))
        L.end()
        size = 1 + 0.30 * q + 0.012 * math.sin(t * 1.7)
        box = QRectF(x - cx * size, y - cy * size, self.lw / z * size, self.lh / z * size)
        p.setOpacity(here * shiver)
        glow = self._bloom()
        p.drawImage(box, glow, QRectF(glow.rect()))
        if abs(size - 1) < 1e-3:
            size = 1
        p.drawImage(box, self.layer, QRectF(self.layer.rect()))
        p.setOpacity(1)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def _bloom(self):
        """The soft glow around everything bright: the sheet, small and blurred."""
        small = self.layer.scaled(self.lw // 8, self.lh // 8, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        small = small.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        w, h = small.width(), small.height()
        b = small.bits()
        b.setsize(small.sizeInBytes())
        a = np.frombuffer(b, np.uint8).reshape(h, w, 4).astype(np.float32)

        def blur(a, step):
            for ax in (0, 1):
                for s in (step, step * 2):
                    pad = [(s, s) if i == ax else (0, 0) for i in range(3)]
                    c = np.pad(a, pad)
                    n = a.shape[ax]
                    cut = lambda o: c[o:o + n] if ax == 0 else c[:, o:o + n]
                    a = 0.5 * cut(s) + 0.25 * (cut(0) + cut(2 * s))
            return a
        near = blur(a, 1)
        out = np.minimum(near * 0.85 + blur(near, 3) * 0.95, 255).astype(np.uint8)
        out[..., :3] = np.minimum(out[..., :3], out[..., 3:])
        self.glow_data = out  # must live as long as the picture
        return QImage(out.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied)

    @staticmethod
    def _lens(t, cx, cy, r):
        """Points in space to points on the sheet. x right, y down, z away from the viewer; 1 is the radius of the core."""
        view = turn(x=0.30 + 0.06 * math.sin(t * 0.9), y=0.42 * math.sin(t * 0.8 - 1.5))

        def flat(P, M=None):
            P = P @ (M @ view if M is not None else view)
            k = 5.2 / (5.2 + P[:, 2])
            return cx + P[:, 0] * k * r, cy + P[:, 1] * k * r, P[:, 2]
        return flat

    def _sparks(self, t, cx, cy, r, z):
        """Hundreds of soft points of light, all at once: they swirl in from far away and become the core."""
        flat = self._lens(t, cx, cy, r)
        q = (t - 0.18 - self.late) / 1.45
        seen = np.clip(q * 5, 0, 1)

        def at(q):
            e = soft(np.clip(q, 0, 1) ** 0.72)
            far = 1 + self.far * (1 - e)
            a = self.twist * (1 - e) + t * 0.30
            c, s = np.cos(a), np.sin(a)
            X, Y, Z = self.to[:, 0] * far, self.to[:, 1] * (1 + self.far * 0.5 * (1 - e)), self.to[:, 2] * np.minimum(far, 2.4)
            return flat(np.stack([X * c + Z * s, Y, Z * c - X * s], 1)), e
        (hx, hy, hz), e = at(q)
        depth = np.clip(0.72 - 0.55 * hz, 0.30, 1.0)  # what is behind is dimmer
        xs, ys, power, wide = [hx], [hy], [seen * depth * np.array([0.85, 1.1, 1.3])[self.kind]], [np.array([0.55, 0.85, 1.35])[self.kind]]
        move = np.nonzero((q > 0) & (e < 0.995))[0]
        if len(move):  # the path of the last moments glows behind them
            steps = 9
            (bx, by, _), _ = at(q - 0.040)
            far = np.hypot(bx - hx, by - hy) + 1e-6  # short enough that the points melt into one streak
            k = np.minimum(1, steps * 1.5 / z / far)
            bx, by = hx + (bx - hx) * k, hy + (by - hy) * k
            for i in range(1, steps):
                k = i / steps
                xs.append((hx + (bx - hx) * k)[move])
                ys.append((hy + (by - hy) * k)[move])
                power.append((seen * depth * 0.85 * (1 - k))[move])
                wide.append(np.full(len(move), 0.72))
        d, o = self.dust, float(soft((t - 0.5) / 0.8))  # dust floats up through the beam
        v = (d[:, 1] + t * (0.05 + 0.07 * d[:, 2])) % 1
        xs.append(cx + (d[:, 0] * 2 - 1) * (0.28 + 1.25 * v) * r + 5 * np.sin(t * 1.3 + d[:, 3] * 9))
        ys.append(cy + r * 2.0 - v * r * 3.2)
        power.append(o * (0.18 + 0.30 * d[:, 3]) * np.minimum(1, np.minimum(v, 1 - v) * 6))
        wide.append(np.full(len(d), 0.75))
        return self._splat(*(np.concatenate(i).astype(np.float32) for i in (xs, ys, power, wide)), cx, cy, z)

    def _splat(self, X, Y, A, S, cx, cy, z):
        """Soft points of light into the mask, all at once: places, brightness 0..1, sizes. Gives the pixels it used."""
        edge = np.clip(np.minimum(1 - np.abs(X / cx - 1), np.minimum(Y, self.lh / z - Y) / cy) * 5, 0, 1)
        X, Y, A = X * z, Y * z, A * edge * 255
        keep = (A > 6) & (X > 3) & (X < self.lw - 4) & (Y > 3) & (Y < self.lh - 4)
        X, Y, A, S = X[keep], Y[keep], np.minimum(A[keep], 255), S[keep] * z
        for small in (True, False):
            k = (S < 1.2 * z) == small
            o = np.arange(-1, 3, dtype=np.int32) if small else np.arange(-2, 4, dtype=np.int32)
            x_, y_, a_, f = X[k][:, None], Y[k][:, None], A[k][:, None], -0.5 / S[k][:, None] ** 2
            ix, iy = np.floor(x_).astype(np.int32), np.floor(y_).astype(np.int32)
            gx = np.exp((ix + o - x_) ** 2 * f)
            gy = np.exp((iy + o - y_) ** 2 * f) * a_
            light = (gy[:, :, None] * gx[:, None, :]).astype(np.uint8)
            where = ((iy + o) * self.lw)[:, :, None] + (ix + o)[:, None, :]
            k = light > 5
            where = where[k].astype(np.intp)
            np.maximum.at(self.mask, where, light[k])
            yield where

    def _body(self, p, L, t, ox, oy, cx, cy, r):
        """The globe, its rings, the discs and the light in the middle."""
        flat = self._lens(t, cx, cy, r)
        glow = float(soft((t - 0.15) / 1.5))
        beat = 1 + 0.045 * math.sin(t * 5.5) * glow
        # the globe and two rings that turn around it
        g = float(soft((t - 0.75) / 1.0))
        if g > 0:
            M = turn(y=t * 0.55)
            ax, ay, az = flat(self.globe_a * (0.75 + 0.25 * g), M)
            bx, by, _ = flat(self.globe_b * (0.75 + 0.25 * g), M)
            for k, a in ((az > 0.12, 0.16), (np.abs(az) <= 0.12, 0.34), (az < -0.12, 0.55)):
                L.setPen(QPen(col(CYAN, a * g), 1.0))
                L.drawLines([QLineF(*i) for i in zip(ax[k].tolist(), ay[k].tolist(), bx[k].tolist(), by[k].tolist())])
        for start, size, tilt, speed, c in ((RINGS[1], 1.02, 1.18, 0.9, ICE), (RINGS[2], 1.10, -0.95, -0.7, CYAN)):
            g = part(t, start, 1.0)
            if g > 0:
                P = ring_points(61, 0, math.tau * g) * size * (1.25 - 0.25 * g)
                X, Y, Z = flat(P, turn(z=t * speed + (1 - g) * 2) @ turn(x=tilt) @ turn(y=t * speed * 0.8))
                for back, a, w in ((True, 0.28, 1.0), (False, 0.95, 1.9)):
                    k = (Z[:-1] > 0) == back
                    L.setPen(QPen(col(c, a * g), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    L.drawLines([QLineF(*i) for i in zip(X[:-1][k].tolist(), Y[:-1][k].tolist(), X[1:][k].tolist(), Y[1:][k].tolist())])
                L.setPen(QPen(col(WHITE, g), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                L.drawPoint(QPointF(X[-1], Y[-1]))
        # discs of light, one behind the other like sheets of glass
        for start, size, n, full, speed, a, w, deep in ((RINGS[0], 1.20, 1, 360, 12, 0.45, 1.2, 0.0), (RINGS[1], 1.28, 3, 74, -26, 0.95, 3.2, -0.22),
                                                        (RINGS[2], 1.40, 2, 118, 20, 0.55, 1.5, 0.20), (RINGS[3], 1.47, 24, 7, 14, 0.60, 4.6, 0.20),
                                                        (RINGS[4], 1.60, 4, 30, -18, 0.85, 2.0, -0.40)):
            g = part(t, start, 1.1)
            if g <= 0:
                continue
            begin = math.radians(speed * t + speed * 5 * (1 - g))
            m = max(4, int(full * g / 5))  # all pieces of one ring together
            P = ring_points(n * m)
            a_ = (begin + math.tau * np.arange(n)[:, None] / n + np.linspace(0, math.radians(full * g), m)[None]).ravel()
            P[:, 0], P[:, 1], P[:, 2] = np.sin(a_), -np.cos(a_), 0
            P *= size * (1.30 - 0.30 * g)
            P[:, 2] = deep - 0.9 * (1 - g)
            X, Y, _ = flat(P)
            points = [QPointF(i, j) for i, j in zip(X.tolist(), Y.tolist())]
            L.setPen(QPen(col(CYAN, a * g), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            for i in range(n):
                L.drawPolyline(QPolygonF(points[i * m:i * m + m]))
        g = part(t, RINGS[3], 1.1)
        if g > 0:
            m = int(100 * g)
            P = ring_points(101)[:m]
            for every, long, a in ((1, 0.030, 0.45), (10, 0.075, 1.0)):
                A, B = P[::every] * 1.33, P[::every] * (1.33 + long)
                X, Y, _ = flat(A)
                U, V, _ = flat(B)
                L.setPen(QPen(col(WHITE if every > 1 else CYAN, a * g), 1.2))
                L.drawLines([QLineF(*i) for i in zip(X.tolist(), Y.tolist(), U.tolist(), V.tolist())])
        # the light in the middle
        L.setCompositionMode(Plus)
        self.light(L, self.wide_spot, cx, cy, r * 1.25 * glow * beat, r * 1.25 * glow * beat, 0.55 * glow)
        big = r * (0.10 + 0.40 * glow) * beat
        self.light(L, self.spot, cx, cy, big, big, min(1, t * 4))
        L.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        first = min(1, t * 6) * (1 - float(soft((t - 0.25) / 0.8)))  # the first light: a streak that fades
        self.light(p, self.spot, ox + cx, oy + cy, self.width() * 0.5 * part(t, 0.0, 0.7), r * 0.07, first)
        self.light(p, self.spot, ox + cx, oy + cy, r * 2.1, r * 0.035, 0.45 * glow)

    @staticmethod
    def _letters(p, t, at, low, size, gap, wide, font):
        p.setFont(font)
        for i, (c, w) in enumerate(zip(theme.me()["dotted"], wide)):
            on = float(soft((t - LETTERS - i * EACH) / 0.55))
            if on > 0:
                off = size * 0.35 * (1 - on) + 0.8  # red and blue light meet as it sharpens
                for dx, c_, a in ((-off, "#ff5fa8", 0.34), (off, "#3f7dff", 0.45), (0, "#f2fdff", 1.0)):
                    p.setPen(col(c_, a * on))
                    p.drawText(QPointF(at + dx, low + (1 - on) * size * 0.25), c)
            at += w + gap

    def _words(self, p, t, x, y, r):
        low = y + r * 1.83
        if t > LETTERS:  # his name comes into focus, letter by letter
            size = r * 0.25
            f, m = self.font_(size, name="Bahnschrift Light")
            gap = size * 0.30
            wide = [m.horizontalAdvance(c) for c in theme.me()["dotted"]]
            at = x - (sum(wide) + gap * (len(theme.me()["dotted"]) - 1)) / 2
            done = t > LETTERS + len(theme.me()["dotted"]) * EACH + 0.55
            left = round(at - size)
            if done and self.name is None:
                self.name = QPixmap(round((2 * (x - left)) * self.fine), round(size * 2 * self.fine))
                self.name.setDevicePixelRatio(self.fine)
                self.name.fill(Qt.GlobalColor.transparent)
                n = QPainter(self.name)
                n.setRenderHints(p.renderHints())
                n.translate(-left, size * 1.5 - low)
                self._letters(n, t, at, low, size, gap, wide, f)
                n.end()
            if done:
                p.drawPixmap(QPointF(left, low - size * 1.5), self.name)
            else:
                self._letters(p, t, at, low, size, gap, wide, f)
            on = part(t, LETTERS + 0.3, 0.9)
            if on > 0:
                g = QLinearGradient(x - r * 1.5 * on, 0, x + r * 1.5 * on + 1, 0)
                for a, k in ((0, 0), (0.5, 0.9), (1, 0)):
                    g.setColorAt(a, col(CYAN, k))
                p.fillRect(QRectF(x - r * 1.5 * on, low + size * 0.36, r * 3 * on, 1.4), g)
        # what is ready, left and right of the core
        size = max(10.0, r * 0.072)
        f, m = self.font_(size, size * 0.13)
        b, bm = self.font_(size * 1.5, 0.0)
        for i, (label, value, ready) in enumerate(self.checks()):
            on = float(soft((t - CHECKS - i * NEXT) / 0.55))
            if on <= 0:
                continue
            side = -1 if i % 2 == 0 else 1
            X, Y = x + side * r * (1.98 + 0.22 * (1 - on)), y + (-0.50 if i < 2 else 0.50) * r
            c = GREEN if ready else CYAN
            p.setPen(QPen(col(TEAL, 0.8 * on), 1.1))
            p.drawLine(QPointF(x + side * r * 1.68, Y), QPointF(x + side * r * (1.68 + 0.22 * on), Y))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col(c, 0.28 * on))
            p.drawEllipse(QPointF(X, Y), size * 0.62, size * 0.62)
            p.setBrush(col(c, on))
            p.drawEllipse(QPointF(X, Y), size * 0.27, size * 0.27)
            for text, font, met, dy, colour in ((label, f, m, -size * 0.35, "#9cc6d3"), (value, b, bm, size * 1.15, WHITE)):
                p.setFont(font)
                p.setPen(col(colour, on))
                w = met.horizontalAdvance(text)
                p.drawText(QPointF(X + side * size * 1.2 - (w if side < 0 else 0), Y + dy), text)


def for_window(win, name, tools, state):
    """The animation, fitted to this version of the screen. `state`: says whether Jarvis is connected."""
    if name == "v2":
        centre, radius = (lambda: (1000 * win.k, win.cy * win.k)), (lambda: 205 * win.k)
    elif name == "v3":
        centre, radius = (lambda: ((win.mid + 700) * win.k, 381 * win.k)), (lambda: 165 * win.k)
    else:
        def centre():
            m = win.hud.mapTo(win, win.hud.rect().center())
            return m.x(), m.y()

        def radius():
            return min(win.hud.width(), win.hud.height()) * 0.22
    if name == "v3":
        from startup_v3 import CoreIntro
        return CoreIntro(win, centre, radius, tuple)
    from ui import _metrics

    def checks():
        now = _metrics.snapshot()
        linked = state()
        return (("PROCESSOR", f"{now['cpu']:.0f}%", True), ("MEMORY", f"{now['mem']:.0f}%", True),
                ("ABILITIES", f"{tools} READY", True), ("VOICE LINK", "ONLINE" if linked else "CONNECTING", linked))
    return Intro(win, centre, radius, checks)
