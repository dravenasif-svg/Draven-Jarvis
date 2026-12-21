"""Jarvis's heavy small jobs: Rust when rust/ was built (bin/jarvis_engine.dll), else the same in Python."""
import collections
import ctypes as C
import os
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DLL = ROOT / "bin" / "jarvis_engine.dll"
VERSION = 4
rust = None
_why = "not built (run rust/build.bat); the Python version is used"


class _Heard(C.Structure):
    _fields_ = [("open", C.c_int), ("claps", C.c_int), ("level", C.c_float), ("floor", C.c_float)]


def _load():
    global rust, _why
    if os.environ.get("JARVIS_NO_RUST"):
        _why = "switched off; the Python version is used"
        return
    if not DLL.exists():
        return
    try:
        d = C.CDLL(str(DLL))
        if d.je_version() != VERSION:
            _why = "an old build; run rust/build.bat again. The Python version is used"
            return
        d.je_ear_new.restype, d.je_ear_new.argtypes = C.c_void_p, [C.c_float]
        d.je_ear_free.argtypes = [C.c_void_p]
        d.je_ear_feed.argtypes = [C.c_void_p, C.c_char_p, C.c_size_t, C.c_float, C.c_float, C.POINTER(_Heard)]
        for f in (d.je_find, d.je_grep):
            f.restype = C.c_ssize_t
            f.argtypes = [C.c_char_p] * 3 + [C.c_size_t, C.c_void_p, C.c_size_t]
        d.je_scan.restype = C.c_ssize_t
        d.je_scan.argtypes = [C.c_char_p] * 3 + [C.c_int, C.c_int, C.c_size_t, C.c_void_p, C.c_void_p, C.c_size_t]
        rust, _why = d, "running"
    except (OSError, AttributeError) as e:
        _why = f"could not be loaded ({e}); the Python version is used"


_load()


def about() -> str:
    return _why


# --- microphone gate and claps: see rust/src/lib.rs, which this follows line by line ----------------------------
class PyEar:
    def __init__(self, floor=0.0):
        self.floor, self.hold, self.prev = max(floor, 4.0), 0, 0.0
        self.hf1 = self.hf2 = 1.0
        self.hit, self.clock, self.claps = None, 0, collections.deque()

    def feed(self, data: bytes, loud: float, sharp: float):
        import numpy as np
        x = np.frombuffer(data, np.int16).astype(np.float32)
        d = np.diff(x, prepend=self.prev)
        self.prev = float(x[-1]) if len(x) else self.prev
        n = len(x) // 80 * 80
        e = (x[:n].reshape(-1, 80) ** 2).mean(1) if n else np.zeros(1, np.float32)
        h = (d[:n].reshape(-1, 80) ** 2).mean(1) + 1 if n else np.ones(1, np.float32)
        rms = np.sqrt(e)
        pairs = 0
        for r, hf, a in zip(rms.tolist(), h.tolist(), (e + 1).tolist()):
            self.clock += 1
            pairs += self._clap(r, hf, a, sharp)
        level = float(rms.mean())
        self.floor = max(self.floor + (level - self.floor) * (0.25 if level < self.floor else 0.004), 4.0)
        self.hold = 18 if float(rms.max()) > self.floor * loud + 6 else max(self.hold - 1, 0)
        return self.hold > 0, pairs, level, self.floor

    def _clap(self, rms, hf, everything, sharp):
        done = False
        if self.hit:
            h = self.hit
            h[2] -= 1
            if self.clock - h[0] <= 2:
                h[1] = max(h[1], hf)
            if h[2] < 6:
                h[3] = max(h[3], hf)
            if h[2] == 0:
                self.hit = None
                if h[3] < h[1] * 0.12:
                    done = self._pair(h[0])
                else:
                    self.claps.clear()
        elif hf > max(self.hf2, 20.0) * sharp and rms > self.floor * 6 + 250 and hf > everything * 0.35:
            self.hit = [self.clock, hf, 20, 0.0]
        self.hf2, self.hf1 = self.hf1, hf
        return done

    def _pair(self, at):
        while self.claps and at - self.claps[0] > 180:
            self.claps.popleft()
        gap = at - self.claps[-1] if self.claps else 0
        self.claps.append(at)
        return 26 <= gap <= 160 and len(self.claps) == 2


class RustEar:
    def __init__(self, floor=0.0):
        self.h, self.out = rust.je_ear_new(floor), _Heard()

    def feed(self, data: bytes, loud: float, sharp: float):
        o = self.out
        if rust.je_ear_feed(self.h, data, len(data) // 2, loud, sharp, C.byref(o)):
            raise RuntimeError("rust engine: sound check failed")
        return bool(o.open), o.claps, o.level, o.floor

    def __del__(self):
        if rust and self.h:
            rust.je_ear_free(self.h)
            self.h = None


def Ear(floor: float = 0.0):
    """feed(16 kHz sound, loud, sharp) -> (worth listening, pairs of claps that just ended, level, room noise)"""
    return RustEar(floor) if rust else PyEar(floor)


# --- files -------------------------------------------------------------------------------------------------------
SKIP = {"node_modules", ".git", "__pycache__", ".venv", "venv", "appdata", "$recycle.bin", ".cache", "target"}
TEXT = {"txt", "md", "csv", "tsv", "json", "html", "css", "js", "ts", "tsx", "py", "xml", "yml", "yaml", "ini", "cfg", "log",
        "srt", "bat", "ps1", "rs", "c", "cpp", "h", "java", "lua", "toml"}
_buf_lock = threading.Lock()


def _ask(f, root, what, ext, n) -> list[str] | None:
    if not rust or "\0" in root + what + ext:
        return None
    cap = 1 << 19
    with _buf_lock:
        out = C.create_string_buffer(cap)
        got = f(root.encode(), what.encode(), ext.encode(), n, out, cap)
        return out.raw[:got].decode("utf-8", "replace").splitlines() if got >= 0 else None


def _walk(root):
    for top, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP]
        yield top, dirs, files


def py_find(root, name, ext, n):
    out, name, ext = [], name.lower(), ext.lower()
    for top, dirs, files in _walk(root):
        for f in ([] if ext else dirs) + files:
            if name in f.lower() and f.lower().endswith(ext):
                out.append(os.path.join(top, f))
                if len(out) >= n:
                    return out
    return out


def py_grep(root, what, ext, n):
    out, what, ext = [], what.lower(), ext.lower()
    for top, _, files in _walk(root):
        for f in files:
            if not (f.lower().endswith(ext) if ext else f.lower().rpartition(".")[2] in TEXT and "." in f):
                continue
            p, here = os.path.join(top, f), 0
            try:
                if os.path.getsize(p) > 4 << 20:
                    continue
                with open(p, encoding="utf-8", errors="replace") as h:
                    for i, line in enumerate(h, 1):
                        if what in line.lower():
                            out.append((p, i, line.strip()[:160].replace("\t", " ")))
                            here += 1
                            if len(out) >= n:
                                return out
                            if here == 3:
                                break
            except OSError:
                pass
    return out


class Stop(C.c_int):
    """stop.value = 1 ends a scan early, from any thread."""


def py_scan(root, name, exts, skip, by_date, n, stop):
    s = dict(files=0, bytes=0, dirs=0, denied=0, kinds={}, top=[])
    todo, name, want = [root], name.lower(), {e for e in exts.lower().split(";") if e}
    while todo and not stop.value:
        try:
            with os.scandir(todo.pop()) as items:
                for it in items:
                    if it.is_symlink() or it.is_junction():
                        continue
                    low = it.name.lower()
                    if it.is_dir():
                        if not skip or low not in SKIP:
                            s["dirs"] += 1
                            todo.append(it.path)
                        continue
                    try:
                        st = it.stat()
                    except OSError:
                        continue
                    ext = low.rpartition(".")[2] if "." in low else ""
                    k = s["kinds"].setdefault(ext if len(ext) <= 10 else "", [0, 0])
                    k[0], k[1] = k[0] + 1, k[1] + st.st_size
                    s["files"] += 1
                    s["bytes"] += st.st_size
                    if name in low and (not want or ext in want):
                        s["top"].append((st.st_size, int(st.st_mtime), it.path))
        except OSError:
            s["denied"] += 1
        time.sleep(0)  # let the sound go first
        if len(s["top"]) > n * 4 + 64:
            s["top"] = sorted(s["top"], key=lambda f: (f[by_date], f[not by_date], f[2]), reverse=True)[:n]
    s["top"] = sorted(s["top"], key=lambda f: (f[by_date], f[not by_date], f[2]), reverse=True)[:n]
    s["kinds"] = dict(sorted(s["kinds"].items(), key=lambda k: (-k[1][1], k[0]))[:60])
    return s


def scan(root: str, name: str = "", exts: str = "", skip=False, by_date=False, n: int = 60, stop: Stop | None = None) -> dict:
    """Totals of a folder and its first n files by size or date: dict(files, bytes, dirs, denied, kinds, top)."""
    stop = stop or Stop()
    if not rust or "\0" in root + name + exts:
        return py_scan(root, name, exts, skip, by_date, n, stop)
    cap = 4096 + n * 900
    out = C.create_string_buffer(cap)
    got = rust.je_scan(root.encode(), name.encode(), exts.encode(), skip, by_date, n, C.addressof(stop), out, cap)
    if got < 0:
        return py_scan(root, name, exts, skip, by_date, n, stop)
    rows = [r.split("\t") for r in out.raw[:got].decode("utf-8", "replace").split("\n") if r]
    s = dict(zip(("files", "bytes", "dirs", "denied"), map(int, rows[0])))
    s["kinds"] = {r[1]: [int(r[2]), int(r[3])] for r in rows if r[0] == "k"}
    s["top"] = [(int(r[1]), int(r[2]), r[3]) for r in rows if r[0] == "f"]
    return s


def find(root: str, name: str, ext: str = "", n: int = 20) -> list[str]:
    got = _ask(rust.je_find, root, name, ext, n) if rust else None
    return py_find(root, name, ext, n) if got is None else got


def grep(root: str, what: str, ext: str = "", n: int = 20) -> list[tuple[str, int, str]]:
    got = _ask(rust.je_grep, root, what, ext, n) if rust else None
    if got is None:
        return py_grep(root, what, ext, n)
    rows = [r.split("\t", 2) for r in got]
    return [(r[0], int(r[1]), r[2]) for r in rows if len(r) == 3]
