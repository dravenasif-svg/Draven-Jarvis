"""Live numbers for the Jarvis screens (versions 2 and 3). Everything shown is read from this PC; nothing is made up."""
import collections
import ctypes
import json
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import psutil

import standby

ROOT = Path(__file__).resolve().parent
SETTINGS = ROOT / "config" / "screen.json"
OUTREACH = Path.home() / "video-automation/remotion-studio/outreach/sent-contacts.md"
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_setting(key, value):
    SETTINGS.write_text(json.dumps({**settings(), key: value}, indent=2), encoding="utf-8")


def outreach() -> dict | None:
    """People emailed and people who answered, from the outreach log."""
    try:
        text = Path(settings().get("outreach_log", OUTREACH)).read_text(encoding="utf-8")
    except OSError:
        return None
    sent = {}
    for part in re.split(r"(?m)^(?=#{1,2} )", text):
        head, _, body = part.partition("\n")
        if re.search(r"reply log|not delivered|bump", head, re.I):
            continue
        day = re.search(r"20\d\d-\d\d-\d\d", head)
        for row in body.split("\n"):
            for mail in _MAIL.findall(row)[:1]:
                sent.setdefault(mail.lower(), day[0] if day else "2026-11-10")
    answered = {}
    real = re.compile(r"real reply|interested|\breplied\b|opt-out|asked to be removed", re.I)
    robot = re.compile(r"check run|auto-?reply|automated|automatic|out-of-office|bounce|sales pitch", re.I)
    for row in text.split("\n"):
        if re.match(r"20\d\d-\d\d-\d\d", row) and real.search(row) and not robot.search(row):
            for mail in _MAIL.findall(row)[:1]:
                if mail.lower() in sent:
                    answered.setdefault(mail.lower(), row[:10])
    if not sent:
        return None
    per = collections.Counter(sent.values())
    today = date.today()

    def this_week(days):
        return sum(1 for d in days if 0 <= (today - date.fromisoformat(d)).days < 7)

    days = sorted(per)
    # Share of the people emailed so far who had answered, at the end of each sending day.
    rates, total = [], 0
    for d in days:
        total += per[d]
        rates.append(100 * sum(1 for a in answered.values() if a <= d) / total)
    return dict(sent=len(sent), replies=len(answered), rate=100 * len(answered) / len(sent),
                week=this_week(sent.values()), week_replies=this_week(answered.values()),
                per_day=[per[d] for d in days], rates=rates, peak=max(per.values()))


def schedule() -> list[tuple[datetime, str, str]]:
    """What this PC will do next, including reminders set through Jarvis."""
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        service = win32com.client.Dispatch("Schedule.Service")
        service.Connect()
        rows, seen, now = [], set(), datetime.now()
        for task in service.GetFolder("\\").GetTasks(0):
            n = task.NextRunTime
            when = datetime(n.year, n.month, n.day, n.hour, n.minute)
            if task.Name.startswith("PlatformExperiences"):  # Windows' own housekeeping
                continue
            if not task.Enabled or not now <= when <= now + timedelta(days=2):
                continue
            if task.Name.startswith("MARKReminder_"):
                note = task.Definition.RegistrationInfo.Description or "Reminder"
                rows.append((when, re.sub(r"^MARK Reminder:\s*", "", note), "Jarvis"))
                continue
            what = re.sub(r"[-_ ]*(S-1-[\d-]+|\{.*?\})", "", task.Name).replace("_", " ").strip()
            what = re.sub(r"(?i)\s*task$", "", re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", what)).replace("One Drive", "OneDrive")
            brands = ("OneDrive", "Adobe", "NVIDIA", "Google", "Microsoft")
            who = next((b for b in brands if b.lower() in what.lower()), "Windows")
            if what not in seen:
                seen.add(what)
                rows.append((when, what, who))
        return sorted(rows)
    finally:
        pythoncom.CoUninitialize()


_NICE = {"chrome": "Google Chrome", "msedge": "Microsoft Edge", "claude": "Claude", "python": "Python and Jarvis",
         "explorer": "Windows Explorer", "code": "VS Code", "node": "Node.js", "msmpeng": "Windows Security",
         "msedgewebview2": "Edge WebView", "svchost": "Windows services", "memcompression": "Windows memory store"}


def _programs():
    used = collections.Counter()
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            used[re.sub(r"(?i)\.exe$", "", p.info["name"] or "")] += p.info["memory_info"].rss
        except (psutil.Error, AttributeError):
            pass
    return [(_NICE.get(n.lower(), n), b / 2**20) for n, b in used.most_common(3)]


def _ping() -> float | None:
    try:
        t = time.perf_counter()
        socket.create_connection(("generativelanguage.googleapis.com", 443), 2).close()
        return (time.perf_counter() - t) * 1000
    except OSError:
        return None


def _graphics_temp() -> float | None:
    """The only chip temperature this PC reports without administrator rights."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"], timeout=5,
                             capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout
        return float(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def _windows_security() -> dict | None:
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        w = win32com.client.GetObject(r"winmgmts:\\.\root\Microsoft\Windows\Defender")
        s = list(w.InstancesOf("MSFT_MpComputerStatus"))[0]
        ends = [str(e)[:8] for e in (s.QuickScanEndTime, s.FullScanEndTime) if e]
        days = (date.today() - datetime.strptime(max(ends), "%Y%m%d").date()).days if ends else None
        return dict(on=bool(s.RealTimeProtectionEnabled), days=days,
                    active=sum(1 for t in w.InstancesOf("MSFT_MpThreat") if t.IsActive))
    finally:
        pythoncom.CoUninitialize()


# --- weather: Open-Meteo, free and without an account; it is only told which city ---------------------
def _get(url, **q):
    with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(q)}", timeout=8) as r:
        return json.load(r)


def _sky(code: int, day: bool) -> tuple[str, str]:
    if code in (0, 1):
        return "clear", "sun" if day else "moon"
    if code == 2:
        return "partly cloudy", "cloud"
    if code == 3:
        return "cloudy", "cloud"
    if code in (45, 48):
        return "foggy", "cloud"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow", "snow"
    return ("thunderstorm" if code >= 95 else "rain"), "rain"


def weather() -> dict | None:
    city = settings().get("city")
    if not city:
        return None
    d = _get("https://api.open-meteo.com/v1/forecast", latitude=city["lat"], longitude=city["lon"], timezone="auto",
             current="temperature_2m,weather_code,is_day", hourly="temperature_2m", forecast_hours=8)
    now, h = d["current"], d["hourly"]
    sky, icon = _sky(now["weather_code"], bool(now["is_day"]))
    return dict(city=city["name"], now=now["temperature_2m"], sky=sky, icon=icon,
                next=[(h["time"][i][11:], h["temperature_2m"][i]) for i in (3, 6)])


hurry = threading.Event()  # set it to refresh the numbers now


def set_city(name: str) -> str:
    """Remember the city for the weather box. Returns what to tell the user."""
    name = name.strip()
    if not name:
        return "Which city? Ask the user."
    try:
        found = _get("https://geocoding-api.open-meteo.com/v1/search", name=name.split(",")[0].strip(), count=10).get("results")
    except OSError:
        return "The weather service did not answer. Try again in a minute."
    if not found:
        return f"No city called {name} was found. Ask the user to say it again."
    hints = [w.strip().lower() for w in name.split(",")[1:]]
    best = next((c for c in found if hints and all(
        any(w in str(c.get(k, "")).lower() for k in ("country", "admin1", "country_code")) for w in hints)), found[0])
    save_setting("city", {"name": best["name"], "lat": best["latitude"], "lon": best["longitude"]})
    hurry.set()
    place = ", ".join(x for x in (best["name"], best.get("admin1"), best.get("country")) if x)
    try:
        w = weather()
        return f"Weather city saved: {place}. Right now: {w['now']:.0f} degrees Celsius, {w['sky']}."
    except (OSError, KeyError):
        return f"Weather city saved: {place}."


class Feed:
    """Refreshes the numbers in the background, only while Jarvis is open."""

    def __init__(self, visible: threading.Event, metrics):
        self.visible, self.metrics = visible, metrics
        self.online = True
        self.programs, self.tasks, self.mail = [], [], None
        self.cpu = collections.deque([0.0] * 30, 30)
        self.body = dict(ping=None, temp=None, battery=None, plugged=False, disk=0.0, guard=None, weather=None)
        self.version = 0
        threading.Thread(target=self._fast, daemon=True).start()
        threading.Thread(target=self._slow, daemon=True).start()

    def _fast(self):
        while True:
            self.visible.wait()
            now = self.metrics.snapshot()["cpu"]
            if not any(self.cpu):
                self.cpu.extend([now] * 30)
            self.cpu.append(now)
            self.version += 1
            time.sleep(2)

    def _slow(self):
        # The heavy jobs run once while Jarvis is hidden and then only after the intro song: doing
        # them while he opens made the song stutter.
        heavy = (self._apps, self._plan, self._post, self._guard)
        for job in (*heavy, self._net, self._body, self._sky):  # all once, so the screen opens with numbers
            self._try(job)
        self.version += 1
        self.visible.wait()
        time.sleep(5.2)  # the opening animation (startup.py) covers the screen and should run smoothly
        opened, n, rushed = time.time(), 0, False
        while True:
            self.visible.wait()
            for job, every in ((self._net, 1), (self._body, 1), (self._apps, 1), (self._plan, 2), (self._post, 20),
                               (self._guard, 20), (self._sky, 60)):
                if n % every == 0 or (job == self._sky and (rushed or self.body["weather"] is None)):
                    if job not in heavy or time.time() - opened > 25:
                        self._try(job)
                        time.sleep(0.2)
            n += 1
            rushed = hurry.wait(15)
            hurry.clear()

    @staticmethod
    def _try(job):
        try:
            job()
        except Exception as e:
            print(f"[SCREEN] {job.__name__}: {e}")

    def _net(self):
        self.body["ping"] = _ping()
        self.online = self.body["ping"] is not None

    def _body(self):
        b = psutil.sensors_battery()
        self.body.update(temp=_graphics_temp(), disk=shutil.disk_usage(ROOT.anchor).free / 1e9,
                         battery=b.percent if b else None, plugged=bool(b and b.power_plugged))

    def _guard(self):
        self.body["guard"] = _windows_security()

    def _sky(self):
        self.body["weather"] = weather()

    def _apps(self):
        self.programs = _programs()

    def _plan(self):
        self.tasks = schedule()

    def _post(self):
        self.mail = outreach()

    def checks(self, linked: bool, muted: bool, mic_silent: bool) -> list[tuple[str, str, bool]]:
        winmm = ctypes.windll.winmm
        mic = "MUTED" if muted else "NO MIC" if not winmm.waveInGetNumDevs() else "SILENT" if mic_silent else "NOMINAL"
        try:
            json.loads((ROOT / "memory" / "long_term.json").read_text(encoding="utf-8"))
            memory = True
        except (OSError, ValueError):
            memory = False
        wake = standby._exists(standby._k.OpenMutexW, standby.LISTENER)

        def row(name, ok, bad):
            return name, "NOMINAL" if ok else bad, ok

        return [row("Voice link", linked, "OFFLINE"), ("Microphone", mic, mic == "NOMINAL"),
                row("Speakers", bool(winmm.waveOutGetNumDevs()), "NONE"), row("Internet", self.online, "OFFLINE"),
                row("Wake word", wake, "OFF"), row("Memory", memory, "EMPTY")]
