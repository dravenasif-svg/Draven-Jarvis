"""One place for settings (config/screen.json). Both identities, all screens and the wake listener use it.
Must stay quick to import: the wake listener uses it too."""
import json
import os
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "config" / "screen.json"
DEFAULTS = {
    "screen": "v3",              # v1, v2, v3
    "identity": "jarvis",        # jarvis, vengeance
    "mode": "hud",               # hud, orb
    "ambient": True,             # the orb moves with what he is doing
    "orb_size": 112,
    "orb_pos": None,             # [x, y]; None = bottom right
    "tray": True,
    "identity_voice": False,     # Vengeance speaks with a voice of its own
    "mic": "",                   # part of a microphone's name; empty = the Windows default
    "wake_sensitivity": 0.6,     # 0 strict ... 1 opens easily
    "claps": "assist",           # off, assist (two claps help a half-heard phrase), alone (two claps are enough)
    "clap_sensitivity": 0.5,
    "wake_floor": 0.0,           # room noise from the calibration
    "keep_conversations": True,  # shown in the memory graph, stored only on this PC
    "startup_orb": False,        # the hidden copy shows itself as a sleeping orb
    "file_roots": ["~", "I:/"],  # folders Jarvis may use
    "look_roots": [],            # folders and drives he may look at but not change
    "file_full": False,          # True: everything Windows lets the user touch
}
_lock = threading.RLock()
_cache = {"at": None, "data": {}, "looked": 0.0}


def write_json(path: Path, data) -> None:
    """Replace a file in one go, so a crash never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    new.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    for i in range(20):
        try:
            os.replace(new, path)
            return
        except PermissionError:  # another program is reading it
            time.sleep(0.02)
    os.replace(new, path)


def saved() -> dict:
    """What the file holds, read again only when it changed."""
    with _lock:
        if time.monotonic() - _cache["looked"] < 0.2:
            return dict(_cache["data"])
        _cache["looked"] = time.monotonic()
        try:
            st = FILE.stat()
            at = (st.st_mtime_ns, st.st_size)
            if at != _cache["at"]:
                data = json.loads(FILE.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    _cache.update(at=at, data=data)
        except FileNotFoundError:
            _cache.update(at=None, data={})
        except (OSError, ValueError):
            pass  # being written, or damaged: keep the last good one
        return dict(_cache["data"])


def get(key: str):
    v = saved().get(key)
    return DEFAULTS.get(key) if v is None else v


def put(**new) -> None:
    with _lock:
        _cache["looked"] = 0.0
        data = saved()
        if any(data.get(k, ...) != v for k, v in new.items()):
            write_json(FILE, {**data, **new})
            _cache["at"], _cache["looked"] = None, 0.0


def find_mic(sd):
    """The number of the microphone the user chose, or None for the Windows default (also when it is unplugged)."""
    want = str(get("mic") or "").lower()
    if not want:
        return None
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] and want in d["name"].lower() and sd.query_hostapis(d["hostapi"])["name"] == "MME":
            return i
    return None


def mics(sd) -> list[str]:
    return [d["name"] for d in sd.query_devices() if d["max_input_channels"] and "Mapper" not in d["name"]
            and "Primary" not in d["name"] and sd.query_hostapis(d["hostapi"])["name"] == "MME"]
