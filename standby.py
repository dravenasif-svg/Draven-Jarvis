"""Keep one Jarvis loaded but hidden, so "Wake up Jarvis" opens him at once.

The hidden copy (main.py --standby) is started by the wake word listener. Until it is woken its
microphone is off and it is not connected to anything. Must stay quick to import.
"""
import ctypes
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DADDY = "JarvisDaddyIsHome"
WAKE, AWAKE, LISTENER = "JarvisWakeUp", "JarvisAwake", "JarvisWakeWordListener"
SHOW = "JarvisShowHud"  # set by a second start of Jarvis: open the full screen

_k = ctypes.WinDLL("kernel32", use_last_error=True)
for _f in ("CreateEventW", "OpenEventW", "CreateMutexW", "OpenMutexW"):
    getattr(_k, _f).restype = ctypes.c_void_p
_k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_k.SetEvent.argtypes = _k.CloseHandle.argtypes = [ctypes.c_void_p]
_held = []


def _exists(opener, name) -> bool:
    h = opener(0x00100000, False, name)
    if h:
        _k.CloseHandle(h)
    return bool(h)


def waiting() -> bool:
    """Is a hidden copy there (ready, or still loading)?"""
    return _exists(_k.OpenEventW, WAKE)


def awake() -> bool:
    """Is Jarvis open and in use?"""
    return _exists(_k.OpenMutexW, AWAKE)


def wake() -> bool:
    """Wake the hidden copy. False if there is none."""
    h = _k.OpenEventW(0x0002, False, WAKE)
    if not h:
        return False
    ok = bool(_k.SetEvent(h))
    _k.CloseHandle(h)
    return ok


def say_daddy_is_home():
    """Called by the listener. The note lasts until the returned handle is closed."""
    return _k.CreateEventW(None, True, False, DADDY)


def daddy_is_home() -> bool:
    return _exists(_k.OpenEventW, DADDY)


def close(handle) -> None:
    _k.CloseHandle(handle)


def show_event():
    """Held by the open Jarvis; it goes off when he is started a second time."""
    h = _k.CreateEventW(None, False, False, SHOW)
    _held.append(h)
    return h


def mark_awake():
    _held.append(_k.CreateMutexW(None, False, AWAKE))


def mark_closed():
    """The window is gone: the listener may listen again while this program is still shutting down."""
    while _held:
        _k.CloseHandle(_held.pop())


def show_open() -> bool:
    """Bring an open Jarvis to the front. False if none is open."""
    h = _k.OpenEventW(0x0002, False, SHOW)
    if h:  # he may be the orb, or minimized
        ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)
        _k.SetEvent(h)
        _k.CloseHandle(h)
        return True
    u = ctypes.WinDLL("user32")
    u.FindWindowExW.restype = ctypes.c_void_p
    h = None
    while h := u.FindWindowExW(None, ctypes.c_void_p(h), None, "J.A.R.V.I.S \u2014 MARK XXXIX"):
        if u.IsWindowVisible(ctypes.c_void_p(h)):
            if u.IsIconic(ctypes.c_void_p(h)):
                u.ShowWindow(ctypes.c_void_p(h), 9)
            u.SetForegroundWindow(ctypes.c_void_p(h))
            return True
    return False


def give_back_memory():
    """While waiting: let Windows use the memory that this program does not touch. What is needed comes back by itself."""
    import gc
    gc.collect()
    _k.K32EmptyWorkingSet(ctypes.c_void_p(-1))


def announce():
    """Called first thing by the hidden copy, so it can be woken while still loading."""
    h = _k.CreateEventW(None, True, False, WAKE)
    if ctypes.get_last_error() == 183:  # there already is one
        raise SystemExit
    return h


def _version():
    return max(p.stat().st_mtime for d in (ROOT, ROOT / "actions", ROOT / "memory") for p in d.glob("*.py"))


def wait_until_woken(event, idle) -> None:
    """Block until woken. Leaves the program if the listener is gone or Jarvis's files changed
    (the listener then starts a fresh copy). `idle` keeps the hidden window answering Windows."""
    version, checked = _version(), time.time()
    began, given = checked, False
    u = ctypes.WinDLL("user32")
    handle = (ctypes.c_void_p * 1)(event)
    # Sleeps until the event, a message for the window (a timer of the sleeping orb, a click) or 5 seconds.
    while u.MsgWaitForMultipleObjects(1, handle, False, 5000, 0x04FF) != 0:
        idle()
        if time.time() - checked > 4:
            checked = time.time()
            if not given and checked - began > 12:  # everything is loaded
                given = True
                give_back_memory()
            if not _exists(_k.OpenMutexW, LISTENER) or _version() != version:
                raise SystemExit
    _k.SetPriorityClass(ctypes.c_void_p(-1), 0x20)  # it may have been loaded at low priority
    mark_awake()
    _k.CloseHandle(event)
