"""The desktop orb: Jarvis as a small light in the corner. Drag it, turn the mouse wheel over it to resize it, click it
for the full screen, right-click it for the menu. It draws 8 small pictures a second at rest and none when ambient mode is off."""
import math
import random
import time

from PyQt6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QApplication, QWidget

import appstate
import theme

SMALL, BIG = 64, 260
REST, BUSY = 125, 33  # milliseconds between pictures


def col(c, a):
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


class Orb(QWidget):
    def __init__(self, owner):
        """owner: open_hud(), menu(point), live values level, user_talking, progress."""
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.setWindowTitle("J.A.R.V.I.S orb")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.owner, self.state, self.asleep = owner, "THINKING", False
        self.error_until = 0.0
        self.glow, self.key = None, None
        self.heat, self.level, self.turn, self.last = 0.0, 0.0, 0.0, time.perf_counter()
        self.wave = [0.0] * 40
        self.pressed = self.moved = None
        rng = random.Random(4)
        self.dots = [(rng.uniform(0, math.tau), rng.uniform(0.15, 0.85), rng.uniform(0.5, 1.6) * rng.choice((-1, 1)),
                      rng.uniform(0.6, 1.5)) for _ in range(26)]
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(180)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.resize_to(appstate.get("orb_size"), keep=False)
        self.put_in_place()

    # --- place and size ---------------------------------------------------------------------------------------
    def put_in_place(self):
        pos, size = appstate.get("orb_pos"), self.width()
        if isinstance(pos, list) and len(pos) == 2 and all(isinstance(v, (int, float)) for v in pos):
            here = QPoint(int(pos[0]), int(pos[1]))
            screen = QApplication.screenAt(here + QPoint(size // 2, size // 2))
            if screen:  # else: that monitor is gone
                return self.move(self._inside(here, screen))
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - size - 8, area.bottom() - size - 8)

    def _inside(self, p, screen):
        a, s = screen.availableGeometry(), self.width()
        return QPoint(min(max(p.x(), a.left()), a.right() - s), min(max(p.y(), a.top()), a.bottom() - s))

    def resize_to(self, size, keep=True):
        size = int(min(BIG, max(SMALL, float(size))))
        middle = self.geometry().center()
        self.setFixedSize(size, size)
        if keep:
            to = middle - QPoint(size // 2, size // 2)
            screen = QApplication.screenAt(middle) or QApplication.primaryScreen()
            self.move(self._inside(to, screen))
            appstate.put(orb_size=size, orb_pos=[self.x(), self.y()])
        self.update()

    # --- life -------------------------------------------------------------------------------------------------
    def appear(self, asleep=False):
        self.asleep = asleep
        self.put_in_place()
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.fade.stop()
        self.fade.setStartValue(0.0)
        self.fade.setEndValue(1.0)
        self.fade.start()
        self._pace()

    def leave(self):
        self.timer.stop()
        self.fade.stop()
        self.hide()

    def set_state(self, state):
        self.state = state
        if self.isVisible():
            self._pace()
            self.update()

    def warn(self):
        self.error_until = time.time() + 6
        if self.isVisible():
            self._pace()

    def look(self):
        """What it shows now, in one word."""
        if self.asleep:
            return "asleep"
        if time.time() < self.error_until:
            return "error"
        if self.state == "SPEAKING":
            return "speaking"
        if self.state == "MUTED" or self.owner.muted:
            return "muted"
        if self.state == "THINKING":
            return "thinking"
        if self.owner.progress() >= 0:
            return "working"
        return "listening" if self.owner.user_talking() else "idle"

    def _pace(self):
        if not self.isVisible():
            return self.timer.stop()
        rest = self.look() in ("asleep", "idle", "muted")
        want = REST if rest else BUSY
        if not appstate.get("ambient") and rest:
            self.timer.start(500)  # only looks whether something changed
        elif self.timer.interval() != want or not self.timer.isActive():
            self.timer.start(want)

    def _tick(self):
        now = time.perf_counter()
        dt, self.last = min(now - self.last, 0.3), now
        look = self.look()
        goal = dict(asleep=0.10, muted=0.12, idle=0.32, listening=0.95, thinking=0.62, speaking=0.80, working=0.60, error=0.85)[look]
        before = self.heat
        self.heat += (goal - self.heat) * min(1, dt * 6)
        loud = self.owner.level if look in ("speaking", "listening") else 0.0
        self.level += (loud - self.level) * min(1, dt * 14)
        self.turn += dt * (1.7 if look == "thinking" else 0.9 if look == "working" else 0.35)
        if look == "speaking":
            self.wave = self.wave[1:] + [self.level]
        self._pace()
        if appstate.get("ambient") or abs(self.heat - before) > 0.002 or look not in ("asleep", "idle", "muted"):
            self.update()

    # --- drawing ----------------------------------------------------------------------------------------------
    def _colours(self, look):
        me = theme.me()
        if look == "error":
            return "#ff5d4d", "#4a120c", me["warn"]
        if look == "muted":
            return "#8b93a0", "#23272e", "#5b626d"
        return me["main"], me["deep"], me["second"]

    def _ball(self, look):
        """The still part, painted once for each size and colour."""
        z, s = self.devicePixelRatioF(), self.width()
        key = (s, z, *self._colours(look))
        if key != self.key:
            main, deep, second = self._colours(look)
            pm = QPixmap(round(s * z), round(s * z))
            pm.setDevicePixelRatio(z)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            c, r = QPointF(s / 2, s / 2), s * 0.29
            g = QRadialGradient(c, s / 2)
            for at, a in ((0, 0.5), (0.58, 0.34), (0.72, 0.13), (0.88, 0.03), (1, 0)):
                g.setColorAt(at, col(main, a))
            p.setBrush(g)
            p.drawEllipse(c, s / 2, s / 2)
            g = QRadialGradient(c, r, QPointF(s * 0.44, s * 0.41))
            g.setColorAt(0, col(main, 0.62))
            g.setColorAt(0.35, col(second, 0.80))
            g.setColorAt(1, col(deep, 0.96))
            p.setBrush(g)
            p.drawEllipse(c, r, r)
            p.end()
            self.key, self.glow = key, pm
        return self.glow

    def paintEvent(self, _):
        look, t, s = self.look(), time.perf_counter(), self.width()
        main, _, second = self._colours(look)
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        breath = 0.5 + 0.5 * math.sin(t * math.tau / 5.2) if appstate.get("ambient") else 0.5
        size = 0.92 + 0.03 * breath + 0.05 * min(1, self.level * 1.4)
        p.translate(s / 2, s / 2)
        p.save()
        p.scale(size, size)
        p.setOpacity(min(1.0, 0.55 + 0.12 * breath + 0.42 * self.heat))
        p.drawPixmap(QPointF(-s / 2, -s / 2), self._ball(look))
        p.restore()
        r = s * 0.29 * size
        p.setPen(QPen(col(main, 0.35 + 0.5 * self.heat), max(1.0, s * 0.010)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(0, 0), r, r)
        if look == "thinking":
            p.setPen(Qt.PenStyle.NoPen)
            for a, far, speed, big in self.dots:
                a += self.turn * speed * 1.6
                d = r * far * (0.86 + 0.14 * math.sin(self.turn * 2 + far * 9))
                p.setBrush(col("#ffffff" if big > 1.2 else main, 0.45 + 0.45 * math.sin(a * 1.3) ** 2))
                p.drawEllipse(QPointF(d * math.cos(a), d * math.sin(a) * 0.92), big * s / 110, big * s / 110)
        elif look in ("speaking", "listening"):
            self._sound(p, look, t, r, main)
        elif look == "working":
            box = QRectF(-r * 1.17, -r * 1.17, r * 2.34, r * 2.34)
            p.setPen(QPen(col(main, 0.20), max(1.4, s * 0.018)))
            p.drawEllipse(box)
            p.setPen(QPen(col(main, 0.95), max(1.4, s * 0.018), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(box, 90 * 16, -round(max(0.02, self.owner.progress()) * 360 * 16))
            a = -self.turn * 2.4
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col("#ffffff", 0.8))
            p.drawEllipse(QPointF(r * 0.62 * math.cos(a), r * 0.62 * math.sin(a)), s * 0.014, s * 0.014)
        elif look == "error":
            on = 0.55 + 0.45 * math.sin(t * 5)
            p.setPen(QPen(col("#ffffff", on), s * 0.034, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(0, -r * 0.45), QPointF(0, r * 0.12))
            p.drawPoint(QPointF(0, r * 0.45))
        elif look == "muted":
            p.setPen(QPen(col("#ff5d73", 0.9), s * 0.020, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(-r * 0.4, -r * 0.4), QPointF(r * 0.4, r * 0.4))

    def _sound(self, p, look, t, r, main):
        if look == "listening":
            far = 1.10 + 0.22 * min(1, self.level * 1.6)
            p.setPen(QPen(col(main, 0.55), max(1.2, r * 0.05)))
            return p.drawEllipse(QPointF(0, 0), r * far, r * far)
        path, n = QPainterPath(), len(self.wave)
        for i, v in enumerate(self.wave):
            x = (i / (n - 1) - 0.5) * 2
            y = math.sin(i * 0.9 + t * 9) * v * r * 0.75 * (1 - x * x)
            q = QPointF(x * r * 0.88, y)
            path.lineTo(q) if i else path.moveTo(q)
        for wide, a in ((0.13, 0.25), (0.045, 0.95)):
            p.setPen(QPen(col("#ffffff" if a > 0.5 else main, a), r * wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)

    # --- mouse ------------------------------------------------------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.pressed, self.moved = e.globalPosition().toPoint(), False
            self.grip = self.pressed - self.pos()

    def mouseMoveEvent(self, e):
        if self.pressed is not None:
            at = e.globalPosition().toPoint()
            self.moved = self.moved or (at - self.pressed).manhattanLength() > 6
            if self.moved:
                self.move(at - self.grip)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.pressed is None:
            return
        self.pressed = None
        if self.moved:
            screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
            self.move(self._inside(self.pos(), screen))
            appstate.put(orb_pos=[self.x(), self.y()])
        else:
            self.owner.orb_clicked()

    def wheelEvent(self, e):
        self.resize_to(self.width() + (10 if e.angleDelta().y() > 0 else -10))

    def contextMenuEvent(self, e):
        self.owner.menu().popup(e.globalPos())
