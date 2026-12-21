"""What Jarvis can do with himself: the application actions of the registry. Voice, buttons, the orb's menu and the tray all
use these. Each one checks its result before it says that it worked."""
import os
import threading
import time

import appstate
import diagnostics  # noqa: F401  registers the checks
import registry
import theme
from registry import action

ON, OFF = {"on", "yes", "true", "enable", "enabled", ""}, {"off", "no", "false", "disable", "disabled"}


def _on(value: str) -> bool:
    v = value.lower()
    if v not in ON | OFF:
        raise ValueError("say on or off")
    return v in ON


def _later(seconds, f):
    t = threading.Timer(seconds, f)
    t.daemon = True
    t.start()


@action("open_full_hud", "leaves the orb, shows the full screen; also 'exit desktop mode'")
def _hud(_):
    registry.ui.set_mode("hud")
    return "The full screen is open." if registry.ui.mode == "hud" else "NOT done: the screen did not open."


@action("orb_mode", "becomes the small orb on the desktop; also 'desktop mode', 'minimize to the orb'")
def _orb(_):
    if not registry.ui._win._ready:
        return "NOT done: finish the first setup first, the API keys are missing."
    registry.ui.set_mode("orb")
    return "I am the orb on the desktop now." if registry.ui.mode == "orb" else "NOT done: the orb did not open."


@action("switch_identity", "value jarvis or vengeance; empty switches to the other one")
def _identity(value):
    low = value.lower()
    want = "vengeance" if "veng" in low else "jarvis" if "jarvis" in low else "jarvis" if theme.current() == "vengeance" else "vengeance"
    if low and "veng" not in low and "jarvis" not in low:
        return "NOT done: there are only Jarvis and Vengeance."
    if want == theme.current():
        return f"I am {theme.me()['name']} already."
    registry.ui.set_identity(want)
    if registry.live:
        registry.live.switch("identity", want)
    registry.ui.write_log(f"SYS: Identity: {theme.me()['name']}")
    return f"Changing to {theme.me()['name']}. Say nothing now."


@action("ambient_mode", "the orb breathes and moves; value on or off")
def _ambient(value):
    appstate.put(ambient=_on(value))
    return f"Ambient mode is {'on' if appstate.get('ambient') else 'off'}."


@action("orb_size", "value small, medium, large, or a number from 64 to 260")
def _size(value):
    v = {"small": 80, "medium": 112, "large": 180, "bigger": appstate.get("orb_size") + 40, "smaller": appstate.get("orb_size") - 40}.get(value.lower())
    size = v if v is not None else float(value)
    registry.ui.on_window_thread(lambda: registry.ui.orb.resize_to(size))
    return f"The orb is {appstate.get('orb_size')} pixels wide."


@action("open_memory_graph", "value: words to search for, may be empty")
def _graph(value):
    registry.ui.open_window("graph", value)
    return "The memory graph is open."


@action("open_settings", "value: display, voice, startup, files, brain, workflows, missions or system")
def _settings(value):
    registry.ui.open_window("settings", value)
    return "Settings are open."


@action("open_files", "the file workspace: drives, folders, search; to look at a certain place use file_workspace")
def _files(_):
    registry.ui.open_window("files")
    return "The file workspace is open."


@action("open_workshop", "agents at work, new features from GitHub, added abilities; value: features, agents or abilities")
def _workshop(value):
    registry.ui.open_window("workshop", value)
    return "The workshop is open."


@action("open_missions", "shows the checklist of the mission and the history")
def _missions(_):
    import missions
    registry.ui.open_window(*(("mission",) if missions.current() else ("settings", "missions")))
    return missions.status()


@action("show_logs", "opens the logs and tells the last errors")
def _logs(_):
    import logs
    registry.ui.open_window("settings", "system")
    bad = logs.tail(3, errors=True)
    return "The logs are open. " + ("Last errors: " + " | ".join(x[:170] for x in bad) if bad else "There are no errors in them.")


@action("diagnose", "checks everything: connection, keys, sound, camera, memory, listener, Rust, errors")
def _diagnose(_):
    return diagnostics.full()


@action("status", "value: what to check, e.g. display, identity, wake listener, startup, files, rust engine; empty: the most important")
def _status(value):
    names = [n for n in registry.STATUS if value and (value.lower() in n or n in value.lower())]
    return registry.report(names or ["identity", "display", "voice connection", "microphone", "wake listener", "missions"])


@action("check_camera", "really takes one picture and throws it away")
def _camera(_):
    import sight
    try:
        size = len(sight.picture())
    except sight.Dark:
        return "PROBLEM: the camera answers but the picture is black. Its cover may be closed."
    return f"The camera works: it gave a picture of {size // 1024} KB, which was not kept."


@action("check_microphone", "measures the microphone now")
def _mic(_):
    return registry.report(["microphone"])


@action("show_ram_usage", "memory and processor use of all my parts")
def _ram(_):
    return registry.report(["resources"])


@action("mute_microphone", "value on (deaf) or off (listening)")
def _mute(value):
    want = _on(value)
    registry.ui.on_window_thread(lambda: setattr(registry.ui, "muted", want))
    return "My microphone is off. Press F4 or the voice button to talk to me again." if registry.ui.muted else "My microphone is on."


@action("restart_audio", "opens microphone and speakers again and reconnects", confirm="restart my microphone, speakers and connection")
def _audio(_):
    if not registry.live:
        return "NOT done: I am not connected."
    registry.live.switch("audio", "")
    return "Restarting the sound now. Say nothing."


@action("restart_wake_listener", "restarts the program that waits for the wake phrase", confirm="restart the wake listener")
def _listener(_):
    import psutil
    import startup_windows
    old = [p for p in diagnostics.family() if diagnostics.role(p) == "wake listener"]
    for p in old:
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(old, 5)
    if not startup_windows.start_listener():
        return "NOT done: the wake listener is not installed. Run Install.bat."
    end = time.time() + 12
    while time.time() < end and not startup_windows.listening():
        time.sleep(0.2)
    return "The wake listener runs again." if startup_windows.listening() else "NOT done: it did not start. Look at wake/wake.log."


@action("wake_sensitivity", "how easily the wake phrase opens me; value higher, lower, or 0 to 100")
def _sensitivity(value):
    now, v = float(appstate.get("wake_sensitivity")), value.lower().strip(" %")
    new = now + 0.1 if v in ("higher", "up", "more") else now - 0.1 if v in ("lower", "down", "less") else float(v) / 100
    appstate.put(wake_sensitivity=round(min(1.0, max(0.0, new)), 2))
    return f"Wake sensitivity is {appstate.get('wake_sensitivity') * 100:.0f} percent."


@action("start_with_windows", "value off, listener (in the background) or orb (a sleeping orb on the desktop)")
def _start(value):
    import startup_windows
    v = value.lower() or "listener"
    return startup_windows.set_state({"on": "listener", "no": "off", "yes": "listener"}.get(v, v))


@action("minimize", "takes the full screen away, I keep listening; becomes the orb if the screen is not open")
def _minimize(_):
    ui = registry.ui
    if ui.mode == "orb":
        return "I am the small orb already."
    ui.on_window_thread(lambda: ui._win.showMinimized())
    return "Minimized. I still listen." if ui.on_window_thread(lambda: ui._win.isMinimized()) else "NOT done: Windows did not minimize me."


@action("standby", "closes the connection and sleeps until the wake phrase")
def _standby(_):
    import startup_windows
    if not startup_windows.start_listener():
        return "NOT done: nobody would hear the wake phrase, the wake listener is not installed."
    end = time.time() + 10
    while time.time() < end and not startup_windows.listening():
        time.sleep(0.2)
    if not startup_windows.listening():
        return "NOT done: the wake listener did not start, so I would not hear you."
    _later(4, close)
    return "Going to sleep in a moment. Tell the user in a few words that the wake phrase or the desktop icon brings you back."


@action("exit", "ends me completely", confirm="close me completely")
def _exit(_):
    _later(3, close)
    return "Closing. Say goodbye in two or three words."


def close():
    """A clean end: nothing half written, camera and sound given back."""
    import logs
    try:
        import sys
        if "camera" in sys.modules and sys.modules["camera"].running():
            sys.modules["camera"].stop()
        from memory import graph
        graph.talk.save()
        import plugins
        plugins.stop()
        logs.add("closed")
        logs.flush()
    finally:
        registry.ui.quit()
        time.sleep(3)
        os._exit(0)  # only if a thread still holds the window
