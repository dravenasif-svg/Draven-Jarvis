"""Find, focus and close the user's open windows by name (Windows only)."""
import ctypes
import os
import re
import time
from ctypes import wintypes

import psutil

user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
WM_CLOSE = 0x0010

BROWSERS = {"msedge", "chrome", "firefox", "brave", "opera", "vivaldi"}
# What people say -> process name
ALIASES = {
    "edge": "msedge", "microsoft edge": "msedge", "google chrome": "chrome", "google": "chrome",
    "vs code": "code", "vscode": "code", "visual studio code": "code", "word": "winword",
    "microsoft word": "winword", "powerpoint": "powerpnt", "file explorer": "explorer",
    "files": "explorer", "folder": "explorer", "paint": "mspaint", "task manager": "taskmgr",
    "terminal": "windowsterminal", "command prompt": "cmd", "claude code": "claude", "cloud": "claude",
    "premiere": "adobe premiere pro", "premiere pro": "adobe premiere pro", "after effects": "afterfx",
}
FRONT = {"", "this", "it", "app", "window", "program", "current", "active"}


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9+#]+", (s or "").lower()))


def list_windows():
    """(handle, title, process name) for the user's real windows, front-most first. Jarvis is left out."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        style = user32.GetWindowLongW(hwnd, -20)
        # Skip overlays and helper windows, the ones Alt+Tab does not show.
        if style & (0x80 | 0x20 | 0x08000000) and not style & 0x40000:
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if not n:
            return True
        cloaked = ctypes.c_int()
        dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        if cloaked.value:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        cls = ctypes.create_unicode_buffer(80)
        user32.GetClassNameW(hwnd, cls, 80)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        title = buf.value
        if pid.value == os.getpid() or "MARK XXXIX" in title or title.lower().endswith("python313\\python.exe"):
            return True
        try:
            proc = psutil.Process(pid.value).name().lower().removesuffix(".exe")
        except psutil.Error:
            proc = ""
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if not user32.IsIconic(hwnd) and (rect.right - rect.left < 120 or rect.bottom - rect.top < 80):
            return True
        if proc in ("textinputhost", "shellexperiencehost", "searchhost"):
            return True
        found.append((hwnd, title, proc))
        return True

    user32.EnumWindows(each, 0)
    return found


def focus(hwnd) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() != hwnd:
        # Windows refuses this from a program in the background, unless it shares input with the front one.
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        front = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        user32.AttachThreadInput(me, front, True)
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            user32.AttachThreadInput(me, front, False)
    time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd


def focus_user_window() -> bool:
    """If Jarvis himself is in front, bring the user's last window forward, so keys go to it."""
    wins = [w for w in list_windows() if not user32.IsIconic(w[0])]
    front = user32.GetForegroundWindow()
    if any(w[0] == front for w in wins):
        return True
    return bool(wins) and focus(wins[0][0])


def match(name: str, wins):
    """(windows of that app, browser windows whose open tab has that name)."""
    want = _norm(name)
    want = re.sub(r"\b(the|app|application|program|window|please)\b", "", want).strip()
    want = " ".join(want.split())
    if want in FRONT:
        return wins[:1], []
    if want == "browser":
        return [w for w in wins if w[2] in BROWSERS], []
    proc = ALIASES.get(want, want)
    squashed = proc.replace(" ", "")
    apps = [w for w in wins if _norm(w[2]) == proc or w[2].replace(" ", "") == squashed]
    if not apps:
        # The app name is normally the whole title or its last part: "notes.txt - Notepad".
        apps = [w for w in wins if w[2] not in BROWSERS
                and want in (_norm(w[1]), _norm(re.split(r" [-–—|] ", w[1])[-1]))]
    if not apps and len(squashed) >= 4:
        apps = [w for w in wins if w[2] not in BROWSERS and w[2].replace(" ", "").startswith(squashed)]
    tabs = [] if apps else [w for w in wins if w[2] in BROWSERS and f" {want} " in f" {_norm(w[1])} "]
    return apps, tabs


def close_program(name: str = "") -> str:
    """Close an app the polite way (like clicking X), so it can still offer to save work."""
    wins = list_windows()
    if _norm(name) in ("all", "everything", "all windows", "all the windows", "all apps", "all programs"):
        apps, tabs, name = wins, [], "all windows"
    else:
        apps, tabs = match(name, wins)
    label = name.strip() or (apps[0][1] if apps else "window")
    if tabs:
        import pyautogui
        if not focus(tabs[0][0]):
            return f"NOT closed: could not bring the {label} tab to the front."
        pyautogui.hotkey("ctrl", "w")
        return f"Closed the {label} browser tab."
    if not apps:
        names = sorted({w[2] if w[2] != "applicationframehost" else w[1] for w in wins})
        return f"NOT closed: {label} has no open window. Open now: {', '.join(names) or 'nothing'}."
    for hwnd, _, _ in apps:
        user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)
    end = time.time() + 3
    left = apps
    while left and time.time() < end:
        time.sleep(0.15)
        left = [w for w in left if user32.IsWindow(w[0]) and user32.IsWindowVisible(w[0])
                and any(w[0] == x[0] for x in list_windows())]
    if left:
        if name == "all windows":
            return f"Closed the rest, but still open: {', '.join(sorted({w[2] for w in left}))}. They may be asking to save."
        return f"NOT closed yet: {label} is still open. It is probably asking whether to save. Ask the user to answer it."
    return f"Closed {label}."
