"""The Workshop: search GitHub for new abilities, watch the agents work, and manage what was added to Jarvis."""
import threading
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QHeaderView, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QSplitter, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

import agents
import features
import plugins
import theme
from ui_kit import Window, button, label, row, sheet

PAGES = ("Features", "Agents", "Abilities")


def table(*heads):
    t = QTableWidget(0, len(heads))
    t.setHorizontalHeaderLabels(heads)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setShowGrid(False)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(28)
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setHighlightSections(False)
    return t


def fill(t, rows, ids):
    """Only if something changed, and the chosen line stays chosen."""
    now = [[str(c) for c in r] for r in rows]
    if getattr(t, "now", None) == (now, ids):
        return
    old = t.ids[t.currentRow()] if getattr(t, "ids", None) and 0 <= t.currentRow() < len(t.ids) else None
    t.now, t.ids = (now, ids), ids
    t.blockSignals(True)
    t.setRowCount(len(now))
    for i, r in enumerate(now):
        for k, c in enumerate(r):
            t.setItem(i, k, QTableWidgetItem(c))
    t.blockSignals(False)
    if old in ids:
        t.selectRow(ids.index(old))


class WorkshopWindow(Window):
    TITLE, SIZE = "Workshop", (1120, 720)
    told = pyqtSignal(object)

    def __init__(self, ui):
        super().__init__(ui)
        self.told.connect(lambda f: f())
        self.tabs = [button(n, lambda i=i: self.show_page(i), check=True) for i, n in enumerate(PAGES)]
        self.body.addLayout(row(*self.tabs))
        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.note = label("", "dim")
        self.body.addWidget(self.note)
        for f in (self._features, self._agents, self._abilities):
            w = QWidget()
            self.lay = QVBoxLayout(w)
            self.lay.setContentsMargins(0, 4, 0, 0)
            f()
            self.stack.addWidget(w)
        self.tabs[0].setChecked(True)
        self.late = QTimer(self, singleShot=True, interval=120, timeout=self._refresh)
        self.restyle()

    def restyle(self):
        t = theme.tint
        self.setStyleSheet(sheet() + f"""
        QTableWidget {{ background: {t('#020b11')}; border: 1px solid {t('#12404f')}; selection-background-color: {t('#0d4555')};
            selection-color: #ffffff; outline: 0; }}
        QHeaderView::section {{ background: {t('#071e2a')}; border: none; border-right: 1px solid {t('#12404f')}; padding: 5px; }}
        QProgressBar {{ background: {t('#071e2a')}; border: none; }} QProgressBar::chunk {{ background: {theme.me()['main']}; }}
        QSplitter::handle {{ background: {t('#04121b')}; width: 8px; }}""")

    def open(self, page="", *_):
        super().open()
        i = next((i for i, n in enumerate(PAGES) if page and page.lower() in n.lower()), None)
        self.show_page(self.stack.currentIndex() if i is None else i)

    def show_page(self, i):
        for k, b in enumerate(self.tabs):
            b.setChecked(k == i)
        self.stack.setCurrentIndex(i)
        self._refresh()

    def refresh(self):
        if self.isVisible() and not self.late.isActive():
            self.late.start()

    def _refresh(self):
        (self._show_features, self._show_agents, self._show_abilities)[self.stack.currentIndex()]()

    def do(self, f, then=None):
        """Off the window thread; what it says appears below."""
        def work():
            try:
                said = str(f() or "")
            except Exception as e:
                said = f"NOT done: {e}"
            self.told.emit(lambda: (self.note.setText(said), self._refresh(), then(said) if then else None))
        self.note.setText("Working...")
        threading.Thread(target=work, daemon=True).start()

    def sure(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def _split(self, a, b, sizes=(640, 440)):
        s = QSplitter()
        s.addWidget(a)
        s.addWidget(b)
        s.setSizes(list(sizes))
        self.lay.addWidget(s, 1)

    def _side(self, *things):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 0, 0, 0)
        for x in things:
            lay.addWidget(x) if isinstance(x, QWidget) else lay.addLayout(x)
        return w

    # --- features from GitHub -------------------------------------------------------------------------------------
    def _features(self):
        self.scan = button("SCAN FOR NEW FEATURES", lambda: self.do(features.stop if features.now["on"] else features.start), "go")
        self.old = button("Show what exists already", self._show_features, check=True)
        self.bar, self.step = QProgressBar(), label("", "dim", False)
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(200, 6)
        self.lay.addLayout(row(self.scan, self.old, self.bar, self.step))
        self.found = table("Feature", "Status", "Effort", "Fits", "From")
        for i, w in enumerate((235, 150, 65, 60)):
            self.found.setColumnWidth(i, w)
        self.found.itemSelectionChanged.connect(self._one_feature)
        self.about = QPlainTextEdit()
        self.about.setReadOnly(True)
        self.make = button("IMPLEMENT", self._implement, "go")
        self._split(self.found, self._side(self.about, row(self.make)))

    def _show_features(self):
        on = features.now
        self.scan.setText("Stop the scan" if on["on"] else "SCAN FOR NEW FEATURES")
        self.bar.setVisible(on["on"])
        self.bar.setRange(0, on["of"])
        self.bar.setValue(on["part"])
        last = features._all()["last"]
        self.step.setText(on["step"][:90] if on["on"] else f"Last scan {last}" if last else "Looks at public GitHub projects. Takes a few minutes.")
        rows = features.rows(self.old.isChecked())
        fill(self.found, [(f["name"], features.STATES[f["state"]], f["effort"], f["fits"], f["repo"]) for f in rows], [f["id"] for f in rows])
        self._one_feature()

    def _feature(self):
        i = self.found.currentRow()
        return features.get(self.found.ids[i]) if getattr(self.found, "ids", None) and 0 <= i < len(self.found.ids) else None

    def _one_feature(self):
        f = self._feature()
        self.make.setEnabled(bool(f and f["state"] == "discovered"))
        self.about.setPlainText("" if not f else "\n\n".join((
            f["name"], f["does"], f"Why: {f['why']}", f"Status: {features.STATES[f['state']]}" + (f", with {f['by']}" if f.get("by") and f["state"] == "exists" else ""),
            f"Effort: {f['effort']}\nFits Windows and Jarvis: {f['fits']}. {f['note']}", f"Needs: {', '.join(f['needs']) or 'nothing special'}",
            f"From: {f['url']}\n{f['stars']:,} stars, license: {f['license'] or 'none given'}\n{f['proof'].capitalize()}",
            "Its code may be adapted, with a notice." if f["license"] in features.FREE_USE and f["file"] else "Its code is not used: the agents write it from scratch.")))

    def _implement(self):
        f = self._feature()
        if f:
            self.do(lambda: features.implement(f["id"]), lambda said: None if said.startswith("NOT") else self.show_page(1))

    # --- agents --------------------------------------------------------------------------------------------------------
    def _agents(self):
        self.wish = QLineEdit()
        self.wish.setPlaceholderText("What should be built? Like: a music player called ONYX that plays my MP3 folder")
        go = lambda kind: self.do(lambda: self._start(kind))
        line = row(stretch=False)
        line.addWidget(self.wish, 1)
        line.addWidget(button("Build a program", lambda: go("project")))
        line.addWidget(button("New ability for Jarvis", lambda: go("ability")))
        self.lay.addLayout(line)
        self.jobs = table("Work", "State", "Started")
        self.jobs.setColumnWidth(0, 170)
        self.jobs.setColumnWidth(1, 85)
        self.jobs.itemSelectionChanged.connect(self._one_job)
        self.team = table("Agent", "State", "Files", "Model", "Note")
        for i, w in enumerate((140, 70, 170, 190)):
            self.team.setColumnWidth(i, w)
        self.what, self.log = label(""), QPlainTextEdit()
        self.log.setReadOnly(True)
        self.yes, self.no = button("Yes, go on", self._yes, "go"), button("Cancel", lambda: self.do(agents.cancel))
        self.run, self.dir = button("Start it", self._launch), button("Show the files", self._files)
        self._split(self.jobs, self._side(self.what, self.team, self.log, row(self.yes, self.no, self.run, self.dir)), (330, 760))

    def _start(self, kind):
        text = self.wish.text().strip()
        if len(text.split()) < 2:
            return "NOT done: say in a sentence what it should do."
        agents.start(text, kind)
        return "The plan is being made. Nothing is built before you agree to it."

    def _job(self):
        i, all_ = self.jobs.currentRow(), agents.builds()
        ids = getattr(self.jobs, "ids", [])
        return next((b for b in all_ if 0 <= i < len(ids) and b["id"] == ids[i]), all_[0] if all_ else None)

    def _show_agents(self):
        all_ = agents.builds()
        first = all_[0]["id"] if all_ else None
        new = first and first not in getattr(self.jobs, "ids", [])
        fill(self.jobs, [(b["title"], b["state"], b["start"]) for b in all_], [b["id"] for b in all_])
        if new:
            self.jobs.selectRow(0)
        self._one_job()

    def _one_job(self):
        b = self._job()
        ask = agents.asking(b) if b and b is agents.current() else ""
        self.yes.setVisible(bool(ask))
        self.yes.setText("Add it to Jarvis" if b and b["state"] == "ready" else "Yes, start the agents")
        self.no.setVisible(bool(b and b is agents.current()))
        self.run.setVisible(bool(b and b["kind"] == "project" and b["state"] == "done"))
        self.dir.setVisible(bool(b and b.get("files")))
        if not b:
            self.what.setText("Nothing has been built yet.")
            return
        self.what.setText(f"{b['title']}: {b['summary']}\n{b['note']}" + (f"\nWaiting for your yes to: {ask}." if ask else ""))
        fill(self.team, [(a["role"], a["state"], ", ".join(a["files"]), a["model"], a["note"] or a["task"][:200]) for a in b["agents"]], list(range(len(b["agents"]))))
        text = "\n".join(b["log"])
        if b.get("changes"):
            text += "\n\nWhat it adds to Jarvis (nothing that exists is changed):\n" + b["changes"]
        if b["wants"]:
            text += "\n\nThe program may use: " + ", ".join(b["wants"])
        if b["state"] == "planned":
            text = f"{b['api']}\n\n{text}"
        if text != self.log.toPlainText():
            self.log.setPlainText(text)
            self.log.verticalScrollBar().setValue(0 if b["state"] == "planned" else self.log.verticalScrollBar().maximum())

    def _yes(self):
        b = agents.current()
        if b and b["state"] == "ready" and not self.sure("Add this ability?", f"Add {b['title']} to Jarvis?\n\n{b['summary']}\n\n{b['note']}\n"
                                                         + (f"It may use: {', '.join(b['wants'])}." if b["wants"] else "It needs no special rights.")
                                                         + "\n\nIt can be taken out again at any time."):
            return
        self.do(agents.approve)

    def _launch(self):
        b = self._job()
        if b and self.sure("Start it?", f"{agents.launch_ask(b['title']).capitalize()}. Start it?"):
            self.do(lambda: agents.launch(b["title"]))

    def _files(self):
        b = self._job()
        at = Path(b["place"]) if b.get("place") else agents._out(b)
        self.ui.window("files").open("go", at)

    # --- abilities -------------------------------------------------------------------------------------------------------
    def _abilities(self):
        self.mine = table("Ability", "State", "Tests", "May use", "Made")
        for i, w in enumerate((200, 90, 290, 180)):
            self.mine.setColumnWidth(i, w)
        self.mine.itemSelectionChanged.connect(self._one_ability)
        self.tells = QPlainTextEdit()
        self.tells.setReadOnly(True)
        chosen = lambda f: (lambda: f(self._ability()) if self._ability() else self.note.setText("Choose an ability first."))
        self._split(self.mine, self._side(self.tells, row(
            button("On / off", chosen(lambda p: self.do(lambda: plugins.turn(p["name"], not p.get("on", True))))),
            button("Test it", chosen(lambda p: self.do(lambda: f"{p['title']} answers." if plugins.ping(p["name"]) == "pong" else "NOT done"))),
            button("Take it out", chosen(self._remove)), button("Put back an old one", self._restore))), (760, 330))

    def _ability(self):
        i, ids = self.mine.currentRow(), getattr(self.mine, "ids", [])
        return plugins.get(ids[i]) if 0 <= i < len(ids) else None

    def _show_abilities(self):
        ps = plugins.load()
        fill(self.mine, [(p["title"], "on" if p.get("on", True) else "off", p.get("tested", ""), ", ".join(p.get("wants", [])) or "nothing special",
                          p.get("made", "")) for p in ps], [p["name"] for p in ps])
        if not ps:
            self.note.setText("No abilities were added yet. Scan for features, or describe one under Agents.")
        self._one_ability()

    def _one_ability(self):
        p = self._ability()
        s = (p or {}).get("source") or {}
        self.tells.setPlainText("" if not p else p["about"] + "\n\n" + "\n".join(f"{t['name']}: {t['description']}" for t in p["tools"])
                                + f"\n\nWritten by: {', '.join(p.get('by', []))}" + (f"\nIdea from: {s['repo']} ({s.get('license') or 'no license'})" if s.get("repo") else ""))

    def _remove(self, p):
        if self.sure("Take it out?", f"Take {p['title']} out of Jarvis? It is kept and can be put back."):
            self.do(lambda: plugins.remove(p["name"]))

    def _restore(self):
        from PyQt6.QtWidgets import QInputDialog
        old = [f.name for f in plugins.olds()]
        if not old:
            return self.note.setText("There are no older versions.")
        n, ok = QInputDialog.getItem(self, "Put back", "Which one?", old, 0, False)
        if ok:
            self.do(lambda: plugins.restore(n))
