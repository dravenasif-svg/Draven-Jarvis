"""Abilities that were added later (plugins/<name>/): plugin.json says what it is, plugin.py does it. Jarvis's own files are
never changed for a new ability, so taking one away again is only removing its folder. Each plugin runs in its own process
(plugin_host.py), may write only into its data folder unless the user allowed more, and is started when it is first used."""
import json
import queue
import re
import shutil
import threading
import time
from pathlib import Path

import appstate
import logs
import registry
import sandbox

FOLDER, HOST = appstate.ROOT / "plugins", appstate.ROOT / "plugin_host.py"
OLD = FOLDER / ".old"
FREE = {"writes files", "deletes or moves files", "programs", "mouse and keyboard"}  # these need more than a low process
IDLE = 300
_hosts, _lock = {}, threading.RLock()


class Bad(RuntimeError):
    pass


# --- what there is ------------------------------------------------------------------------------------------------------
def load() -> list[dict]:
    out = []
    for f in sorted(FOLDER.glob("*/plugin.json")):
        if f.parent.name.startswith("."):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out.append({**d, "name": f.parent.name})
        except (OSError, ValueError) as e:
            logs.error(f"plugin {f.parent.name}: {e}")
    return out


def get(name: str) -> dict | None:
    low = str(name or "").lower().strip()
    return next((p for p in load() if low and low in (p["name"], p.get("title", "").lower())), None) or next(
        (p for p in load() if low and low in f"{p['name']} {p.get('title', '')}".lower()), None)


def _write(p: dict, **new) -> None:
    f = FOLDER / p["name"] / "plugin.json"
    appstate.write_json(f, {**json.loads(f.read_text(encoding="utf-8")), **new})


def declarations() -> list[dict]:
    return [dict(name=t["name"], description=t["description"], parameters=t["parameters"]) for p in load() if p.get("on", True) for t in p["tools"]]


def owner(tool: str) -> dict | None:
    return next((p for p in load() if p.get("on", True) and any(t["name"] == tool for t in p["tools"])), None)


def asks(tool: str) -> str:
    """What the user has to say yes to before this tool runs."""
    p = owner(tool)
    if not p:
        return ""
    t = next(t for t in p["tools"] if t["name"] == tool)
    return t.get("confirm") or (f"let {p['title']} run {tool.replace('_', ' ')}; it can delete or move files"
                                if "deletes or moves files" in p.get("wants", []) else "")


def knowledge() -> str:
    rows = [p for p in load() if p.get("on", True)]
    return "".join(f"- Added ability '{p['title']}' ({', '.join(t['name'] for t in p['tools'])}): {p['about']} {p.get('notes', '')}\n" for p in rows)


# --- checking a new one --------------------------------------------------------------------------------------------------
def fit(tools, taken: set) -> list[dict]:
    """The tools of a plugin in the form the voice model needs. Raises Bad with the reason."""
    if not isinstance(tools, list) or not 1 <= len(tools) <= 8:
        raise Bad("TOOLS has to be a list of 1 to 8 tools")
    out = []
    for t in tools:
        n = str((t or {}).get("name", "")) if isinstance(t, dict) else ""
        if not re.fullmatch(r"[a-z][a-z0-9_]{2,39}", n):
            raise Bad(f"'{n}' is no good tool name: small letters, digits and _ only")
        if n in taken:
            raise Bad(f"there is already a tool called {n}")
        taken = taken | {n}
        d = str(t.get("description", "")).strip()
        if not 15 <= len(d) <= 900:
            raise Bad(f"the description of {n} has to say when to use it, in 15 to 900 letters")
        props = (t.get("parameters") or {}).get("properties") or {}
        clean = {}
        for k, v in props.items():
            kind = str((v or {}).get("type", "string")).upper()
            if kind not in ("STRING", "INTEGER", "NUMBER", "BOOLEAN"):
                raise Bad(f"parameter {k} of {n} has the type {kind}; use STRING, INTEGER, NUMBER or BOOLEAN")
            clean[k] = {"type": kind, "description": str(v.get("description", k))[:300]}
            if v.get("enum") and kind == "STRING":
                clean[k]["enum"] = [str(x) for x in v["enum"]]
        need = [k for k in (t.get("parameters") or {}).get("required") or [] if k in clean]
        out.append(dict(name=n, description=d, parameters=dict(type="OBJECT", properties=clean, required=need), confirm=str(t.get("confirm") or "")[:160]))
    return out


def describe(folder: Path, cwd: Path) -> dict:
    """Start the plugin once, in the sandbox, and ask what it offers."""
    _, out = sandbox.run([sandbox.PYTHON, "-s", HOST, folder, "--describe"], cwd, 25)
    line = next((x[3:] for x in out.split("\n") if x.startswith("\x1eJ ")), None)
    if not line:
        raise Bad("it did not start: " + out[-300:])
    d = json.loads(line)
    if not d["ready"]:
        raise Bad("it did not start: " + d["error"])
    return d


# --- putting in and taking out ----------------------------------------------------------------------------------------------
def _shelf(name: str) -> Path:
    """A free place for an old version; the time in its name is only exact to a second."""
    while (to := OLD / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}").exists():
        time.sleep(0.2)
    return to


def install(source: Path, name: str) -> dict:
    """Copy a finished plugin in. The version before is kept and comes back if the new one does not answer."""
    to, data = FOLDER / name, FOLDER / name / "data"
    stop(name)
    OLD.mkdir(parents=True, exist_ok=True)
    before = None
    if to.exists():
        before = _shelf(name)
        shutil.copytree(to, before)
        for f in to.iterdir():
            if f.name != "data":
                shutil.rmtree(f) if f.is_dir() else f.unlink()
    shutil.copytree(source, to, dirs_exist_ok=True, ignore=shutil.ignore_patterns("tmp", "data", "__pycache__", ".git"))
    data.mkdir(exist_ok=True)
    try:
        if ping(name) != "pong":
            raise Bad("it did not answer")
    except Exception as e:
        stop(name)
        shutil.rmtree(to, ignore_errors=True)
        if before:
            shutil.copytree(before, to, dirs_exist_ok=True)  # Windows may hold the emptied folder a moment longer
        raise Bad(f"it did not start in its place, so {'the version before is back' if before else 'it was taken out again'}: {e}")
    changed()
    return get(name)


def remove(name: str) -> str:
    p = get(name)
    if not p:
        return f"NOT done: there is no added ability called {name}."
    stop(p["name"])
    OLD.mkdir(parents=True, exist_ok=True)
    shutil.move(FOLDER / p["name"], _shelf(p["name"]))
    changed()
    return f"{p['title']} is taken out. It can be put back in the Workshop."


def olds() -> list[Path]:
    return sorted((f for f in OLD.glob("*-*") if (f / "plugin.json").exists()), key=lambda f: f.name[-15:], reverse=True)


def restore(folder: str) -> str:
    f = next((o for o in olds() if o.name == folder or o.name[:-16] == (get(folder) or {}).get("name", folder)), None)
    if not f:
        return f"NOT done: no older version of {folder} is kept."
    p = install(f, f.name[:-16])
    return f"{p['title']} is back, as it was on {f.name[-15:-7]}."


def turn(name: str, on: bool) -> str:
    p = get(name)
    if not p:
        return f"NOT done: there is no added ability called {name}."
    _write(p, on=on)
    if not on:
        stop(p["name"])
    changed()
    return f"{p['title']} is {'on' if on else 'off'}."


def changed() -> None:
    """The list of abilities changed: checks, windows and the voice have to know."""
    sign_in()
    if registry.live:
        registry.live.switch("abilities", "")
    if registry.ui:
        registry.ui.refresh_work()


def sign_in() -> None:
    for k in [k for k in registry.STATUS if k.startswith("ability ")]:
        del registry.STATUS[k]
    for p in load():
        registry.STATUS["ability " + p["title"].lower()] = lambda p=p: (
            (None, "switched off") if not p.get("on", True) else (ping(p["name"]) == "pong", f"answers; {p.get('tested', 'not tested')}"))


# --- running -------------------------------------------------------------------------------------------------------------------
class _Host:
    def __init__(self, p):
        folder = FOLDER / p["name"]
        self.name, self.n, self.used, self.lock, self.said = p["name"], 0, time.time(), threading.Lock(), queue.Queue()
        self.stay = bool(p.get("background"))
        self.run = sandbox.Run([sandbox.PYTHON, "-s", HOST, folder], folder / "data", low=not FREE & set(p.get("wants", [])), memory=700)
        threading.Thread(target=self._read, daemon=True).start()
        first = self._next(20)
        if not first.get("ready"):
            self.run.kill()
            raise Bad(first.get("error") or "it did not start")

    def _read(self):
        for line in self.run.stdout:
            if line.startswith("\x1eJ "):
                self.said.put(json.loads(line[3:]))
            elif line.strip():
                logs.add(f"plugin {self.name}: {line.strip()[:300]}")
        self.said.put({"error": "it ended", "end": True})

    def _next(self, seconds):
        try:
            return self.said.get(timeout=seconds)
        except queue.Empty:
            return {"error": f"no answer in {seconds} seconds", "end": True}

    def call(self, tool, args, seconds):
        with self.lock:
            self.n, self.used = self.n + 1, time.time()
            self.run.send(json.dumps(dict(id=self.n, tool=tool, args=args)))
            end = time.time() + seconds
            while True:
                d = self._next(max(0.1, end - time.time()))
                if d.get("end"):
                    self.run.kill()
                    raise Bad(d["error"])
                if d.get("id") == self.n:
                    self.used = time.time()
                    if "error" in d:
                        raise Bad(d["error"])
                    return d["result"]


def _host(name) -> _Host:
    with _lock:
        h = _hosts.get(name)
        if h and h.run.alive():
            return h
        p = get(name)
        if not p:
            raise Bad(f"there is no ability called {name}")
        h = _hosts[name] = _Host(p)
        if len(_hosts) == 1 or not any(t.name == "plugins" for t in threading.enumerate()):
            threading.Thread(target=_tidy, name="plugins", daemon=True).start()
        return h


def _tidy():
    """End the ones that are not used, so they take no memory."""
    while _hosts:
        time.sleep(20)
        with _lock:
            for n, h in list(_hosts.items()):
                if not h.run.alive() or not h.stay and time.time() - h.used > IDLE and not h.lock.locked():
                    h.run.kill()
                    del _hosts[n]


def ping(name: str) -> str:
    return _host(name).call("", {}, 15)


def call(tool: str, args: dict, seconds=60) -> str:
    p = owner(tool)
    try:
        return _host(p["name"]).call(tool, args, seconds) or "Done."
    except Exception as e:
        return f"NOT done: {p['title']} had a fault: {e}"


def stop(name: str = "") -> None:
    with _lock:
        for n in [name] if name else list(_hosts):
            h = _hosts.pop(n, None)
            if h:
                h.run.kill()
                for _ in range(40):  # until Windows has let go of its folder
                    if not h.run.alive():
                        break
                    time.sleep(0.05)


def begin() -> None:
    """When Jarvis is awake: checks for all, and those that watch something in the background start now."""
    sign_in()

    def work():
        for p in load():
            if p.get("on", True) and p.get("background"):
                try:
                    _host(p["name"])
                except Exception as e:
                    logs.error(f"plugin {p['name']}: {e}")
    threading.Thread(target=work, daemon=True).start()
