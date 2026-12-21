"""Offline "Wake up Jarvis" listener for both identities: opens him when it hears the phrase, "Wake up Vengeance" opens Vengeance.

Audio is checked in memory on this PC only; it is never saved or sent anywhere.
While Jarvis is open the listener lets go of the microphone.
A cheap check (engine.Ear) runs all the time; the speech recognizer only works while there is sound above the room noise.

  wake_jarvis.py            run the listener
  wake_jarvis.py --stop     stop a running listener
  wake_jarvis.py --calibrate   measure the room, the voice and two claps; one line of JSON for each step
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

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # otherwise numpy sets 350 MB aside, one buffer for each core
import numpy as np
import psutil
import vosk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import appstate  # noqa: E402
import engine  # noqa: E402
import standby  # noqa: E402

JARVIS = HERE.parent / "main.py"
PYTHON = Path(sys.base_prefix) / "python.exe"  # the Python that this listener's .venv was made with
LOG, PID = HERE / "wake.log", HERE / "wake.pid"
# Two word lists are checked side by side; either one hearing the phrase is enough.
GRAMMARS = [["wake up jarvis", "wake up vengeance", "[unk]"],
            ["wake up jarvis", "wake up vengeance", "wake up", "hey jarvis", "jarvis", "travis", "vengeance", "daddy's home", "[unk]"]]
NAMES = {"jarvis": "jarvis", "travis": "jarvis", "vengeance": "vengeance"}  # "Jarvis" is sometimes heard as "travis"
RATE, FRAME = 16000, 1280  # 80 ms
BEFORE = 6   # pieces kept from before the sound began, so the first word is whole
HOLD = 3     # pieces of 80 ms for which the phrase has to stay recognized
HELP = 6.0   # seconds in which two claps or "daddy's home" help a half-heard phrase


def threshold():
    """0.4 at the usual sensitivity of 0.6; higher sensitivity opens more easily."""
    return 0.7 - 0.5 * min(1.0, max(0.0, float(appstate.get("wake_sensitivity"))))


def clap_sharpness():
    return 24.0 * 0.25 ** min(1.0, max(0.0, float(appstate.get("clap_sensitivity"))))


def log(text):
    if LOG.exists() and LOG.stat().st_size > 200_000:
        LOG.unlink()
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")


def load_model():
    vosk.SetLogLevel(-1)
    return vosk.Model(str(HERE / "vosk-model-small-en-us-0.15"))


class Detector:
    """Feed it 16 kHz pieces of one microphone. Returns (score, who) when the phrase was heard, else None."""

    def __init__(self, model, floor=None):
        self.recs = [vosk.KaldiRecognizer(model, RATE, json.dumps(g)) for g in GRAMMARS]
        self.level = 3000.0
        self.ear = engine.Ear(float(appstate.get("wake_floor") or 0) if floor is None else floor)
        self.before, self.open = [], False
        self.near = ""           # last words that almost matched, for the log
        self.weak = (0.0, "")    # when the phrase was half heard, and for whom
        self.helped = 0.0        # when two claps or "daddy's home" came
        self.why, self.held = "", 0
        self.need, self.sharp, self.claps = threshold(), clap_sharpness(), appstate.get("claps")
        for r in self.recs:
            r.SetWords(True)
            r.SetPartialWords(True)  # react while the phrase is spoken, without waiting for silence

    @staticmethod
    def score(words):
        """(lowest word confidence, who) of the phrase said in one go."""
        best = (0.0, "")
        for a, b, c in zip(words, words[1:], words[2:]):
            if (a["word"], b["word"]) == ("wake", "up") and c["word"] in NAMES and c["start"] - b["end"] < 1.0:
                best = max(best, (min(a["conf"], b["conf"], c["conf"]), NAMES[c["word"]]))
        return best

    def feed(self, data, now=None):
        now = time.time() if now is None else now
        listening, pairs, _, _ = self.ear.feed(data, 2.2, self.sharp)
        found = None
        if pairs and self.claps != "off":
            self.helped, self.why = now, "two claps"
            if self.claps == "alone":
                found = (1.0, "")
        if listening:
            if not self.open:
                self.open = True
                for old in self.before:
                    found = self._hear(old, now) or found
            found = self._hear(data, now) or found
        elif self.open:  # it is quiet again: finish the sentence and start fresh
            self.open = False
            found = self._hear(bytes(FRAME * 2), now, last=True) or found
        self.before = (self.before + [data])[-BEFORE:]
        if not found and self.weak[0] and self.helped and abs(self.weak[0] - self.helped) < HELP and now - max(self.weak[0], self.helped) < 1:
            found = (self.need, self.weak[1])
            self.why = f"half heard, with {self.why}"
        if found:
            self.weak, self.helped = (0.0, ""), 0.0
            for r in self.recs:
                r.Reset()
        return found

    def _hear(self, data, now, last=False):
        x = np.frombuffer(data, np.int16).astype(np.float32)
        # Bring a quiet voice up to a normal level.
        self.level = max(float(np.abs(x).max()), self.level * 0.985, 60.0)
        data = np.clip(x * min(8000 / self.level, 40.0), -32767, 32767).astype(np.int16).tobytes()
        best, sure = (0.0, ""), last
        for r in self.recs:
            if r.AcceptWaveform(data) or last:
                sure = True
                words = json.loads(r.FinalResult() if last else r.Result()).get("result", [])
                text = " ".join(w["word"] for w in words if w["word"] != "[unk]")
                name = next((NAMES[n] for n in NAMES if n in text.split()), "")
                if name:
                    self.near = text
                    # Half heard: the name alone does not count, it comes up in talk about Jarvis.
                    if "wake" in text or "up" in text.split() or "hey" in text or "home" in text:
                        self.weak = (now, name)
                if "daddy's home" in text:
                    self.helped, self.why = now, "'daddy's home'"
            else:
                words = json.loads(r.PartialResult()).get("partial_result", [])
            best = max(best, self.score(words))
        # In the middle of a sentence the first guess is often wrong; the same guess in three pieces is not.
        self.held = self.held + 1 if best[0] >= self.need else 0
        if best[0] >= self.need and (sure or self.held >= HOLD):
            self.held = 0
            self.why = f"{best[0]:.2f}"
            return best
        if best[0]:
            self.weak = (now, best[1])
        return None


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
    return standby.awake()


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


def built_in_mic(sd, chosen):
    """The laptop's own mic, or None. Bluetooth headsets are left alone: using their mic ruins their sound."""
    default = sd.query_devices(chosen, kind="input")["name"]
    for i, d in enumerate(sd.query_devices()):
        if (d["max_input_channels"] and "Array" in d["name"] and d["name"] != default
                and sd.query_hostapis(d["hostapi"])["name"] == "MME"):
            return i
    return None


def settings():
    return [appstate.get(k) for k in ("mic", "wake_sensitivity", "claps", "clap_sensitivity", "wake_floor")]


def microphones(sd):
    """The chosen or default mic, and the laptop's own one: a headset mic often goes silent between words."""
    sd._terminate()
    sd._initialize()  # look for microphones again
    pieces = queue.Queue(maxsize=200)

    def heard(label):
        def callback(d, *_):
            try:
                pieces.put_nowait((label, bytes(d)))
            except queue.Full:
                pass
        return callback

    def opened(device, label):
        return sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME, device=device,
                                 latency="high", callback=heard(label))
    chosen = appstate.find_mic(sd)
    streams = {}
    try:
        streams["main mic"] = opened(chosen, "main mic")
    except sd.PortAudioError:
        chosen = None
        streams["main mic"] = opened(None, "main mic")
    spare = built_in_mic(sd, chosen)
    if spare is not None:
        try:
            streams["laptop mic"] = opened(spare, "laptop mic")
        except sd.PortAudioError:
            pass
    return streams, pieces


def listen(model):
    """Return True once the phrase is heard, False when the mics should be reopened."""
    import sounddevice as sd
    mic_id, now_set = default_mic(), settings()
    streams, pieces = microphones(sd)
    dets = {label: Detector(model) for label in streams}
    checked, recent = time.time(), {label: [] for label in streams}
    last = dict.fromkeys(streams, checked)
    given = checked - 105
    try:
        for s in streams.values():
            s.start()
        while True:
            label, data = pieces.get(timeout=5)  # no sound data at all: queue.Empty, and main() reopens
            now = last[label] = time.time()
            det = dets[label]
            found = det.feed(data, now)
            recent[label] = (recent[label] + [data])[-3:]
            if found and not jarvis_running():
                who = f" for {found[1].capitalize()}" if found[1] else ""
                log(f"heard the wake phrase{who} ({det.why}) on the {label}, opening")
                if found[1] and ("vengeance" == found[1]) != (appstate.get("identity") == "vengeance"):
                    # "Wake up Jarvis" opens whoever was used last; only the other name changes that.
                    if found[1] == "vengeance":
                        appstate.put(identity="vengeance")
                opening = threading.Thread(target=open_jarvis)
                opening.start()
                if "daddy" in det.why:
                    global _home
                    _home = standby.say_daddy_is_home()
                elif hear_daddy(model, pieces, label, recent[label]):
                    log("heard 'daddy's home'")
                opening.join()
                return True
            if now - given > 120 and now - det.weak[0] > HELP:  # most of the speech model is hardly ever touched
                given = now
                standby.give_back_memory()
            if det.near:
                log(f"almost: heard '{det.near}' on the {label}")
                det.near = ""
            if now - checked > 2:
                checked = now
                if default_mic() != mic_id or settings() != now_set or jarvis_running():
                    return False
                if any(now - t > 5 for t in last.values()):
                    log("a microphone stopped sending, opening it again")
                    return False
                keep_copy_ready()
    finally:
        for s in streams.values():
            s.close()


def calibrate():
    """Three short steps. Prints what to do and what was measured, and keeps the result."""
    import sounddevice as sd
    say = lambda **d: print(json.dumps(d), flush=True)
    model = load_model()
    streams, pieces = microphones(sd)
    for s in streams.values():
        s.start()
    try:
        def gather(seconds):
            while not pieces.empty():
                pieces.get_nowait()
            end = time.time() + seconds
            while time.time() < end:
                try:
                    yield pieces.get(timeout=1)
                except queue.Empty:
                    pass
        say(step="quiet", text="Stay quiet for three seconds.")
        levels = {k: [] for k in streams}
        for label, d in gather(3.5):
            levels[label].append(float(np.sqrt((np.frombuffer(d, np.int16).astype(np.float32) ** 2).mean())))
        floor = min(300.0, max((float(np.median(v)) for v in levels.values() if v), default=0.0))
        if not any(levels.values()):
            say(step="end", ok=False, text="No microphone sends any sound.")
            return
        say(step="phrase", text="Say: Wake up Jarvis. Three times, with a short pause.", noise=round(floor, 1))
        dets = {k: Detector(model, floor) for k in streams}
        for d in dets.values():
            d.need = 0.15
            d.claps = "off"
        scores, at = [], 0.0
        for label, d in gather(14):
            f = dets[label].feed(d)
            if f:
                if time.time() - at > 1.2:
                    scores.append(f[0])
                    at = time.time()
                    say(step="heard", n=len(scores), score=round(f[0], 2))
                elif scores:
                    scores[-1] = max(scores[-1], f[0])
            if len(scores) >= 3 and time.time() - at > 1:
                break
        say(step="claps", text="Now clap twice, like: clap, clap.")
        claps = 0.0
        ears = {(k, s): engine.Ear(floor) for k in streams for s in (0.2, 0.5, 0.8)}
        for label, d in gather(8):
            hit = [s for s in (0.2, 0.5, 0.8) if ears[(label, s)].feed(d, 2.2, 24.0 * 0.25 ** s)[1]]
            if hit:
                claps = hit[0]
                break
        new = dict(wake_floor=round(floor, 1))
        if scores:  # never stricter than usual, never so easy that talk opens him
            need = min(0.4, max(0.3, min(scores) * 0.8))
            new["wake_sensitivity"] = round((0.7 - need) / 0.5, 2)
        if claps:
            new["clap_sensitivity"] = round(min(0.8, max(0.5, claps + 0.1)), 2)
        appstate.put(**new)
        say(step="end", ok=bool(scores), phrase=len(scores), claps=bool(claps),
            text=f"Heard the phrase {len(scores)} of 3 times, " + ("and the claps. " if claps else "but not the claps. ") +
                 ("Saved." if scores else "Move closer to the microphone or choose another one, then try again."))
    finally:
        for s in streams.values():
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
    kernel.CreateMutexW(None, False, standby.LISTENER)
    if ctypes.get_last_error() == 183:  # already running
        return
    PID.write_text(str(os.getpid()))
    model = load_model()
    log(f"listener started, rust engine: {engine.about()}")
    wait = 1
    while True:
        try:
            opened = time.time()
            while jarvis_running():
                # The next copy loads while this Jarvis is open (after his song), so closing him and
                # calling again is quick too.
                if time.time() - opened > 20:
                    keep_copy_ready(gently=True)
                time.sleep(0.5)
            keep_copy_ready()
            if _home:
                standby.close(_home)
                _home = None
            started = time.time()
            listen(model)
            wait = 1
        except Exception as e:  # e.g. mic unplugged or PC waking from sleep
            if time.time() - started > 30:
                wait = 1
            if wait == 1:  # once, not every time while no mic is there
                log(f"problem, trying again: {type(e).__name__}: {e}")
            time.sleep(wait)
            wait = min(wait * 2, 15)


if __name__ == "__main__":
    if "--stop" in sys.argv:
        stop()
    elif "--calibrate" in sys.argv:
        calibrate()
    elif "--wav" in sys.argv:
        model = load_model()
        for path in sys.argv[sys.argv.index("--wav") + 1:]:
            det = Detector(model)
            with wave.open(path) as f:
                pcm = bytes(RATE * 2) + f.readframes(f.getnframes()) + bytes(RATE * 2)
            hits = [h for i in range(0, len(pcm) - FRAME * 2, FRAME * 2) if (h := det.feed(pcm[i:i + FRAME * 2], i / 32000 + 1))]
            print(f"{'OPENS ' + str(hits[0]) if hits else '-----'}  {det.near}  {Path(path).stem}")
    else:
        main()
