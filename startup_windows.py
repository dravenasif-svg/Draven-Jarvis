"""Start with Windows, or not. One shortcut starts the wake listener; the listener keeps the hidden copy of Jarvis, which
shows itself as a sleeping orb if the user wants that. So there is never more than one of each."""
import os
import subprocess
import sys
from pathlib import Path

import appstate
import standby

ROOT = Path(__file__).resolve().parent
LISTENER = ROOT / "wake" / "wake_jarvis.py"
PYTHONW = ROOT / "wake" / ".venv" / "Scripts" / "pythonw.exe"
LINK = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/Jarvis wake word.lnk"


def _link(change=None):
    """The startup shortcut, given to change() if there is one. Returns what it starts."""
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    shell = s = None
    try:
        shell = win32com.client.Dispatch("WScript.Shell")
        s = shell.CreateShortcut(str(LINK))
        if change:
            change(s)
            s.Save()
        return f"{s.Arguments} {s.TargetPath}"
    finally:
        shell = s = None  # let go of them before COM is closed for this thread
        pythoncom.CoUninitialize()


def _ours() -> bool:
    """The shortcut exists and starts this copy of Jarvis."""
    if not LINK.exists():
        return False
    return str(LISTENER).lower() in _link().lower()


def state() -> str:
    if not _ours():
        return "off"
    return "orb" if appstate.get("startup_orb") else "listener"


def set_state(want: str) -> str:
    """off, listener (nothing on the screen) or orb (a sleeping orb on the desktop)."""
    if want not in ("off", "listener", "orb"):
        return "NOT done: choose off, listener or orb."
    if want == "off":
        if LINK.exists():
            if not _ours():
                return "NOT done: the startup entry belongs to another copy of Jarvis, so I left it alone."
            LINK.unlink()
        return "I no longer start with Windows." if state() == "off" else "NOT done: Windows kept the entry."
    if not PYTHONW.exists():
        return "NOT done: the wake listener is not installed. Run Install.bat first."
    if LINK.exists() and not _ours():
        return "NOT done: another copy of Jarvis already starts with Windows."
    appstate.put(startup_orb=want == "orb")
    if not LINK.exists():
        def fill(s):
            s.TargetPath, s.Arguments, s.WorkingDirectory = str(PYTHONW), f'"{LISTENER}"', str(ROOT)
            s.Description = "Listens for the wake phrase of Jarvis"
        _link(fill)
    return ("From now on I start with Windows" + (", as a sleeping orb on the desktop." if want == "orb" else ", listening in the background.")
            ) if state() == want else "NOT done: Windows did not keep the entry."


def listening() -> bool:
    return standby._exists(standby._k.OpenMutexW, standby.LISTENER)


def start_listener() -> bool:
    if listening():
        return True
    if not PYTHONW.exists():
        return False
    subprocess.Popen([str(PYTHONW), str(LISTENER)], cwd=str(ROOT), close_fds=True,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    return True
