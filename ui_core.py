"""Version 3 of the Jarvis screen: the dark blue "cognitive core"."""
import math
import time

from PyQt6.QtCore import QByteArray, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QFont, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtSvg import QSvgRenderer

import theme
from theme import QColor
from ui_hud import ROOT, HudWindow, col

CYAN, TEAL, ICE, DIM, FAINT = "#12dcf0", "#1fa3b4", "#cfe6f2", "#5f7c88", "#42636f"
PURPLE, GOLD, RED, EDGE = "#a77bf5", "#d8b21c", "#ff5d73", "#12404f"

ICONS = {  # drawn on a 24 x 24 grid
    "pulse": '<path d="M2 12h3l3-9 6 18 3-9h5"/>',
    "radio": '<circle cx="12" cy="12" r="2"/><path d="M7.8 16.2a6 6 0 0 1 0-8.4M16.2 7.8a6 6 0 0 1 0 8.4'
             'M4.9 19.1a10 10 0 0 1 0-14.2M19.1 4.9a10 10 0 0 1 0 14.2"/>',
    "shield": '<path d="M12 22c5-2 8-5 8-10V5l-8-3-8 3v7c0 5 3 8 8 10zM9 12l2 2 4-4"/>',
    "bolt": '<path d="M13 2 4 14h7l-1 8 10-12h-7z"/>',
    "power": '<path d="M12 2v10M18.4 6.6a9 9 0 1 1-12.8 0"/>',
    "command": '<path d="M9 9V6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3z"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4"/>',
    "send": '<path d="M22 2 11 13M22 2l-7 20-4-9-9-4z"/>',
    "gauge": '<path d="M12 14l4-4M4 19a10 10 0 1 1 16 0"/>',
    "waves": '<path d="M2 6c3 0 3 2 5 2s3-2 5-2 3 2 5 2 2-2 5-2M2 12c3 0 3 2 5 2s3-2 5-2 3 2 5 2 2-2 5-2'
             'M2 18c3 0 3 2 5 2s3-2 5-2 3 2 5 2 2-2 5-2"/>',
    "sound": '<path d="M11 5 6 9H2v6h4l5 4zM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/>',
    "camera": '<path d="M3 8a2 2 0 0 1 2-2h2l2-3h6l2 3h2a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
              '<circle cx="12" cy="13" r="4"/>',
    "lines": '<path d="M2 10v4M6 6v12M10 3v18M14 8v8M18 5v14M22 10v4"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="1"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6 19 19'
           'M5 19l1.4-1.4M17.6 6.4 19 5"/>',
    "moon": '<path d="M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10z"/>',
    "cloud": '<path d="M7 18a5 5 0 1 1 1-9.9A6 6 0 0 1 19.500 10 4 4 0 0 1 18 18z"/>',
    "rain": '<path d="M7 14a4.500 4.500 0 1 1 1-8.900A6 6 0 0 1 19 7a3.800 3.800 0 0 1-1 7M8 17l-1 4M12.500 17l-1 4M17 17l-1 4"/>',
    "snow": '<path d="M12 2v20M3.500 7l17 10M3.500 17l17-10"/>',
    "orb": '<circle cx="12" cy="12" r="5"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2"/>',
    "graph": '<circle cx="5" cy="6" r="2.500"/><circle cx="19" cy="8" r="2.500"/><circle cx="11" cy="18" r="2.500"/>'
             '<path d="M7.400 6.400l9.200 1.200M6 8.300l4 7.500M17.500 10l-5 6"/>',
    "sliders": '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h7M15 18h5"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/>'
               '<circle cx="13" cy="18" r="2"/>',
    "folder": '<path d="M3 6h6l2 2.500h10V19H3z"/>',
    "flask": '<path d="M10 3v6L4.500 19a1.500 1.500 0 0 0 1.300 2h12.400a1.500 1.500 0 0 0 1.300-2L14 9V3M8.500 3h7M7.500 15h9"/>',
    "swap": '<path d="M7 4 3 8l4 4M3 8h15M17 12l4 4-4 4M21 16H6"/>',
    "place": '<path d="M12 22c5-6 7-9 7-12a7 7 0 1 0-14 0c0 3 2 6 7 12z"/><circle cx="12" cy="10" r="2.500"/>',
}

# name: x, y, w, h. "m" = middle block, "l"/"r" = stuck to the left/right side of the window
PANELS = {"diag": (134, 194, 245, 199), "env": (134, 415, 245, 168), "threat": (1021, 190, 245, 168),
          "power": (1021, 380, 245, 206), "cmd": (320, 688, 760, 134)}
BUTTONS = {"voice": ("m", 339, 731, 79, 38), "send": ("m", 1023, 731, 38, 38), "input": ("m", 424, 731, 592, 38),
           "q_diag": ("m", 339, 781, 110, 27), "q_env": ("m", 457, 781, 92, 27), "q_status": ("m", 557, 781, 101, 27),
           "camera": ("m", 666, 781, 116, 27),
           "d_diag": ("m", 338, 204, 32, 22), "d_env": ("m", 338, 425, 32, 22),
           "d_threat": ("m", 1225, 200, 32, 22), "d_power": ("m", 1225, 390, 32, 22),
           "close": ("r", 1324, 34, 34, 34), "v1": ("r", 1206, 34, 34, 34), "v2": ("r", 1240, 34, 34, 34),
           "v3": ("r", 1274, 34, 34, 34),
           "files": ("r", 990, 34, 34, 34), "workshop": ("r", 1024, 34, 34, 34), "orb_mode": ("r", 1058, 34, 34, 34), "graph": ("r", 1092, 34, 34, 34), "settings": ("r", 1126, 34, 34, 34),
           "identity": ("r", 1160, 34, 34, 34)}


class CoreWindow(HudWindow):
    HOT = tuple(b for b in BUTTONS if b not in ("input", "v3"))
    HAND = HOT + ("orb",)
    FAMILY = "Cousine"

    def __init__(self, *a, **kw):
        for f in ("Regular", "Bold"):
            QFontDatabase.addApplicationFont(str(ROOT / "fonts" / f"Cousine-{f}.ttf"))
        super().__init__(*a, **kw)

    # --- sizes: the picture is 1400 wide; a wider window moves the corners out and keeps the middle --------
    @property
    def k(self):
        return min(self.width() / 1400, self.height() / 866)

    @property
    def W(self):
        return self.width() / self.k

    @property
    def mid(self):
        return (self.W - 1400) / 2

    def _shift(self, side):
        return {"l": 0, "m": self.mid, "r": 2 * self.mid}[side]

    def _moving(self):
        m = self.mid
        return ((m + 440, 100, 600, 587), (m + 424, 728, 596, 44), (m + 560, 36, 400 + m, 30))

    def _where(self, e):
        x, y = e.position().x() / self.k, e.position().y() / self.k
        for name, (side, bx, by, w, h) in BUTTONS.items():
            if 0 <= x - bx - self._shift(side) <= w and 0 <= y - by <= h:
                return name
        if math.hypot(x - self.mid - 700, y - 381) < 134:
            return "orb"
        return "bar" if y < 90 else ""

    def _press(self, at):
        if at == "input":
            self.typed = self.typed or ""
        elif at == "send":
            self._enter()
        elif at[:2] in ("q_", "d_"):
            self._ask(at[2:])

    def _ask(self, what):
        """The small buttons: Jarvis reads out the real numbers on the screen."""
        f, b = self.feed, self.feed.body
        checks = ", ".join(f"{n} {s.lower()}" for n, s, _ in f.checks(self.linked, self._muted, self.mic_silent))
        power = (f"graphics chip {self._num(b['temp'], ' C')}, processor load {f.cpu[-1]:.0f}%, memory in use "
                 f"{self.metrics.snapshot()['mem']:.0f}%, battery {self._num(b['battery'], '%')}"
                 f"{' and charging' if b['plugged'] else ''}")
        level, note, scan = self._threat()
        guard = f"threat level {level.lower()} ({note.lower()}), last Windows Security scan: {scan.lower()}"
        disk = f"free disk space {b['disk']:.0f} GB, internet delay {self._num(b['ping'], ' ms')}"
        w = b["weather"]
        sky = (f"{w['city']}: {w['now']:.0f} C, {w['sky']}, then " + ", ".join(f"{t} {d:.0f} C" for t, d in w["next"])
               if w else "no weather city is set; ask the user which city they want and save it with weather_city")
        title, facts = {
            "env": ("ENVIRONMENT", sky), "threat": ("THREAT ASSESSMENT", guard), "power": ("POWER DISTRIBUTION", power),
            "status": ("SYSTEM STATUS", f"{checks}; {power}"),
            "diag": ("FULL DIAGNOSTIC", f"{checks}; {disk}; {power}; {guard}")}[what]
        self._on_log(f"You: {title.capitalize()}")
        self._send(f"[SCREEN BUTTON: {title}] Live readings from this PC: {facts}. Tell the user the result in one or "
                   f"two short spoken sentences; mention anything that needs attention. Do not use other tools"
                   f"{'' if w or what != 'env' else ' until they name a city'}.")

    @staticmethod
    def _num(v, unit):
        return "unknown" if v is None else f"{v:.0f}{unit}"

    def _threat(self):
        g = self.feed.body["guard"]
        if not g:
            return "UNKNOWN", "NO READING", "UNKNOWN"
        level, note = (("HIGH", f"{g['active']} ACTIVE") if g["active"] else ("ELEVATED", "PROTECTION IS OFF")
                       if not g["on"] else ("LOW", "NO ACTIVE THREATS"))
        d = g["days"]
        return level, note, "NEVER" if d is None else "COMPLETE" if d < 8 else f"{d} DAYS AGO"

    def text(self, p, x, base, *a, **kw):
        return super().text(p, x, base - 0.8, *a, **kw)

    # --- drawing tools --------------------------------------------------------------------------------
    def big(self, p, x, base, s, size, color, gap=-0.6, align="l", weight=QFont.Weight.Light, glow=0.0):
        key = (size, gap, weight, "big")
        if key not in self._fonts:
            f = QFont("Segoe UI Variable Display")
            f.setPointSizeF(size * 72 / self.logicalDpiY())
            f.setWeight(weight)
            f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, gap)
            self._fonts[key] = f
        path = QPainterPath()
        path.addText(QPointF(0, 0), self._fonts[key], s)
        path.translate(x - {"l": 0, "r": 1, "c": 0.5}[align] * path.boundingRect().right(), base)
        if glow:
            p.setBrush(Qt.BrushStyle.NoBrush)
            for pen, a in ((22, 0.02), (15, 0.03), (9, 0.04), (5, 0.06)):
                p.setPen(QPen(col(color, a * glow), pen, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                              Qt.PenJoinStyle.RoundJoin))
                p.drawPath(path)
        p.fillPath(path, QColor(color))

    @staticmethod
    def icon(p, name, x, y, size, color, w=2.0, glow=False):
        def draw(c, width, alpha):
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-6 -6 36 36" fill="none" stroke="{c}" '
                   f'stroke-opacity="{alpha}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">'
                   f'{ICONS[name]}</svg>')
            QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(x - size / 4, y - size / 4, size * 1.5, size * 1.5))
        if glow:
            for width, alpha in ((11, 0.05), (7, 0.08), (4.5, 0.12)):
                draw(color, width, alpha)
        draw(color, w, 1)

    @staticmethod
    def glow(p, x, y, r, c, a):
        g = QRadialGradient(x, y, r)
        for at, part in ((0, 1.0), (0.3, 0.55), (0.6, 0.18), (1, 0)):
            g.setColorAt(at, col(c, a * part))
        p.fillRect(QRectF(x - r, y - r, 2 * r, 2 * r), g)

    @staticmethod
    def box(p, x, y, w, h, edge=EDGE, hot=False, fill=True):
        if fill:
            g = QLinearGradient(x, y, x + w, y + h)
            g.setColorAt(0, col("#021233", 0.62))
            g.setColorAt(1, col("#010318", 0.72))
            p.fillRect(QRectF(x, y, w, h), g)
        if hot:
            p.fillRect(QRectF(x, y, w, h), col(CYAN, 0.10))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(CYAN if hot else edge), 1))
        p.drawRect(QRectF(x + 0.5, y + 0.5, w - 1, h - 1))

    def bar(self, p, x, y, w, part, c, h=2.0):
        p.fillRect(QRectF(x, y, w, h), col(TEAL, 0.20))
        part = max(0.0, min(1.0, part)) * w
        p.setPen(Qt.PenStyle.NoPen)
        for grow, a in ((7, 0.035), (5, 0.05), (3, 0.08), (1.5, 0.14)):
            p.setBrush(col(c, a))
            p.drawRoundedRect(QRectF(x - grow, y - grow, part + 2 * grow, h + 2 * grow), grow, grow)
        p.fillRect(QRectF(x, y, part, h), QColor(c))

    # --- the still parts ------------------------------------------------------------------------------
    def _still(self, p):
        self._header(p)
        p.save()
        p.translate(self.mid, 0)
        self._diag(p)
        self._env(p)
        self._guard(p)
        self._power(p)
        self._command(p)
        p.restore()
        self._footer(p)

    def _make_sweep(self, dpr):
        self._sweep = True  # version 3 has no radar

    def _background(self, p):
        W, H, m = self.W, self.H, self.mid
        p.fillRect(QRectF(0, 0, W + 2, H + 2), QColor("#00020c"))
        for x, y, r, c, a in ((m + 700, 420, 620, "#04164a", 0.62), (110, 740, 470, "#100f30", 0.55),
                              (W - 260, 300, 420, "#020a28", 0.5), (0, 0, 380, "#000004", 0.8)):
            g = QRadialGradient(x, y, r)
            for at, part in ((0, 1.0), (0.35, 0.66), (0.7, 0.2), (1, 0)):
                g.setColorAt(at, col(c, a * part))
            p.fillRect(QRectF(0, 0, W + 2, H + 2), g)
        p.save()
        p.translate(m, 0)
        self._ball(p)
        p.restore()

    def _ball(self, p):
        p.save()
        p.translate(700, 381)
        p.setPen(Qt.PenStyle.NoPen)
        g = QRadialGradient(0, 0, 262)  # the blue light around it
        for at, a in ((0, 0.78), (0.50, 0.72), (0.60, 0.48), (0.72, 0.22), (0.86, 0.06), (1, 0)):
            g.setColorAt(at, col("#0a3f66", a))
        p.setBrush(g)
        p.drawEllipse(QPointF(0, 0), 262, 262)
        g = QLinearGradient(0, -134, 0, 134)
        g.setColorAt(0, QColor("#002238"))
        g.setColorAt(1, QColor("#002d49"))
        p.setBrush(g)
        p.drawEllipse(QPointF(0, 0), 134.5, 134.5)
        ball = QPainterPath()
        ball.addEllipse(QPointF(0, 0), 113, 113)
        p.save()
        p.setClipPath(ball)
        g = QLinearGradient(-80, -95, 62, 90)
        for at, c in ((0, "#0097b0"), (0.20, "#0082a0"), (0.38, "#025088"), (0.54, "#011a62"), (0.74, "#01072e"),
                      (1, "#00020c")):
            g.setColorAt(at, QColor(c))
        p.fillRect(QRectF(-114, -114, 228, 228), g)
        g = QRadialGradient(10, 10, 100)
        for at, a in ((0, 0.50), (0.45, 0.30), (0.8, 0.07), (1, 0)):
            g.setColorAt(at, col("#0057b8", a))
        p.fillRect(QRectF(-114, -114, 228, 228), g)
        self.glow(p, 0, 0, 88, "#0fb2dc", 0.55)
        g = QRadialGradient(118, 10, 85)  # the dark right side
        g.setColorAt(0, col("#000108", 0.85))
        g.setColorAt(1, col("#000108", 0))
        p.fillRect(QRectF(-114, -114, 228, 228), g)
        p.setPen(QPen(col("#5fd0e8", 0.03), 1))
        for i in range(-16, 17):
            p.drawLine(QPointF(i * 13 + 25, -114), QPointF(i * 13 - 25, 114))
        for x1, y1, x2, y2, side in ((-60, -89, 72, 9, -1), (-68, 45, 84, -31, 1), (-92, 25, 84, 53, 1)):  # flares
            n = math.hypot(x2 - x1, y2 - y1)
            p.save()
            p.translate((x1 + x2) / 2, (y1 + y2) / 2)
            p.rotate(math.degrees(math.atan2(y2 - y1, x2 - x1)))
            p.scale(n / 2, 1)
            for tall, a in ((40, 0.36), (12, 0.40)):  # light spilling to one side of the line
                p.save()
                p.setClipRect(QRectF(-1, 0 if side < 0 else -tall, 2, tall))
                p.scale(1, tall)
                g = QRadialGradient(0, 0, 1)
                for at, part in ((0, 1.0), (0.4, 0.45), (0.75, 0.1), (1, 0)):
                    g.setColorAt(at, col("#12a8d8", a * part))
                p.fillRect(QRectF(-1, -1, 2, 2), g)
                p.restore()
            g = QLinearGradient(-1, 0, 1, 0)
            for at, a in ((0, 0), (0.5, 0.75), (1, 0)):
                g.setColorAt(at, col("#22b6d6", a))
            p.fillRect(QRectF(-1, -0.6, 2, 1.2), g)
            p.restore()
        self.glow(p, -30, -47, 15, "#9ff4f4", 0.85)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col("#49c4d2", 0.85), 1.3))
        p.drawEllipse(QPointF(0, 0), 113, 113)
        p.restore()

    def _header(self, p):
        self.glow(p, 59, 51, 52, CYAN, 0.16)
        for r, fill in ((23.5, False), (8.5, True)):
            p.setPen(QPen(QColor("#18b4c6"), 1.3) if not fill else Qt.PenStyle.NoPen)
            p.setBrush(QColor("#08e2f2") if fill else Qt.BrushStyle.NoBrush)
            p.drawPolygon(QPolygonF([QPointF(59, 51 - r), QPointF(59 + r, 51), QPointF(59, 51 + r), QPointF(59 - r, 51)]))
        self.text(p, 90, 36.5, "STARK INDUSTRIES / MARK VII", 8, TEAL, gap=1.42)
        self.big(p, 90, 65, "J.A.R.V.I.S." if theme.current() == "jarvis" else theme.me()["dotted"], 21, "#f2f8fc", gap=4.5, weight=QFont.Weight.Medium)
        p.save()
        p.translate(2 * self.mid, 0)
        self.box(p, 1324, 34, 34, 34, hot=self._hot == "close", fill=False)
        self.icon(p, "power", 1333, 43, 16, RED if self._hot == "close" else "#1fb6c8")
        for name, ic in (("files", "folder"), ("workshop", "flask"), ("orb_mode", "orb"), ("graph", "graph"), ("settings", "sliders"), ("identity", "swap")):
            x = BUTTONS[name][1]
            self.box(p, x, 34, 35, 34, hot=self._hot == name, fill=False)
            self.icon(p, ic, x + 9, 43, 16, CYAN if self._hot == name else "#1fb6c8")
        for i, v in enumerate(("v1", "v2", "v3")):
            x, on = 1206 + i * 34, v == "v3"
            self.box(p, x, 34, 35, 34, hot=self._hot == v, fill=False)
            if on:
                p.fillRect(QRectF(x + 1, 35, 33, 32), col(CYAN, 0.16))
            self.text(p, x + 17.5, 54.3, v.upper(), 9.5, CYAN if on else "#4f8793", gap=0.6, align="c")
        p.restore()

    def _panel(self, p, name, icon, title):
        x, y, w, h = PANELS[name]
        self.box(p, x, y, w, h)
        self.icon(p, icon, x + 17, y + 16, 14, "#22a9bb")
        self.text(p, x + 38, y + 24.5, title, 9, TEAL, gap=1.0)
        self.line(p, x + 17, y + 41.5, x + w - 17, y + 41.5, "#12404f", 1, 1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(CYAN if self._hot == "d_" + name else "#2b5f6d"))
        for i in range(3):
            p.drawEllipse(QPointF(x + w - 33 + i * 6.5, y + 20.5), 1.4, 1.4)

    def _row(self, p, x1, x2, base, label, value, c=ICE, bold=False):
        self.text(p, x1, base, label, 9, DIM, gap=0.68)
        self.text(p, x2, base, value, 9, c, bold, gap=0.6, align="r")

    def _diag(self, p):
        b, rows = self.feed.body, self.feed.checks(self.linked, self._muted, self.mic_silent)
        bad = [r for r in rows if not r[2]]
        self._panel(p, "diag", "pulse", "SYSTEM DIAGNOSTICS")
        what = "OPTIMAL" if not bad else f"{bad[0][0]} {bad[0][1]}".upper() if len(bad) == 1 else f"{len(bad)} FAULTS"
        self._row(p, 151, 362, 264.5, "ARC REACTOR", what, CYAN if not bad else "#ffc46b")
        d = b["disk"]
        self._row(p, 151, 362, 292, "MEMORY INDEX", f"{d / 1000:.1f} TB FREE" if d >= 1000 else f"{d:.0f} GB FREE")
        self._row(p, 151, 362, 319.5, "UPLINK LATENCY", "OFFLINE" if b["ping"] is None else f"{b['ping']:02.0f} MS")
        p.save()
        p.setClipRect(QRectF(151, 341, 211, 34))
        g = QLinearGradient(0, 341, 0, 375)
        g.setColorAt(0, col("#06333f", 0.50))
        g.setColorAt(1, col("#06333f", 0.05))
        p.fillRect(QRectF(151, 341, 211, 34), g)
        for (x1, y1, x2, y2), up, a in (((158, 375, 302, 342), 1, 0.85), ((252, 375, 362, 350), -1, 0.42)):
            n = math.hypot(x2 - x1, y2 - y1)
            ux, uy = (x2 - x1) / n, (y2 - y1) / n
            nx, ny = uy * up, -ux * up  # points to the side the light falls on
            for tall, part in ((15, 1.0),):
                g = QLinearGradient(x1, y1, x1 + nx * tall, y1 + ny * tall)
                g.setColorAt(0, col("#13b9cd", a * part))
                g.setColorAt(0.45, col("#0e8496", a * part * 0.5))
                g.setColorAt(1, col("#0a5663", 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                far = 150
                p.drawPolygon(QPolygonF([QPointF(x1 - ux * far, y1 - uy * far), QPointF(x2 + ux * far, y2 + uy * far),
                                         QPointF(x2 + ux * far + nx * 40, y2 + uy * far + ny * 40),
                                         QPointF(x1 - ux * far + nx * 40, y1 - uy * far + ny * 40)]))
        p.fillRect(QRectF(151, 341, 211, 1), col(TEAL, 0.35))
        p.restore()

    def _env(self, p):
        self._panel(p, "env", "radio", "ENVIRONMENTAL FEED")
        w = self.feed.body["weather"]
        if not w:
            self.icon(p, "place", 149, 486, 25, GOLD, 1.6, True)
            self.big(p, 185, 503, "--°", 31, "#e9f4fb")
            self.text(p, 185, 531, "City not set", 8, "#2aa5b6", gap=0.95)
            self.text(p, 151, 561, "SAY: MY WEATHER CITY IS ...", 7.8, DIM, gap=0.4)
            return
        self.icon(p, w["icon"], 149, 486, 25, GOLD, 1.6, True)
        self.big(p, 185, 503, f"{w['now']:.0f}°", 31, "#e9f4fb")
        self.text(p, 185, 531, f"{w['sky'].capitalize()} / {w['city']}", 8, "#2aa5b6", gap=0.95, width=175)
        cells = [("NOW", w["now"])] + w["next"]
        for (t, d), (x, side) in zip(cells, ((151, "l"), (256.5, "c"), (362, "r"))):
            self.text(p, x, 561, f"{t}  {d:.0f}°", 7.8, DIM, gap=0.1, align=side)

    def _guard(self, p):
        self._panel(p, "threat", "shield", "THREAT ASSESSMENT")
        level, note, scan = self._threat()
        c, part = {"LOW": (CYAN, 0.12), "ELEVATED": ("#ffc46b", 0.5), "HIGH": (RED, 1.0)}.get(level, (DIM, 0))
        self.big(p, 1037, 276, level, 27 if len(level) < 5 else 20, c, -0.8, glow=1.0)
        self.text(p, 1249, 276, note, 7.8, DIM, gap=0.1, align="r")
        self.bar(p, 1038, 297, 211, part, c, 3)
        self._row(p, 1038, 1249, 327.5, "PERIMETER SCAN", scan, CYAN if scan == "COMPLETE" else "#ffc46b")

    def _power(self, p):
        self._panel(p, "power", "bolt", "POWER DISTRIBUTION")
        b = self.feed.body
        rows = (("Core temperature", b["temp"], "°", "C", "#1ccbe0", 448), ("Neural load", self.feed.cpu[-1], "", "%", PURPLE, 492.5),
                ("Power reserve", b["battery"], "", "%", "#12dcf0", 537.5))
        for label, v, sign, unit, c, base in rows:
            if label != "Neural load" and v is not None and (v >= 92 if unit == "C" else v <= 15 and not b["plugged"]):
                c = RED
            self.text(p, 1038, base, label, 8.2, DIM, gap=0.42)
            w = self.text(p, 1249, base, unit if v is not None else "", 8, TEAL, align="r")
            self.text(p, 1248 - w, base, "--" if v is None else f"{v:.1f}{sign}" if unit == "C" or v < 100 else "100", 13,
                      "#dcebf4", gap=0.45, align="r")
            self.bar(p, 1038, base + 13, 211, (v or 0) / 100, c)

    def _command(self, p):
        x, y, w, h = PANELS["cmd"]
        self.box(p, x, y, w, h, "#155263")
        self.icon(p, "command", 339, 704, 14, "#1fb6c8")
        self.text(p, 360, 712.5, "COMMAND CHANNEL", 9, "#20b3c5", gap=0.55)
        self.text(p, 1061, 711, "ENCRYPTED / VOICE + TEXT", 7.8, FAINT, gap=0.1, align="r")
        c = RED if self._muted else "#1fb6c8"
        self.box(p, 339, 731, 79, 38, RED if self._muted else EDGE, self._hot == "voice")
        self.icon(p, "mic", 352, 741, 17, c)
        self.text(p, 378, 752.5, "MUTED" if self._muted else "VOICE", 8, c, gap=0.65)
        self.box(p, 1023, 731, 38, 38, EDGE, self._hot == "send")
        self.icon(p, "send", 1034, 742, 16, "#1fb6c8")
        for name, ic, label in (("q_diag", "gauge", "FULL DIAGNOSTIC"), ("q_env", "waves", "ENVIRONMENT"),
                                ("q_status", "sound", "SYSTEM STATUS"),
                                ("camera", "camera", "FINGER CONTROL")):
            _, bx, by, bw, bh = BUTTONS[name]
            on = name == "camera" and self.camera_on
            self.box(p, bx, by, bw, bh, CYAN if on else EDGE, on or self._hot == name)
            self.icon(p, ic, bx + 10, by + 7.5, 12.5, CYAN if on else "#3f8f9d")
            self.text(p, bx + 29, by + 15.8, label, 7.8, CYAN if on else "#4f8390", gap=0.1)

    def _footer(self, p):
        y, W = self._foot(), self.W
        w = self.text(p, 42, y, theme.me()["dotted"] + " OS ", 7.8, FAINT, gap=0.1)
        self.text(p, 42 + w + 1, y, "v7.2.04", 7.8, "#1f9cad", True, gap=0.1)
        self.icon(p, "lines", W / 2 - 76, y - 9, 13, "#35606d")
        self.text(p, W / 2 - 57, y, "SYNCHRONIZED AUDIO FEEDBACK ENABLED", 7.8, FAINT, gap=0.1)
        self.text(p, W - 54, y, "SECURE SESSION", 7.8, FAINT, gap=0.1, align="r")
        self.icon(p, "lock", W - 50, y - 7.5, 8, FAINT, 2.4)

    def _foot(self):
        return 847.5

    # --- the moving parts -------------------------------------------------------------------------------
    def _live(self, p):
        self._clock(p)
        p.save()
        p.translate(self.mid, 0)
        self._core(p)
        self._wave(p)
        self._status(p)
        p.restore()

    def _clock(self, p):
        x = (258 + self.W - (76 + 152)) / 2 + (76 if self.mid < 60 else 0)
        z = time.strftime("%z")
        zone = "UTC" + ("" if z == "+0000" else f"{z[0]}{int(z[1:3])}" + (f":{z[3:]}" if z[3:] != "00" else ""))
        word, c = (("NEURAL LINK STABLE", CYAN) if self.linked else ("NEURAL LINK CONNECTING", "#ffc46b"))
        w = len(word) * 5.95
        x -= (w + 110) / 2
        self.glow(p, x, 50.5, 9, c, 0.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(x, 50.5), 2.6, 2.6)
        self.text(p, x + 12, 53, word, 9, TEAL, gap=0.55)
        p.fillRect(QRectF(x + w + 22, 44, 1, 12), col(TEAL, 0.5))
        self.text(p, x + w + 33, 53, time.strftime("%H:%M:%S ") + zone, 9, TEAL, gap=0.55)

    def _core(self, p):
        s, e, t = self.spin, self.energy, time.time()
        main = RED if self._muted else "#06ecf0"
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col("#7fa6b8", 0.19), 1, Qt.PenStyle.CustomDashLine))
        pen = p.pen()
        pen.setDashPattern([3, 3])
        pen.setDashOffset(s * 8)
        p.setPen(pen)
        p.drawEllipse(QPointF(744, 425), 262, 262)

        def arc(cx, cy, r, start, span, c, a, w):
            p.setPen(QPen(col(c, a), w))
            p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), round(start * 16), round(span * 16))
        arc(700, 381, 206, 54.5 - s * 5, -270, "#7c6fc4", 0.46 + 0.35 * e, 1.4)
        arc(769, 450, 161, 135 + s * 9, -270, "#14808f", 0.85, 1.6)
        a = math.radians(90 - s * 9)
        spots = ((495, 223 + 7 * math.sin(s * 0.9), "#1a8f9c", 0.9), (495 + 5 * math.sin(s * 0.7), 293, "#b48aff", 1.0),
                 (769 + 161 * math.cos(a), 450 + 161 * math.sin(a), "#08dcf0", 1.0),
                 (924 - 6 * math.sin(s * 0.8), 668 - 6 * math.sin(s * 0.5), "#8f7a10", 0.9))
        for x, y, c, al in spots:
            self.glow(p, x, y, 14, c, 0.42)
            p.fillRect(QRectF(x - 2.7, y - 2.7, 5.4, 5.4), col(c, al))

        b = self.feed.body
        hot = self.feed.cpu[-1] > 90 or self._threat()[0] == "HIGH" or ((b["battery"] or 100) <= 15 and not b["plugged"])
        for x, y, turn, word, on, c in ((525, 198, -8, "PROCESSING", self.state == "THINKING", CYAN),
                                        (474, 410, -90, "CRITICAL", hot, RED)):
            p.save()
            p.translate(x, y)
            p.rotate(turn)
            self.text(p, 0, 0, word, 7.6, c if on else "#1d6f7c" if turn == -8 else "#16414d", gap=0.9, align="c")
            p.restore()

        # the centre of the ball
        beat = 1 + 0.02 * math.sin(t * 2) + e * 0.22 * abs(math.sin(t * 7) * math.sin(t * 3.1))
        for i in range(2):  # rings of sound while Jarvis talks
            far = (t * 0.7 + i / 2) % 1
            if e > 0.3:
                p.setPen(QPen(col(main, 0.35 * e * (1 - far)), 1.2))
                p.drawEllipse(QPointF(700, 381), 42 + 70 * far, 42 + 70 * far)
        p.setPen(QPen(col("#3cc6d6" if not self._muted else RED, 0.75), 1.3))
        p.drawEllipse(QPointF(700, 381), 42, 42)
        self.glow(p, 700, 381, 44 * beat, main, 0.62)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(main))
        p.drawEllipse(QPointF(700, 381), 15.6 * beat, 15.6 * beat)
        self.text(p, 700, 319.5, "CORE OUTPUT", 7.4, "#c4f2f8", gap=1.35, align="c")
        self.big(p, 696, 351.5, f"{self.metrics.snapshot()['mem']:.1f}", 24, "#bdf3fb", -1.2, "c")
        g = QLinearGradient(684, 0, 716, 0)
        for at, al in ((0, 0.35), (0.5, 0.9), (1, 0.35)):
            g.setColorAt(at, col("#35cfe0", al))
        p.fillRect(QRectF(684, 362.7, 32, 1.3), g)

        word = {"LISTENING": "IDLE", "SPEAKING": "SPEAKING", "THINKING": "PROCESSING", "MUTED": "MUTED"}.get(self.state, "STARTING")
        if self.state == "THINKING" and not self.linked:
            word = "STARTING"
        self.glow(p, 619, 125, 17, CYAN, 0.16)
        for i, h in enumerate((7, 11, 5, 8)):
            h = h * (1 + 0.5 * e * math.sin(t * 9 + i * 1.7))
            p.fillRect(QRectF(612 + i * 4, 131 - h, 2, h), col(CYAN, (0.95, 1, 0.6, 0.6)[i]))
        self.text(p, 636.5, 126.5, f"COGNITIVE CORE / {word}", 9, TEAL, gap=1.75)

    def _wave(self, p):
        e, t = max(self.energy, 0.0), time.time()
        c = RED if self._muted else "#10a9bb"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col(c, 0.05))
        for grow in (8, 5, 2):
            p.drawRoundedRect(QRectF(433 - grow, 737 - grow, 82 + 2 * grow, 26 + 2 * grow), grow, grow)
        for i in range(24):
            h = 23 + 8 * math.sin(i * 1.93 + 0.8) + 5 * math.sin(i * 0.7 + 2)
            h *= 0.15 if self._muted else 1 - 0.06 * (1 + math.sin(t * 2.4 + i)) + e * 0.35 * math.sin(t * 12 + i * 2.2)
            h = max(2.0, min(31.0, h))
            p.fillRect(QRectF(433 + i * 3.53, 750 - h / 2, 1.1 + (i % 2) * 0.9, h), QColor(c))

    def _status(self, p):
        if self.typed is not None:
            mark = "_" if time.time() % 1 < 0.6 else " "
            self.text(p, 530, 753.5, f"{self.typed[-64:]}{mark}", 11, "#dcebf4", gap=0.6)
        else:
            self.text(p, 530, 753.5, "Speak or type a command...", 11, "#4d6672", gap=0.6)
        age, stay = time.time() - self.caption_at, 5 + len(self.caption) * 0.06
        if self.caption and age < stay:
            who = f"{theme.me()['name'] if self.caption_who == 'JARVIS' else self.caption_who}: " if self.caption_who in ("YOU", "JARVIS", "CLAUDE", "FILE") else ""
            rows = [""]
            for word in (who + self.caption).split():
                if len(rows[-1]) + len(word) > 84:
                    rows.append("")
                rows[-1] = (rows[-1] + " " + word).strip()
            if len(rows) > 2:
                rows = [rows[0], rows[1] + " ..."]
            c = {"JARVIS": "#a9eef6", "ERR": RED, "YOU": "#86aab3"}.get(self.caption_who, "#5f9aa6")
            p.setOpacity(min(1.0, (stay - age) / 1.5))
            for i, row in enumerate(rows):
                self.text(p, 700, (654 if len(rows) == 1 else 648) + 14 * i, row, 9.2, c, gap=0.3, align="c")
            p.setOpacity(1)
            return
        say = {"LISTENING": "Awaiting your instruction", "SPEAKING": f"{theme.me()['name'].capitalize()} is speaking", "MUTED": "Microphone is off",
               "THINKING": "Working on it" if self.linked else f"Connecting to {theme.me()['name'].capitalize()}"}.get(self.state, f"Connecting to {theme.me()['name'].capitalize()}")
        w = self.text(p, 700, 654.8, say, 8, "#4b7f8c", gap=1.04, align="c") / 2 + 10
        for a, b in ((700 - w - 35, 700 - w), (700 + w + 35, 700 + w)):
            g = QLinearGradient(a, 0, b, 0)
            g.setColorAt(0, col(TEAL, 0))
            g.setColorAt(1, col(TEAL, 0.75))
            p.fillRect(QRectF(min(a, b), 651, 35, 1), g)
