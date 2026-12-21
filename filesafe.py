"""Which files Jarvis may touch, and which steps the user has to say yes to. Used by both identities."""
import os
import re
from pathlib import Path

import appstate

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
WRITES = {"create_file", "create_folder", "write", "append", "edit", "rename", "move", "copy", "delete", "organize",
          "organize_desktop"}
MANY = 10  # more files than this in one step is a bulk change


def _known(name: str, value: str) -> Path:
    """Windows may keep Desktop and Documents in OneDrive: ask it."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            p = Path(os.path.expandvars(winreg.QueryValueEx(k, value)[0]))
            if p.is_dir():
                return p
    except OSError:
        pass
    return HOME / name


def shortcuts() -> dict:
    return {"desktop": _known("Desktop", "Desktop"), "documents": _known("Documents", "Personal"),
            "downloads": _known("Downloads", "{374DE290-123F-4565-9164-39C4925E467B}"),
            "pictures": _known("Pictures", "My Pictures"), "music": _known("Music", "My Music"),
            "videos": _known("Videos", "My Video"), "home": HOME}


def resolve(raw: str) -> Path:
    """'desktop', 'desktop/Orders', '~/x', 'C:/x' -> a real path. A bare name belongs on the desktop."""
    raw = str(raw or "desktop").strip().strip('"').replace("\\", "/")
    drive = re.fullmatch(r"(?:drive |disk )?([a-z]):?/?|([a-z]) drive", raw, re.I)
    if drive and (len(raw) > 1):  # "I:", "drive I"
        return Path((drive[1] or drive[2]).upper() + ":/")
    p = Path(os.path.expandvars(raw)).expanduser()
    if not p.is_absolute() and not p.drive:
        first, _, rest = raw.partition("/")
        known = shortcuts()
        p = known[first.lower()] / rest if first.lower() in known else known["desktop"] / raw
    return Path(os.path.abspath(p))


def _inside(p: Path, folder: Path) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(p), os.path.normcase(folder)]) == os.path.normcase(folder)
    except ValueError:  # another drive
        return False


def roots() -> list[Path]:
    return [Path(os.path.realpath(os.path.expandvars(os.path.expanduser(r)))) for r in appstate.get("file_roots") or []]


def look_roots() -> list[Path]:
    return [Path(os.path.realpath(r)) for r in appstate.get("look_roots") or []]


def refusal(path: Path, write: bool) -> str:
    """Why Jarvis may not touch this, or ''. Links are followed first, so they cannot lead out."""
    p = Path(os.path.realpath(path))
    env = os.environ
    private = [ROOT / "config", HOME / ".ssh", HOME / ".gnupg", HOME / ".aws",
               HOME / "AppData/Local/Google/Chrome/User Data", HOME / "AppData/Local/Microsoft/Edge/User Data",
               HOME / "AppData/Roaming/Microsoft/Credentials", HOME / "AppData/Roaming/Microsoft/Protect"]
    if any(_inside(p, Path(os.path.realpath(x))) for x in private):
        return f"{p} holds keys or passwords, so it stays closed to me"
    if write:
        system = [env.get("SystemRoot", r"C:\Windows"), env.get("ProgramFiles", r"C:\Program Files"),
                  env.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), env.get("ProgramData", r"C:\ProgramData")]
        if any(_inside(p, Path(x)) for x in system) or p == Path(p.anchor):
            return f"{p} belongs to Windows, so I do not change it"
    if not appstate.get("file_full") and not any(_inside(p, r) for r in roots()):
        if any(_inside(p, r) for r in look_roots()):
            return f"I may look at {p} but not change it. The user can allow that in Settings, Files" if write else ""
        return f"{p} is outside the folders I may use. The user can add it in Settings, Files"
    return ""


def count(p: Path, stop: int = 5000) -> int:
    if not p.is_dir() or p.is_symlink():
        return 1
    n = 0
    for _, d, f in os.walk(p):
        n += len(f) + len(d)
        if n >= stop:
            break
    return n


def target(params: dict) -> Path:
    p = resolve(params.get("path") or "desktop")
    return Path(os.path.abspath(p / str(params["name"]))) if params.get("name") else p


def needs_yes(params: dict) -> str:
    """Describe a step that deletes, replaces or changes many files; '' if it may just be done."""
    a = str(params.get("action", "")).lower().strip()
    if a not in WRITES:
        return ""
    if a == "organize_desktop":
        return "sort all files on the desktop into folders"
    p = target(params)
    if a == "organize":
        n = sum(1 for x in p.iterdir() if x.is_file()) if p.is_dir() else 0
        return f"sort {n} files in {p} into folders" if n else ""
    if a == "delete":
        n = count(p)
        return f"move {p}{f' with {n} things in it' if p.is_dir() else ''} to the Recycle Bin"
    if a in ("write", "create_file") and p.is_file() and p.stat().st_size and not params.get("append"):
        return f"replace what is in {p}"
    if a in ("move", "copy"):
        to = resolve(params.get("destination") or "desktop")
        to = to / p.name if to.is_dir() else to
        if to.is_file():
            return f"replace {to}"
        n = count(p) if p.exists() else 0
        if n > MANY:
            return f"{a} {p} with {n} things in it to {to.parent}"
    if a == "rename" and p.is_dir() and count(p) > 1000:
        return f"rename the folder {p}"
    return ""


def about() -> str:
    if appstate.get("file_full"):
        return "may use every folder Windows lets you use; asks before deleting, replacing and big changes"
    return "may use " + ", ".join(str(r) for r in roots()) + (
        "; may only look at " + ", ".join(str(r) for r in look_roots()) if look_roots() else "") + "; asks before deleting, replacing and big changes"
