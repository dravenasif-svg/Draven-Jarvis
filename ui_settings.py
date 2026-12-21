"""Settings window and the mission checklist. Every switch here is the same registered action or setting that the voice uses."""
import json
import subprocess
import threading

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QScrollArea, QSlider,
    QStackedWidget, QVBoxLayout, QWidget,
)

import appstate
import registry
import theme
from ui_kit import Window, button, label, row

PAGES = ("Display", "Voice", "Startup", "Files", "Brain", "Workflows", "Missions", "System")
MARKS = {"todo": "\u25cb", "doing": "\u25b6", "done": "\u2713", "failed": "\u2715", "skipped": "\u2013"}


class SettingsWindow(Window):
    TITLE, SIZE = "Settings", (920, 680)
    told = pyqtSignal(object)

    def __init__(self, ui):
        super().__init__(ui)
        self.told.connect(lambda f: f())
        self.tabs = [button(n, lambda i=i: self.show_page(i), check=True) for i, n in enumerate(PAGES)]
        self.body.addLayout(row(*self.tabs))
        self.stack, self.pages = QStackedWidget(), {}
        self.body.addWidget(self.stack, 1)
        self.note = label("", "dim")
        self.body.addWidget(self.note)
        self.busy = False

    def open(self, page=""):
        super().open()
        i = next((i for i, n in enumerate(PAGES) if page and page.lower() in n.lower()), None)
        self.show_page(self.now() if i is None else i)

    def now(self):
        return next((i for i, b in enumerate(self.tabs) if b.isChecked()), 0)

    def show_page(self, i):
        """Pages are made when they are looked at, with the values of that moment."""
        for k, b in enumerate(self.tabs):
            b.setChecked(k == i)
        self.tabs[i].setFocus()
        old = self.pages.pop(i, None)
        if old:
            self.stack.removeWidget(old)
            old.deleteLater()
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setSpacing(11)
        self.lay.setContentsMargins(2, 6, 12, 6)
        getattr(self, "_" + PAGES[i].lower())()
        self.lay.addStretch()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inner)
        self.pages[i] = area
        self.stack.addWidget(area)
        self.stack.setCurrentWidget(area)

    def refresh(self):
        if self.isVisible() and PAGES[self.now()] == "Missions":
            self.show_page(self.now())

    def restyle(self):
        super().restyle()
        if self.pages:
            self.show_page(self.now())

    # --- pieces ---------------------------------------------------------------------------------------------
    def add(self, *things):
        for x in things:
            self.lay.addWidget(x) if isinstance(x, QWidget) else self.lay.addLayout(x)

    def head(self, text):
        self.add(label(text, "head"))

    def say(self, text):
        self.note.setText(text)

    def background(self, f, then=None):
        """Run f off the window thread and show what it says."""
        def work():
            try:
                said = f()
            except Exception as e:
                said = f"NOT done: {e}"
            self.told.emit(lambda: (then(said) if then else None, self.say(said)))
        self.say("Working...")
        threading.Thread(target=work, daemon=True).start()

    def do(self, action, value="", then=None):
        self.background(lambda: registry.run(action, value), then)

    def ask(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def choice(self, options, now, f):
        made = {}

        def chosen(value):
            for v, b in made.items():
                b.setChecked(v == value)
            f(value)
        for value, text in options:
            made[value] = button(text, lambda v=value: chosen(v), check=True)
            made[value].setChecked(value == now)
        return row(*made.values())

    def tick(self, text, key, f=None):
        c = QCheckBox(text)
        c.setChecked(bool(appstate.get(key)))
        c.toggled.connect(lambda on: (appstate.put(**{key: on}), f(on) if f else None))
        self.add(c)

    def slide(self, text, low, high, now, f):
        s, show, name = QSlider(Qt.Orientation.Horizontal), label(str(now), wrap=False), label(text, wrap=False)
        s.setRange(low, high)
        s.setValue(int(now))
        s.setFixedWidth(330)
        s.valueChanged.connect(lambda v: (show.setText(str(v)), f(v)))
        name.setMinimumWidth(190)
        self.add(row(name, s, show))

    # --- pages ----------------------------------------------------------------------------------------------
    def _display(self):
        self.head("Who answers")
        self.add(self.choice((("jarvis", "Jarvis"), ("vengeance", "Vengeance")), theme.current(), lambda v: self.do("switch_identity", v)))
        self.add(label("Both share memory, tools, files and missions. Only manner, colours and, if you like, the voice differ.", "dim"))
        self.head("How he shows himself")
        self.add(self.choice((("hud", "Full screen"), ("orb", "Orb on the desktop")), self.ui.mode,
                             lambda v: self.do("open_full_hud" if v == "hud" else "orb_mode")))
        self.add(self.choice((("v1", "Version 1"), ("v2", "Version 2"), ("v3", "Version 3")), self.ui._screen, self.ui.use_screen))
        self.head("Orb")
        self.tick("Ambient mode: the orb breathes and moves", "ambient")
        self.slide("Size", 64, 260, appstate.get("orb_size"), lambda v: self.ui.orb.resize_to(v))
        self.add(row(button("Back to the bottom right", lambda: (appstate.put(orb_pos=None), self.ui.orb.put_in_place()))))
        self.tick("Icon next to the clock (after the next start)", "tray")

    def _voice(self):
        import sounddevice as sd
        self.head("Microphone")
        box = QComboBox()
        box.addItem("Windows default", "")
        for n in appstate.mics(sd):
            box.addItem(n, n)
        box.setCurrentIndex(max(0, box.findData(appstate.get("mic"))))
        box.activated.connect(lambda *_: (appstate.put(mic=box.currentData()), self.say("Changing the microphone, this takes about two seconds.")))
        self.add(row(box, button("Check it", lambda: self.do("check_microphone")), button("Restart sound", lambda: self.do("restart_audio"))))
        self.head("Wake phrase")
        self.add(label("Say \"Wake up Jarvis\" or \"Wake up Vengeance\". Heard on this PC only; no sound is kept or sent.", "dim"))
        self.slide("Sensitivity", 0, 100, round(appstate.get("wake_sensitivity") * 100), lambda v: appstate.put(wake_sensitivity=v / 100))
        self.head("Two claps")
        self.add(self.choice((("off", "Off"), ("assist", "Help the phrase"), ("alone", "Open him alone")), appstate.get("claps"),
                             lambda v: appstate.put(claps=v)))
        self.slide("Clap sensitivity", 0, 100, round(appstate.get("clap_sensitivity") * 100), lambda v: appstate.put(clap_sensitivity=v / 100))
        self.cal = label("Calibration measures your room, your voice and your clap. It takes about 25 seconds.", "dim")
        self.add(self.cal, row(button("Calibrate", self._calibrate)))
        self.head("Voice")
        self.tick("Vengeance speaks with a voice of his own", "identity_voice",
                  lambda on: registry.live.switch("identity", "vengeance") if theme.current() == "vengeance" and registry.live else None)

    def _calibrate(self):
        import startup_windows as sw
        if self.busy:
            return
        if not sw.PYTHONW.exists():
            return self.say("NOT done: the wake listener is not installed. Run Install.bat.")
        self.busy, was, cal = True, self.ui.muted, self.cal
        self.ui.muted = True  # he must not answer the test

        def show(text):
            def f():
                try:
                    cal.setText(text)
                except RuntimeError:  # another page is open
                    self.say(text)
            self.told.emit(f)

        def work():
            text = "Calibration ended without a result. See the logs."
            try:
                p = subprocess.Popen([str(sw.PYTHONW.with_name("python.exe")), str(sw.LISTENER), "--calibrate"], cwd=str(sw.ROOT), text=True,
                                     encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
                for line in p.stdout:
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    text = f"Heard it, {d['n']} of 3." if d["step"] == "heard" else d["text"]
                    show(text)
                p.wait(10)
            except Exception as e:
                text = f"NOT done: {e}"
            show(text)

            def end():
                self.ui.muted, self.busy = was, False
            self.told.emit(end)
        threading.Thread(target=work, daemon=True).start()

    def _startup(self):
        import startup_windows as sw
        self.head("When Windows starts")
        self.add(self.choice((("off", "Do nothing"), ("listener", "Wait for the wake phrase"), ("orb", "Wait as a sleeping orb")), sw.state(),
                             lambda v: self.do("start_with_windows", v)))
        self.add(label("While waiting he is not connected to anything and nothing is sent. The sleeping orb appears the next time he sleeps.", "dim"))
        self.head("Wake listener")
        self.add(label("Running." if sw.listening() else "Not running."))

        def again():
            if self.ask("Restart the wake listener?", "He cannot hear the wake phrase for a few seconds."):
                self.do("restart_wake_listener", then=lambda _: self.show_page(self.now()))
        self.add(row(button("Restart it", again)))

    def _files(self):
        import filesafe
        self.head("Folders he may use")
        roots = QListWidget()
        roots.setFixedHeight(150)
        roots.addItems([str(r) for r in filesafe.roots()])

        def add():
            d = QFileDialog.getExistingDirectory(self, "Choose a folder or drive")
            if d:
                appstate.put(file_roots=appstate.get("file_roots") + [d])
                self.show_page(self.now())

        def drop():
            if roots.currentRow() >= 0:
                left = list(appstate.get("file_roots"))
                left.pop(roots.currentRow())
                appstate.put(file_roots=left)
                self.show_page(self.now())
        self.add(roots, row(button("Add a folder", add), button("Remove", drop)))
        self.head("Drives")
        import filework
        ds = filework.drives()
        if not any(d["letter"] == "I" for d in ds):
            self.add(label("I:   not connected. It is allowed already and appears when it is plugged in.", "dim"))

        def drive(path, how):
            keep = lambda key: [r for r in appstate.get(key) if str(r).replace("\\", "/").upper() != path.upper()]
            appstate.put(file_roots=keep("file_roots") + ([path] if how == "change" else []), look_roots=keep("look_roots") + ([path] if how == "look" else []))
            self.say(f"{path} is now {dict(shut='closed', look='only for looking', change='open for looking and, after a yes, changing')[how]}.")
        for d in ds:
            p = d["path"]
            has = lambda rs: any(str(r).replace("\\", "/").upper() == p.upper() for r in rs)
            now = "change" if has(filesafe.roots()) else "look" if has(filesafe.look_roots()) else "shut"
            line = self.choice((("shut", "Closed"), ("look", "Look only"), ("change", "Look and change")), now, lambda v, p=p: drive(p, v))
            name = label(f"{d['letter']}:  {d['label']}", wrap=False)
            name.setMinimumWidth(190)
            line.insertWidget(0, name)
            self.add(line)
        c = QCheckBox("Allow every folder that Windows lets me use")
        c.setChecked(bool(appstate.get("file_full")))

        def full(on):
            if on and not self.ask("Allow every folder?", "He could then read and change files on all drives, also those of other programs. "
                                                          "Windows' own folders and your passwords stay closed. Allow it?"):
                c.blockSignals(True)
                c.setChecked(False)
                c.blockSignals(False)
                return
            appstate.put(file_full=on)
        c.toggled.connect(full)
        self.add(c, label("He always asks before he deletes, replaces or changes many files. Deleted and replaced files go to the Recycle Bin. "
                          "He never gets around the permissions of Windows.", "dim"))

    def _brain(self):
        import providers
        self.add(label("Up to three AI services think, research and write code. The first that answers is used. His voice always stays with Gemini Live. "
                       "Keys are stored encrypted for your Windows account. Without a key here he uses the two keys from the first setup.", "dim"))
        for i, p in enumerate(providers.load()):
            self.head(providers.ROLES[i])
            kind, name, url, key, model = QComboBox(), QLineEdit(p["name"]), QLineEdit(p["url"]), QLineEdit(), QLineEdit(p["models"].get("code", ""))
            for k, t in (("openrouter", "OpenRouter"), ("gemini", "Gemini"), ("other", "Other (OpenAI style)")):
                kind.addItem(t, k)
            kind.setCurrentIndex(kind.findData(p["kind"]))
            name.setPlaceholderText("Name")
            name.setMinimumWidth(140)
            url.setPlaceholderText("Address, like https://api.example.com/v1")
            key.setPlaceholderText("Key: " + ("saved" if p["key"] else "from the first setup" if p["kind"] != "other" else "none") + ". Type a new one to change it")
            key.setEchoMode(QLineEdit.EchoMode.Password)
            model.setPlaceholderText("Model for writing code; empty: he chooses a free one")
            on, paid, says = QCheckBox("Use it"), QCheckBox("Models that cost money are allowed"), label("", "dim")
            on.setChecked(p["on"])
            paid.setChecked(p["paid"])
            url.setVisible(p["kind"] == "other")
            kind.currentIndexChanged.connect(lambda _, url=url, kind=kind: url.setVisible(kind.currentData() == "other"))

            def ask_paid(yes, paid=paid):
                if yes and not self.ask("Allow models that cost money?", "The service can then charge your account there for every use. Allow it?"):
                    paid.setChecked(False)
            paid.toggled.connect(ask_paid)

            def keep(i=i, kind=kind, name=name, url=url, key=key, model=model, on=on, paid=paid, p=p, says=says):
                k = kind.currentData()
                models = {**p["models"], "code": model.text().strip()}
                new = dict(kind=k, name=name.text().strip() or kind.currentText().split(" (")[0], url=url.text().strip() if k == "other" else "", on=on.isChecked(),
                           paid=paid.isChecked(), models={a: b for a, b in models.items() if b})
                if key.text().strip():
                    new["key"] = key.text()
                elif k != p["kind"]:
                    new["key"] = ""
                try:
                    providers.save(i, **new)
                except ValueError as e:
                    return self.say(f"NOT done: {e}.")
                key.clear()
                look(i, says)

            def look(i=i, says=says):
                def show(text):
                    try:
                        says.setText(text)
                    except RuntimeError:  # another page is open
                        pass
                self.background(lambda: (lambda r: {True: "Works: ", None: "", False: "PROBLEM: "}[r[0]] + r[1])(providers.check(providers.load()[i])), show)
            buttons = [button("Save", keep), button("Check", look)] + (
                [button("Move up", lambda i=i: (providers.swap(i, i - 1), self.show_page(self.now())))] if i else [])
            self.add(row(kind, name, on, paid), url, key, model, row(*buttons), says)

    def _workflows(self):
        import workflows
        saved = workflows.load()
        self.head("Your workflows")
        box, steps = QListWidget(), QPlainTextEdit()
        box.addItems(list(saved))
        box.setFixedHeight(150)
        steps.setReadOnly(True)
        steps.setFixedHeight(120)
        box.currentTextChanged.connect(lambda n: steps.setPlainText(
            "\n".join(f"{i}. {s['about']}" for i, s in enumerate(saved.get(n, {}).get("steps", []), 1))))
        name, what = QLineEdit(), QLineEdit()
        name.setPlaceholderText("Name, like: editing workspace")
        what.setPlaceholderText("What it does, or what to change: open Chrome with YouTube, then the folder Downloads")
        again = lambda _: self.show_page(PAGES.index("Workflows"))

        def chosen(f):
            it = box.currentItem()
            self.say("Choose a workflow first.") if not it else f(it.text())

        def drop(n):
            if self.ask("Delete this workflow?", f"Delete '{n}'?"):
                self.background(lambda: workflows.delete(n), again)
        self.add(box, steps, row(
            button("Run", lambda: chosen(lambda n: self.background(lambda: workflows.run(n)))),
            button("Change", lambda: chosen(lambda n: self.background(lambda w=what.text(): workflows.tool("edit", n, w), again))),
            button("Delete", lambda: chosen(drop))))
        self.add(name, what, row(button("Save new", lambda: self.background(lambda n=name.text(), w=what.text(): workflows.create(n, w), again))))
        self.add(label("Running stops and asks before every step that sends, deletes or replaces something.", "dim"))

    def _missions(self):
        import missions
        self.head("Now")
        self.add(label(missions.status()))
        if missions.current():
            self.add(row(button("Open the checklist", lambda: self.ui.open_window("mission"))))
        self.head("History")
        for m in missions.history()[:25]:
            self.add(label(f"{m['start']}   {m['title']}, {m['state']}"))
            self.add(label("\n".join(f"   {MARKS.get(s['state'], ' ')} {s['about']}" for s in m["steps"]), "dim"))
        if not missions.history():
            self.add(label("No missions yet. Say, for example: prepare my editing workspace.", "dim"))

    def _system(self):
        import logs
        self.head("Check")
        out = QPlainTextEdit()
        out.setReadOnly(True)
        out.setMinimumHeight(170)

        def look():
            self.found = "\n".join(f"{'OK     ' if ok else 'off    ' if ok is None else 'PROBLEM'}  {n}: {t}" for n, ok, t in registry.check())
            return "Checked just now."

        def show(_):
            try:
                out.setPlainText(getattr(self, "found", ""))
            except RuntimeError:  # another page is open
                pass
        self.add(row(button("Check everything", lambda: self.background(look, show)), button("Test the camera", lambda: self.do("check_camera")),
                     button("Memory graph", lambda: self.do("open_memory_graph"))), out)
        self.tick("Keep past conversations for the memory graph, only on this PC", "keep_conversations")
        self.head("Logs")
        log = QPlainTextEdit("\n".join(logs.tail(150)))
        log.setReadOnly(True)
        log.setMinimumHeight(190)
        log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.add(log)
        log.verticalScrollBar().setValue(log.verticalScrollBar().maximum())


class MissionCard(Window):
    """The checklist of the mission that is going on, small and on top. A click on a button is the user's own answer."""
    TITLE, SIZE = "Mission", (420, 430)

    def __init__(self, ui):
        super().__init__(ui, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.title, self.note, self.steps = label("", "title"), label(""), QListWidget()
        self.steps.setWordWrap(True)
        self.steps.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.body.addWidget(self.title)
        self.body.addWidget(self.steps, 1)
        self.body.addWidget(self.note)
        self.buttons = {}
        import missions
        for name, text in (("approve", "Yes, go on"), ("pause", "Pause"), ("resume", "Resume"), ("retry", "Try again"), ("skip", "Skip"),
                           ("replan", "Plan differently"), ("cancel", "Cancel")):
            self.buttons[name] = button(text, lambda f=getattr(missions, name): self._press(f), "go" if name in ("approve", "resume") else "")
        self.body.addLayout(row(*(self.buttons[n] for n in ("approve", "pause", "resume", "retry"))))
        self.body.addLayout(row(*(self.buttons[n] for n in ("skip", "replan", "cancel"))))
        a = QApplication.primaryScreen().availableGeometry()
        self.move(a.right() - self.width() - 24, a.top() + 70)
        self.seen = None

    def _press(self, f):
        def work():
            try:
                said = str(f())
            except Exception as e:
                said = f"NOT done: {e}"
            if said.startswith("NOT done"):
                self.ui.on_window_thread(lambda: self.note.setText(said))
        threading.Thread(target=work, daemon=True).start()

    def open(self, *_):
        self.refresh()
        self.show()
        self.raise_()

    def refresh(self):
        import missions
        m = missions.last()
        if not m:
            return self.hide()
        state = m["state"]
        self.title.setText(m["title"])
        self.steps.clear()
        for s in m["steps"]:
            self.steps.addItem(f"{MARKS.get(s['state'], ' ')}  {s['about']}" + (f"\n     {s['result'][:110]}" if s["state"] == "failed" else ""))
        self.steps.setCurrentRow(min(m["at"], len(m["steps"]) - 1) if state in missions.OPEN else -1)
        self.note.setText({"planned": "Nothing has started. Shall I begin?", "running": "Running.", "paused": m["note"] or "Paused.",
                           "waiting": f"This needs your yes: {m['note']}", "stuck": "A step did not work."}.get(state, f"{state.capitalize()}."))
        use = {"planned": ("approve", "cancel"), "running": ("pause", "cancel"), "paused": ("resume", "skip", "cancel"),
               "waiting": ("approve", "skip", "cancel"), "stuck": ("retry", "skip", "replan", "cancel")}.get(state, ())
        for n, b in self.buttons.items():
            b.setVisible(n in use)
        if m["id"] != self.seen and state in missions.OPEN:  # a new one shows itself, once
            self.seen = m["id"]
            self.show()
