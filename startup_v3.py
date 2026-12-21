"""The opening of version 3: a mind wakes up.

Signals run through a net of nerves towards the middle, the net folds into the blue ball, and the panels of the real
screen lock in around it, all on the beats of its own song (sounds/intro_v3.wav). The animation waits until the song
is really heard and then follows it. It ends as the finished screen itself, so nothing has to be faded over."""
import math
import sys
import time

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import QImage, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF, QTransform

import startup
import theme
from startup import Intro, Plus, blob, col, part, picture, soft, turn

CYAN, ICE, BLUE, PURPLE, GOLD = "#12dcf0", "#d9fbff", "#1e62c8", "#a77bf5", "#e8c23a"
BEAT = 0.4535                    # seconds between the beats of the song
BEATS = [0.24 + BEAT * i for i in range(10)]
WAVES = BEATS[:3]                # signals run inwards
IGNITE = BEATS[3]                # the ball
SEAL = BEATS[7]                  # everything is there; the song is at its fullest just before
WAIT = 0.10                      # it rests here until the song is heard
# name: beat it lands on, where it is joined to the core (x, y in the units of ui_core), its box, hinge
HALF = BEAT / 2
PIECES = {
    "diag": (BEATS[4], (379, 293), (134, 194, 245, 199), "r"),
    "threat": (BEATS[4] + HALF, (1021, 274), (1021, 190, 245, 168), "l"),
    "env": (BEATS[5], (379, 499), (134, 415, 245, 168), "r"),
    "power": (BEATS[5] + HALF, (1021, 483), (1021, 380, 245, 206), "l"),
    "cmd": (BEATS[6], (700, 688), (320, 688, 760, 134), "t"),
}
EDGES = BEATS[6] + HALF          # header and footer


def haze(colour, n=256):
    """A wide soft light in one colour, without a bright middle."""
    y, x = np.mgrid[-1:1:n * 1j, -1:1:n * 1j]
    a = np.clip(1 - x * x - y * y, 0, 1) ** 2.4
    c = col(colour)
    return QPixmap.fromImage(picture(np.array([c.redF(), c.greenF(), c.blueF()]) * a[..., None], a))


class CoreIntro(Intro):
    OPEN, OPENING = SEAL, 0.60

    def __init__(self, *a):
        super().__init__(*a)
        self.lag = None
        rng = np.random.default_rng(3)
        n = 190
        v = rng.normal(size=(n, 3))
        v /= np.linalg.norm(v, axis=1)[:, None]
        r = rng.uniform(0.55, 2.0, n) ** 1.0 * 250
        self.home = v * r[:, None] * np.array([1.35, 0.92, 0.9])       # the net, spread out
        self.ball = v * 112                                            # and folded into the ball
        d = np.linalg.norm(self.home[:, None] - self.home[None], axis=2) + np.eye(n) * 1e6
        near = np.argsort(d, 1)[:, :3]
        pairs = {tuple(sorted((i, int(j)))) for i in range(n) for j in near[i]}
        self.a, self.b = np.array(sorted(pairs)).T
        self.far = np.linalg.norm((self.home[self.a] + self.home[self.b]) / 2, axis=1)
        out = np.linalg.norm(self.home[self.a], axis=1) > np.linalg.norm(self.home[self.b], axis=1)
        self.a, self.b = np.where(out, self.a, self.b), np.where(out, self.b, self.a)  # signals run inwards
        self.hue = rng.random(len(self.a)) < 0.24                      # some nerves are purple
        self.shift, self.node = rng.random(len(self.a)), rng.choice(3, n, p=[0.70, 0.22, 0.08])
        self.late = rng.uniform(0, 1, n)
        self.stars = np.stack([rng.uniform(0, 1, 110), rng.uniform(0, 1, 110), rng.uniform(0.2, 1, 110)], 1)

    # --- its clock ------------------------------------------------------------------------------------------
    @property
    def now(self):
        if not self.began:
            return 0.0
        own = time.perf_counter() - self.began
        if self.hurried is not None:  # he speaks already: everything runs to its place quickly
            at, t = self.hurried
            return t + 4.5 * (time.perf_counter() - at)
        if self.lag is None:
            welcome = sys.modules.get("welcome")
            song = getattr(welcome, "playing", None)
            if song is not None:
                self.lag = own - (time.time() - song.heard)
            elif welcome is None or not welcome.song_on():
                self.lag = 0.0
            elif own > 2.2:  # there is no sound device, perhaps
                self.lag = own - WAIT
            else:
                return min(own, WAIT)
        return max(min(own, WAIT), own - self.lag)

    def hurry(self):
        if self.began and self.hurried is None and self.now < SEAL - 0.2:
            self.hurried = time.perf_counter(), self.now

    # --- ahead of time --------------------------------------------------------------------------------------
    def prepare(self):
        self.setGeometry(self.win.rect())
        size = (self.width(), self.height(), self.devicePixelRatioF())
        key = size, self.win._key()
        if self.back is not None and (self.said == key or self.began):
            return
        w, z = self.win, size[2]
        fresh = self.back is None or self.said[0] != size
        self.said = key
        hints = QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing

        def sheet(x, y, wide, tall, draw):
            """One part of the real screen on its own, see-through where it is empty."""
            k = w.k
            pm = QPixmap(round(wide * k * z), round(tall * k * z))
            pm.setDevicePixelRatio(z)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHints(hints)
            p.scale(k, k)
            p.translate(-x, -y)
            draw(p)
            p.end()
            return pm
        self.parts = {}
        for name, draw in (("diag", w._diag), ("env", w._env), ("threat", w._guard), ("power", w._power), ("cmd", w._command)):
            x, y, a, b = PIECES[name][2]
            self.parts[name] = sheet(x - 4, y - 4, a + 8, b + 8, draw)
        self.parts["head"] = sheet(0, 0, w.W, 120, w._header)
        self.parts["foot"] = sheet(0, w._foot() - 22, w.W, 40, w._footer)
        if not fresh:
            return
        ball, w._ball = w._ball, lambda p: None  # the dark room without the ball, then the ball alone
        try:
            self.back = QPixmap(round(size[0] * z), round(size[1] * z))
            self.back.setDevicePixelRatio(z)
            p = QPainter(self.back)
            p.setRenderHints(hints)
            p.scale(w.k, w.k)
            w._background(p)
            p.end()
        finally:
            del w._ball
        self.parts_ball = sheet(430, 111, 540, 540, w._ball)
        self.spot, self.wide_spot, self.violet = blob(256, 3.4, "#2fd4ff"), haze("#1460c8"), haze("#7a4cf0")
        z = self.fine = min(z, 1.0)
        self.lw, self.lh = round(1120 * w.k * z / 8) * 8, round(744 * w.k * z / 8) * 8
        self.layer = QImage(self.lw, self.lh, QImage.Format.Format_ARGB32_Premultiplied)
        self.mask = np.zeros(self.lw * self.lh, np.uint8)
        a = np.arange(256) / 255

        def ramp(*rgb):
            r8, g8, b8 = (np.round(np.interp(a, (0, 0.4, 0.8, 1), v) * a * 255).astype(np.uint32) for v in rgb)
            return (np.arange(256, dtype=np.uint32) << 24) | (r8 << 16) | (g8 << 8) | b8
        self.heat = ramp((0.08, 0.10, 0.70, 1), (0.42, 0.85, 0.98, 1), (1, 1, 1, 1))
        self.heat2 = ramp((0.45, 0.65, 0.88, 1), (0.25, 0.48, 0.82, 1), (0.95, 1, 1, 1))
        self.font_(40, name="Bahnschrift Light")

    # --- drawing --------------------------------------------------------------------------------------------
    def paintEvent(self, _):
        self.drawn = time.perf_counter()
        if self.back is None or self.said[0] != (self.width(), self.height(), self.devicePixelRatioF()):
            self.back = None
            self.prepare()
        if self.began == 0.0:
            self.began = time.perf_counter()
        t, own = self.now, time.perf_counter() - (self.began or time.perf_counter())
        w, k = self.win, self.win.k
        x, y = self.centre()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(0, 0, self.back)
        dark = 1 - float(soft((own + t) / 1.2))  # it starts in the dark
        if dark > 0.01:
            p.fillRect(self.rect(), col("#000006", dark))
        self._core(p, t, own, x, y, k)
        live = float(soft((t - IGNITE - 0.15) / 0.9))
        if live > 0:  # the moving parts of the real screen: its rings turn already
            p.save()
            p.scale(k, k)
            p.translate(w.mid, 0)
            p.setOpacity(live)
            self._rings(p, t)
            p.restore()
        for name in PIECES:
            self._piece(p, t, name, k)
        head = float(soft((t - EDGES + 0.22) / 0.5))
        if head > 0:
            p.setOpacity(head)
            p.drawPixmap(QPointF(0, -26 * (1 - head) * k), self.parts["head"])
            p.drawPixmap(QPointF(0, (w._foot() - 22 + 18 * (1 - head)) * k), self.parts["foot"])
        end = float(soft((t - SEAL) / 0.45))
        if end > 0:
            p.save()
            p.setOpacity(end)
            p.scale(k, k)
            w._clock(p)
            p.translate(w.mid, 0)
            w._wave(p)
            w._status(p)
            p.restore()
        p.setOpacity(1)
        self._name(p, t, x, y, k)
        self._seal(p, t, x, y, k)
        p.end()

    def _rings(self, p, t):
        """The real core, drawn by the screen itself, opening like a fan."""
        grow = float(soft((t - IGNITE - 0.15) / 1.1))
        if grow < 1:
            p.translate(700, 381)
            p.rotate(-70 * (1 - grow))
            p.scale(0.72 + 0.28 * grow, 0.72 + 0.28 * grow)
            p.translate(-700, -381)
        self.win._core(p)

    def _core(self, p, t, own, x, y, k):
        """The net, the light in the middle and the ball."""
        z = self.fine
        fold = float(soft((t - IGNITE + 0.62) / 0.66))
        gone = 1 - float(soft((t - IGNITE - 0.05) / 0.38))
        pulse = sum(math.exp(-max(t - b, 0) * 7) * (t >= b) for b in BEATS)
        p.setCompositionMode(Plus)
        # light in the room, beating with the song
        wake = float(soft((t + 0.15) / 1.5))
        breath = 0.5 + 0.5 * math.sin(own * 3)
        self.light(p, self.wide_spot, x, y, 560 * k, 400 * k, (0.16 * wake + 0.10 * pulse * wake + 0.03 * breath) * max(gone, 0.25 * (t < SEAL)))
        self.light(p, self.violet, x - 190 * k, y + 120 * k, 330 * k, 260 * k, 0.20 * wake * gone)
        if gone > 0.01:
            cx, cy = self.lw / 2 / z, y
            self.layer.setDevicePixelRatio(1)
            self.layer.fill(0)
            bits = self.layer.bits()
            bits.setsize(self.layer.sizeInBytes())
            view = turn(x=0.16 + 0.10 * math.sin(own * 0.5), y=0.55 * t - 0.5 + 2.2 * fold)
            near = 0.80 + 0.22 * float(soft(t / 1.6))  # the viewer drifts in
            e = soft(np.clip((t - IGNITE + 0.66 - self.late * 0.16) / 0.52, 0, 1))[:, None]
            P = (self.home * (1 - e) + self.ball * e) @ view * near ** (1 - fold)
            f = 900 / (900 + P[:, 2])
            X, Y, Z = cx + P[:, 0] * f * k, cy + P[:, 1] * f * k, P[:, 2]
            deep = np.clip(0.75 - Z / 620, 0.25, 1.0)
            # each beat sends signals from outside to the middle
            lit = np.zeros(len(self.a))
            for b in WAVES:
                if t > b - 0.06:
                    front = 560 - (t - b + 0.06) * 1250
                    lit += np.exp(-((self.far - front) / 75) ** 2) + 0.30 * np.exp(-np.maximum(self.far - front, 0) / 160) * (self.far > front)
            seen = np.clip((t + 0.06 - (560 - self.far) / 1250 - WAVES[0]) * 4, 0, 1)
            # it fades out towards the edge of its sheet
            rim = soft(np.minimum(1 - np.abs(X / cx - 1), np.minimum(Y, self.lh / z - Y) / cy) * 3.6)
            rim = np.minimum(rim[self.a], rim[self.b])
            glow = (np.clip(seen * 0.16 + lit, 0, 1.15) * deep[self.a] + fold * 0.55) * rim
            lit *= rim
            sheet = np.frombuffer(bits, np.uint32)
            self._signals(sheet, t, X, Y, deep, lit, seen, fold, cx, cy, z, k)
            L = QPainter(self.layer)
            L.setRenderHints(QPainter.RenderHint.Antialiasing)
            L.scale(z, z)
            xa, ya, xb, yb = X[self.a], Y[self.a], X[self.b], Y[self.b]
            for low, high, c, c2, wide in ((0.03, 0.16, "#15407e", "#3b2c78", 0.8), (0.16, 0.34, BLUE, "#5d44b8", 0.9),
                                           (0.34, 0.62, "#2a9be0", "#8a66e6", 1.1), (0.62, 9, "#8df0ff", "#cdb4ff", 1.5)):
                for hue, c_ in ((False, c), (True, c2)):
                    q = np.nonzero((glow > low) & (glow <= high) & (self.hue == hue))[0]
                    if len(q):
                        L.setPen(QPen(col(c_, 0.9), wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                        L.drawLines([QLineF(*i) for i in zip(xa[q].tolist(), ya[q].tolist(), xb[q].tolist(), yb[q].tolist())])
            L.end()
            box = QRectF(x - cx, 0, self.lw / z, self.lh / z)
            p.setOpacity(gone)
            shine = self._bloom()
            p.drawImage(box, shine, QRectF(shine.rect()))
            p.drawImage(box, self.layer, QRectF(self.layer.rect()))
            p.setOpacity(1)
        # a seed of light that grows with every beat
        seed = (0.15 + 0.85 * wake) * gone
        big = (26 + 26 * wake + 24 * pulse * wake + 60 * fold + 4 * breath) * k
        self.light(p, self.spot, x, y, big * 1.6, big * 1.6, seed)
        self.light(p, self.spot, x, y, big * 7 * wake + 1, big * 0.13, 0.55 * seed)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        # the ball
        on = float(soft((t - IGNITE + 0.10) / 0.50))
        if on > 0:
            s = (0.62 + 0.38 * part(t, IGNITE - 0.10, 0.75) + 0.035 * math.sin(math.pi * min(max((t - IGNITE) / 0.5, 0), 1)))
            half = 270 * k * s
            p.setOpacity(on)
            if t > IGNITE + 0.66:  # at rest: no need to resize it
                p.drawPixmap(QPointF(x - 270 * k, y - 270 * k), self.parts_ball)
            else:
                p.drawPixmap(QRectF(x - half, y - half, 2 * half, 2 * half), self.parts_ball, QRectF(self.parts_ball.rect()))
            p.setOpacity(1)
        p.setCompositionMode(Plus)
        p.setBrush(Qt.BrushStyle.NoBrush)
        flash = float(soft((t - IGNITE + 0.12) / 0.14)) * (1 - float(soft((t - IGNITE - 0.02) / 0.6)))
        self.light(p, self.spot, x, y, 330 * k, 330 * k, 0.95 * flash)
        self.light(p, self.spot, x, y, 820 * k, 24 * k, 0.8 * flash)
        for i, b in enumerate(BEATS[3:7]):  # every beat leaves the ball as a ring
            f = (t - b) / 0.95
            if 0 < f < 1:
                R = (113 + (330 if i == 0 else 170) * part(f, 0, 1)) * k
                a = (1 - f) ** 2 * (0.9 if i == 0 else 0.40)
                for wide, m in ((9, 0.16), (1.5, 0.9)):
                    p.setPen(QPen(col(PURPLE if i % 2 else CYAN, a * m), wide))
                    p.drawEllipse(QPointF(x, y), R, R)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def _signals(self, sheet, t, X, Y, deep, lit, seen, fold, cx, cy, z, k):
        """The nodes, the sparks that run along the nerves, and faint stars: soft points of light."""
        node = np.zeros(len(X))
        np.maximum.at(node, self.a, np.clip(lit + seen * 0.35, 0, 1))
        np.maximum.at(node, self.b, np.clip(lit + seen * 0.35, 0, 1))
        node = np.maximum(node, fold * 0.8) * deep
        run = np.nonzero(lit > 0.16)[0]
        xs, ys, ps, ws = [], [], [], []
        for i in range(5):  # each spark has a short tail
            at = (self.shift[run] + t * 2.4 - i * 0.055) % 1
            a, b = self.a[run], self.b[run]
            xs.append(X[a] + (X[b] - X[a]) * at)
            ys.append(Y[a] + (Y[b] - Y[a]) * at)
            ps.append(np.clip(lit[run] * 1.5, 0, 1) * deep[a] * (1 - i * 0.18) * np.sin(math.pi * at))
            ws.append(np.full(len(run), 1.25 - i * 0.12))
        s = self.stars
        xs.append((s[:, 0] * 1.1 - 0.05) * cx * 2 + (cx - X.mean()) * 0.02 + t * 6 * s[:, 2])
        ys.append(s[:, 1] * self.lh / z)
        ps.append(0.22 * s[:, 2] * min(1, t * 2) * (0.7 + 0.3 * np.sin(t * 3 + s[:, 0] * 30)))
        ws.append(np.full(len(s), 0.7))
        violet = self.node == 1
        for heat, args in ((self.heat2, (X[violet], Y[violet], node[violet], np.full(violet.sum(), 1.5))),
                           (self.heat, (np.concatenate([X[~violet], *xs]), np.concatenate([Y[~violet], *ys]), np.concatenate([node[~violet], *ps]),
                                        np.concatenate([np.where(self.node[~violet] == 2, 2.0, 1.15), *ws])))):
            used = list(self._splat(*(i.astype(np.float32) for i in args), cx, cy, z))
            for q in used:
                sheet[q] = heat[self.mask[q]]
            for q in used:
                self.mask[q] = 0

    def _piece(self, p, t, name, k):
        """A panel of the real screen: light runs to it, and it swings open on its beat."""
        beat, (ax, ay), (bx, by, bw, bh), hinge = PIECES[name]
        m = self.win.mid
        f = float(soft((t - beat + 0.40) / 0.40))
        gone = 1 - float(soft((t - beat - 0.05) / 0.55))
        if f > 0 and gone > 0:  # the line from the core
            side = {"r": -1, "l": 1, "t": 0}[hinge]
            if side:
                sx, off = 700 + side * 128, 22 if ay > 381 else -22
                path = [(sx, 381 + off), (sx + side * 52, 381 + off), (ax - side * 44, ay), (ax, ay)]
            else:
                path = [(700, 381 + 136), (700, 688)]
            path = np.array(path, float)
            long = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(path, axis=0).T))])

            def spot(s):
                return (np.interp(s, long, path[:, 0]) + m) * k, np.interp(s, long, path[:, 1]) * k
            head = f * long[-1]
            stops = [0.0, *[s for s in long[1:-1] if s < head], head]
            line = QPolygonF([QPointF(*spot(s)) for s in stops])
            p.setCompositionMode(Plus)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for wide, a in ((7, 0.12), (1.4, 0.85)):
                p.setPen(QPen(col(CYAN, a * gone), wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline(line)
            self.light(p, self.spot, *spot(head), 24 * k, 24 * k, gone)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        on = part(t, beat - 0.16, 0.62)
        if on <= 0:
            return
        pic = self.parts[name]
        p.save()
        left = 1 - on
        x0, y0 = (bx + m) * k, by * k
        if left > 0.002:
            px, py = {"r": (x0 + bw * k, y0 + bh * k / 2), "l": (x0, y0 + bh * k / 2), "t": (x0 + bw * k / 2, y0)}[hinge]
            swing = QTransform()
            swing.translate(px, py)
            swing.rotate(*((left * (-78 if hinge == "r" else 78), Qt.Axis.YAxis) if hinge != "t" else (left * -74, Qt.Axis.XAxis)), 1100)
            swing.translate(-px, -py)
            p.setTransform(swing, True)
        p.setOpacity(min(1, on * 1.6))
        p.drawPixmap(QPointF(x0 - 4 * k, y0 - 4 * k), pic)
        hot = float(soft((t - beat + 0.16) / 0.16)) * (1 - float(soft((t - beat) / 0.6)))
        if hot > 0.01:  # its frame flares up as it locks in
            p.setCompositionMode(Plus)
            p.setOpacity(1)
            box = QRectF(x0, y0, bw * k, bh * k)
            g = QLinearGradient(box.topLeft(), box.bottomLeft())
            g.setColorAt(0, col(CYAN, 0.16 * hot))
            g.setColorAt(1, col(BLUE, 0.04 * hot))
            p.fillRect(box, g)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for wide, a in ((9, 0.10), (4, 0.20), (1.3, 0.95)):
                p.setPen(QPen(col(ICE if wide < 2 else CYAN, a * hot), wide))
                p.drawRect(box)
        p.restore()

    def _name(self, p, t, x, y, k):
        """His name under the young ball. It opens out and melts away when the panel below arrives."""
        go = float(soft((t - BEATS[6] + 0.30) / 0.50))
        if t < IGNITE - 0.1 or go >= 1:
            return
        f, m = self.font_(38 * k, name="Bahnschrift Light")
        gap = 38 * k * (0.34 + 0.30 * go)
        name = "J.A.R.V.I.S." if theme.current() == "jarvis" else theme.me()["dotted"]
        wide = [m.horizontalAdvance(c) for c in name]
        at, half = x - (sum(wide) + gap * (len(name) - 1)) / 2, (len(name) - 1) / 2
        p.setFont(f)
        for i, (c, w) in enumerate(zip(name, wide)):
            on = float(soft((t - IGNITE + 0.1 - abs(i - half) * 0.045) / 0.5))
            if on > 0:
                slide = (i - half) * 10 * k * (on - 1)
                for dx, c_, a in ((-1.4, PURPLE, 0.40), (1.4, "#1e90ff", 0.40), (0, "#f2fbff", 1.0)):
                    p.setPen(col(c_, a * on * (1 - go)))
                    p.drawText(QPointF(at + dx + slide, y + 222 * k), c)
            at += w + gap

    def _seal(self, p, t, x, y, k):
        """The last beat: one calm ring of light leaves the core and passes over the finished screen."""
        f = (t - SEAL + 0.08) / (self.OPENING + 0.08)
        if not 0 < f < 1:
            return
        p.setCompositionMode(Plus)
        p.setBrush(Qt.BrushStyle.NoBrush)
        R = (120 + 900 * float(soft(0.25 + 0.75 * f) - soft(0.25)) / float(1 - soft(0.25))) * k
        a = (1 - f) ** 1.5
        for wide, m, c in ((34, 0.05, PURPLE), (16, 0.08, CYAN), (5, 0.18, CYAN), (1.5, 0.75, ICE)):
            p.setPen(QPen(col(c, a * m), wide))
            p.drawEllipse(QPointF(x, y), R, R)
        self.light(p, self.spot, x, y, 190 * k, 190 * k, 0.5 * a * min(1, f * 8))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
