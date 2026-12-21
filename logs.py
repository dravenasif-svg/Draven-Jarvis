"""A small log for repairs (logs/jarvis.log): errors, what was started, what tools returned. No conversations, no keys."""
import collections
import re
import sys
import threading
import time
from pathlib import Path

FILE = Path(__file__).resolve().parent / "logs" / "jarvis.log"
LIMIT = 300_000
_SECRET = re.compile(r"AIza[\w-]{10,}|sk-[\w-]{10,}|(?i:bearer)\s+\S+|(?<=key=)[\w-]{10,}")
recent = collections.deque(maxlen=400)
_new, _lock, _started = [], threading.Lock(), False


def clean(text: str) -> str:
    return _SECRET.sub("***", str(text))


def add(text: str, kind: str = "INFO") -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {kind:5} {clean(text).strip()[:600]}"
    with _lock:
        recent.append(line)
        _new.append(line)
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_writer, daemon=True).start()


def error(text: str) -> None:
    add(text, "ERROR")


def flush() -> None:
    with _lock:
        lines, _new[:] = list(_new), []
    if not lines:
        return
    try:
        FILE.parent.mkdir(exist_ok=True)
        if FILE.exists() and FILE.stat().st_size > LIMIT:
            FILE.replace(FILE.with_suffix(".old.log"))
        with FILE.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass


def _writer():
    while True:
        time.sleep(5)  # together, so the disk is rarely used
        flush()


def tail(n: int = 40, errors: bool = False) -> list[str]:
    flush()
    try:
        lines = FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = list(recent)
    return [x for x in lines if not errors or " ERROR " in x][-n:]


def catch_crashes() -> None:
    """Unexpected errors in any thread end up in the log too."""
    import traceback
    old = sys.excepthook

    def main_hook(t, v, tb):
        error("".join(traceback.format_exception(t, v, tb))[-600:])
        flush()
        old(t, v, tb)

    def thread_hook(a):
        if a.exc_type is not SystemExit:
            error(f"thread {a.thread.name if a.thread else '?'}: " + "".join(
                traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback))[-500:])
    sys.excepthook, threading.excepthook = main_hook, thread_hook
