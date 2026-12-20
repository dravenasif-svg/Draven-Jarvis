"""Turns finger control (hand/hand_control.py) on and off. It runs as its own program, so it cannot slow Jarvis."""
import base64
import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

import standby

HAND = Path(__file__).resolve().parent / "hand"
MUTEX, STOP = "JarvisHandControl", "JarvisHandStop"
HOW = ("Thumb and index finger together is a left click, kept together it grabs; thumb and middle finger together is a "
       "right click. In the panels view the tabs and panels on the camera are grabbed and moved by hand, two hands stretch "
       "them. Spreading all the fingers wide zooms in, pinching them all together zooms out. In the mouse view the index finger moves the PC's pointer and two fingers up scroll.")
_lock = threading.Lock()
_pictures = queue.Queue()  # pictures asked for with picture()
_program = None       # the running camera window
on_command = None     # called with a dict when something is pressed on the camera window


def running() -> bool:
    return standby._exists(standby._k.OpenMutexW, MUTEX)


def send(**news) -> None:
    """Tell the camera window something: the state of Jarvis, numbers, or view="panels" / "mouse"."""
    p = _program
    if p and p.poll() is None:
        try:
            p.stdin.write(json.dumps(news) + "\n")
            p.stdin.flush()
        except (OSError, ValueError):
            pass


def picture(wait: float = 2.5) -> bytes | None:
    """The camera window's picture as JPEG, while it stays on. None if it does not hand one over."""
    while not _pictures.empty():
        _pictures.get_nowait()
    if not (_program and _program.poll() is None):
        return None
    send(look=True)
    try:
        return base64.b64decode(_pictures.get(timeout=wait)) or None
    except (queue.Empty, ValueError):
        return None


def start(view: str | None = None) -> str:
    """view: "panels", "mouse", or None for the one used last. Returns what to tell the user. Takes a few seconds."""
    global _program
    view = view if view in ("panels", "mouse") else None
    with _lock:
        if running():
            if view:
                send(view=view)
                return f"Hand control is on and shows the {view} view. {HOW}"
            return f"Hand control is already on. {HOW}"
        python = HAND / ".venv" / "Scripts" / "python.exe"
        if not python.exists():
            return "Hand control is not installed on this PC."
        with open(HAND / "last_messages.txt", "w", encoding="utf-8") as notes:  # errors, for repairs
            p = subprocess.Popen([str(python), str(HAND / "hand_control.py"), str(os.getpid())] + ([view] if view else []),
                                 cwd=str(HAND), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=notes, text=True,
                                 encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        _program = p
        lines = queue.Queue()

        def read():
            for line in p.stdout:
                if line.startswith("CMD "):
                    try:
                        if on_command:
                            on_command(json.loads(line[4:]))
                    except Exception as e:
                        print(f"[CAMERA] {e}")
                elif line.startswith("PIC"):
                    _pictures.put(line[3:].strip())
                else:
                    lines.put(line.strip())
            lines.put("ERROR It closed unexpectedly.")
        threading.Thread(target=read, daemon=True).start()
        end = time.time() + 25
        while time.time() < end:
            try:
                line = lines.get(timeout=1)
            except queue.Empty:
                continue
            if line == "READY":
                return f"Hand control is on. {HOW}"
            if line.startswith("ERROR"):
                return f"Hand control could not start: {line[6:]}"
        _ask_to_stop()
        return "Hand control could not start: the webcam did not answer."


def _ask_to_stop() -> bool:
    h = standby._k.OpenEventW(0x0002, False, STOP)
    if not h:
        return False
    standby._k.SetEvent(h)
    standby._k.CloseHandle(h)
    return True


def stop() -> str:
    if not _ask_to_stop():
        return "Hand control was already off."
    end = time.time() + 5
    while running() and time.time() < end:
        time.sleep(0.05)
    return "Hand control is off and the webcam is released."
