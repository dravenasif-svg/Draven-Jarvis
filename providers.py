"""Up to three AI services for thinking and building: primary, secondary, fallback. (The voice itself stays with Gemini Live.)

Without any setup these are the two keys Jarvis already has (config/api_keys.json, which is never changed here). Own keys are
kept in config/providers.json, encrypted by Windows for this user. Only free models are used unless the user allows others.
Which models exist is looked up once a day; which one does a job is decided from that list and from how well it worked."""
import base64
import json
import queue
import re
import threading
import time

import requests

import appstate
import logs

FILE, SEEN = appstate.ROOT / "config" / "providers.json", appstate.ROOT / "config" / "models.json"
OLD = appstate.ROOT / "config" / "api_keys.json"
URLS = {"openrouter": "https://openrouter.ai/api/v1", "gemini": "https://generativelanguage.googleapis.com/v1beta/openai", "other": ""}
JOBS = {"plan": "Planning", "code": "Writing code", "research": "Research", "review": "Checking and repairing", "quick": "Small questions"}
DEFAULT = [dict(name="OpenRouter", kind="openrouter", url="", key="", on=True, paid=False, models={}),
           dict(name="Gemini", kind="gemini", url="", key="", on=True, paid=False, models={}),
           dict(name="", kind="other", url="", key="", on=False, paid=False, models={})]
ROLES = ("Primary", "Secondary", "Fallback")
PATIENCE = 20  # seconds until a slow model gets company
_lock = threading.RLock()
_rest = {}     # (service, model) -> time until which it is left alone
_spent = {}    # service -> time at which its free requests of the day come back
_busy = {}     # (service, model) -> calls running now
_models = None


class NoModel(RuntimeError):
    pass


# --- the three places ----------------------------------------------------------------------------------------------
def load() -> list[dict]:
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = []
    return [{**d, **(saved[i] if i < len(saved) and isinstance(saved[i], dict) else {})} for i, d in enumerate(DEFAULT)]


def save(i: int, **new) -> None:
    """Change one place. A key is given in plain text and stored encrypted; '' goes back to the key Jarvis already has."""
    import win32crypt
    with _lock:
        all_ = load()
        if "key" in new and new["key"]:
            new["key"] = base64.b64encode(win32crypt.CryptProtectData(new["key"].strip().encode(), None, None, None, None, 1)).decode()
        url = new.get("url", all_[i]["url"]).strip().rstrip("/")
        if url and not re.match(r"https://|http://(localhost|127\.0\.0\.1)[:/]", url + "/"):
            raise ValueError("the address has to start with https:// (or be on this PC)")
        all_[i].update(new, url=url)
        appstate.write_json(FILE, all_)
        _rest.clear()
        _spent.clear()


def swap(a: int, b: int) -> None:
    with _lock:
        all_ = load()
        all_[a], all_[b] = all_[b], all_[a]
        appstate.write_json(FILE, all_)


def _key(p: dict) -> str:
    if p["key"]:
        import win32crypt
        try:
            return win32crypt.CryptUnprotectData(base64.b64decode(p["key"]), None, None, None, 1)[1].decode()
        except Exception:
            raise NoModel(f"the key of {p['name']} was saved by another Windows user. Enter it again")
    if p["kind"] in ("openrouter", "gemini"):
        try:
            return json.loads(OLD.read_text(encoding="utf-8")).get(p["kind"] + "_api_key", "").strip()
        except (OSError, ValueError):
            return ""
    return ""


def spent(p: dict) -> str:
    """When the free requests of a service come back, if they are used up for today; else ''."""
    t = _spent.get(_url(p), 0)
    return time.strftime("%H:%M", time.localtime(t)) if t > time.time() else ""


def ready(p: dict) -> bool:
    local = p["url"].startswith("http://")
    return bool(p["on"] and (_url(p)) and (local or _key(p)))


def _url(p):
    return p["url"] or URLS.get(p["kind"], "")


def _head(p):
    k = _key(p)
    return {"Authorization": f"Bearer {k}"} if k else {}


# --- which models there are -------------------------------------------------------------------------------------------
def catalogue(p: dict, fresh=False) -> list[dict]:
    """[dict(id, room, new, free)] of this service, looked up at most once a day."""
    global _models
    with _lock:
        if _models is None:
            try:
                _models = json.loads(SEEN.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                _models = {}
        old = _models.get(_url(p))
    if old and not fresh and time.time() - old["at"] < 86400:
        return old["list"]
    try:
        r = requests.get(_url(p) + "/models", headers=_head(p), timeout=12)
        r.raise_for_status()
        out = []
        for m in r.json()["data"]:
            price = m.get("pricing") or {}
            free = m["id"].endswith(":free") if p["kind"] == "openrouter" else p["kind"] == "gemini" and bool(
                re.fullmatch(r"(models/)?gemini-[\d.]+-flash(-lite)?", m["id"])) or p["url"].startswith("http://")
            if p["kind"] == "openrouter" and free and any(float(price.get(k) or 0) for k in ("prompt", "completion")):
                free = False
            if "text" in ((m.get("architecture") or {}).get("output_modalities") or ["text"]):
                out.append(dict(id=m["id"], room=int(m.get("context_length") or 0), new=int(m.get("created") or 0), free=free))
    except Exception as e:
        if old:
            return old["list"]
        raise NoModel(f"{p['name'] or 'the service'} gave no list of models: {_short(e)}")
    with _lock:
        _models[_url(p)] = dict(at=time.time(), list=out)
        appstate.write_json(SEEN, _models)
    return out


NOT = re.compile(r"guard|safety|embed|tts|image|audio|-vl|omni|robot|live|toolcall|translate|transcribe|rerank|computer|router|lyria|"
                 r"roleplay|uncensored|^~", re.I)
GOOD = {  # words in a model's name that speak for a job; only names that are in the list of the day are ever used
    "code": (("coder", 5), ("devstral", 4), ("codestral", 4), ("glm", 4), ("kimi", 4), ("qwen", 3), ("deepseek", 3), ("ultra", 3), ("minimax", 3),
             ("gpt-oss", 2), ("super", 2), ("lightning", 1), ("intellect", 1), ("gemma", 1), ("flash", 3), ("lite", -2), ("mini", -1), ("nano", -2)),
    "quick": (("lite", 4), ("lightning", 4), ("gemma", 4), ("flash", 3), ("nano", 1), ("ultra", -2)),
}


def _score(m: dict, job: str) -> float:
    name = m["id"].lower()
    s = sum(v for w, v in GOOD["quick" if job == "quick" else "code"] if w in name)
    billions = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)b\b", name)]
    if billions and max(billions) < 12:
        s -= 6
    if m["new"]:
        s -= min(4.0, (time.time() - m["new"]) / 86400 / 120)  # a year and a half old: 4 less
    ver = re.search(r"gemini-([\d.]+)", name)
    return s + (float(ver[1].rstrip(".")) if ver else 0) + _luck(name)


_tries = {}


def _luck(name):
    good, bad = _tries.get(name, (0, 0))
    return min(good, 4) * 0.5 - min(bad, 6) * 1.0


def options(p: dict, job: str) -> list[str]:
    """The models of this service for a job, the best first. The user's own choice always comes first."""
    mine = str(p["models"].get(job) or "").strip()
    out = [mine] if mine else []
    try:
        found = catalogue(p)
    except NoModel:
        if out:
            return out
        raise
    fit = [m for m in found if (m["free"] or p["paid"] and p["kind"] != "other") and not NOT.search(m["id"]) and not 0 < m["room"] < 32000]
    if job != "quick":  # very small models only waste time on real work
        fit = [m for m in fit if not (n := re.search(r"(?<![\d.])(\d+(?:\.\d+)?)b\b", m["id"])) or float(n[1]) >= 12] or fit
    if p["paid"]:  # allowed to cost money, but free ones still go first
        fit.sort(key=lambda m: not m["free"])
    return out + [m["id"] for m in sorted(fit, key=lambda m: (m["free"], _score(m, job)), reverse=True) if m["id"] != mine]


# --- asking -------------------------------------------------------------------------------------------------------------
def _short(e) -> str:
    return logs.clean(f"{type(e).__name__}: {e}")[:160]


def _line_up(job, skip, seat, why) -> list:
    """Every (service, model) that may be asked now, in the order in which they are."""
    out, now = [], time.time()
    for p in load():
        if not ready(p) or p["kind"] in skip:
            continue
        try:
            models = options(p, job)
        except NoModel as e:
            why.append(str(e))
            continue
        if spent(p):
            models = [m for m in models if not m.endswith(":free")] if p["paid"] else []
            why.append(f"the free requests of {p['name']} for today are used up until {spent(p)}")
        models = [m for m in models if _rest.get((_url(p), m), 0) < now][:6]
        if not p["models"].get(job) and len(models) > 1:
            k = seat % len(models)
            models = models[k:] + models[:k]
            models.sort(key=lambda m: _busy.get((_url(p), m), 0))
        out += [(p, m) for m in models]
    return out


def ask(job: str, system: str, text: str, as_json=False, room=4000, seconds=90, skip=(), stop=None, seat=0) -> tuple:
    """(answer, 'service / model'). Goes through primary, secondary and fallback until one answers. With as_json the answer is
    already read. seat: agents that work at the same time get different models, so no free one is asked by all of them.
    One that is slow gets company: after PATIENCE seconds another is asked too, and the first good answer counts."""
    why, end = [], time.time() + seconds * 2
    off = lambda: bool(stop and stop())
    for turn in range(2):
        line, asked, over, answers = _line_up(job, skip, seat, why), [], threading.Event(), queue.Queue()

        def go(p, m):
            answers.put((p, m, _one(p, m, system, text, as_json, room, seconds, why, lambda: over.is_set() or off())))

        def following(spare):
            """The next to ask. A spare one comes from another service if it can, and never from one that may cost money."""
            can = [x for x in line if not (spare and x[0]["paid"])]
            here = {_url(p) for p, _ in asked}
            x = next((x for x in can if spare and _url(x[0]) not in here), can[0] if can else None)
            if x:
                line.remove(x)
                asked.append(x)
                threading.Thread(target=go, args=x, daemon=True).start()
                return True
            return False
        last = time.time()
        following(False)
        while asked:
            if off() or time.time() > end:
                over.set()
                raise NoModel("stopped" if off() else f"no answer in {seconds * 2} seconds")
            try:
                p, m, got = answers.get(timeout=0.25)
            except queue.Empty:
                if len(asked) < 3 and time.time() - last > PATIENCE and following(True):
                    last = time.time()
                continue
            asked[:] = [x for x in asked if not (x[0] is p and x[1] == m)]
            if got is not None:
                over.set()
                for q, slow in asked:  # these lost by far; others go first for a while
                    _rest[(_url(q), slow)] = time.time() + 180
                return got, f"{p['name'] or 'Service'} / {m.split('/')[-1].removesuffix(':free')}"
            if not asked:
                last = time.time()
                following(False)
        if turn == 0 and seconds > 60 and why:  # free models are often full for a moment
            for _ in range(20):
                if off():
                    raise NoModel("stopped")
                time.sleep(1)
    raise NoModel("no AI model answered. " + ("Last: " + why[-1] if why else "No service is set up; see Settings, Brain"))


def _one(p, m, system, text, as_json, room, seconds, why, stop=None):
    at, name = (_url(p), m), m.lower()
    body = dict(model=m, messages=[dict(role="system", content=system), dict(role="user", content=text)], max_tokens=max(room, 9000) if seconds > 60 else room, temperature=0.2)
    if as_json and p["kind"] == "gemini":
        body["response_format"] = {"type": "json_object"}
    _busy[at] = _busy.get(at, 0) + 1
    good, bad = _tries.get(name, (0, 0))
    try:
        end = time.time() + seconds
        with requests.post(at[0] + "/chat/completions", headers=_head(p), json=body, timeout=(10, seconds), stream=True) as r:
            raw = b""
            for piece in r.iter_content(None):  # as it comes: some free services keep the line open with blanks for minutes
                raw += piece
                if stop and stop():
                    raise RuntimeError("stopped")
                if time.time() > end:
                    _rest[at] = time.time() + 300
                    raise TimeoutError(f"no answer in {seconds} seconds")
        if r.status_code == 429 and b"per-day" in raw:
            try:
                _spent[at[0]] = int(r.headers["X-RateLimit-Reset"]) / 1000
            except (KeyError, ValueError):
                _spent[at[0]] = time.time() + 3600
        if r.status_code != 200:
            _rest[at] = time.time() + (60 if r.status_code in (429, 500, 502, 503, 504, 529) else 600 if r.status_code == 400 else 21600)
            raise RuntimeError(f"answered with error {r.status_code}: {raw[:200].decode('utf-8', 'replace').strip()}")
        data = json.loads(raw)
        if "choices" not in data:
            _rest[at] = time.time() + 60
            raise RuntimeError(str((data.get("error") or {}).get("message") or "no answer in it")[:100])
        c = data["choices"][0]
        said = ((c.get("message") or {}).get("content") or "").strip()
        said = re.sub(r"(?s)^<think>.*?</think>\s*", "", said)
        if not said:
            _rest[at] = time.time() + 300
            raise RuntimeError("gave an empty answer")
        if c.get("finish_reason") == "length":
            raise RuntimeError("was cut off before the end")
        out = read_json(said) if as_json else said
        _tries[name] = (good + 1, bad)
        return out
    except Exception as e:
        if stop and stop():  # not its fault
            return None
        _tries[name] = (good, bad + 1)
        why.append(f"{p['name']} {m.split('/')[-1]}: {_short(e)}")
        logs.add("ai: " + why[-1])
        return None
    finally:
        _busy[at] -= 1


def read_json(text: str):
    """The JSON in an answer, also when the model wrote something around it."""
    text = re.sub(r"^```\w*\s*|\s*```$", "", text.strip())
    try:
        return json.loads(text)
    except ValueError:
        a = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
        if a < 0:
            raise ValueError("no JSON in the answer")
        return json.JSONDecoder(strict=False).raw_decode(text[a:])[0]


def check(p: dict) -> tuple[bool | None, str]:
    """Really look: does the key work, and which model would write code? Asks no model, so it costs nothing."""
    if not p["on"]:
        return None, "off"
    if not _url(p):
        return None, "not set up"
    if not ready(p):
        return False, "has no key"
    try:
        if p["kind"] == "openrouter":  # its list of models is public, so the key is checked on its own
            r = requests.get(_url(p) + "/key", headers=_head(p), timeout=10)
            if r.status_code != 200:
                return False, "refused the key" if r.status_code in (401, 403) else f"answered with error {r.status_code}"
        n = catalogue(p, True)
        best = options(p, "code")
    except (NoModel, requests.RequestException) as e:
        return False, _short(e) if not isinstance(e, NoModel) else str(e)
    if not best:
        return False, f"connected, {len(n)} models, but none is known to be free. Choose a model for it"
    if spent(p):
        return True, f"connected, but its free requests for today are used up until {spent(p)}"
    return True, f"connected, {sum(m['free'] for m in n)} free of {len(n)} models; writes code with {best[0]}"


def status() -> tuple[bool | None, str]:
    rows = [(ROLES[i], p["name"] or "empty", *check(p)) for i, p in enumerate(load())]
    return any(r[2] for r in rows), "; ".join(f"{a} {n}: {t}" for a, n, _, t in rows)
