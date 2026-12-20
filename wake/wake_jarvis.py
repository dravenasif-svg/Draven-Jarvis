"""Offline "Wake up Jarvis" listener: opens Jarvis when it hears the phrase.

Audio is checked in memory on this PC only; it is never saved or sent anywhere.
While Jarvis is open the listener lets go of the microphone.

  wake_jarvis.py            run the listener
  wake_jarvis.py --stop     stop a running listener
  wake_jarvis.py --wav F..  print the detection score of WAV files (16 kHz mono)
"""
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import psutil
import vosk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import standby  # noqa: E402

JARVIS = HERE.parent / "main.py"
PYTHON = Path(sys.base_prefix) / "python.exe"  # the Python that this listener's .venv was made with
LOG, PID = HERE / "wake.log", HERE / "wake.pid"
THRESHOLD = 0.4  # raise towards 1.0 if it triggers by mistake, lower if it misses you
# Two word lists are checked side by side; either one hearing the phrase is enough.
GRAMMARS = [["wake up jarvis", "[unk]"],
            ["wake up jarvis", "wake up", "hey jarvis", "jarvis", "travis", "[unk]"]]
NAMES = {"jarvis", "travis"}  # "Wake up Jarvis" is sometimes heard as "wake up travis"
RATE, FRAME = 16000, 1280  # 80 ms


def log(text):
    if LOG.exists() and LOG.stat().st_size > 200_000:
        LOG.unlink()
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")


def load_model():
    vosk.SetLogLevel(-1)
    return vosk.Model(str(HERE / "vosk-model-small-en-us-0.15"))


class Detector:
    """Feed it 16 kHz audio pieces; returns the score when the phrase is heard, else 0."""

    def __init__(self, model):
        self.recs = [vosk.KaldiRecognizer(model, RATE, json.dumps(g)) for g in GRAMMARS]
        self.level = 3000.0
        self.near = ""  # last words that almost matched, for the log
        for r in self.recs:
            r.SetWords(True)
            r.SetPartialWords(True)  # react while the phrase is spoken, without waiting for silence

    @staticmethod
    def score(words):
        """Lowest word confidence of "wake up jarvis" said in one go, 0 if it is not there."""
        best = 0.0
        for a, b, c in zip(words, words[1:], words[2:]):
            if (a["word"], b["word"]) == ("wake", "up") and c["word"] in NAMES and c["start"] - b["end"] < 1.0:
                best = max(best, min(a["conf"], b["conf"], c["conf"]))
        return best

    def feed(self, data):
        x = np.frombuffer(data, np.int16).astype(np.float32)
        # Bring a quiet voice up to a normal level.
        self.level = max(float(np.abs(x).max()), self.level * 0.985, 60.0)
        data = np.clip(x * min(8000 / self.level, 40.0), -32767, 32767).astype(np.int16).tobytes()
        best = 0.0
        for r in self.recs:
            if r.AcceptWaveform(data):
                words = json.loads(r.Result()).get("result", [])
                text = " ".join(w["word"] for w in words if w["word"] != "[unk]")
                if "jarvis" in text or "travis" in text:
                    self.near = text
            else:
                words = json.loads(r.PartialResult()).get("partial_result", [])
            best = max(best, self.score(words))
        if best >= THRESHOLD:
            for r in self.recs:
                r.Reset()
            return best
        return 0.0


def default_mic():
    """Changes when a mic is plugged in, removed or made the default. Does not disturb recording."""
    winmm = ctypes.windll.winmm
    wanted, flags = ctypes.c_uint(0), ctypes.c_uint(0)
    winmm.waveInMessage(ctypes.c_void_p(0xFFFFFFFF), 0x2015, ctypes.byref(wanted), ctypes.byref(flags))
    caps = ctypes.create_string_buffer(80)
    winmm.waveInGetDevCapsW(ctypes.c_size_t(wanted.value), caps, 80)
    return winmm.waveInGetNumDevs(), caps.raw[8:72]


def jarvis_running():
    """Is Jarvis open? A hidden copy waiting to be woken does not count."""
    if standby.awake():
        return True
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() not in ("python.exe", "pythonw.exe"):
                continue
            if "--standby" in p.cmdline():
                continue
            for arg in p.cmdline()[1:]:
                if Path(arg).name.lower() == "main.py" and (Path(p.cwd()) / arg).resolve() == JARVIS:
                    return True
        except (psutil.Error, OSError):
            continue
    return False


def song_on():
    """Jarvis plays his intro song, so no beep is needed."""
    try:
        return (HERE.parent / "config" / "intro_song.txt").read_text().strip() != "off"
    except OSError:
        return (HERE.parent / "sounds" / "intro.wav").exists()


_spawned = 0.0


def keep_copy_ready(gently=False):
    """Have a loaded, hidden Jarvis waiting. At most one try every 20 seconds, unless the last one was used."""
    global _spawned
    if time.time() - _spawned < 20 or standby.waiting():
        return
    _spawned = time.time()
    subprocess.Popen([str(PYTHON), str(JARVIS), "--standby"], cwd=str(JARVIS.parent),
                     creationflags=subprocess.CREATE_NO_WINDOW | (subprocess.BELOW_NORMAL_PRIORITY_CLASS if gently else 0),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_jarvis():
    """Wake the hidden copy, or start Jarvis the slow way if there is none."""
    global _spawned
    _spawned = 0.0
    if not song_on():
        import winsound
        threading.Thread(target=winsound.Beep, args=(880, 120)).start()
    if standby.wake():
        end = time.time() + 12  # it may still be loading
        while time.time() < end and standby.waiting():
            if standby.awake():
                return
            time.sleep(0.05)
        if standby.awake():
            return
    subprocess.Popen([str(PYTHON), str(JARVIS)], cwd=str(JARVIS.parent),
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    time.sleep(3)


_home = None  # kept open while Jarvis should know that "daddy's home" was said


def hear_daddy(model, pieces, using, recent):
    """Just after "Wake up Jarvis": did the user go on with "daddy's home"? Jarvis opens meanwhile."""
    global _home
    rec = vosk.KaldiRecognizer(model, RATE, json.dumps(["daddy's home", "daddy home", "daddy", "home", "[unk]"]))
    end = time.time() + 2.6
    data = b"".join(recent)
    while time.time() < end:
        x = np.frombuffer(data, np.int16).astype(np.float32)
        data = np.clip(x * min(8000 / max(float(np.abs(x).max()), 60.0), 12.0), -32767, 32767).astype(np.int16)
        done = rec.AcceptWaveform(data.tobytes())
        text = json.loads(rec.Result())["text"] if done else json.loads(rec.PartialResult())["partial"]
        if "daddy" in text and "home" in text:
            _home = standby.say_daddy_is_home()
            return True
        try:
            label, data = pieces.get(timeout=0.3)
            while label != using:
                label, data = pieces.get(timeout=0.3)
        except queue.Empty:
            data = bytes(FRAME * 2)
    return False


DEAD = 3  # a muted mic gives a level of 0 or 1; even a silent room gives more


def built_in_mic(sd):
    """The laptop's own mic, or None. Bluetooth headsets are left alone: using their mic ruins their sound."""
    default = sd.query_devices(kind="input")["name"]
    for i, d in enumerate(sd.query_devices()):
        if (d["max_input_channels"] and "Array" in d["name"] and d["name"] != default
                and sd.query_hostapis(d["hostapi"])["name"] == "MME"):
            return i
    return None


def listen(model):
    """Return the score once the phrase is heard, or 0 when the mics should be reopened.

    Listens to the default mic, and to the laptop's own mic while the default one is muted."""
    import sounddevice as sd
    # Look for microphones again, so the current default one is used.
    sd._terminate()
    sd._initialize()
    pieces = queue.Queue()

    def opened(device, label):
        return sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME, device=device,
                                 latency="high", callback=lambda d, *_: pieces.put((label, bytes(d))))

    mic_id, streams = default_mic(), [opened(None, "default")]
    spare = built_in_mic(sd)
    if spare is not None:
        try:
            streams.append(opened(spare, "spare"))
        except sd.PortAudioError:
            pass
    dets = {"default": Detector(model), "spare": Detector(model)}
    checked = alive = time.time()
    using, recent = "default", []
    try:
        for s in streams:
            s.start()
        while True:
            label, data = pieces.get(timeout=5)  # no sound data at all: queue.Empty, and main() reopens
            now = time.time()
            if label == "default" and np.abs(np.frombuffer(data, np.int16).astype(int)).max() > DEAD:
                alive = now
            use = "spare" if len(streams) > 1 and now - alive > 1.5 else "default"
            if use != using:
                using = use
                log("main mic is muted or silent, using the laptop mic" if use == "spare" else "main mic is back")
            if label == using:
                score = dets[label].feed(data)
                recent = (recent + [data])[-3:]
                if score:
                    log(f"heard 'Wake up Jarvis' ({score:.2f}), opening Jarvis")
                    opening = threading.Thread(target=open_jarvis)
                    opening.start()
                    if hear_daddy(model, pieces, using, recent):
                        log("heard 'daddy's home'")
                    opening.join()
                    return score
                if dets[label].near:
                    log(f"almost: heard '{dets[label].near}'")
                    dets[label].near = ""
            # Reopen only when the default mic changed: nothing is heard during the moment that takes.
            if now - checked > 2:
                checked = now
                if default_mic() != mic_id or jarvis_running():
                    return 0
                keep_copy_ready()
    finally:
        for s in streams:
            s.close()


def stop():
    try:
        p = psutil.Process(int(PID.read_text()))
        if any(Path(a).name == Path(__file__).name for a in p.cmdline()):
            p.terminate()
            print("Wake word listener stopped.")
            return
    except (OSError, ValueError, psutil.Error):
        pass
    print("The wake word listener is not running.")


def main():
    global _home
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW(None, False, "JarvisWakeWordListener")
    if ctypes.get_last_error() == 183:  # already running
        return
    PID.write_text(str(os.getpid()))
    model = load_model()
    log("listener started")
    while True:
        try:
            opened = time.time()
            while jarvis_running():
                # The next copy loads while this Jarvis is open (after his song), so closing him and
                # calling again is quick too.
                if time.time() - opened > 20:
                    keep_copy_ready(gently=True)
                time.sleep(0.3)
            keep_copy_ready()
            if _home:
                standby.close(_home)
                _home = None
            listen(model)
        except Exception as e:  # e.g. mic unplugged or PC waking from sleep
            log(f"problem, retrying: {type(e).__name__}: {e}")
            time.sleep(5)


if __name__ == "__main__":
    if "--stop" in sys.argv:
        stop()
    elif "--wav" in sys.argv:
        model = load_model()
        for path in sys.argv[sys.argv.index("--wav") + 1:]:
            det = Detector(model)
            with wave.open(path) as f:
                pcm = bytes(RATE * 2) + f.readframes(f.getnframes()) + bytes(RATE * 2)
            best = max(det.feed(pcm[i:i + FRAME * 2]) for i in range(0, len(pcm) - FRAME * 2, FRAME * 2))
            print(f"{best:.2f}  {'OPENS' if best >= THRESHOLD else '-----'}  {Path(path).stem}")
    else:
        main()
