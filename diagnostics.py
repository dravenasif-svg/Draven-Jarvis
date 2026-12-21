"""Real checks of Jarvis himself. Each one looks at the thing it reports on."""
import ctypes
import json
import os
import time
from pathlib import Path

import psutil

import appstate
import registry
import standby
from registry import status

ROOT = Path(__file__).resolve().parent


def family() -> list[psutil.Process]:
    """The programs that belong to this Jarvis: himself, the hidden copy, the wake listener, finger control."""
    out, root = [], str(ROOT).lower()
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() not in ("python.exe", "pythonw.exe"):
            continue
        try:
            line = p.cmdline()
            if p.pid == os.getpid() or any(Path(a).name in ("main.py", "wake_jarvis.py", "hand_control.py") for a in line) and (
                    root in " ".join(line).lower() or p.cwd().lower() == root):
                out.append(p)
        except (psutil.Error, OSError):
            pass
    return out


def role(p) -> str:
    line = " ".join(p.cmdline())
    return ("wake listener" if "wake_jarvis" in line else "finger control" if "hand_control" in line
            else "hidden copy" if "--standby" in line and not (p.pid == os.getpid() and standby.awake()) else "Jarvis")


def resources(seconds: float = 0.6) -> dict:
    rows, ps = [], family()
    for p in ps:
        try:
            p.cpu_percent()
        except psutil.Error:
            pass
    time.sleep(seconds)
    for p in ps:
        try:
            rows.append((role(p), p.memory_full_info().uss / 2**20, p.cpu_percent()))
        except psutil.Error:
            pass
    return dict(rows=rows, ram=sum(r[1] for r in rows), cpu=sum(r[2] for r in rows) / (psutil.cpu_count() or 1),
                pc_ram=psutil.virtual_memory().percent, pc_cpu=psutil.cpu_percent(0.1))


@status("resources")
def _resources():
    r = resources()
    each = ", ".join(f"{n} {m:.0f} MB" for n, m, _ in r["rows"])
    return True, (f"all of Jarvis uses {r['ram']:.0f} MB of memory ({each}) and {r['cpu']:.1f}% of the processor; "
                  f"the whole PC: {r['pc_ram']:.0f}% of memory, {r['pc_cpu']:.0f}% of the processor in use")


@status("identity")
def _identity():
    import theme
    return True, theme.me()["name"]


@status("display")
def _display():
    ui = registry.ui
    if not ui:
        return False, "no screen is open"
    return True, ("orb" if ui.mode == "orb" else f"full HUD, version {ui._screen[1:]}") + (
        "" if ui.shown() else ", minimized")


@status("voice connection")
def _voice():
    live = registry.live
    if live is None or live.session is None:
        return False, "not connected to Gemini"
    return bool(live.connected), f"{'connected' if live.connected else 'reconnecting'} ({live._model.split('/')[-1]})"


@status("api")
def _api():
    import urllib.error
    import urllib.request
    keys = json.loads((ROOT / "config" / "api_keys.json").read_text(encoding="utf-8"))
    out, ok = [], True
    for name, url, head in (
            ("Gemini", "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", {"x-goog-api-key": keys.get("gemini_api_key", "")}),
            ("OpenRouter", "https://openrouter.ai/api/v1/key", {"Authorization": "Bearer " + keys.get("openrouter_api_key", "")})):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=8):
                out.append(f"{name} key works")
        except urllib.error.HTTPError as e:
            ok = False
            out.append(f"{name} " + {400: "refused the key", 401: "refused the key", 403: "refused the key",
                                     429: "is over its free limit for now"}.get(e.code, f"answered with error {e.code}"))
        except OSError:
            ok = False
            out.append(f"{name} cannot be reached (internet?)")
    return ok, ", ".join(out)


@status("microphone")
def _mic():
    live, ui = registry.live, registry.ui
    if not ctypes.windll.winmm.waveInGetNumDevs():
        return False, "Windows sees no microphone"
    if ui and ui.muted:
        return None, "muted by the user in Jarvis"
    if live is None or not live.mic_name:
        return False, "the microphone is not open"
    quiet = time.time() - live.mic_alive
    if quiet > 3:
        return False, f"{live.mic_name} gives only silence: it is muted or unplugged"
    return True, f"{live.mic_name} works, room noise level {live._noise:.0f}"


@status("speakers")
def _speakers():
    n = ctypes.windll.winmm.waveOutGetNumDevs()
    return bool(n), f"{n} output device(s)" if n else "Windows sees no speakers"


@status("camera")
def _camera():
    """Without switching it on: is it there, and is it in use? app_control check_camera really takes a picture."""
    import camera
    if camera.running():
        return True, "in use by finger control"
    n = len(_cams())
    return bool(n), f"{n} webcam(s) connected, off" if n else "Windows sees no webcam"


def _cams():
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        wmi = win32com.client.GetObject("winmgmts:")
        return [d.Name for d in wmi.ExecQuery("SELECT Name FROM Win32_PnPEntity WHERE PNPClass='Camera' OR PNPClass='Image'")]
    finally:
        pythoncom.CoUninitialize()


@status("memory")
def _memory():
    from memory import graph
    s = graph.stats()
    return s["ok"], f"{s['memories']} memories, {s['conversations']} conversations, {s['links']} manual connections"


@status("wake listener")
def _wake():
    on = standby._exists(standby._k.OpenMutexW, standby.LISTENER)
    n = len({p.ppid() if p.ppid() in {q.pid for q in family()} else p.pid for p in family() if role(p) == "wake listener"})
    if n > 1:
        return False, f"{n} listeners are running, there should be one"
    return on, f"listening for the wake phrase, claps: {appstate.get('claps')}" if on else "not running"


@status("rust engine")
def _rust():
    import engine
    return (True, engine.about()) if engine.rust else (None, engine.about())


@status("startup")
def _startup():
    import startup_windows
    s = startup_windows.state()
    return (True if s != "off" else None), {"off": "does not start with Windows", "listener": "wake listener starts with Windows",
                                             "orb": "starts with Windows as the orb"}[s]


@status("missions")
def _missions():
    import missions
    m = missions.current()
    return True, f"active: {m['title']} ({m['state']}, step {m['at'] + 1} of {len(m['steps'])})" if m else "none active"


@status("workflows")
def _workflows():
    import workflows
    names = list(workflows.load())
    return True, f"{len(names)} saved" + (f": {', '.join(names[:12])}" if names else "")


@status("files")
def _files():
    import filesafe
    return True, filesafe.about()


@status("drives")
def _drives():
    import filework
    ds = filework.drives()
    return True, ", ".join(f"{d['letter']}: " + (f"{filework.size(d['free'])} free" + ("" if d["open"] else ", only the folders allowed in Settings") if d["ready"] else "empty")
                           for d in ds) + ("" if any(d["letter"] == "I" for d in ds) else "; drive I is not connected")


@status("ai services")
def _brain():
    import providers
    return providers.status()


@status("workshop")
def _workshop():
    import agents
    import features
    import plugins
    b = agents.current()
    return True, (f"building {b['title']} ({b['state']})" if b else "nothing is being built") + f"; {len(plugins.load())} added abilities; " + (
        "scanning GitHub" if features.now["on"] else f"{sum(f['state'] == 'discovered' for f in features.rows())} found features not built")


@status("errors")
def _errors():
    import logs
    today = time.strftime("%Y-%m-%d")
    bad = [x for x in logs.tail(400, errors=True) if x.startswith(today)]
    return True, f"{len(bad)} logged today" + (f"; the last: {bad[-1][20:160]}" if bad else "")


FIXES = {  # problem -> (what to suggest, action that repairs it)
    "wake listener": ("restart the wake listener", "restart_wake_listener"),
    "microphone": ("check the mute button and the cable, or restart my audio", "restart_audio"),
    "voice connection": ("I reconnect by myself; check the internet if it lasts", "restart_audio"),
    "api": ("check the internet and the keys in Settings", ""),
    "ai services": ("look at Settings, Brain; free services are often full for a while", ""),
    "camera": ("open the camera cover and close other programs that use it", ""),
}


def full() -> str:
    rows = registry.check()
    bad = [(n, t) for n, ok, t in rows if ok is False]
    text = "Checked just now. " + "; ".join(f"{n}: {t}" for n, ok, t in rows if ok is not False)
    if not bad:
        return text + ". No problems found."
    tips = "; ".join(f"{n}: {t}. Suggested fix: {FIXES.get(n, ('look at the logs', ''))[0]}"
                     + (f" (app_control {FIXES[n][1]}, ask first)" if FIXES.get(n, ('', ''))[1] else "") for n, t in bad)
    return f"PROBLEM: {tips}. Everything else: {text}"
