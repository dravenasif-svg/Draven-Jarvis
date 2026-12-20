"""Moves things on the screen for real: windows, Jarvis himself, the camera window and its panels, desktop icons."""
import ctypes
import re
import time
from ctypes import wintypes

from actions.windows_apps import _norm, focus, list_windows, match

user32 = ctypes.WinDLL("user32")
dwmapi = ctypes.WinDLL("dwmapi")
user32.GetDesktopWindow.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
user32.MonitorFromWindow.argtypes, user32.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
for _f in (user32.GetWindowRect, user32.IsIconic, user32.IsZoomed, user32.ShowWindow):
    _f.argtypes = [wintypes.HWND] + ([ctypes.c_int] if _f is user32.ShowWindow else
                                     [ctypes.c_void_p] if _f is user32.GetWindowRect else [])

# place: (how far from the left, how far from the top), as a share of the free room
PLACES = {"center": (0.5, 0.5), "left": (0, 0.5), "right": (1, 0.5), "top": (0.5, 0), "bottom": (0.5, 1),
          "top left": (0, 0), "top right": (1, 0), "bottom left": (0, 1), "bottom right": (1, 1)}
PANELS = {"system": "system", "clock": "clock", "weather": "weather", "schedule": "plan", "plan": "plan", "open": "apps",
          "apps": "apps", "setup": "setup", "core": "core", "jarvis": "core"}
GLIDE = 0.45  # seconds


class _Monitor(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("full", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def _box(r):
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _outer(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return _box(r)


def _seen(hwnd):
    """The window as the eye sees it: Windows counts an invisible rim in the outer box."""
    r = wintypes.RECT()
    if dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) or r.right <= r.left:
        return _outer(hwnd)
    return _box(r)


def _work(hwnd):
    m = _Monitor(ctypes.sizeof(_Monitor))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(m))
    return _box(m.work)


def _target(hwnd, place, w, h):
    """Outer position that puts the visible window (w x h) at `place`."""
    (ox, oy, _, _), (sx, sy, _, _), (ax, ay, aw, ah) = _outer(hwnd), _seen(hwnd), _work(hwnd)
    px, py = PLACES[place]
    return round(ax + (aw - w) * px) - (sx - ox), round(ay + (ah - h) * py) - (sy - oy)


def move_window(hwnd, place="center") -> bool:
    """Glides a window to its place. True if it really arrived."""
    if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):  # a minimized or full-size window has no place of its own
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.35)
        if user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, 9)
            time.sleep(0.35)
    (_, _, ow, oh), (_, _, w, h), (_, _, aw, ah) = _outer(hwnd), _seen(hwnd), _work(hwnd)
    flags = 0x0004 | 0x0010 | 0x4000 | 0x0200  # keep order, do not activate, do not wait for a busy program
    if w > aw * 0.96 or h > ah * 0.96:  # fills the screen, so nobody would see it move
        nw, nh = min(w, round(aw * 0.8)), min(h, round(ah * 0.85))
        user32.SetWindowPos(hwnd, None, 0, 0, ow - w + nw, oh - h + nh, flags | 0x0002)
        time.sleep(0.25)
        _, _, w, h = _seen(hwnd)
    x0, y0, _, _ = _outer(hwnd)
    x1, y1 = _target(hwnd, place, w, h)
    start = time.perf_counter()
    while (q := (time.perf_counter() - start) / GLIDE) < 1:
        s = 1 - (1 - q) ** 3
        user32.SetWindowPos(hwnd, None, round(x0 + (x1 - x0) * s), round(y0 + (y1 - y0) * s), 0, 0, flags | 0x0001)
        time.sleep(0.01)
    for _ in range(3):
        user32.SetWindowPos(hwnd, None, x1, y1, 0, 0, flags | 0x0001)
        time.sleep(0.12)
        x, y, _, _ = _outer(hwnd)
        if abs(x - x1) < 4 and abs(y - y1) < 4:
            return True
    return False


def _own(title):
    """Jarvis's own windows, which list_windows leaves out."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        buf = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 200)
        if title in buf.value and user32.IsWindowVisible(wintypes.HWND(hwnd)):
            found.append(hwnd)
        return True
    user32.EnumWindows(each, 0)
    return found


# --- desktop icons ----------------------------------------------------------------------------------------
class _Desktop:
    """The desktop's list of icons (IFolderView2). The numbers are the places of the functions in that interface."""

    def __init__(self):
        import comtypes
        import comtypes.client
        from comtypes import COMMETHOD, GUID, IUnknown
        self.GUID = GUID

        class Service(IUnknown):
            _iid_ = GUID("{6D5140C1-7436-11CE-8034-00AA006009FA}")
            _methods_ = [COMMETHOD([], ctypes.HRESULT, "QueryService", (["in"], ctypes.POINTER(GUID)),
                                   (["in"], ctypes.POINTER(GUID)), (["in"], ctypes.POINTER(ctypes.c_void_p)))]
        comtypes.CoInitialize()
        desk = comtypes.client.CreateObject("Shell.Application", dynamic=True).Windows().FindWindowSW(0, 0, 8, 0, 1)
        desk = desk[0] if isinstance(desk, tuple) else desk
        desk = getattr(desk, "_comobj", desk)
        self.view = ctypes.c_void_p()
        desk.QueryInterface(Service).QueryService(
            GUID("{CDE725B0-CCC9-4519-917E-325D72FAB4CE}"), GUID("{1AF3A467-214F-4298-908E-06B03E0B39F9}"), self.view)

    @staticmethod
    def _call(obj, number, *args, plain=False):
        kind = ctypes.WINFUNCTYPE(ctypes.c_long if plain else ctypes.HRESULT, ctypes.c_void_p, *[type(a) for a in args])
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return kind(table[number])(obj, *args)

    def icons(self):
        n = ctypes.c_int()
        self._call(self.view, 7, ctypes.c_uint(2), ctypes.pointer(n))
        iid, out = self.GUID("{43826D1E-E718-42EE-BC55-A1E261C37BFE}"), []
        for i in range(n.value):
            item, text = ctypes.c_void_p(), ctypes.c_void_p()
            self._call(self.view, 29, ctypes.c_int(i), ctypes.pointer(iid), ctypes.pointer(item))
            try:
                self._call(item, 5, ctypes.c_uint(0), ctypes.pointer(text))
                out.append((ctypes.wstring_at(text.value), i))
                ctypes.windll.ole32.CoTaskMemFree(text)
            finally:
                self._call(item, 2, plain=True)
        return out

    def auto(self):
        flags = wintypes.DWORD()
        self._call(self.view, 25, ctypes.pointer(flags))
        return bool(flags.value & 1)

    def free(self):
        """Turns off 'Auto arrange icons', which pulls every icon back into its column."""
        self._call(self.view, 24, wintypes.DWORD(1), wintypes.DWORD(0))
        time.sleep(0.3)
        return not self.auto()

    def cell(self):
        p = wintypes.POINT()
        self._call(self.view, 12, ctypes.pointer(p))
        return p.x, p.y

    def _item(self, i):
        pidl = ctypes.c_void_p()
        self._call(self.view, 6, ctypes.c_int(i), ctypes.pointer(pidl))
        return pidl

    def where(self, i):
        pidl, p = self._item(i), wintypes.POINT()
        self._call(self.view, 11, pidl, ctypes.pointer(p))
        ctypes.windll.ole32.CoTaskMemFree(pidl)
        return p.x, p.y

    def put(self, i, x, y):
        pidl = self._item(i)
        one, at = (ctypes.c_void_p * 1)(pidl.value), wintypes.POINT(x, y)
        self._call(self.view, 16, ctypes.c_uint(1), ctypes.cast(one, ctypes.c_void_p), ctypes.pointer(at), wintypes.DWORD(0x80))
        ctypes.windll.ole32.CoTaskMemFree(pidl)


def _find_icon(name, icons):
    want = re.sub(r"\b(the|my|icon|shortcut|folder|file|desktop|on|from)\b", " ", _norm(name)).split()
    names = [(_norm(re.sub(r"\.(lnk|url)$", "", n, flags=re.I)).split(), n, item) for n, item in icons]
    if not want:
        return []
    exact = [(n, i) for w, n, i in names if w == want or w[:-1] == want]
    return exact or [(n, i) for w, n, i in names if all(x in w for x in want)]


def move_icon(name, place="center", free=False):
    """Text for Jarvis, or None if there is no such icon."""
    desk = _Desktop()
    hits = _find_icon(name, desk.icons())
    if not hits:
        return None
    if len(hits) > 1:
        return f"NOT moved: several desktop icons fit: {', '.join(n for n, _ in hits[:6])}. Ask which one."
    label, i = hits[0]
    if desk.auto():
        if not free:
            return ("NOT moved yet: Windows has 'Auto arrange icons' turned on, which pulls every desktop icon back into its "
                    "column. Ask the user if you may turn that off. After a yes, call move_item again with free_icons true.")
        if not desk.free():
            return ("NOT moved: 'Auto arrange icons' could not be turned off. The user can do it: right-click the desktop, "
                    "View, untick Auto arrange icons.")
    (cw, ch), (_, _, w, h), (px, py) = desk.cell(), _work(user32.GetDesktopWindow()), PLACES[place]
    x, y = round((w - cw) * px), round((h - ch) * py)
    desk.put(i, x, y)
    time.sleep(0.2)
    at = next(desk.where(j) for n, j in desk.icons() if n == label)
    if abs(at[0] - x) <= cw and abs(at[1] - y) <= ch:
        return f"Moved the {label} icon to the {place} of the desktop. Open windows may be covering it."
    return f"NOT moved: Windows kept the {label} icon where it was."


# --- what Jarvis calls ------------------------------------------------------------------------------------
def _place(words):
    w = _norm(words).replace("centre", "center").replace("middle", "center").replace("upper", "top").replace("lower", "bottom")
    has = [p for p in ("top", "bottom", "left", "right") if p in w.split()]
    if "center" in w or not has:
        return "center"
    return " ".join(has[:2]) if " ".join(has[:2]) in PLACES else has[0]


def move_item(name="", place="center", kind="", free_icons=False) -> str:
    place, n, kind = _place(place), _norm(name), _norm(kind)
    words = set(n.split())

    if kind == "panel" or ("panel" in words and not kind):
        import camera
        panel = next((p for w, p in PANELS.items() if w in words), None)
        if not panel:
            return "NOT moved: say which camera panel: Jarvis, system, clock, weather, schedule, open or setup."
        if not camera.running():
            return "NOT moved: the camera window with the panels is off. Ask if you should turn it on."
        camera.send(view="panels", place=[panel, *PLACES[place]])
        return f"Moved the {panel} panel to the {place}."

    if kind == "icon" or (words & {"icon", "shortcut"} and not kind):
        return move_icon(name, place, free_icons) or f"NOT moved: there is no desktop icon called {name}."

    if words & {"jarvis", "yourself", "you"}:
        hits, label = _own("MARK XXXIX"), "Jarvis"
    elif words & {"camera", "webcam"}:
        hits, label = _own("Jarvis hand control"), "camera window"
        if not hits:
            return "NOT moved: the camera window is not open."
    else:
        wins = list_windows()
        everything = n in ("all", "everything", "all windows", "all the windows", "all of them")
        if not n or n in ("this", "it", "that", "window", "this window", "the window", "item", "this item"):
            hits = [w[0] for w in wins if not user32.IsIconic(w[0])][:1]
        elif everything:
            hits = [w[0] for w in wins if not user32.IsIconic(w[0])]
        else:
            apps, tabs = match(name, wins)
            hits = [w[0] for w in (apps or tabs)][:1]
        label = next((w[1] for w in wins if hits and w[0] == hits[0]), name) if not n or len(hits) == 1 else name
    if not hits:
        if kind != "window" and n:
            try:
                said = move_icon(name, place, free_icons)
            except Exception as e:
                print(f"[move] desktop: {e}")
                said = None
            if said:
                return said
        names = sorted({w[2] for w in list_windows()})
        return (f"NOT moved: nothing called '{name or 'this'}' is open or on the desktop. Open now: {', '.join(names) or 'nothing'}. "
                f"If it is a thing inside an app or page, use operate_screen to drag it.")
    stuck = [h for h in hits if not move_window(h, place)]
    if len(hits) == 1 and not stuck:
        if hits[0] != user32.GetForegroundWindow():
            focus(hits[0])  # so the user sees what was moved
    if stuck:
        return (f"NOT moved: {label} did not go along. Its window may be fixed, not answering, or running as administrator."
                if len(hits) == 1 else f"Moved {len(hits) - len(stuck)} of {len(hits)} windows to the {place}.")
    return f"Moved {label if len(hits) == 1 else str(len(hits)) + ' windows'} to the {place}."
