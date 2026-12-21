"""The new Jarvis screen. Drawn on a 2000-wide sheet that is scaled to the window."""
import math
import threading
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QConicalGradient, QFont, QFontDatabase, QFontMetricsF, QKeySequence, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient, QShortcut,
)
from PyQt6.QtWidgets import QApplication, QWidget

import theme
from theme import QColor
from ui_kit import while_seen

ROOT = Path(__file__).resolve().parent
CYAN, ICE, GREEN, DIM, FAINT, WHITE = "#5ee8ff", "#b5f4ff", "#45c991", "#5d8089", "#3f626b", "#d8f3f8"
MINT, RED, AMBER, LINE = "#63dda9", "#ff5d73", "#ffc46b", "#1b3a43"


def col(c, a=1.0):
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


class _Files:
    """Answers the same question as the old screen: which file was dropped in?"""

    def __init__(self):
        self.path = None

    def current_file(self):
        return self.path


class HudWindow(QWidget):
    """Version 2. Version 3 (ui_core.py) builds on the same window."""
    TOOLS = (("files", "FILE"), ("workshop", "LAB"), ("orb_mode", "ORB"), ("graph", "MIND"), ("settings", "SET"), ("identity", "ID"))  # left of the camera button
    HOT = ("close", "v1", "v3", "camera", "files", "workshop", "orb_mode", "graph", "settings", "identity")  # lights up under the mouse
    HAND = HOT + ("orb",)
    FAMILY = "Space Mono"
    _log_sig = pyqtSignal(str)
    _state_sig = pyqtSignal(str)
    screen_wanted = pyqtSignal(str)
    camera_wanted = pyqtSignal()
    tool_wanted = pyqtSignal(str)  # orb, graph, settings, identity
    camera_on = False

    def __init__(self, feed, metrics, tools=0):
        super().__init__()
        self.setWindowTitle("J.A.R.V.I.S — MARK XXXIX")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowMinimizeButtonHint)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumSize(900, 500)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        for f in ("Regular", "Bold"):
            QFontDatabase.addApplicationFont(str(ROOT / "fonts" / f"SpaceMono-{f}.ttf"))
        self._fonts = {}
        self.on_text_command = None
        self._muted, self._ready, self._overlay = False, True, None
        self._drop_zone = _Files()
        self.tools = tools
        self.metrics = metrics
        self.feed = feed
        self.state, self.linked, self.mic_silent = "OFFLINE", False, False
        self.caption, self.caption_at, self.caption_who = "", 0.0, ""
        self.typed = None
        self._hot, self._size = "", None
        self._time = self._time_pic = None
        self._sheet = self._sweep = self._back = self._seen = None
        self.spin, self.energy = 0.0, 0.0
        rng = np.random.default_rng(7)
        n = 820
        u, a = rng.uniform(-1, 1, n), rng.uniform(0, 2 * np.pi, n)
        r = 205 * rng.uniform(0.35, 1, n) ** 0.45
        ring = np.sqrt(1 - u * u)
        self.dots = np.stack([r * ring * np.cos(a), r * u * 0.92, r * ring * np.sin(a)])
        self.kind = rng.choice(3, n, p=[0.55, 0.34, 0.11])
        self._last = time.time()
        self._log_sig.connect(self._on_log)
        self._state_sig.connect(self._apply_state)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        while_seen(self, self._timer, 40)
        QShortcut(QKeySequence("F4"), self).activated.connect(self._toggle_mute)
        QShortcut(QKeySequence("F11"), self).activated.connect(self._toggle_size)
        self.setGeometry(QApplication.primaryScreen().availableGeometry())

    def closeEvent(self, e):
        QApplication.quit()

    # --- window -------------------------------------------------------------------------------------
    @property
    def k(self):
        return self.width() / 2000

    @property
    def H(self):
        return self.height() / self.k

    @property
    def cy(self):
        return self.H * 0.5086

    def _toggle_size(self):
        area = QApplication.primaryScreen().availableGeometry()
        if self.geometry() == area:
            w, h = int(area.width() * 0.72), int(area.height() * 0.72)
            self.setGeometry(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2, w, h)
        else:
            self.setGeometry(area)

    def prepare(self):
        """Draw the still parts ahead of time, while the window is hidden."""
        if self._sheet is None:
            self.build()

    def resizeEvent(self, _):
        if self._size == (self.width(), self.height(), self.devicePixelRatioF()):
            return  # drawn ahead for exactly this size
        self._sheet = self._sweep = self._back = None

    def _key(self):
        return theme.current(), self.feed.version, self.linked, self._muted, self.mic_silent, self._hot, self.camera_on

    def _px(self, x, y, w, h):
        k = self.k
        return QRect(int(x * k) - 1, int(y * k) - 1, int(w * k) + 3, int(h * k) + 3)

    def _tick(self):
        if not self.isVisible() or self.isMinimized():
            return
        now = time.time()
        calm = self.state not in ("SPEAKING", "THINKING") and self.energy < 0.2 and self.typed is None
        if calm and now - self._last < 0.075:  # half the pictures while nothing much happens
            return
        dt, self._last = min(now - self._last, 0.2), now
        goal = {"SPEAKING": 1.0, "THINKING": 0.45, "LISTENING": 0.12}.get(self.state, 0.0)
        self.energy += (goal - self.energy) * min(1, dt * 5)
        self.spin += dt * (0.25 + 0.9 * self.energy)
        if self._seen != self._key():
            self._sheet = None
            self.update()
            return
        for area in self._moving():
            self.update(self._px(*area))

    def _moving(self):
        return (630, self.cy - 365, 740, 730), (820, 20, 360, 70), (480, self.H - 190, 1040, 170)

    # --- messages from Jarvis -----------------------------------------------------------------------
    def _apply_state(self, state):
        if state == "LISTENING":
            self.linked = True
        self.state = "MUTED" if self._muted and state == "LISTENING" else state

    def _on_log(self, text):
        low = text.lower()
        if "your microphone is muted" in low:
            self.mic_silent = True
        elif "microphone is working" in low:
            self.mic_silent = False
        elif "jarvis online" in low:
            self.linked = True
            return
        who, _, rest = text.partition(":")
        if who.strip().lower() in ("you", "jarvis", "sys", "err", "file", "claude") and rest.strip():
            self.caption_who, self.caption = who.strip().upper(), rest.strip()
        else:
            self.caption_who, self.caption = "", text.strip()
        self.caption_at = time.time()

    def _toggle_mute(self):
        self._muted = not self._muted
        self._apply_state("MUTED" if self._muted else "LISTENING")
        self._on_log("SYS: Microphone off." if self._muted else "SYS: Microphone on.")

    # --- mouse, keys, files -------------------------------------------------------------------------
    def _where(self, e):
        x, y = e.position().x() / self.k, e.position().y() / self.k
        if 1715 <= x <= 1849 and 29 <= y <= 77:
            return "v1" if x < 1763 else "v2" if x < 1800 else "v3"
        if 1601 <= x <= 1701 and 29 <= y <= 77:
            return "camera"
        if 1217 <= x <= 1589 and 29 <= y <= 77:
            return self.TOOLS[min(5, int((x - 1217) // 62))][0]
        if 1864 <= x <= 1961 and 30 <= y <= 76:
            return "close"
        if math.hypot(x - 1000, y - self.cy) < 250 or (800 < x < 1200 and y > self.H - 125):
            return "orb"
        return "bar" if y < 107 else ""

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        at = self._where(e)
        if at == "close":
            self.close()
            QApplication.quit()
        elif at in ("v1", "v2", "v3"):
            self.screen_wanted.emit(at)
        elif at == "camera":
            self.camera_wanted.emit()
        elif at in dict(self.TOOLS):
            self.tool_wanted.emit(at)
        elif at in ("orb", "voice"):
            if self.linked:
                self._toggle_mute()
        elif at == "bar" and self.windowHandle():
            self.windowHandle().startSystemMove()
        else:
            self._press(at)

    def _press(self, at):
        pass

    def mouseDoubleClickEvent(self, e):
        if self._where(e) == "bar":
            self._toggle_size()

    def mouseMoveEvent(self, e):
        at = self._where(e)
        self._hot = at if at in self.HOT else ""
        hand = at in self.HAND
        self.setCursor(Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor)

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.StandardKey.Paste):
            self.typed = (self.typed or "") + QApplication.clipboard().text().replace("\n", " ")[:500]
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._enter()
        elif e.key() == Qt.Key.Key_Escape:
            if self.typed is not None:
                self.typed = None
            else:
                self.showMinimized()
        elif e.key() == Qt.Key.Key_Backspace and self.typed is not None:
            self.typed = self.typed[:-1] or None
        elif e.text() and e.text().isprintable() and (self.typed or e.text() != " "):
            self.typed = (self.typed or "") + e.text()

    def _enter(self):
        text, self.typed = (self.typed or "").strip(), None
        if text:
            self._on_log(f"You: {text}")
            self._send(text)

    def _send(self, text):
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(text,), daemon=True).start()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        from ui import _fmt_size
        path = Path(e.mimeData().urls()[0].toLocalFile())
        if not path.is_file():
            return
        self._drop_zone.path = str(path)
        size = _fmt_size(path.stat().st_size)
        self._on_log(f"FILE: {path.name} ({size}) loaded")
        self._send(f"[FILE_UPLOADED] path={path} | name={path.name} | type={path.suffix.lstrip('.')} | size={size} | "
                   f"Briefly tell the user you can see the file '{path.name}' ({size}) has been uploaded and ask "
                   f"what they'd like to do with it.")

    # --- drawing tools ------------------------------------------------------------------------------
    def font_(self, size, bold=False, gap=0.0):
        key = (size, bold, gap)
        if key not in self._fonts:
            f = QFont(self.FAMILY)
            f.setPointSizeF(size * 72 / self.logicalDpiY())
            f.setBold(bold)
            f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, gap)
            self._fonts[key] = f
        return self._fonts[key]

    def text(self, p, x, base, s, size, color, bold=False, gap=0.0, align="l", glow=0.0, width=None):
        """Draw text with its baseline at `base`; returns its width."""
        f = self.font_(size, bold, gap)
        fm = QFontMetricsF(f)
        if width and fm.horizontalAdvance(s) > width:
            while s and fm.horizontalAdvance(s + "…") > width:
                s = s[:-1]
            s = s.rstrip() + "…"
        w = fm.horizontalAdvance(s) - gap
        x -= {"l": 0, "r": w, "c": w / 2}[align]
        p.setFont(f)
        if glow:
            path = QPainterPath()
            path.addText(QPointF(x, base), f, s)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for pen, a in ((34, 0.012), (27, 0.014), (20, 0.018), (14, 0.022), (9, 0.028), (5, 0.035)):
                p.setPen(QPen(col(color, a * glow), pen, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                              Qt.PenJoinStyle.RoundJoin))
                p.drawPath(path)
        p.setPen(QColor(color))
        p.drawText(QPointF(x, base), s)
        return w

    @staticmethod
    def line(p, x1, y1, x2, y2, c=LINE, a=1.0, w=1.3):
        p.setPen(QPen(col(c, a), w))
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    @staticmethod
    def frame(p, x, y, w, h, cut=13, fill=True, c="#235058"):
        corners = [QPointF(x + cut, y), QPointF(x + w, y), QPointF(x + w, y + h - cut),
                   QPointF(x + w - cut, y + h), QPointF(x, y + h), QPointF(x, y + cut)]
        if fill:
            g = QLinearGradient(x, y, x + w * 0.7, y + min(h, 500))
            g.setColorAt(0, col("#06202a", 0.85))
            g.setColorAt(1, col("#020d14", 0.80))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawPolygon(QPolygonF(corners))
        p.setPen(QPen(QColor(c), 1.6))
        for a, b in ((0, 1), (1, 2), (3, 4), (4, 5)):  # the two cut corners stay open
            p.drawLine(corners[a], corners[b])

    @staticmethod
    def graph(p, x, y, w, h, values, color, lo=None, hi=None):
        v = np.array(values if len(values) > 1 else [0, 0], float)
        lo, hi = (v.min() if lo is None else lo), (v.max() if hi is None else hi)
        t = (v - lo) / (hi - lo) if hi > lo else v * 0
        pts = [QPointF(x + w * i / (len(v) - 1), y + h * (1 - q)) for i, q in enumerate(t.tolist())]
        g = QLinearGradient(0, y, 0, y + h + 4)
        g.setColorAt(0, col(CYAN, 0.38))
        g.setColorAt(1, col(CYAN, 0.02))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawPolygon(QPolygonF(pts + [QPointF(x + w, y + h + 4), QPointF(x, y + h + 4)]))
        p.setPen(QPen(QColor(color), 1.7))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF(pts))

    @staticmethod
    def pill(p, x, y, c):
        p.setPen(Qt.PenStyle.NoPen)
        for grow, a in ((10, 0.03), (8, 0.04), (6, 0.05), (4, 0.07), (2, 0.10)):
            p.setBrush(col(c, a))
            p.drawRoundedRect(QRectF(x - grow, y - grow, 39 + 2 * grow, 4 + 2 * grow), grow, grow)
        p.fillRect(QRectF(x, y, 39, 4), QColor(c))

    # --- the still parts: redrawn only when a number changes ----------------------------------------
    def build(self):
        dpr = self.devicePixelRatioF()
        self._size = self.width(), self.height(), dpr
        hints = QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
        if self._back is None:
            self._back = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
            self._back.setDevicePixelRatio(dpr)
            p = QPainter(self._back)
            p.setRenderHints(hints)
            p.scale(self.k, self.k)
            self._background(p)
            p.end()
        pm = QPixmap(self._back)
        self._seen = self._key()
        p = QPainter(pm)
        p.setRenderHints(hints)
        p.scale(self.k, self.k)
        self._still(p)
        p.end()
        self._sheet = pm
        if self._sweep is None:
            self._make_sweep(dpr)

    def _still(self, p):
        self._header(p)
        self._left(p)
        self._right(p)

    def _background(self, p):
        H, cy = self.H, self.cy
        p.fillRect(QRectF(0, 0, 2000, H + 2), QColor("#010911"))
        for x, y, r, c, a in ((1000, cy, 560, "#07425a", 0.80), (1500, 200, 700, "#06293a", 0.72),
                              (300, H, 1000, "#051d2a", 0.70), (1700, H, 800, "#04141e", 0.60)):
            g = QRadialGradient(x, y, r)
            for at, part in ((0, 1.0), (0.3, 0.62), (0.6, 0.26), (1, 0)):
                g.setColorAt(at, col(c, a * part))
            p.fillRect(QRectF(0, 0, 2000, H + 2), g)
        for i in range(1, 28):
            self.line(p, i * 72, 108, i * 72, H, CYAN, 0.022, 1)
        for i in range(int(H / 72) + 1):
            self.line(p, 0, 145 + i * 72, 2000, 145 + i * 72, CYAN, 0.022, 1)
        p.fillRect(QRectF(0, 0, 2000, 107), col("#00080d", 0.72))
        self.line(p, 0, 107.5, 2000, 107.5, "#24434c", 1, 1.5)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for r, a, style in ((327, 0.24, Qt.PenStyle.SolidLine), (202, 0.15, Qt.PenStyle.SolidLine),
                            (142, 0.17, Qt.PenStyle.DotLine)):
            p.setPen(QPen(col("#4aa3a8", a), 1.5, style))
            p.drawEllipse(QPointF(1000, cy), r, r)

    def _header(self, p):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(CYAN))
        p.drawPolygon(QPolygonF([QPointF(65 + 26 * math.sin(a), 56 - 26 * math.cos(a))
                                 for a in (i * math.pi / 3 for i in range(6))]))
        self.text(p, 65, 60, theme.me()["name"][0], 11, "#a9f4ff", align="c")
        self.text(p, 108, 52, theme.me()["name"], 24, "#dcfbff", True, 5.2)
        self.text(p, 108, 72, "MARK XXXIX · LIVE OPERATIONS", 11, DIM, gap=1.65)
        self.frame(p, 1217, 29, 372, 48, 12, False)
        for i, (name, word) in enumerate(self.TOOLS):
            self.text(p, 1248 + i * 62, 59, word, 14, ICE if self._hot == name else "#4a6a73", gap=1.5, align="c")
        self.frame(p, 1601, 29, 100, 48, 12, False)
        if self.camera_on:
            p.fillRect(QRectF(1610, 40, 82, 27), QColor(CYAN))
        self.text(p, 1652, 59, "CAMERA", 14, "#04222b" if self.camera_on else ICE if self._hot == "camera"
                  else "#4a6a73", gap=1.5, align="c")
        self.frame(p, 1715, 29, 134, 48, 12, False)
        g = QRadialGradient(1782, 53, 42)
        g.setColorAt(0, col(CYAN, 0.25))
        g.setColorAt(1, col(CYAN, 0))
        p.fillRect(QRectF(1727, 12, 110, 84), g)
        p.fillRect(QRectF(1764, 40, 35, 27), QColor(CYAN))
        self.text(p, 1745, 59, "V1", 14, ICE if self._hot == "v1" else "#4a6a73", gap=1.5, align="c")
        self.text(p, 1782, 59, "V2", 14, "#04222b", gap=1.5, align="c")
        self.text(p, 1819, 59, "V3", 14, ICE if self._hot == "v3" else "#4a6a73", gap=1.5, align="c")
        self.frame(p, 1864, 30, 97, 46, 12, False)
        c = RED if self._hot == "close" else "#8fbcc6"
        self.text(p, 1882, 59, "ESC", 14, c, gap=1.5)
        self.text(p, 1937, 58, "×", 13, c, align="c")

    def _title(self, p, x, y, s):
        self.text(p, x + 20, y + 30, s, 14, "#bfeef8", gap=2.3)
        self.line(p, x + 20, y + 47, x + 409, y + 47)

    def _left(self, p):
        x, y = 34, 134
        self.frame(p, x, y, 429, 326)
        self._title(p, x, y, "SYSTEM VITALS")
        rows = self.feed.checks(self.linked, self._muted, self.mic_silent)
        good = sum(ok for *_, ok in rows)
        c = GREEN if good == len(rows) else AMBER
        self.text(p, 54, 224, "GATEWAY", 12.5, DIM, gap=1.3)
        self.text(p, 392, 226, f"{good}/{len(rows)}", 21.5, c, True, align="r")
        self.pill(p, 404, 217, c)
        self.line(p, 54, 240.5, 443, 240.5, LINE, 0.8)
        self.text(p, 54, 267, "TOOLS", 12.5, DIM, gap=1.3)
        self.text(p, 392, 269, str(self.tools), 21.5, CYAN, True, align="r")
        self.pill(p, 404, 260, CYAN)
        self.line(p, 54, 283.5, 443, 283.5, LINE, 0.8)
        for i, (name, status, ok) in enumerate(rows):
            b = 311 + i * 25
            dot = GREEN if ok else AMBER if status in ("MUTED", "SILENT", "OFF") else RED
            p.setPen(Qt.PenStyle.NoPen)
            for r, a in ((8, 0.08), (5.5, 0.16), (3.6, 1)):
                p.setBrush(col(dot, a))
                p.drawEllipse(QPointF(57.5, b - 4.5), r, r)
            self.text(p, 73, b, name, 12, WHITE)
            self.text(p, 442, b - 3, status, 10, "#4c6a73" if ok else dot, gap=0.2, align="r")

        y = 481
        self.frame(p, x, y, 429, self.H - 25 - y)
        self._title(p, x, y, "AUTOMATION SCHEDULE")
        room = int((self.H - 60 - 558) / 30) + 1
        for i, (when, what, who) in enumerate(self.feed.tasks[:max(1, min(room, 16))]):
            b, first = 558.5 + i * 30.1, i == 0
            self.text(p, 54, b, when.strftime("%H:%M"), 12, GREEN if first else DIM, glow=0.8 if first else 0)
            self.text(p, 118, b, what, 12, "#e6f8fb" if first else "#93b4bc", width=245)
            self.text(p, 442, b, who, 11, GREEN if first else "#3f8794", align="r")
        if not self.feed.tasks:
            self.text(p, 54, 558.5, "Nothing planned yet.", 12, DIM)

    def _right(self, p):
        x, y = 1537, 134
        L, R, m = 1557, 1946, self.metrics.snapshot()
        self.frame(p, x, y, 429, 390)
        self._title(p, x, y, "PC PERFORMANCE")
        cpu = self.feed.cpu[-1]
        self.text(p, L, 208, "PROCESSOR LOAD · LIVE", 10, FAINT, gap=1.8)
        self.text(p, L, 249, f"{cpu:.0f}%", 38, ICE, True)
        word, c = ("SMOOTH", MINT) if cpu < 60 else ("BUSY", AMBER) if cpu < 88 else ("OVERLOADED", RED)
        self.text(p, L, 272, f"▲ RUNNING · {word}", 12.5, c, gap=0.95)
        self.graph(p, L, 290, 389, 40, list(self.feed.cpu), CYAN, 0, max(25, max(self.feed.cpu)))
        self.text(p, L, 359.5, "MEMORY IN USE", 10, FAINT, gap=1.8)
        self.text(p, 1756, 359.5, "NETWORK", 10, FAINT, gap=1.8)
        self.text(p, L, 390, f"{m['mem']:.0f}%", 20, WHITE, True)
        net = m["net"]
        self.text(p, 1756, 390, f"{net:.1f} MB/s" if net >= 1 else f"{net * 1024:.0f} KB/s", 20, WHITE, True)
        self.line(p, L, 411.5, R, 411.5)
        self.text(p, L, 432, "TOP PROGRAMS · MEMORY", 10, FAINT, gap=1.8)
        for i, (name, mb) in enumerate(self.feed.programs):
            b = 456 + i * 22
            self.text(p, L, b, name, 11, "#7fa0a8", width=290)
            self.text(p, R, b, f"{mb:,.0f} MB", 11.5, WHITE, True, align="r")

        y = 545
        self.frame(p, x, y, 429, self.H - 25 - y)
        self._title(p, x, y, "OUTBOUND CAMPAIGN")
        self.line(p, 1761.5, 608, 1761.5, 778, LINE, 0.9)
        self.text(p, L, 618, "PEOPLE EMAILED", 10, FAINT, gap=1.5)
        self.text(p, 1782, 618, "REPLY RATE", 10, FAINT, gap=1.5)
        o = self.feed.mail
        if not o:
            self.text(p, L, 660, "--", 38, ICE, True)
            self.text(p, 1782, 660, "--", 38, ICE, True)
            return
        n = o["sent"]
        w = self.text(p, L, 660, f"{n / 1000:.1f}K" if n >= 1000 else str(n), 38, ICE, True)
        self.text(p, L + w + 13, 660, f"▲ +{o['week']}", 12.5, MINT)
        self.text(p, L + w + 13, 677, "THIS WEEK", 9, FAINT, gap=0.8)
        self.text(p, L, 696, f"▲ {n:,} IN TOTAL", 11, MINT, gap=0.8)
        self.graph(p, L, 713, 185, 51, o["per_day"], WHITE, 0)
        self.text(p, L, 783, f"PEAK {o['peak']} · ONE DAY", 10, FAINT, gap=1.4)
        w = self.text(p, 1782, 660, f"{o['rate']:.1f}%", 34, ICE, True)
        self.text(p, 1782 + w + 10, 660, f"▲ +{o['week_replies']}" if o["week_replies"] else "NONE", 12.5,
                  MINT if o["week_replies"] else DIM)
        self.text(p, 1782 + w + 10, 677, "THIS WEEK", 9, FAINT, gap=0.5)
        self.text(p, 1782, 696, f"▲ {o['replies']} REPLIED", 11, MINT, gap=0.8)
        self.graph(p, 1782, 713, 164, 51, o["rates"], WHITE, 0)

    def _make_sweep(self, dpr):
        size = round(720 * self.k * dpr)
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 720, size / 720)
        p.translate(360, 360)
        p.setPen(Qt.PenStyle.NoPen)
        g = QConicalGradient(0, 0, -36)
        for at, a in ((0, 0.20), (0.05, 0.11), (0.14, 0.035), (0.2, 0), (1, 0)):
            g.setColorAt(at, col("#6fd9d0", a))
        p.setBrush(g)
        p.drawEllipse(QPointF(0, 0), 353, 353)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        g = QRadialGradient(0, 0, 353)
        for at, a in ((0, 0), (0.70, 0), (0.90, 0.55), (1, 1)):
            g.setColorAt(at, col("#ffffff", a))
        p.setBrush(g)
        p.drawRect(QRectF(-360, -360, 720, 720))
        p.end()
        self._sweep = pm

    # --- the moving parts ---------------------------------------------------------------------------
    def paintEvent(self, e):
        if self._sheet is None:
            self.build()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        p.setClipRegion(e.region())
        p.drawPixmap(0, 0, self._sheet)
        p.scale(self.k, self.k)
        self._live(p)

    def _live(self, p):
        self._clock(p)
        self._orb(p)
        self._status(p)

    def _clock(self, p):
        t = time.time()
        now = time.strftime("%H:%M:%S", time.localtime(t))
        if self._time != (now, self.k):  # the glow is costly, so it is drawn once a second
            self._time = now, self.k
            z = self.k * self.devicePixelRatioF()
            self._time_pic = QPixmap(round(300 * z), round(100 * z))
            self._time_pic.fill(Qt.GlobalColor.transparent)
            q = QPainter(self._time_pic)
            q.setRenderHints(p.renderHints())
            q.scale(z, z)
            self.text(q, 38, 69, now, 40, "#a6f1ff", gap=4.4, glow=1.0)
            q.end()
        p.drawPixmap(QRectF(820, 0, 300, 100), self._time_pic, QRectF(self._time_pic.rect()))
        self.text(p, 1091, 69, f".{int(t * 100) % 100:02d}", 22, "#58cfe4", gap=2.4)

    def _orb(self, p):
        s, e, t, muted = self.spin, self.energy, time.time(), self._muted
        p.save()
        p.translate(1000, self.cy)
        p.save()
        p.rotate(s * 22)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)  # it is only a soft glow
        p.drawPixmap(QRectF(-360, -360, 720, 720), self._sweep, QRectF(self._sweep.rect()))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#00060a"), 2.2))
        for r, start, speed in ((245, -28, 4), (212, -5, -6), (178, 36, 8)):
            for q in range(4):
                p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), int((start + q * 90 + s * speed) * 16), 68 * 16)
        p.setPen(QPen(QColor("#ff8a98" if muted else "#4aa9bd"), 2.3))
        for i in range(72):
            a = math.radians(i * 5 + s * 3)
            far = 233 + 6 * e * (0.5 + 0.5 * math.sin(i * 0.9 + s * 14))
            c, d = math.cos(a), math.sin(a)
            p.drawLine(QPointF(227 * c, 226 * d), QPointF(far * c, far * d))
        # the cloud of dots: a slowly turning ball
        a, tilt = s * 0.35, 0.35
        x, y, z = self.dots
        X, Z = x * math.cos(a) + z * math.sin(a), z * math.cos(a) - x * math.sin(a)
        Y = y * math.cos(tilt) - Z * math.sin(tilt)
        breathe = 1 + e * 0.06 * math.sin(s * 9)
        X, Y = X * breathe, Y * breathe
        clear = X * X + Y * Y > 46 ** 2
        for kind, size, alpha in ((0, 2.0, 0.42), (1, 3.3, 0.60), (2, 4.8, 0.72)):
            pick = clear & (self.kind == kind)
            p.setPen(QPen(col("#ff8a98" if muted else "#7fdcec", alpha + 0.15 * e), size,
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPoints(QPolygonF([QPointF(i, j) for i, j in zip(X[pick].tolist(), Y[pick].tolist())]))
        # the light in the middle
        beat = 1 + 0.03 * math.sin(t * 2) + e * 0.16 * abs(math.sin(t * 7) * math.sin(t * 3.1))
        hot, near, mid, edge = (("#fff0f2", "#ffd5da", "#ffb3bd", RED) if muted
                                else ("#ffffff", "#e2fbff", "#b9f3ff", "#55d9f0"))
        p.setPen(Qt.PenStyle.NoPen)
        for r, stops in ((95 * beat, ((0, mid, 0.34), (0.45, edge, 0.20), (0.7, edge, 0.06), (1, edge, 0))),
                         (47 * beat, ((0, hot, 1), (0.22, near, 1), (0.50, mid, 1), (0.74, edge, 0.95),
                                      (0.90, edge, 0.55), (1, edge, 0)))):
            g = QRadialGradient(0, 0, r)
            for at, c, al in stops:
                g.setColorAt(at, col(c, al))
            p.setBrush(g)
            p.drawEllipse(QPointF(0, 0), r, r)
        p.restore()

    STATES = {"LISTENING": ("VOICE LINK ACTIVE", GREEN, "TAP JARVIS TO MUTE"),
              "SPEAKING": ("JARVIS SPEAKING", CYAN, "TAP JARVIS TO MUTE"),
              "THINKING": ("WORKING ON IT", AMBER, "ONE MOMENT"),
              "MUTED": ("MICROPHONE MUTED", RED, "TAP JARVIS TO TALK")}

    def _status(self, p):
        H = self.H
        label, dot, hint = self.STATES.get(self.state, ("VOICE LINK OFFLINE", "#a9a9c9", "CONNECTING TO JARVIS"))
        label, hint = (s.replace("JARVIS", theme.me()["name"]) for s in (label, hint))
        if self.state == "THINKING" and not self.linked:
            label = "CONNECTING"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(dot))
        p.drawEllipse(QPointF(1000, H - 113), 4.2, 4.2)
        self.text(p, 1000, H - 85, label, 14, ICE, True, 2.7, "c")
        self.text(p, 1000, H - 49, hint, 12, FAINT, gap=2.9, align="c")
        if self.typed is not None:
            mark = "_" if time.time() % 1 < 0.6 else " "
            self.text(p, 1000, H - 144, f"> {self.typed[-95:]}{mark}", 14, "#e6f8fb", align="c")
            return
        age, stay = time.time() - self.caption_at, 5 + len(self.caption) * 0.06
        if not self.caption or age >= stay:
            return
        who = f"{theme.me()['name'] if self.caption_who == 'JARVIS' else self.caption_who}: " if self.caption_who in ("YOU", "JARVIS", "CLAUDE", "FILE") else ""
        rows = [""]
        for word in (who + self.caption).split():
            if len(rows[-1]) + len(word) > 92:
                rows.append("")
            rows[-1] = (rows[-1] + " " + word).strip()
        if len(rows) > 2:
            rows = [rows[0], rows[1] + " …"]
        c = {"JARVIS": ICE, "ERR": RED, "YOU": "#86aab3"}.get(self.caption_who, DIM)
        p.setOpacity(min(1.0, (stay - age) / 1.5))
        for i, row in enumerate(rows):
            self.text(p, 1000, H - 138 - 19 * (len(rows) - 1 - i), row, 12.5, c, align="c")
        p.setOpacity(1)
