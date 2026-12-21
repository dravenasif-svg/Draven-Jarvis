"""The File Workspace: look at drives and folders inside Jarvis, without Windows Explorer. Looking never changes anything;
the buttons that change something show exactly what, ask, and go through actions/file_controller.py."""
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImageReader, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHeaderView, QInputDialog, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QSplitter,
    QStackedWidget, QTableView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

import filesafe
import filework as fw
import theme
from ui_kit import Window, button, label, row, sheet


def when(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else ""


class Files(QAbstractTableModel):
    """rows: (path, name, is folder, size or -1, changed)"""
    HEAD = ("Name", "Type", "Size", "Changed", "Folder")
    BY = (lambda r: r[1].lower(), lambda r: Path(r[1]).suffix.lower(), lambda r: r[3], lambda r: r[4], lambda r: str(r[0]).lower())

    def __init__(self):
        super().__init__()
        self.rows, self.wide, self.by, self.down = [], False, 0, False

    def show(self, rows, wide=False, keep=False):
        """keep: they come in the right order already"""
        self.beginResetModel()
        self.rows, self.wide = list(rows), wide
        if not keep:
            self.rows.sort(key=self.BY[self.by], reverse=self.down)
            self.rows.sort(key=lambda r: not r[2])  # folders stay on top
        self.endResetModel()

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        self.by, self.down = max(0, column), order == Qt.SortOrder.DescendingOrder
        self.show(self.rows, self.wide)

    def rowCount(self, _=QModelIndex()):
        return len(self.rows)

    def columnCount(self, _=QModelIndex()):
        return 5 if self.wide else 4

    def headerData(self, i, way, role=0):
        if role == Qt.ItemDataRole.DisplayRole and way == Qt.Orientation.Horizontal:
            return self.HEAD[i]

    def data(self, at, role=0):
        p, name, folder, b, t = self.rows[at.row()]
        c = at.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return (("\u25b8 " if folder else "   ") + name, "folder" if folder else Path(name).suffix.lstrip(".").lower(),
                    "" if b < 0 else fw.size(b), when(t), str(Path(p).parent))[c]
        if role == Qt.ItemDataRole.TextAlignmentRole and c == 2:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ForegroundRole and folder and c == 0:
            return QColor(theme.me()["main"])
        if role == Qt.ItemDataRole.ToolTipRole:
            return str(p)


class FilesWindow(Window):
    TITLE, SIZE = "File Workspace", (1180, 720)
    told = pyqtSignal(object)

    def __init__(self, ui):
        super().__init__(ui)
        self.here, self.back_to, self.asked, self.file = None, [], {}, None
        self.told.connect(lambda f: f())
        self.path = QLineEdit()
        self.path.setPlaceholderText("A folder, a drive, or just a folder's name")
        self.path.returnPressed.connect(lambda: self.find_place(self.path.text()))
        top = row(button("\u2190", self.back), button("\u2191", self.up), stretch=False)
        top.addWidget(self.path, 1)
        for b in (button("Refresh", self.refresh), button("Largest files", lambda: self.largest()), button("Storage", lambda: self.storage())):
            top.addWidget(b)
        self.body.addLayout(top)
        self.name, self.kind, self.places = QLineEdit(), QComboBox(), QComboBox()
        self.name.setPlaceholderText("Search here by name")
        self.name.returnPressed.connect(self._search)
        self.kind.addItems(["all files", *fw.KINDS])
        self.kind.activated.connect(lambda *_: self._search())
        self.places.activated.connect(lambda i: self.go(self.places.itemData(i)))
        line = row(self.places, stretch=False)
        line.addWidget(self.name, 1)
        line.addWidget(self.kind)
        line.addWidget(button("Search", self._search))
        self.body.addLayout(line)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemExpanded.connect(self._unfold)
        self.tree.itemClicked.connect(lambda it: self.go(it.data(0, 256)))
        self.model, self.table = Files(), QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.doubleClicked.connect(lambda i: self._enter(self.model.rows[i.row()]))
        self.table.selectionModel().currentRowChanged.connect(lambda i, _: self._look(self.model.rows[i.row()][0]) if i.isValid() else None)
        self.sizes = QWidget()  # the storage page
        self.sizes_lay = QVBoxLayout(self.sizes)
        self.middle = QStackedWidget()
        self.middle.addWidget(self.table)
        self.middle.addWidget(self.sizes)

        side = QWidget()
        lay = QVBoxLayout(side)
        lay.setContentsMargins(8, 0, 0, 0)
        self.what, self.pic, self.text = label("", "dim"), label(""), QPlainTextEdit()
        self.what.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.what)
        lay.addWidget(self.pic)
        lay.addWidget(self.text, 1)
        lay.addStretch()
        self.save = button("Save the changes", self._save, "go")
        self.acts = [button("Rename", self._rename), button("Move", lambda: self._send("move")), button("Copy", lambda: self._send("copy")),
                     button("Delete", self._delete)]
        self.edit = button("Edit text", self._edit)
        lay.addLayout(row(*self.acts))
        lay.addLayout(row(self.edit, button("New folder", self._new), button("Show in Explorer", self._explorer)))
        lay.addWidget(self.save)
        split = QSplitter()
        for w in (self.tree, self.middle, side):
            split.addWidget(w)
        split.setSizes([220, 560, 380])
        self.body.addWidget(split, 1)
        self.note, self.bar, self.stop = label("", "dim", False), QProgressBar(), button("Stop", fw.halt)
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(170, 6)
        end = row(stretch=False)
        end.addWidget(self.note, 1)
        end.addWidget(self.bar)
        end.addWidget(self.stop)
        self.body.addLayout(end)
        self._busy(None)
        self._chosen(None)
        self.restyle()

    def restyle(self):
        t = theme.tint
        self.setStyleSheet(sheet() + f"""
        QTableView, QTreeWidget {{ background: {t('#020b11')}; border: 1px solid {t('#12404f')}; selection-background-color: {t('#0d4555')};
            selection-color: #ffffff; outline: 0; }}
        QHeaderView::section {{ background: {t('#071e2a')}; border: none; border-right: 1px solid {t('#12404f')}; padding: 5px; }}
        QProgressBar {{ background: {t('#071e2a')}; border: none; }} QProgressBar::chunk {{ background: {theme.me()['main']}; }}
        QPushButton {{ padding: 6px 8px; }}""")

    # --- work in the background; the newest question wins ----------------------------------------------------------
    def job(self, key, f, then):
        me = self.asked[key] = object()

        def work():
            try:
                out, bad = f(), None
            except fw.No as e:
                out, bad = None, str(e)
            except Exception as e:
                out, bad = None, f"{type(e).__name__}: {e}"

            def end():
                if self.asked.get(key) is me:
                    self.say(f"Not possible: {bad}.") if bad else then(out)
            self.told.emit(end)
        threading.Thread(target=work, daemon=True).start()

    def say(self, text):
        self.note.setText(text)
        self.note.setToolTip(text)

    def _busy(self, part):
        self.bar.setVisible(part is not None)
        self.stop.setVisible(part is not None)
        if part:
            self.bar.setRange(0, part[1])
            self.bar.setValue(part[0])

    # --- where -------------------------------------------------------------------------------------------------------
    def open(self, what="", *a):
        super().open()
        self._places()
        if what in ("go", "storage", "largest", "find"):
            getattr(self, what)(*a)
        elif self.here:
            self.go(self.here)
        else:
            self.job("list", fw.start, self.go)

    def closeEvent(self, e):
        fw.unwatch()
        fw.halt()
        super().closeEvent(e)

    def _places(self):
        self.places.clear()
        self.tree.clear()
        drives, done = fw.drives(), set()
        if not any(d["letter"] == "I" and d["ready"] for d in drives):
            self.places.addItem("I:  not connected", "I:/")
        for d in drives:
            if d["open"] and d["ready"]:
                self._place(f"{d['letter']}:  {d['label']}  {fw.size(d['free'])} free", d["path"])
        short = filesafe.shortcuts()
        for name, p in [(r.name, r) for r in filesafe.roots() + filesafe.look_roots() if r != Path(r.anchor)] + [
                (n.capitalize(), short[n]) for n in ("desktop", "documents", "downloads", "pictures", "videos", "music")]:
            if p not in done and p.is_dir() and not filesafe.refusal(p, False):
                done.add(p)
                self._place(name, str(p))

    def _place(self, text, path):
        self.places.addItem(text, path)
        it = QTreeWidgetItem(self.tree, [text])
        it.setData(0, 256, path)
        it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

    def _unfold(self, it):
        """The folders inside are read when they are looked at."""
        path = it.data(0, 256)

        def then(rows):
            try:
                it.takeChildren()
                for n, folder, *_ in rows:
                    if folder:
                        c = QTreeWidgetItem(it, [n])
                        c.setData(0, 256, os.path.join(path, n))
                        c.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
                if not it.childCount():
                    it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicator)
            except RuntimeError:  # the tree was made anew meanwhile
                pass
        self.job(("tree", path), lambda: fw.listing(Path(path)), then)

    def find_place(self, words):
        self.say("Looking for it...")
        self.job("list", lambda: fw.place(words, self.here), lambda p: self.go(p.parent, p.name) if p.is_file() else self.go(p))

    def go(self, p, pick="", again=False, remember=True):
        p = Path(p)

        def then(rows):
            if remember and self.here and self.here != p:
                self.back_to.append(self.here)
            self.here = p
            self.path.setText(str(p))
            self._busy(None)
            self.middle.setCurrentIndex(0)
            self._chosen(None)
            self.model.show([(p / n, n, f, -1 if f else b, t) for n, f, b, t in rows])
            self._widths()
            self.say(f"{sum(r[1] for r in rows)} folders, {sum(not r[1] for r in rows)} files, "
                     f"{fw.size(sum(r[2] for r in rows if not r[1]))} directly in here")
            i = next((i for i, r in enumerate(self.model.rows) if r[1] == pick), None) if pick else None
            if i is not None:
                self.table.selectRow(i)
        self.job("list", lambda: fw.listing(p, again), then)

    def _widths(self):
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for i, w in enumerate((230, 60, 85, 135, 300)[:self.model.columnCount()]):
            self.table.setColumnWidth(i, w)
        h.setSectionResizeMode(4 if self.model.wide else 0, QHeaderView.ResizeMode.Stretch)

    def back(self):
        if self.back_to:
            self.go(self.back_to.pop(), remember=False)

    def up(self):
        if self.here and self.here.parent != self.here:
            self.go(self.here.parent, self.here.name)

    def refresh(self):
        if self.middle.currentIndex() == 1:
            self.storage(refresh=True)
        elif self.here:
            self.go(self.here, again=True)

    def _enter(self, r):
        self.go(r[0]) if r[2] else self._look(r[0])

    # --- search, largest, storage -----------------------------------------------------------------------------------
    def _search(self):
        if self.here:
            self.find(self.here, self.name.text(), "" if self.kind.currentIndex() < 1 else self.kind.currentText())

    def find(self, p, name="", what="", by_date=True):
        if not (name or fw.kind(what)):
            return self.go(p)
        self.here = Path(p)
        self.path.setText(str(p))
        self.name.setText(name)
        self.kind.setCurrentIndex(max(0, self.kind.findText(fw.WORDS.get(what, what))))
        self.say(f"Searching {p}...")

        def then(rows):
            self._busy(None)
            self.middle.setCurrentIndex(0)
            self._chosen(None)
            self.model.show([(Path(f), Path(f).name, False, b, t) for b, t, f in rows], True, True)
            self._widths()
            self.say(f"{len(rows)}{' (the first)' if len(rows) == 300 else ''} found, {'newest' if by_date else 'largest'} first. "
                     "Folders of programs are left out.")
        self.job("list", lambda: fw.search(Path(p), name, what, by_date), then)

    def _scan(self, p, show, refresh):
        p = Path(p)
        self.here = p
        self.path.setText(str(p))
        self.say(f"Counting {p}...")
        self._busy((0, 0))
        me = self.asked["list"] = object()
        mine = lambda f: self.told.emit(lambda: f() if self.asked.get("list") is me else None)

        def tell(s, i, n):
            mine(lambda: (self._busy((i, n)), show(s), self.say(f"Counting: folder {i} of {n}")))

        def work():
            try:
                fw.watch(p)
                s = fw.shared(p, tell, refresh)
                text = (f"{s['files']:,} files, {fw.size(s['bytes'])}. Counted {when(s['at'])}"
                        + (f". {s['denied']} folders are closed by Windows" if s["denied"] else "")
                        + ("" if s["done"] else ". Stopped before the end"))
                mine(lambda: (self._busy(None), show(s), self.say(text)))
            except Exception as e:
                text = f"Not possible: {e}" if isinstance(e, fw.No) else f"Not possible: {type(e).__name__}: {e}"
                mine(lambda: (self._busy(None), self.say(text)))
        threading.Thread(target=work, daemon=True).start()

    def largest(self, p=None, refresh=False):
        def show(s):
            self.middle.setCurrentIndex(0)
            self._chosen(None)
            self.model.show([(Path(f), Path(f).name, False, b, t) for b, t, f in s["top"]], True, True)
            self._widths()
        if p or self.here:
            self._scan(p or self.here, show, refresh)

    def storage(self, p=None, refresh=False):
        if not (p or self.here):
            return
        p = Path(p or self.here)

        def show(s):
            self.middle.setCurrentIndex(1)
            while self.sizes_lay.count():
                w = self.sizes_lay.takeAt(0).widget()
                if w:
                    w.hide()
                    w.deleteLater()
            u = shutil.disk_usage(p)
            self._line(f"Drive {p.anchor}", u.used, u.total, f"{fw.size(u.free)} free of {fw.size(u.total)}")
            self.sizes_lay.addWidget(label("Biggest folders here", "head"))
            for n, b in sorted(s["folders"].items(), key=lambda f: -f[1])[:9]:
                self._line(n, b, s["bytes"], fw.size(b), lambda n=n: self.go(p / n))
            self.sizes_lay.addWidget(label("By type", "head"))
            for k, c, b in fw.by_kind(s)[:7]:
                self._line(k, b, s["bytes"], f"{fw.size(b)}, {c:,} files", (lambda k=k: self.find(p, "", k, False)) if k in fw.KINDS else None)
            self.sizes_lay.addStretch()
        self._scan(p, show, refresh)

    def _line(self, name, part, whole, text, f=None):
        w, b = QWidget(), QProgressBar()
        b.setTextVisible(False)
        b.setFixedHeight(8)
        b.setRange(0, 1000)
        b.setValue(int(1000 * part / whole) if whole else 0)
        short = name if len(name) < 24 else name[:22] + "..."
        n = button(short, f) if f else label(short, wrap=False)
        n.setFixedWidth(200)
        t = label(text, "dim", False)
        t.setFixedWidth(205)
        lay = row(n, stretch=False)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(b, 1)
        lay.addWidget(t)
        w.setLayout(lay)
        self.sizes_lay.addWidget(w)

    # --- one file ------------------------------------------------------------------------------------------------------
    def _chosen(self, d):
        self.file = d
        self.text.setReadOnly(True)
        self.save.hide()
        for b in self.acts:
            b.setEnabled(bool(d))
        self.edit.setEnabled(bool(d and d["whole"]))
        self.pic.setVisible(bool(d and d["picture"]))
        self.text.setVisible(bool(d and d["text"] is not None))
        if not d:
            self.what.setText("Choose a file to see it here.")

    def _look(self, p):
        def read():
            d, img = fw.about(Path(p)), None
            if d["picture"]:
                r = QImageReader(str(p))
                r.setAutoTransform(True)
                s = r.size()
                d["pixels"] = (s.width(), s.height()) if s.isValid() else None
                if s.isValid() and max(s.width(), s.height()) > 340:
                    r.setScaledSize(s.scaled(340, 340, Qt.AspectRatioMode.KeepAspectRatio))
                img = r.read()
            return d, img

        def then(x):
            d, img = x
            self._chosen(d)
            self.what.setText(f"{d['name']}\n{'Folder' if d['folder'] else fw.size(d['size']) + '  ' + (d['ext'] or 'no ending')}"
                              + (f"  {d['pixels'][0]} x {d['pixels'][1]}" if d.get("pixels") else "")
                              + f"\nChanged {when(d['changed'])}\nMade {when(d['made'])}\n{Path(p).parent}"
                              + ("\nLies only in OneDrive, so it is not opened here." if d["away"] else ""))
            if img is not None and not img.isNull():
                self.pic.setPixmap(QPixmap.fromImage(img))
            elif d["picture"]:
                self.pic.setText("This picture cannot be shown.")
            if d["text"] is not None:
                self.text.setPlainText(d["text"] + ("" if d["whole"] else "\n\n[only the beginning is shown]"))
        self.job("look", read, then)

    # --- changes: always the exact target, always a yes ---------------------------------------------------------------
    def _change(self, question, **q):
        if question:
            ask = filesafe.needs_yes(q)
            if QMessageBox.question(self, "Change this?", question + (f"\n\nThis would {ask}." if ask else "")) != QMessageBox.StandardButton.Yes:
                return self.say("Nothing was changed.")

        def then(said):
            said = said.splitlines()[0]
            if self.here:
                self.go(self.here, again=True)
            QTimer.singleShot(500, lambda: self.say(said))

        def do():
            from actions.file_controller import file_controller
            return file_controller(q, player=self.ui, approved=True)
        self.job("change", do, then)

    def _rename(self):
        p = self.file["path"]
        n, ok = QInputDialog.getText(self, "Rename", f"New name for\n{p}", text=p.name)
        if ok and n and n != p.name:
            self._change(f"Rename\n{p}\nto\n{p.parent / n}", action="rename", path=str(p), new_name=n)

    def _send(self, how):
        p = self.file["path"]
        to = QFileDialog.getExistingDirectory(self, f"{how.capitalize()} {p.name} to", str(self.here),
                                              QFileDialog.Option.DontUseNativeDialog | QFileDialog.Option.ShowDirsOnly)
        if to:
            self._change(f"{how.capitalize()}\n{p}\nto\n{Path(to) / p.name}", action=how, path=str(p), destination=to)

    def _delete(self):
        p = self.file["path"]
        self._change(f"Put this in the Recycle Bin?\n{p}", action="delete", path=str(p))

    def _new(self):
        if self.here:
            n, ok = QInputDialog.getText(self, "New folder", f"Name of the new folder in\n{self.here}")
            if ok and n:
                self._change("", action="create_folder", path=str(self.here / n))

    def _edit(self):
        self.text.setReadOnly(False)
        self.text.setFocus()
        self.save.show()
        self.say("Change the text, then save it.")

    def _save(self):
        d = self.file
        try:
            same = d["path"].stat().st_mtime == d["changed"]
        except OSError:
            same = False
        if not same:
            return self.say("Not saved: another program changed this file meanwhile. Choose it again.")
        self._change(f"Replace the text of\n{d['path']}\nwith what you see?", action="write", path=str(d["path"]), content=self.text.toPlainText())

    def _explorer(self):
        p = self.file["path"] if self.file else self.here
        if p:
            subprocess.Popen(f'explorer /select,"{p}"' if self.file else f'explorer "{p}"')
