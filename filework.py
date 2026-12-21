"""Looking at drives and folders for the File Workspace and the voice. It only reads; every change goes through
actions/file_controller.py. Big scans go folder by folder, are kept, and only what changed is scanned again."""
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import appstate
import engine
import filesafe

STORE = appstate.ROOT / "config" / "file_index.json"
KINDS = {
    "videos": "mp4;mkv;mov;avi;webm;wmv;m4v;flv;mpg;mpeg;3gp",
    "pictures": "jpg;jpeg;png;gif;bmp;webp;svg;ico;heic;tif;tiff;psd;raw;avif",
    "music": "mp3;wav;flac;aac;ogg;wma;m4a;opus;mid",
    "documents": "pdf;doc;docx;txt;md;rtf;odt;xls;xlsx;csv;ppt;pptx;epub",
    "archives": "zip;rar;7z;tar;gz;iso;cab",
    "programs": "exe;msi;bat;cmd;ps1;apk;dll",
    "code": "py;js;ts;tsx;jsx;html;css;json;rs;c;cpp;h;cs;java;lua;go;php;xml;yml;yaml;toml",
}
WORDS = {"video": "videos", "movies": "videos", "clips": "videos", "picture": "pictures", "photos": "pictures", "images": "pictures",
         "image": "pictures", "songs": "music", "audio": "music", "document": "documents", "zip": "archives", "apps": "programs"}
KEEP, FRESH = 86400, 600  # seconds a result is shown; and is good enough when a refresh is asked for
_lock = threading.RLock()
_index = None      # root -> part -> result of engine.scan with "at"
_dirty = set()     # (root, part) that changed since
_watch = {}


class No(Exception):
    """Why it cannot be shown, in words for the user."""


def size(n: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u in ("B", "KB") else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.2f} TB"


def kind(word: str) -> str:
    """'video' or '.mp4' -> the endings; '' for everything."""
    w = str(word or "").lower().strip(" .")
    w = WORDS.get(w, w)
    return KINDS.get(w) or ("" if w in ("", "all", "any", "everything", "files", "file", "all files") else w)


# --- places ------------------------------------------------------------------------------------------------------
def drives() -> list[dict]:
    import win32api
    import win32file
    out = []
    for d in win32api.GetLogicalDriveStrings().split("\0"):
        if not d:
            continue
        what = {2: "removable", 3: "drive", 4: "network", 5: "disc"}.get(win32file.GetDriveType(d), "other")
        r = dict(path=d[0].upper() + ":/", letter=d[0].upper(), what=what, label="", total=0, free=0, ready=False)
        try:
            u = shutil.disk_usage(d)
            r.update(total=u.total, free=u.free, ready=True, label=win32api.GetVolumeInformation(d)[0])
        except Exception:  # an empty card reader, a drive that is locked
            pass
        r["open"] = not filesafe.refusal(Path(r["path"]), False)
        out.append(r)
    return out


def allowed(p: Path) -> Path:
    """The path if it is there and may be looked at; says why not in plain words."""
    p = Path(os.path.abspath(p))
    if p.drive and not p.drive.startswith("\\\\") and not os.path.exists(p.anchor):
        have = ", ".join(d["letter"] for d in drives() if d["ready"])
        raise No(f"drive {p.drive[0].upper()} is not connected. Connected: {have}")
    no = filesafe.refusal(p, False)
    if no:
        raise No(no)
    if not os.path.lexists(p):
        raise No(f"there is no {p}")
    return p


def start() -> Path:
    """Where the workspace opens: drive I if it is there, else the first folder he may use."""
    for p in [Path("I:/")] + filesafe.roots() + filesafe.look_roots():
        try:
            return allowed(p)
        except No:
            pass
    raise No("no folder is allowed. Add one in Settings, Files")


def place(words: str, near: Path | None = None) -> Path:
    """A path, a drive, or just the name of a folder ('CLIPFARM'), which is then looked for."""
    raw = str(words or "").strip().strip('"')
    if not raw:
        return start()
    low = raw.lower().removeprefix("the ").removesuffix(" folder").strip()
    if len(low) == 1 and low.isalpha():
        low += ":"
    p = filesafe.resolve(low if low in filesafe.shortcuts() or low.endswith(":") or "drive" in low else raw)
    if any(c in low for c in ":/\\") or low in filesafe.shortcuts() or p == Path(p.anchor):
        return allowed(p)
    flat = lambda s: "".join(c for c in s.lower() if c.isalnum())
    want, seen = flat(low), []
    for top in ([near] if near else []) + filesafe.roots() + filesafe.look_roots() + list(filesafe.shortcuts().values()):
        if top in seen or not top.is_dir() or filesafe.refusal(top, False):
            continue
        seen.append(top)
        try:
            for it in os.scandir(top):
                if it.is_dir() and flat(it.name) == want:
                    return allowed(Path(it.path))
        except OSError:
            pass
    word = max(low.split() or [low], key=len)
    for top in seen:
        hits = [h for h in engine.find(str(top), word, "", 300) if flat(os.path.basename(h)) == want and os.path.isdir(h)]
        if hits:
            return allowed(Path(min(hits, key=len)))
    raise No(f"I found no folder called {raw} in the places I may look at")


_seen = {}


def listing(p: Path, again=False) -> list[tuple]:
    """[(name, is folder, size, changed)], folders first. Read again only if the folder changed or after 20 seconds."""
    p = allowed(p)
    try:
        at = p.stat().st_mtime_ns
        old = _seen.get(str(p))
        if old and not again and old[0] == at and time.time() - old[1] < 20:
            return old[2]
        rows = []
        with os.scandir(p) as items:
            for it in items:
                try:
                    st = it.stat(follow_symlinks=False)
                    if st.st_file_attributes & 6 == 6:  # hidden files of Windows itself
                        continue
                    rows.append((it.name, it.is_dir(), st.st_size, st.st_mtime))
                except OSError:
                    rows.append((it.name, False, 0, 0))
    except PermissionError:
        raise No(f"Windows does not let me into {p}")
    except NotADirectoryError:
        raise No(f"{p} is a file, not a folder")
    except OSError as e:
        raise No(f"{p} cannot be read: {e.strerror or e}")
    rows.sort(key=lambda r: (not r[1], r[0].lower()))
    if len(_seen) > 60:
        _seen.clear()
    _seen[str(p)] = (at, time.time(), rows)
    return rows


# --- whole drives ------------------------------------------------------------------------------------------------
def _load() -> dict:
    global _index
    with _lock:
        if _index is None:
            try:
                _index = json.loads(STORE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                _index = {}
        return _index


def _parts(root: Path) -> list[str]:
    return [n for n, folder, *_ in listing(root) if folder and not (root / n).is_symlink() and not (root / n).is_junction()]


def scan(root: Path, tell=None, stop: engine.Stop | None = None, refresh=False) -> dict:
    """dict(files, bytes, kinds, folders {name: bytes}, top, at, done). tell(the same so far, part, of parts) after each folder."""
    root, stop = allowed(root), stop or engine.Stop()
    key, index = os.path.normcase(root), _load()
    old, names, now = index.get(key, {}), _parts(root), time.time()
    new, looked, told = {}, 0, 0.0
    for i, name in enumerate(names):
        r = old.get(name)
        age = now - r["at"] if r else 1e9
        with _lock:
            changed = (key, name) in _dirty
        if not r or age > KEEP or refresh and (changed or age > FRESH and key not in _watch):
            with _lock:
                _dirty.discard((key, name))
            r = dict(engine.scan(str(root / name), n=60, stop=stop), at=time.time())
            if stop.value:
                new.update({n: old[n] for n in names[i:] if n in old})
                break
            looked += 1
        new[name] = r
        if tell and looked and time.time() - told > 0.4:
            told = time.time()
            tell(_sum(root, new, False), i + 1, len(names))
    if looked:
        with _lock:
            index[key] = new
            for k in sorted(index, key=lambda k: max((p["at"] for p in index[k].values()), default=0))[:-12]:
                del index[k]
            appstate.write_json(STORE, index)
    return _sum(root, new, not stop.value)


def _sum(root, parts, done) -> dict:
    s = dict(files=0, bytes=0, denied=0, kinds={}, folders={}, top=[], done=done,
             at=min((p["at"] for p in parts.values()), default=time.time()))
    for n, p in parts.items():
        s["files"] += p["files"]
        s["bytes"] += p["bytes"]
        s["denied"] += p["denied"]
        s["folders"][n] = p["bytes"]
        for e, (c, b) in p["kinds"].items():
            k = s["kinds"].setdefault(e, [0, 0])
            k[0], k[1] = k[0] + c, k[1] + b
        s["top"] += [tuple(t) for t in p["top"]]
    for n, folder, b, at in listing(root):  # the files that lie directly in it
        if not folder:
            k = s["kinds"].setdefault(n.rpartition(".")[2].lower() if "." in n else "", [0, 0])
            k[0], k[1] = k[0] + 1, k[1] + b
            s["files"] += 1
            s["bytes"] += b
            s["top"].append((b, int(at), str(root / n)))
    s["top"] = [t for t in sorted(s["top"], reverse=True)[:120] if os.path.exists(t[2]) and not filesafe.refusal(Path(t[2]), False)][:60]
    return s


def by_kind(s: dict) -> list[tuple[str, int, int]]:
    """[(videos, count, bytes)], the biggest first."""
    out, of = {}, {e: k for k, es in KINDS.items() for e in es.split(";")}
    for e, (c, b) in s["kinds"].items():
        k = out.setdefault(of.get(e, "other"), [0, 0])
        k[0], k[1] = k[0] + c, k[1] + b
    return sorted(((k, c, b) for k, (c, b) in out.items()), key=lambda r: -r[2])


def search(root: Path, name="", what="", by_date=True, n=300, stop=None) -> list[tuple]:
    """[(size, changed, path)] of files, the newest or biggest first."""
    s = engine.scan(str(allowed(root)), str(name).lower(), kind(what), True, by_date, n, stop)
    return [t for t in s["top"] if not filesafe.refusal(Path(t[2]), False)]


def watch(root: Path) -> None:
    """While the workspace shows a place, Windows tells which folders in it change: only those are scanned again."""
    key = os.path.normcase(root)
    if key in _watch:
        return
    unwatch()
    import win32con
    import win32file
    try:
        h = win32file.CreateFileW(str(root), 1, 7, None, win32con.OPEN_EXISTING, win32con.FILE_FLAG_BACKUP_SEMANTICS, None)
    except Exception:
        return  # a network drive may not offer it; then the age of the result decides
    _watch[key] = h

    def work():
        while _watch.get(key) is h:
            try:
                changes = win32file.ReadDirectoryChangesW(h, 65536, True, 1 | 2 | 8, None, None)
            except Exception:
                break
            with _lock:
                if changes:
                    _dirty.update((key, name.split("\\")[0]) for _, name in changes)
                else:  # too many at once for Windows to list: everything counts as changed
                    _dirty.update((key, n) for n in _load().get(key, {}))
            time.sleep(0.5)
        if _watch.get(key) is h:
            _watch.pop(key)
        h.Close()
    threading.Thread(target=work, daemon=True).start()


def unwatch() -> None:
    import ctypes
    for key, h in list(_watch.items()):
        _watch.pop(key, None)
        ctypes.windll.kernel32.CancelIoEx(ctypes.c_void_p(int(h)), None)


# --- one file ------------------------------------------------------------------------------------------------------
PICTURES = {"jpg", "jpeg", "png", "gif", "bmp", "webp", "ico", "svg"}
NOT_TEXT = {e for k in ("videos", "pictures", "music", "archives", "programs") for e in KINDS[k].split(";")} - {"bat", "cmd", "ps1", "svg"}


def about(p: Path) -> dict:
    """What Windows knows about it, and the text if it is a text file. Nothing is started."""
    p = allowed(p)
    try:
        st = p.stat()
    except OSError as e:
        raise No(f"Windows does not let me read {p.name}: {e.strerror or e}")
    ext = p.suffix.lower().lstrip(".")
    d = dict(path=p, name=p.name, folder=p.is_dir(), ext=ext, size=st.st_size, changed=st.st_mtime, made=st.st_ctime, text=None,
             picture=ext in PICTURES and st.st_size < 60 << 20, whole=False, away=bool(st.st_file_attributes & 0x400000))
    if d["away"]:  # it lies only in OneDrive: reading would download it
        d["picture"] = False
    elif not d["folder"] and not d["picture"] and ext not in NOT_TEXT:
        try:
            with open(p, "rb") as f:
                raw = f.read(200_000)
        except OSError as e:
            raise No(f"Windows does not let me read {p.name}: {e.strerror or e}")
        if b"\0" not in raw[:4000]:
            d["text"] = raw.decode("utf-8", "replace")
            d["whole"] = len(raw) == st.st_size and "\ufffd" not in d["text"]
    return d


# --- the voice -------------------------------------------------------------------------------------------------------
_running = {}


def shared(root: Path, tell=None, refresh=False) -> dict:
    """One scan at a time for a place: voice and window wait for the same one."""
    key = os.path.normcase(root)
    with _lock:
        job = _running.get(key)
        mine = job is None
        if mine:
            job = _running[key] = dict(end=threading.Event(), stop=engine.Stop(), tell=[], out=None, error=None)
        if tell:
            job["tell"].append(tell)
    if mine:
        try:
            job["out"] = scan(root, lambda *a: [t(*a) for t in list(job["tell"])], job["stop"], refresh)
        except Exception as e:
            job["error"] = e
        finally:
            with _lock:
                _running.pop(key, None)
            job["end"].set()
    job["end"].wait()
    if job["error"]:
        raise job["error"]
    return job["out"]


def halt() -> None:
    with _lock:
        for j in _running.values():
            j["stop"].value = 1


def _within(p, seconds):
    """The scan if it is ready in time; otherwise it goes on in the workspace."""
    out = []

    def work():
        try:
            out.append(shared(p))
        except Exception as e:
            out.append(e)
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(seconds)
    if out and isinstance(out[0], Exception):
        raise out[0]
    return out[0] if out and out[0]["done"] else None


def _words(s: dict) -> str:
    top = sorted(s["folders"].items(), key=lambda f: -f[1])[:6]
    return (f"{s['files']} files, {size(s['bytes'])}, counted at {time.strftime('%H:%M', time.localtime(s['at']))}. Biggest folders: "
            + ", ".join(f"{n} {size(b)}" for n, b in top) + ". By type: " + ", ".join(f"{k} {size(b)}" for k, _, b in by_kind(s)[:5])
            + (f". {s['denied']} folders are closed by Windows" if s["denied"] else ""))


def tool(action: str, path: str = "", name: str = "", what: str = "", ui=None) -> str:
    """Looks, shows it in the workspace, and says it in words."""
    win = (lambda *a: ui.open_window("files", *a)) if ui else (lambda *a: None)
    near = ui._extra["files"].here if ui and "files" in ui._extra else None
    wait = "I am still counting. It appears in the file workspace; ask me again in a minute."
    try:
        if action == "close":
            if ui:
                ui.on_window_thread(lambda: ui.window("files").close())
            return "The file workspace is closed."
        p = near if near and not path and action != "open" else place(path, near)
        if action == "explorer":  # only when the user asked for Windows Explorer by name
            subprocess.Popen(f'explorer /select,"{p}"' if p.is_file() else f'explorer "{p}"')
            return f"Windows Explorer shows {p}."
        if p.is_file():
            win("go", p.parent, p.name)
            return f"Shown: {p}, {size(p.stat().st_size)}."
        if action in ("open", "inspect"):
            rows = listing(p)
            text = f"The file workspace shows {p}: {sum(r[1] for r in rows)} folders and {sum(not r[1] for r in rows)} files: " \
                   + ", ".join(r[0] for r in rows[:15]) + ("..." if len(rows) > 15 else "")
            if action == "open":
                win("go", p)
                return text
            u = shutil.disk_usage(p)
            win("storage", p)
            s = _within(p, 12)
            return text + f". The drive holds {size(u.total)}, {size(u.free)} are free. " + (_words(s) if s else wait)
        if action == "storage":
            win("storage", p)
            s = _within(p, 20)
            return _words(s) if s else wait
        if action == "largest" and not kind(what):
            win("largest", p)
            s = _within(p, 20)
            return f"Largest files in {p}: " + "; ".join(
                f"{Path(f).name}, {size(b)}, in {Path(f).parent}" for b, _, f in s["top"][:8]) if s else wait
        if action in ("find", "largest"):
            newest = action == "find"
            win("find", p, name, what, newest)
            rows = search(p, name, what, newest, 60)
            if not rows:
                return f"NOT found: nothing in {p} fits."
            return f"{'More than ' if len(rows) == 60 else ''}{len(rows)} found in {p}, {'newest' if newest else 'largest'} first: " + "; ".join(
                f"{Path(f).name}, {size(b)}, in {Path(f).parent}" for b, _, f in rows[:8])
        return "NOT done: I can open, inspect, find, largest, storage, explorer and close."
    except No as e:
        return f"NOT done: {e}."
