"""The camera window. Two views: "panels" (big, with floating panels to grab) and "mouse" (small, controls the PC)."""
import base64
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRect, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QWidget

import hand_control as hc
import panels

FONTS = Path(__file__).resolve().parent.parent / "fonts"
CYAN, ICE, TEAL, DIM, GREEN, AMBER, RED, PURPLE = ("#5ee8ff", "#dff8ff", "#35b4c8", "#8fb3bf", "#63dda9", "#ffc46b",
                                                   "#ff5d73", "#a77bf5")
EDGE = 12  # the rim of the window that resizes it


def col(c, a=1.0):
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


class Sounds:
    """The short computer sounds in hand/sounds (made by make_sounds.py). Without speakers it stays silent."""
    WAIT = {"hover": 0.11, "lock": 2.5, "zoom_in": 0.15, "zoom_out": 0.15}  # seconds before the same one again

    def __init__(self, on=True):
        self.on, self.all, self.last = on, {}, {}
        try:
            from PyQt6.QtMultimedia import QSoundEffect
            for f in (Path(__file__).resolve().parent / "sounds").glob("*.wav"):
                s = QSoundEffect()
                s.setSource(QUrl.fromLocalFile(str(f)))
                self.all[f.stem] = s
        except (ImportError, OSError) as e:
            print(f"no sounds: {e}", file=sys.stderr)

    def play(self, name):
        s, now = self.all.get(name), time.time()
        if self.on and s and now - self.last.get(name, 0) > self.WAIT.get(name, 0.04):
            self.last[name] = now
            s.play()


class Screen(QWidget):
    told = pyqtSignal(dict)

    def __init__(self, cam, done, view=None):
        super().__init__()
        self.cam, self.done = cam, done
        self.setWindowTitle("Jarvis hand control")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowDoesNotAcceptFocus)  # never takes the keyboard
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setMinimumSize(240, 160)
        for f in ("Regular", "Bold"):
            QFontDatabase.addApplicationFont(str(FONTS / f"Cousine-{f}.ttf"))
        self._fonts = {}
        self.world = panels.World(self._do)
        self.hands = panels.Hands(self.world)
        self.sounds = Sounds(bool(self.world.extra.get("sounds", True)))
        self.world.noise = self.sounds.play
        self.world.state["sounds"] = self.sounds.on
        self.born, self.was_mode, self.hands_seen, self.soft = time.time(), "NO HAND", 0, None
        for k, v in self.world.values.items():
            self._value(k, v)
        self.view = ""
        self.frame, self.frame_no, self.pic, self.pic_for = None, -1, None, None
        self.drawn, self.level, self.grip = 0.0, 0.0, None
        self.cost = 0.0  # seconds one picture takes to draw
        self.told.connect(self._hear)
        self.set_view(view or self.world.extra.get("view") or "panels")
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        threading.Thread(target=self._listen, daemon=True).start()
        QTimer.singleShot(250, lambda: self.sounds.play("on"))

    # --- Jarvis on the other end ---------------------------------------------------------------------------
    def _listen(self):
        try:
            for line in sys.stdin:
                try:
                    news = json.loads(line)
                    if news.pop("look", None):  # Jarvis was asked about something held up to the camera
                        print("PIC " + base64.b64encode(hc.snapshot(self.cam)).decode(), flush=True)
                    if news:
                        self.told.emit(news)
                except (ValueError, TypeError):
                    pass
        except (OSError, ValueError, RuntimeError):
            pass

    def _hear(self, d):
        if d.get("view") in ("panels", "mouse"):
            self.set_view(d.pop("view"))
        if "place" in d:
            self.world.send(*d.pop("place"))
        self.world.state.update(d)

    @staticmethod
    def _say(**d):
        print("CMD " + json.dumps(d), flush=True)

    def _do(self, what, *a):
        if what == "mouse":
            self.set_view("mouse")
        elif what == "close":
            self.done.set()
        elif what == "full":
            self.full()
        elif what == "sounds":
            on = not self.sounds.on
            self.sounds.on = self.world.state["sounds"] = self.world.extra["sounds"] = on
            self.sounds.play("open")
        elif what == "value":
            self._value(*a)
        elif what == "open":
            try:
                os.startfile(a[1])
                self.set_view("mouse")  # out of the way, and the hand now controls what was opened
            except OSError as e:
                self.world.state["caption"] = f"Could not open {a[0]}: {e.strerror}"
        elif what == "jarvis":
            self._say(do=a[0], value=a[1])

    @staticmethod
    def _value(key, v):
        if key == "speed":
            hc.FINE = v
        elif key == "pinch":
            hc.TOUCH, hc.APART = v, v + 0.14

    # --- window --------------------------------------------------------------------------------------------
    def set_view(self, view):
        if view == self.view:
            return
        if self.view:
            self._remember()
            self.sounds.play("open" if view == "panels" else "close")
        self.hands.clear()
        self.world.menu = None
        self.born = time.time()
        self.view = self.cam.view = self.world.extra["view"] = view
        area = QApplication.primaryScreen().availableGeometry()
        g = self.world.extra.get(view)
        box = QRect(*g) if isinstance(g, list) and len(g) == 4 else None
        if not box or not area.intersects(box) or box.width() > area.width() or box.height() > area.height():
            if view == "panels":
                w = min(round(area.width() * 0.82), round(area.height() * 0.92 * 16 / 9))
                h = round(w * 9 / 16)
                box = QRect(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2, w, h)
            else:
                box = QRect(area.right() - 418, area.bottom() - 248, 400, 230)
        self.setGeometry(box)
        self.world.save()
        self.update()

    def _remember(self):
        g = self.geometry()
        self.world.extra[self.view] = [g.x(), g.y(), g.width(), g.height()]

    def full(self):
        area = QApplication.primaryScreen().availableGeometry()
        if self.geometry() == area:
            self.world.extra.pop(self.view, None)
            view, self.view = self.view, ""
            self.set_view(view)
        else:
            self.setGeometry(area)
        self._remember()

    def resizeEvent(self, _):
        self.world.resize(self.width(), self.height())
        self.pic = None

    @property
    def k(self):
        return self.height() / 720

    def bar_buttons(self):
        """Buttons of the small view: (key, label, rect)."""
        w = self.width()
        return [("panels", "PANELS", QRectF(w - 142, 8, 92, 32)), ("close", "×", QRectF(w - 46, 8, 36, 32))]

    def _edge(self, p):
        w, h = self.width(), self.height()
        return (p.x() < EDGE, p.y() < EDGE / 2, p.x() > w - EDGE * 1.6, p.y() > h - EDGE * 1.6)

    def mousePressEvent(self, e):
        p = e.position()
        if any(self._edge(p)):
            self.grip = ("size", self._edge(p), e.globalPosition(), self.geometry())
            return
        x, y = p.x() / self.k, p.y() / self.k
        if self.view == "panels":
            if e.button() == Qt.MouseButton.RightButton:
                self.world.right("mouse", x, y)
                return
            if self.world.find(x, y)[0] != "air" or self.world.menu:
                self.world.press("mouse", x, y)
                return
        else:
            for key, _, r in self.bar_buttons():
                if r.contains(p):
                    self.set_view("panels") if key == "panels" else self.done.set()
                    return
        self.grip = ("move", None, e.globalPosition(), self.geometry())

    def mouseMoveEvent(self, e):
        p = e.position()
        if self.grip:
            what, side, start, g = self.grip
            d = (e.globalPosition() - start).toPoint()
            if what == "move":
                self.move(g.topLeft() + d)
                return
            left, top, right, low = side
            n = QRect(g)
            if right:
                n.setRight(g.right() + d.x())
            if low:
                n.setBottom(g.bottom() + d.y())
            if left:
                n.setLeft(min(g.left() + d.x(), g.right() - 240))
            if top:
                n.setTop(min(g.top() + d.y(), g.bottom() - 160))
            n.setWidth(max(n.width(), 240))
            n.setHeight(max(n.height(), 160))
            self.setGeometry(n)
            return
        left, top, right, low = self._edge(p)
        shape = (Qt.CursorShape.SizeFDiagCursor if (right and low) or (left and top)
                 else Qt.CursorShape.SizeBDiagCursor if (right and top) or (left and low)
                 else Qt.CursorShape.SizeHorCursor if left or right
                 else Qt.CursorShape.SizeVerCursor if top or low else Qt.CursorShape.ArrowCursor)
        self.setCursor(shape)
        if self.view == "panels":
            self.world.move("mouse", p.x() / self.k, p.y() / self.k)

    def mouseReleaseEvent(self, _):
        if self.grip:
            self.grip = None
            self._remember()
            self.world.save()
        else:
            self.world.release("mouse")

    def leaveEvent(self, _):
        h = self.world.hands.get("mouse")
        if h and not h["hold"]:
            self.world.hands.pop("mouse")

    # --- every 16 ms ---------------------------------------------------------------------------------------
    def tick(self):
        if self.done.is_set():
            self.timer.stop()
            self._remember()
            self.world.save()
            self.hide()
            self.sounds.play("off")  # the window is gone at once, the sound may finish
            QTimer.singleShot(900 if self.sounds.on and self.sounds.all else 0, QApplication.quit)
            return
        now, new = time.time(), self.cam.number != self.frame_no
        if new:
            self.frame_no, self.frame = self.cam.number, self.cam.frame
            self.pic = None
            if self.view == "panels":
                seen = [(self.to_view(flat), *rest) for flat, *rest in self.cam.seen]
                self.hands.see(seen, now, hc.TOUCH)
        if self.view == "panels":
            rest = not new and now - self.drawn < self.cost * 1.8  # a busy PC gets fewer pictures, not a slow hand
            self.hands.tick(now)
            if len(self.hands.slots) > self.hands_seen:
                self.sounds.play("lock")
            self.hands_seen = len(self.hands.slots)
            self.world.glide()
            goal = 1.0 if self.world.state.get("state") == "SPEAKING" else 0.4 if self.world.state.get("state") == "THINKING" else 0.08
            self.level += (goal - self.level) * 0.08
            for n, p in self.world.panels.items():
                held = any(h["hold"] and h["hold"].get("panel") is p for h in self.world.hands.values())
                over = any(h.get("over", (0, 0, 0))[1] is p for h in self.world.hands.values() if not h["hold"])
                p.show += ((1.0 if p.open else 0.0) - p.show) * 0.2
                p.glow += ((1.0 if held else 0.35 if over else 0.0) - p.glow) * 0.25
            if not rest and (new or self.world.hands or self.world.flash or self.world.going or self.world.growing or now - self.born < 1.2 \
                    or any(abs(p.show - p.open) > 0.01 for p in self.world.panels.values()) or now - self.drawn > 0.045):
                self.update()
        else:
            mode, was = self.cam.mode, self.was_mode
            if mode != was:
                name = {"CLICK": "click", "DRAG": "grab", "RIGHT CLICK": "menu", "ZOOM": "zoom_in", "ZOOM OUT": "zoom_out"}.get(mode)
                name = name or ("lock" if was == "NO HAND" else "drop" if was == "DRAG" else None)
                if name:
                    self.sounds.play(name)
                self.was_mode = mode
            if new or now - self.drawn > 0.045:
                self.update()

    def cover(self):
        """How the camera picture fills the window: (scale, left, top)."""
        h, w = self.frame.shape[:2] if self.frame is not None else (720, 1280)
        f = max(self.width() / w, self.height() / h)
        return f, (w * f - self.width()) / 2, (h * f - self.height()) / 2

    def to_view(self, flat):
        f, ox, oy = self.cover()
        h, w = self.frame.shape[:2]
        return np.stack([(flat[:, 0] * w * f - ox) / self.k, (flat[:, 1] * h * f - oy) / self.k], 1)

    # --- drawing -------------------------------------------------------------------------------------------
    def font_(self, size, bold=False, gap=0.0, big=False):
        key = (size, bold, gap, big)
        if key not in self._fonts:
            f = QFont("Bahnschrift Light" if big else "Bahnschrift SemiBold" if bold else "Bahnschrift")
            f.setPixelSize(max(1, round(size)))
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, gap)
            f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            self._fonts[key] = f
        return self._fonts[key]

    def text(self, p, x, y, s, size=13, c=ICE, align="l", bold=False, gap=0.5, big=False, width=None, a=1.0):
        f = self.font_(size, bold, gap, big)
        m = QFontMetricsF(f)
        if width and m.horizontalAdvance(s) > width:
            while s and m.horizontalAdvance(s + "…") > width:
                s = s[:-1]
            s += "…"
        w = m.horizontalAdvance(s)
        p.setFont(f)
        p.setPen(col(c, a))
        p.drawText(QPointF(x - {"l": 0, "c": (w - gap) / 2, "r": w - gap}[align], y), s)
        return w

    @staticmethod
    def cut_(x, y, w, h, c=12.0):
        """The shape of everything here: a box with the top left and bottom right corner cut off."""
        q = QPainterPath()
        q.addPolygon(QPolygonF([QPointF(x + c, y), QPointF(x + w, y), QPointF(x + w, y + h - c), QPointF(x + w - c, y + h),
                                QPointF(x, y + h), QPointF(x, y + c)]))
        q.closeSubpath()
        return q

    @staticmethod
    def arc_(p, x, y, r, start, span, c, a, wide):
        """Degrees, clockwise from the top."""
        p.setPen(QPen(col(c, a), wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), round((90 - start) % 360 * 16), round(-span * 16))

    @staticmethod
    def ticks_(p, x, y, r0, r1, n, c, a, wide=1.0, turn=0.0, some=None):
        p.setPen(QPen(col(c, a), wide))
        out = []
        for i in range(n):
            if some is None or some(i):
                q = math.tau * i / n + turn
                s, k = math.sin(q), -math.cos(q)
                out.append(QLineF(x + s * r0, y + k * r0, x + s * r1, y + k * r1))
        p.drawLines(out)

    def paintEvent(self, _):
        self.drawn = time.time()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self._camera(p)
        if self.view == "panels":
            p.save()
            p.scale(self.k, self.k)
            self._scene(p)
            for n in self.world.order:
                if self.world.panels[n].show > 0.02:
                    self._panel(p, self.world.panels[n])
            self._tabs(p)
            self._menu(p)
            self._hands(p)
            self._hint(p)
            p.restore()
        else:
            self._small(p)
        w, h = self.width(), self.height()
        p.setPen(QPen(col(CYAN, 0.30), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
        p.setPen(QPen(col(CYAN, 0.9), 1.6))
        for d in (6, 11, 16):  # the corner to pull
            p.drawLine(QPointF(w - d, h - 3), QPointF(w - 3, h - d))
        p.end()
        self.cost += 0.2 * (min(time.time() - self.drawn, 0.05) - self.cost)

    def _camera(self, p):
        if self.pic is None:
            W, H, big = self.width(), self.height(), self.view == "panels"
            dpr = self.devicePixelRatioF()
            pm = QPixmap(round(W * dpr), round(H * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor("#02080d"))
            if self.frame is not None:
                h, w = self.frame.shape[:2]
                img = QImage(self.frame.data, w, h, w * 3, QImage.Format.Format_RGB888)
                f, ox, oy = self.cover()
                q = QPainter(pm)
                q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                q.drawImage(QRectF(-ox, -oy, w * f, h * f), img)
                # Cool, calm colours, so the light of the panels stands out from the room.
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
                q.fillRect(self.rect(), QColor("#7fa3b8" if big else "#a9c4d0"))
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                q.fillRect(self.rect(), col("#03202f", 0.22 if big else 0.10))
                v = QRadialGradient(W / 2, H * 0.46, max(W, H) * 0.64)
                v.setColorAt(0.35, col("#01080e", 0))
                v.setColorAt(1, col("#01080e", 0.78 if big else 0.45))
                q.fillRect(self.rect(), v)
                q.end()
            self.pic = pm
            if big:  # the same picture out of focus, seen through the glass of the panels
                small = pm.scaled(max(8, round(W * dpr / 28)), max(8, round(H * dpr / 28)), Qt.AspectRatioMode.IgnoreAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
                small.setDevicePixelRatio(1)
                self.soft = small.scaled(small.width() * 5, small.height() * 5, Qt.AspectRatioMode.IgnoreAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
        p.drawPixmap(0, 0, self.pic)

    def _scene(self, p):
        """The thin instrument lines around the picture."""
        W, H, now = self.world.W, self.world.H, time.time()
        up = min((now - self.born) / 0.9, 1.0)
        up = 1 - (1 - up) ** 3
        L, R, T, B = 18, W - 18, panels.TOP + 18, H - 18
        p.setPen(QPen(col(CYAN, 0.65 * up), 1.6))
        d = 34 * up
        for x, y, sx, sy in ((L, T, 1, 1), (R, T, -1, 1), (L, B, 1, -1), (R, B, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + sx * d, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + sy * d))
        mid, span = (T + B) / 2, (B - T) * 0.28 * up
        for a, long, some in ((0.42, 11, range(-12, 13, 4)), (0.22, 5, [i for i in range(-12, 13) if i % 4])):
            p.setPen(QPen(col(CYAN, a), 1))
            p.drawLines([QLineF(x, mid + i * span / 12, x + s * long, mid + i * span / 12) for x, s in ((L, 1), (R, -1)) for i in some])
        if not self.hands.slots:  # looking for a hand
            x, y, pulse = W / 2, H * 0.47, 0.5 + 0.5 * math.sin(now * 2.2)
            if not any(q.open and self.world._in(x, y, self.world.rect(q), 70) for q in self.world.panels.values()):
                self.arc_(p, x, y, 70, now * 40 % 360, 70, CYAN, 0.5, 2)
                self.arc_(p, x, y, 70, now * 40 % 360 + 180, 70, CYAN, 0.5, 2)
                self.ticks_(p, x, y, 78, 84, 48, CYAN, 0.22)
                self.text(p, x, y + 4, "SHOW YOUR HAND", 11.5, ICE, "c", gap=1.4, a=0.55 + 0.4 * pulse)
        if now - self.born < 1.1:  # one line of light when the view opens
            y = T + (B - T) * min((now - self.born) / 1.0, 1)
            g = QLinearGradient(0, y - 60, 0, y)
            g.setColorAt(0, col(CYAN, 0))
            g.setColorAt(1, col(CYAN, 0.22 * (1.1 - (now - self.born))))
            p.fillRect(QRectF(0, y - 60, W + 2, 60), g)

    def _glass(self, p, path, x, y, w, h, glow=0.0, dark=0.50):
        """Frosted glass: the room behind it out of focus, a tint, a light edge."""
        g = QLinearGradient(x, y, x + w * 0.35, y + h)
        g.setColorAt(0, col("#0d4560", dark))
        g.setColorAt(0.5, col("#062233", dark + 0.10))
        g.setColorAt(1, col("#020d16", dark + 0.22))
        p.fillPath(path, g)
        shine = QLinearGradient(x, y, x, y + min(h * 0.4, 70))
        shine.setColorAt(0, col("#bff3ff", 0.13 + 0.08 * glow))
        shine.setColorAt(1, col("#bff3ff", 0))
        p.fillPath(path, shine)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for pen, a in ((12, 0.05), (7, 0.08), (3.5, 0.14)):
            p.setPen(QPen(col(CYAN, a * (0.25 + 0.9 * glow)), pen))
            p.drawPath(path)
        edge = QLinearGradient(x, y, x + w, y + h)
        for at, a in ((0, 0.95), (0.3, 0.30), (0.7, 0.24), (1, 0.85)):
            edge.setColorAt(at, col("#9df1ff", min(1, a + 0.5 * glow)))
        p.setPen(QPen(edge, 1.2))
        p.drawPath(path)

    def _button(self, p, x, y, w, h, label, lit=False, over=False, size=12.5):
        path = self.cut_(x, y, w, h, 7)
        g = QLinearGradient(x, y, x, y + h)
        hi, lo = (0.95, 0.70) if lit else (0.42, 0.20) if over else (0.15, 0.05)
        g.setColorAt(0, col("#8ff2ff" if lit else CYAN, hi))
        g.setColorAt(1, col(CYAN if lit else TEAL, lo))
        p.fillPath(path, g)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if over:
            p.setPen(QPen(col(CYAN, 0.18), 6))
            p.drawPath(path)
        p.setPen(QPen(col("#9df1ff", 1.0 if over else 0.42), 1.1))
        p.drawPath(path)
        if label == "×":
            self._cross(p, x + w / 2, y + h / 2, 5, RED if over else ICE)
            return
        self.text(p, x + w / 2, y + h / 2 + size * 0.36, label, size, "#02212c" if lit else "#ffffff" if over else ICE, "c", lit,
                  gap=0.9, width=w - 10)

    @staticmethod
    def _cross(p, x, y, d, c):
        p.setPen(QPen(QColor(c), 1.6))
        p.drawLine(QPointF(x - d, y - d), QPointF(x + d, y + d))
        p.drawLine(QPointF(x - d, y + d), QPointF(x + d, y - d))

    def _over(self, key):
        """Does a hand point at this?"""
        return any(h.get("over", (0, 0, 0))[2] == key for h in self.world.hands.values() if not h["hold"])

    def _tabs(self, p):
        g = QLinearGradient(0, 0, 0, panels.TOP + 14)
        g.setColorAt(0, col("#010a10", 0.90))
        g.setColorAt(0.7, col("#010a10", 0.45))
        g.setColorAt(1, col("#010a10", 0))
        p.fillRect(QRectF(0, 0, self.world.W + 2, panels.TOP + 14), g)
        for n, x, y, w, h in self.world.tabs():
            over = self._over(n)
            if n.startswith("win:"):
                self._button(p, x, y, w, h, {"win:mouse": "MOUSE", "win:full": "SIZE", "win:close": "×"}[n], False, over)
                continue
            q = self.world.panels[n]
            lit = q.show
            path = self.cut_(x, y, w, h, 9)
            f = QLinearGradient(x, y, x, y + h)
            f.setColorAt(0, col(CYAN, 0.04 + 0.08 * lit + 0.16 * over))
            f.setColorAt(1, col(CYAN, 0.04 + 0.24 * lit + 0.16 * over))
            p.fillPath(path, f)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col("#9df1ff", 1 if over else 0.22 + 0.5 * lit), 1.1))
            p.drawPath(path)
            if lit > 0.02:
                half = (w - 26) / 2 * lit
                for wide, a in ((6, 0.16), (2, 1)):
                    p.setPen(QPen(col(CYAN, a * lit), wide))
                    p.drawLine(QPointF(x + w / 2 - half, y + h - 3), QPointF(x + w / 2 + half, y + h - 3))
            self.text(p, x + w / 2, y + h / 2 + 4, q.title, 12.5 if w > 90 else 10, "#ffffff" if q.open or over else DIM, "c",
                      q.open, gap=1.3)

    def _panel(self, p, q):
        x, y, w, h = self.world.rect(q)
        s = 1 - (1 - min(q.show, 1.0)) ** 2
        p.save()
        if s < 0.995:  # unfolds from its middle line
            p.setOpacity(s)
            p.translate(x + w / 2, y + h / 2)
            p.scale(0.90 + 0.10 * s, 0.25 + 0.75 * s)
            p.translate(-x - w / 2, -y - h / 2)
        path = self.cut_(x, y, w, h, 16 * q.scale)
        for i, a in ((10, 0.10), (5, 0.16)):  # its shadow
            p.fillPath(path.translated(0, i * (1 + q.glow)), col("#000509", a))
        if self.soft is not None:
            p.save()
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QRectF(0, 0, self.world.W, self.world.H), self.soft, QRectF(self.soft.rect()))
            p.restore()
        p.translate(x, y)
        p.scale(q.scale, q.scale)
        self._glass(p, self.cut_(0, 0, q.w, q.h, 16), 0, 0, q.w, q.h, q.glow)
        p.fillRect(QRectF(18, 17, 3, 12), QColor(CYAN))
        self.text(p, 29, 27.5, q.title, 13.5, "#ffffff", bold=True, gap=2.4)
        line = QLinearGradient(16, 0, q.w - 16, 0)
        for at, a in ((0, 0.85), (0.35, 0.30), (1, 0.06)):
            line.setColorAt(at, col(CYAN, a))
        p.setPen(QPen(line, 1))
        p.drawLine(QPointF(16, 40), QPointF(q.w - 16, 40))
        getattr(self, "_p_" + q.name)(p, q, self.world.state)
        for key, label, bx, by, bw, bh, lit in q.buttons(self.world.state):
            if key.startswith("away:"):
                self._cross(p, bx + bw / 2 + 2, by + 19, 4.5, RED if self._over(key) else DIM)
            else:
                self._button(p, bx, by, bw, bh, label, lit, self._over(key))
        for key, label, sx, sy, sw in q.sliders():
            lo, hi = panels.LIMITS[key]
            part = (self.world.values[key] - lo) / (hi - lo)
            self.text(p, sx, sy - 15, label, 11, DIM, gap=1.2)
            self.text(p, sx + sw, sy - 15, f"{part * 100:.0f}%", 11.5, ICE, "r", gap=0.6)
            marks = [(i / 40 <= part, QLineF(sx + sw * i / 40, sy - (3 if i % 10 else 5), sx + sw * i / 40, sy + (3 if i % 10 else 5)))
                     for i in range(41)]
            for on in (True, False):
                p.setPen(QPen(col(CYAN, 0.95 if on else 0.22), 1.6))
                p.drawLines([m for o, m in marks if o == on])
            p.setPen(QPen(col(CYAN, 0.25), 7))
            p.setBrush(QColor("#eafcff"))
            p.drawEllipse(QPointF(sx + sw * part, sy), 7, 7)
        p.setPen(QPen(col(CYAN, 0.75), 1.4))
        for d in (4, 8):  # the corner that resizes it
            p.drawLine(QPointF(q.w - 14 - d, q.h - 2), QPointF(q.w - 2, q.h - 14 - d))
        if q.glow > 0.4:  # held: four corners lock on to it
            g, d = 9 - 3 * q.glow, 16
            p.setPen(QPen(col("#ffffff", (q.glow - 0.4) / 0.6), 2))
            for cx, cy, sx, sy in ((-g, -g, 1, 1), (q.w + g, -g, -1, 1), (-g, q.h + g, 1, -1), (q.w + g, q.h + g, -1, -1)):
                p.drawLine(QPointF(cx, cy), QPointF(cx + sx * d, cy))
                p.drawLine(QPointF(cx, cy), QPointF(cx, cy + sy * d))
        p.restore()

    def _p_core(self, p, q, s):
        t, e = time.time(), self.level
        c = RED if s.get("muted") else CYAN
        x, y = q.w / 2, 109
        g = QRadialGradient(x, y, 78)
        g.setColorAt(0, col(c, 0.34 + 0.2 * e))
        g.setColorAt(1, col(c, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), 78, 78)
        turn = t * 0.05 % math.tau
        self.ticks_(p, x, y, 60, 64, 72, c, 0.45, 1, turn)
        self.ticks_(p, x, y, 60, 67, 4, "#ffffff", 0.9, 1.6, turn)
        for r, n, span, speed, a, wide in ((55, 3, 84, 14, 0.75, 2.2), (48.5, 2, 130, -22, 0.40, 1.2), (42, 10, 24, 9, 0.85, 6),
                                           (34, 1, 250, 48, 0.8, 1.4)):
            for i in range(n):
                self.arc_(p, x, y, r, t * speed % 360 + i * 360 / n, span, c, a, wide)
        p.setPen(QPen(col(c, 0.85), 1.3))
        rays = []
        for i in range(44):  # his voice runs around the middle
            k = abs(math.sin(i * 1.7 + t * 9) * math.sin(i * 0.63 - t * 5.2))
            at, r1 = math.tau * i / 44, 25.5 + 6.5 * k * min(1, e * 1.2)
            rays.append(QLineF(x + math.sin(at) * 24.5, y - math.cos(at) * 24.5, x + math.sin(at) * r1, y - math.cos(at) * r1))
        p.drawLines(rays)
        r = 15 * (1 + 0.035 * math.sin(t * 2) + 0.14 * e * abs(math.sin(t * 7) * math.sin(t * 3.1)))
        g = QRadialGradient(x, y, r * 1.6)
        for at, cc, a in ((0, "#ffffff", 1), (0.42, "#e9fdff" if c == CYAN else "#ffe1e5", 1), (0.6, c, 0.75), (1, c, 0)):
            g.setColorAt(at, col(cc, a))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), r * 1.6, r * 1.6)
        word = {"LISTENING": "LISTENING", "SPEAKING": "SPEAKING", "THINKING": "WORKING", "MUTED": "MUTED"}.get(s.get("state"), "CONNECTING")
        self.text(p, x, 187, word, 11.5, ICE if c == CYAN else c, "c", gap=3)

    def _p_system(self, p, q, s):
        for i, (label, key, unit, c, bad) in enumerate((("CPU", "cpu", "%", CYAN, 90), ("MEMORY", "mem", "%", PURPLE, 92),
                                                        ("BATTERY", "battery", "%", GREEN, None), ("GRAPHICS", "temp", "°", AMBER, 92))):
            v, x, y = s.get(key), 72 + i % 2 * 126, 80 + i // 2 * 81
            part = min(max((v or 0) / 100, 0), 1)
            c = RED if bad and v is not None and v >= bad else c
            self.arc_(p, x, y, 26, -130, 260, CYAN, 0.16, 4)
            for wide, a in ((9, 0.16), (4, 1)):
                self.arc_(p, x, y, 26, -130, 260 * part, c, a, wide)
            self.ticks_(p, x, y, 32, 35, 36, c, 0.45, 1, 0, lambda i: i <= 13 or i >= 23)
            self.text(p, x, y + 5.5, "--" if v is None else f"{v:.0f}{unit}", 15.5, "#ffffff", "c", True, gap=0)
            self.text(p, x, y + 36, label, 10.5, DIM, "c", gap=1.3)

    def _p_clock(self, p, q, s):
        now = time.time()
        w = self.text(p, 20, 89, time.strftime("%H:%M"), 50, "#ffffff", big=True, gap=0)
        self.text(p, 26 + w, 89, time.strftime("%S"), 24, CYAN, big=True, gap=0)
        self.text(p, 21, 109, time.strftime("%A %d %B").upper(), 10.5, DIM, gap=1.5)
        part = (now % 60) / 60
        for on in (True, False):
            p.setPen(QPen(col(CYAN, 0.95 if on else 0.2), 1))
            p.drawLines([QLineF(21 + i * 3.2, 116, 21 + i * 3.2, 120) for i in range(61) if (i / 60 <= part) == on])

    def _sky(self, p, icon, x, y):
        """A small drawing of the weather."""
        p.setBrush(Qt.BrushStyle.NoBrush)
        if icon == "sun":
            self.ticks_(p, x, y, 15, 20, 12, AMBER, 1, 1.6, time.time() * 0.15 % math.tau)
            p.drawEllipse(QPointF(x, y), 10, 10)
            return
        p.setPen(QPen(QColor(ICE), 1.6))
        a = QPainterPath()
        if icon == "moon":
            b = QPainterPath()
            a.addEllipse(QPointF(x, y), 13, 13)
            b.addEllipse(QPointF(x + 7, y - 4), 12, 12)
            p.drawPath(a.subtracted(b))
            return
        for dx, dy, r in ((-8, 2, 7), (1, -3, 10), (10, 2, 7)):
            b = QPainterPath()
            b.addEllipse(QPointF(x + dx, y + dy), r, r)
            a = a.united(b)
        p.drawPath(a.simplified())
        if icon in ("rain", "snow"):
            p.setPen(QPen(QColor(CYAN), 1.8))
            lean, long = (2, 19) if icon == "rain" else (0, 14)
            for dx in (-7, 1, 9):
                p.drawLine(QPointF(x + dx, y + 13), QPointF(x + dx - lean, y + long))

    def _p_weather(self, p, q, s):
        w = s.get("weather")
        if not w:
            self.text(p, 18, 78, "No city yet", 19, "#ffffff", big=True)
            self.text(p, 18, 108, "Tell Jarvis:", 12.5, DIM)
            self.text(p, 18, 128, "“my weather city is ...”", 13.5, CYAN)
            return
        self._sky(p, w.get("icon", "cloud"), 212, 68)
        self.text(p, 18, 98, f"{w['now']:.0f}°", 56, "#ffffff", big=True, gap=0)
        self.text(p, 104, 79, w["sky"].capitalize(), 13.5, ICE, width=82)
        self.text(p, 104, 97, w["city"], 12, DIM, width=q.w - 122)
        p.setPen(QPen(col(CYAN, 0.18), 1))
        p.drawLine(QPointF(18, 116), QPointF(q.w - 18, 116))
        for i, (t, d) in enumerate(w["next"]):
            n = self.text(p, 18 + i * 108, 139, t, 12.5, DIM)
            self.text(p, 24 + i * 108 + n, 139, f"{d:.0f}°", 14.5, "#ffffff", bold=True)

    def _p_plan(self, p, q, s):
        rows = s.get("tasks") or []
        if not rows:
            self.text(p, 18, 74, "Nothing planned yet", 14, DIM)
        p.setPen(QPen(col(CYAN, 0.25), 1))
        if len(rows) > 1:
            p.drawLine(QPointF(23, 64), QPointF(23, 64 + (min(len(rows), 5) - 1) * 29))
        for i, (when, what, _) in enumerate(rows[:5]):
            y, c = 64 + i * 29, GREEN if i == 0 else CYAN
            p.setPen(Qt.PenStyle.NoPen)
            if i == 0:
                p.setBrush(col(c, 0.25))
                p.drawEllipse(QPointF(23, y), 7, 7)
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(23, y), 3.4, 3.4)
            self.text(p, 38, y + 4.5, when, 13, c, bold=True)
            self.text(p, 84, y + 4.5, what, 13, "#ffffff" if i == 0 else "#b4d0d9", width=q.w - 102)

    def _p_apps(self, p, q, s):
        pass

    _p_setup = _p_apps

    def _menu(self, p):
        m = self.world.menu
        if not m:
            return
        n, x0, y0 = len(m["rows"]), m["x"], m["y"] - 4
        self._glass(p, self.cut_(x0, y0, 210, n * 46 + 6, 12), x0, y0, 210, n * 46 + 6, 0.45, 0.76)
        for i, (label, key) in enumerate(m["rows"]):
            x, y, w, h = self.world.menu_row(i)
            over = self._over(key)
            if over:
                g = QLinearGradient(x, 0, x + w, 0)
                g.setColorAt(0, col(CYAN, 0.55))
                g.setColorAt(1, col(CYAN, 0.04))
                p.fillRect(QRectF(x + 5, y + 2, w - 10, h - 4), g)
                p.fillRect(QRectF(x + 5, y + 2, 3, h - 4), QColor("#ffffff"))
            elif i:
                p.setPen(QPen(col(CYAN, 0.14), 1))
                p.drawLine(QPointF(x + 16, y - 1), QPointF(x + w - 16, y - 1))
            self.text(p, x + 20, y + 27, label, 13, "#ffffff" if over else ICE, bold=over, gap=1.2)

    def _hands(self, p):
        now = time.time()
        for s in self.hands.slots.values():
            pts = s["pts"]
            left, right = s["pinch"].left, s["pinch"].right
            c = GREEN if left else AMBER if right else CYAN
            for wide, a in ((5, 0.07), (1.2, 0.42)):
                p.setPen(QPen(col(c, a), wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
                p.drawLines([QLineF(*pts[i], *pts[j]) for i, j in hc.BONES])
            for tip in (False, True):  # round dots: points drawn with a thick round pen
                p.setPen(QPen(col("#ffffff" if tip else c, 0.9 if tip else 0.55), 6.4 if tip else 4, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap))
                p.drawPoints([QPointF(*pts[i]) for i in range(21) if (i in (4, 8, 12, 16, 20)) == tip])
            x, y = s["spring"].at
            # The ring closes as the fingers come together, so it shows when a pinch is about to count.
            near = min(s["near"], s["near2"]) if not left else 0
            q = min(max((near - hc.TOUCH) / 0.7, 0), 1)
            r = 13 + 25 * q
            g = QRadialGradient(x, y, r * 1.7)
            g.setColorAt(0, col(c, 0.30 if left or right else 0.16))
            g.setColorAt(1, col(c, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(x, y), r * 1.7, r * 1.7)
            for i in range(3):
                for wide, a in ((6, 0.16), (2, 1)):
                    self.arc_(p, x, y, r, now * 60 % 360 + i * 120, 120 - 46 * q, c, a, wide)
            self.ticks_(p, x, y, r + 5, r + 9, 24, c, 0.45, 1, -(now * 0.4 % math.tau))
            self.ticks_(p, x, y, r + 5, r + 13, 4, "#ffffff", 0.9, 1.4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff"))
            dot = 4.5 if left or right else 2.6
            p.drawEllipse(QPointF(x, y), dot, dot)
        for x, y, t, kind in self.world.flash:
            q = (now - t) / 0.5
            if q < 1:
                c, out = {"right": AMBER, "zoom": CYAN}.get(kind, GREEN), 1 - (1 - q) ** 3
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(col(c, 1 - q), 3 * (1 - q) + 0.5))
                p.drawEllipse(QPointF(x, y), 12 + 48 * out, 12 + 48 * out)
                self.ticks_(p, x, y, 20 + 48 * out, 27 + 48 * out, 12, c, (1 - q) * 0.9, 1.6)
        self.world.flash = [f for f in self.world.flash if now - f[2] < 0.5]

    def _hint(self, p):
        c, caption = "#b9d7e0", self.world.state.get("caption")
        if caption and time.time() - self.world.state.get("caption_at", 0) < 5 + len(caption) * 0.06:
            say, c = caption, "#ffffff"
        elif self.cam.light < hc.DARK:
            say, c = "Too dark: turn on a light in front of you, then your hand is followed much better", AMBER
        elif not self.hands.slots:
            say = "Thumb + index finger grabs and clicks, thumb + middle finger opens a menu"
        else:
            holds = [h["hold"] for h in self.world.hands.values() if h["hold"]]
            say = ("Both hands: pull apart to make it bigger" if sum(1 for k in holds if k.get("pair")) else
                   "Let go to leave it here. Drop it on the tabs to put it away" if any(k["kind"] == "move" for k in holds) else
                   "Pinch a tab and pull it down, grab a panel to move it, spread your fingers to zoom in, pinch them all together to zoom out")
        w = min(QFontMetricsF(self.font_(13, False, 0.4)).horizontalAdvance(say) + 54, self.world.W - 100)
        x = self.world.W / 2
        path = self.cut_(x - w / 2, 674, w, 30, 10)
        p.fillPath(path, col("#010c14", 0.74))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col(c, 0.35), 1))
        p.drawPath(path)
        p.fillRect(QRectF(x - w / 2 + 14, 685, 3, 8), QColor(c))
        self.text(p, x + 5, 693.5, say, 13, c, "c", gap=0.4, width=w - 44)

    def _small(self, p):
        mode, now = self.cam.mode, time.time()
        c = hc.COLORS[mode]
        f, ox, oy = self.cover()
        h, w = self.frame.shape[:2] if self.frame is not None else (720, 1280)
        W, H = self.width(), self.height()
        l, t, r, b = hc.AREA
        l, t, r, b = l * w * f - ox, t * h * f - oy, r * w * f - ox, b * h * f - oy
        p.setPen(QPen(col(CYAN, 0.75), 1.4))
        for x, y, sx, sy in ((l, t, 1, 1), (r, t, -1, 1), (l, b, 1, -1), (r, b, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + sx * 13, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + sy * 13))
        for flat, *_ in self.cam.seen:
            pts = [QPointF(a * w * f - ox, d * h * f - oy) for a, d in flat[:, :2]]
            for wide, a in ((4, 0.12), (1.3, 0.75)):
                p.setPen(QPen(col(c, a), wide))
                for i, j in hc.BONES:
                    p.drawLine(pts[i], pts[j])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff"))
            for i in (4, 8, 12):
                p.drawEllipse(pts[i], 2.6, 2.6)
            for half in (0, 180):
                self.arc_(p, pts[8].x(), pts[8].y(), 11, now * 90 % 360 + half, 110, c, 1, 1.8)
        g = QLinearGradient(0, H - 46, 0, H)
        for at, a in ((0, 0), (0.5, 0.80), (1, 0.94)):
            g.setColorAt(at, col("#010a10", a))
        p.fillRect(QRectF(0, H - 46, W, 46), g)
        dark = self.cam.light < hc.DARK and mode in ("NO HAND", "REST")
        c = AMBER if dark else c
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col(c, 0.28))
        p.drawEllipse(QPointF(15, H - 13), 6, 6)
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(15, H - 13), 3, 3)
        self.text(p, 28, H - 8.5, ("Too dark: turn on a light" if dark else hc.HINTS[mode]).upper(), 12, c if dark else "#ffffff",
                  gap=1.2, width=W - 54)
        for key, label, q in self.bar_buttons():
            p.fillPath(self.cut_(q.x(), q.y(), q.width(), q.height(), 7), col("#010a10", 0.62))
            self._button(p, q.x(), q.y(), q.width(), q.height(), label, size=12)


def _note(kind, e, trace):
    """Without this, Qt ends the whole program at the first error while drawing."""
    import traceback
    text = "".join(traceback.format_exception(kind, e, trace))
    if text != _note.last:
        _note.last = text
        print(text, file=sys.stderr, flush=True)


_note.last = ""


def run(cam, done, view=None):
    sys.excepthook = _note
    app = QApplication.instance() or QApplication(["hand"])
    app.setQuitOnLastWindowClosed(False)
    s = Screen(cam, done, view)
    s.show()
    app.exec()
