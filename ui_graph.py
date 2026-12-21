"""The memory graph window: everything Jarvis remembers as points and lines. The data comes from memory/graph.py.
The points move only until they have found their places; after that nothing is computed or drawn until something changes."""
import math
import zlib
from datetime import date, timedelta

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QTextCursor
from PyQt6.QtWidgets import QComboBox, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QStackedWidget, QTextEdit, QVBoxLayout, QWidget

import theme
from memory import graph
from ui_kit import Window, button, label, row

COLOURS = {"identity": "#5ee8ff", "preferences": "#ffc46b", "projects": "#63dda9", "relationships": "#ff8fab", "wishes": "#b48aff",
           "notes": "#8fb4c4", "topics": "#6f8794", "conversations": "#5c9dff"}
SIZES = {"category": 13, "project": 10, "memory": 7, "conversation": 6.5, "topic": 5}
FIRST = 250  # points loaded at first; the rest with one click


class Board(QWidget):
    """The drawing. Drag the background to move, wheel to zoom, drag a point to place it."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMouseTracking(True)
        self.ids, self.pos, self.vel, self.lines = [], np.zeros((0, 2)), np.zeros((0, 2)), np.zeros((0, 2), int)
        self.nodes, self.index, self.degree = {}, {}, np.zeros(0)
        self.zoom, self.shift, self.warm = 1.0, QPointF(0, 0), 0.0
        self.hover = self.held = self.grab = None
        self.touched = False  # after that the view is the user's
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._step)

    def show_graph(self, nodes, edges):
        old = {i: self.pos[k] for k, i in enumerate(self.ids)}
        self.hover = self.held = None
        self.nodes, self.ids = nodes, list(nodes)
        self.index = {i: k for k, i in enumerate(self.ids)}
        links = [(self.index[a], self.index[b]) for a, b in edges if a in nodes and b in nodes]
        self.lines = np.array(links, int).reshape(-1, 2)
        spots = []
        for i in self.ids:
            r = np.random.default_rng(zlib.crc32(i.encode()))  # the same place every time
            a, d = r.uniform(0, math.tau), 60 + 22 * math.sqrt(len(self.ids)) * r.uniform(0.2, 1)
            spots.append(old.get(i, np.array([d * math.cos(a), d * math.sin(a)])))
        self.pos = np.array(spots, float).reshape(-1, 2)
        self.vel = np.zeros_like(self.pos)
        self.degree = np.bincount(self.lines.ravel(), minlength=len(self.ids))
        self.warm = 1.0 if any(i not in old for i in self.ids) else 0.3
        for _ in range(60 if not old else 0):  # find the rough shape before it is seen
            self._move()
        if not old:
            self.fit()
        self.timer.start(33)
        self.update()

    def _move(self):
        if not len(self.ids):
            return
        d = self.pos[:, None] - self.pos[None]
        far = (d ** 2).sum(-1) + 40
        push = (d * (2600 / far)[..., None]).sum(1)
        if len(self.lines):
            a, b = self.lines.T
            v = self.pos[b] - self.pos[a]
            long = np.sqrt((v ** 2).sum(1)) + 0.01
            pull = v * ((long - 70) / long * 0.09 / np.sqrt(np.minimum(self.degree[a], self.degree[b]).clip(1)))[:, None]
            np.add.at(push, a, pull)
            np.add.at(push, b, -pull)
        push -= self.pos * 0.012
        self.vel = (self.vel + push * 0.5) * 0.72
        step = np.sqrt((self.vel ** 2).sum(1, keepdims=True)).clip(1e-6)
        move = self.vel * np.minimum(1, 26 * self.warm / step)
        if self.held is not None:
            move[self.held] = 0
        self.pos += move

    def _step(self):
        if not self.isVisible() or self.warm < 0.02:
            return self.timer.stop()
        self._move()
        self.warm *= 0.965
        if not self.touched:
            self.fit()
        self.update()

    def fit(self):
        if len(self.pos):
            low, high = self.pos.min(0), self.pos.max(0)
            w, h = (high - low + 130).tolist()
            self.zoom = min(1.6, max(0.12, min(self.width() / w, self.height() / h)))
            mid = (low + high) / 2 * self.zoom
            self.shift = QPointF(-mid[0], -mid[1])
            self.update()

    def centre_on(self, i):
        if i in self.index:
            x, y = self.pos[self.index[i]] * self.zoom
            self.shift = QPointF(-x, -y)
            self.update()

    def _xy(self, k):
        return QPointF(self.width() / 2 + self.shift.x() + self.pos[k][0] * self.zoom,
                       self.height() / 2 + self.shift.y() + self.pos[k][1] * self.zoom)

    def _at(self, p):
        if not len(self.ids):
            return None
        q = np.array([self.width() / 2 + self.shift.x() - p.x(), self.height() / 2 + self.shift.y() - p.y()]) + self.pos * self.zoom
        d = np.hypot(*q.T)
        j = int(d.argmin())
        return j if d[j] < 16 + 4 * self.zoom else None

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        me, t = theme.me(), theme.tint
        p.fillRect(self.rect(), QColor(t("#020b11")))
        picked, found = self.index.get(self.win.picked), self.win.found
        near = {picked, self.hover} - {None}
        lit = {int(x) for a, b in self.lines for x in (a, b) if a in near or b in near} | near
        xy = [self._xy(k) for k in range(len(self.ids))]
        view = QRectF(self.rect()).adjusted(-40, -40, 40, 40)
        faint, bright = QColor(t("#1a6274")), QColor(me["main"])
        faint.setAlphaF(0.55 if not near else 0.25)
        for a, b in self.lines:
            if view.contains(xy[a]) or view.contains(xy[b]):
                hot = a in near or b in near
                p.setPen(QPen(bright if hot else faint, 1.6 if hot else 1))
                p.drawLine(xy[a], xy[b])
        font = QFont("Cousine")
        font.setPixelSize(12)
        p.setFont(font)
        fm, taken = QFontMetricsF(font), []
        order = sorted(range(len(self.ids)), key=lambda k: (k in lit, self.degree[k]), reverse=True)
        for k in reversed(order):
            if not view.contains(xy[k]):
                continue
            n = self.nodes[self.ids[k]]
            c = QColor(COLOURS.get(n["category"], "#8fb4c4"))
            r = SIZES[n["kind"]] * min(1.5, max(0.6, self.zoom ** 0.5))
            dim = (found is not None and self.ids[k] not in found) or (near and k not in lit)
            c.setAlphaF(0.22 if dim else 1)
            if n.get("new") and not dim:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor("#ffffff"), 1))
                p.drawEllipse(xy[k], r + 4, r + 4)
            p.setPen(QPen(QColor("#ffffff"), 2) if k == picked else Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(xy[k], r, r)
        for k in order:  # names, the important ones first, never on top of each other
            n = self.nodes[self.ids[k]]
            sure = k in lit or n["kind"] == "category" or (found and self.ids[k] in found)
            if not view.contains(xy[k]) or (near and not sure) or (not sure and self.zoom < 0.55):
                continue
            s = fm.elidedText(n["label"], Qt.TextElideMode.ElideRight, 170)
            box = QRectF(xy[k].x() + 13, xy[k].y() - 8, fm.horizontalAdvance(s) + 4, 17)
            if any(box.intersects(o) for o in taken):
                continue
            taken.append(box)
            p.setPen(QColor("#ffffff" if sure else t("#9fc0cc")))
            p.drawText(QPointF(box.x(), box.y() + 12.5), s)
        if not self.ids:
            p.setPen(QColor(t("#9fc0cc")))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nothing matches. Clear the search or choose other filters.")

    def mousePressEvent(self, e):
        self.start, self.was = e.position(), QPointF(self.shift)
        self.held, self.dragged = self._at(e.position()), False
        self.grab = e.button() == Qt.MouseButton.LeftButton
        self.touched = True

    def mouseMoveEvent(self, e):
        if self.grab:
            d = e.position() - self.start
            self.dragged = self.dragged or d.manhattanLength() > 5
            if self.dragged and self.held is not None:
                self.pos[self.held] = ((e.position().x() - self.width() / 2 - self.shift.x()) / self.zoom,
                                       (e.position().y() - self.height() / 2 - self.shift.y()) / self.zoom)
                self.warm = max(self.warm, 0.25)
                if not self.timer.isActive():
                    self.timer.start(33)
            elif self.dragged:
                self.shift = self.was + d
            return self.update()
        k = self._at(e.position())
        if k != self.hover:
            self.hover = k
            self.setCursor(Qt.CursorShape.PointingHandCursor if k is not None else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, e):
        if self.grab and not self.dragged:
            self.win.pick(self.ids[self.held] if self.held is not None else None)
        self.grab = self.held = None

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def wheelEvent(self, e):
        self.touched = True
        new = min(4.0, max(0.12, self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        q = e.position() - QPointF(self.width() / 2, self.height() / 2)
        self.shift = q - (q - self.shift) * (new / self.zoom)
        self.zoom = new
        self.update()


class GraphWindow(Window):
    TITLE, SIZE = "Memory graph", (1240, 780)

    def __init__(self, ui):
        super().__init__(ui)
        self.picked, self.found, self.joining, self.limit = None, None, None, FIRST
        self.all, self.edges = {}, {}
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search all memories")
        self.find.setClearButtonEnabled(True)
        self.find.setMinimumWidth(230)
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.timeout.connect(self.reload)
        self.find.textChanged.connect(lambda *_: self.wait.start(180))
        self.kind, self.when, self.project = QComboBox(), QComboBox(), QComboBox()
        for text, days in (("Any time", 0), ("Today", 1), ("Last 7 days", 7), ("Last 30 days", 30), ("Last year", 365)):
            self.when.addItem(text, days)
        for box in (self.kind, self.when, self.project):
            box.activated.connect(lambda *_: self.reload())
        self.view = button("Timeline", self._flip, check=True)
        self.more = button("Load all", self._all)
        self.body.addLayout(row(self.find, self.kind, self.when, self.project, self.view, button("Fit", lambda: self.board.fit()), self.more))
        self.board, self.line = Board(self), QListWidget()
        self.line.itemClicked.connect(lambda it: self.pick(it.data(Qt.ItemDataRole.UserRole)))
        self.stack = QStackedWidget()
        self.stack.addWidget(self.board)
        self.stack.addWidget(self.line)
        side = QWidget()
        side.setFixedWidth(320)
        s = QVBoxLayout(side)
        s.setContentsMargins(6, 0, 0, 0)
        self.name, self.info, self.text = label("", "head"), label("", "dim"), QTextEdit()
        self.text.setReadOnly(True)
        self.links = QListWidget()
        self.links.itemClicked.connect(self._link_clicked)
        self.join, self.cut, self.drop = button("Connect", self._join), button("Disconnect", self._cut), button("Forget", self._forget)
        s.addWidget(self.name)
        s.addWidget(self.info)
        s.addWidget(self.text, 3)
        s.addWidget(label("Connections, and why", "dim"))
        s.addWidget(self.links, 2)
        s.addLayout(row(self.join, self.cut, self.drop))
        lay = row(self.stack, side, stretch=False)
        lay.setStretch(0, 1)
        self.body.addLayout(lay, 1)
        self.note = label("", "dim")
        self.body.addWidget(self.note)
        self.pick(None)

    def open(self, words=""):
        super().open()
        if words:
            self.find.setText(words)
        self.board.touched = False
        self.reload()

    def _flip(self):
        self.stack.setCurrentIndex(int(self.view.isChecked()))

    def _all(self):
        self.limit = 10 ** 9
        self.reload()

    @staticmethod
    def _fill(box, first, items):
        keep = box.currentData()
        box.clear()
        box.addItem(first, "")
        for text, data in items:
            box.addItem(text, data)
        box.setCurrentIndex(max(0, box.findData(keep)))

    def reload(self):
        g = graph.build()
        self.all, self.edges = nodes, edges = g["nodes"], g["edges"]
        self._fill(self.kind, "All categories", [(c.capitalize(), c) for c in sorted({n["category"] for n in nodes.values()})])
        self._fill(self.project, "All projects", [(n["label"], i) for i, n in nodes.items() if n["kind"] == "project"])
        near = {}
        for a, b in edges:
            near.setdefault(a, set()).add(b)
            near.setdefault(b, set()).add(a)
        keep = set(nodes)
        if self.kind.currentData():
            keep &= {i for i, n in nodes.items() if n["category"] == self.kind.currentData()}
        if self.project.currentData():
            keep &= {self.project.currentData()} | near.get(self.project.currentData(), set())
        if self.when.currentData():
            since = str(date.today() - timedelta(days=self.when.currentData() - 1))
            keep &= {i for i, n in nodes.items() if n["date"] >= since or n["kind"] == "category"}
        words = self.find.text().strip()
        self.found = {i for i, _ in graph.search(words, 500)} & keep if words else None
        if self.found is not None:
            keep &= self.found | {b for i in self.found for b in near.get(i, ())}
        total = len(keep)
        rank = sorted(keep, key=lambda i: (nodes[i]["kind"] in ("category", "project"), nodes[i]["date"], i), reverse=True)[:self.limit]
        fresh = str(date.today() - timedelta(days=2))
        shown = {i: dict(nodes[i], new=nodes[i]["kind"] in ("memory", "project") and nodes[i]["date"] >= fresh) for i in rank}
        self.board.show_graph(shown, edges)
        self.more.setVisible(total > len(shown))
        self._timeline(shown)
        self.note.setText(f"{len(shown)} of {total} entries, {sum(a in shown and b in shown for a, b in edges)} connections. "
                          "A white ring marks what is new or changed in the last two days.")
        self.pick(self.picked if self.picked in nodes else None)

    def _timeline(self, shown):
        self.line.clear()
        day = None
        for i in sorted((i for i in shown if shown[i]["kind"] not in ("category", "topic")),
                        key=lambda i: (shown[i]["date"], shown[i].get("time", "")), reverse=True):
            n = shown[i]
            if n["date"] != day:
                day = n["date"]
                head = QListWidgetItem(day or "No date")
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                self.line.addItem(head)
            added = "added" if n.get("created", n["date"]) == n["date"] else "updated"
            it = QListWidgetItem(f"   {n.get('time') or added:8} {n['category']:14} {n['label']}")
            it.setForeground(QColor(COLOURS.get(n["category"], "#8fb4c4")))
            it.setData(Qt.ItemDataRole.UserRole, i)
            self.line.addItem(it)

    def pick(self, i):
        if self.joining and i and i != self.joining:
            said = graph.connect(self.joining, i)
            self.joining = None
            self.reload()
            self.note.setText(said)
        self.joining, self.picked = None, i
        self.join.setText("Connect")
        self.cut.setEnabled(False)
        self.links.clear()
        n = self.all.get(i)
        self.join.setEnabled(bool(n))
        self.drop.setEnabled(bool(n) and n["kind"] in ("memory", "project", "conversation"))
        if not n:
            self.name.setText("Nothing selected")
            self.info.setText("Click a point to read all of it.")
            self.text.clear()
            return self.board.update()
        self.name.setText(n["label"])
        dates = n["date"] and (f"updated {n['date']}" + (f", first saved {n['created']}" if n.get("created", n["date"]) != n["date"] else ""))
        self.info.setText(", ".join(x for x in (n["kind"], n["category"] if n["category"] != n["kind"] + "s" else "", dates) if x))
        self.text.setPlainText(n["text"])
        self.text.moveCursor(QTextCursor.MoveOperation.Start)
        for (a, b), why in self.edges.items():
            if i in (a, b):
                other = b if i == a else a
                it = QListWidgetItem(f"{self.all[other]['label']}\n   {why}")
                it.setData(Qt.ItemDataRole.UserRole, other)
                self.links.addItem(it)
        self.board.update()

    def _link_clicked(self, it):
        self.cut.setEnabled(True)
        self.board.centre_on(it.data(Qt.ItemDataRole.UserRole))

    def _join(self):
        self.joining = None if self.joining else self.picked
        self.join.setText("Click the other" if self.joining else "Connect")

    def _cut(self):
        it = self.links.currentItem()
        if it and self.picked:
            said = graph.disconnect(self.picked, it.data(Qt.ItemDataRole.UserRole))
            self.reload()
            self.note.setText(said)

    def _forget(self):
        n = self.all.get(self.picked)
        if n and QMessageBox.question(self, "Forget this?", f"Delete '{n['label']}' from memory? This cannot be undone."
                                      ) == QMessageBox.StandardButton.Yes:
            said, self.picked = graph.forget(self.picked), None
            self.reload()
            self.note.setText(said)
