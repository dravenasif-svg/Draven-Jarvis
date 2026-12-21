"""What this assistant can do and what state it is in. The ONE list: both identities, the settings window, the
diagnostics and the model's own knowledge of itself come from here.

Features are the tools of main.py plus the application actions below. Nothing is said to work unless it was checked."""
import threading
import time

ACTIONS = {}      # name -> dict(about, run, confirm, values)
STATUS = {}       # name -> function that returns (ok, text); ok None = off on purpose
TOOLS = []        # the tool declarations of main.py
live = None       # the running JarvisLive
ui = None         # the running JarvisUI


def action(name, about, confirm="", values=None):
    """Register an application action. `run(value)` returns what to tell the user, and raises if it did not work."""
    def keep(f):
        ACTIONS[name] = dict(about=about, run=f, confirm=confirm, values=values)
        return f
    return keep


def status(name):
    def keep(f):
        STATUS[name] = f
        return f
    return keep


def confirm(name: str, value: str = "") -> str:
    """What the user has to say yes to first, or ''."""
    return ACTIONS.get(name, {}).get("confirm", "")


def run(name: str, value: str = "") -> str:
    a = ACTIONS.get(str(name or "").strip().lower())
    if not a:
        return f"NOT done: there is no action called {name}. There are: {', '.join(sorted(ACTIONS))}."
    try:
        return a["run"](str(value or "").strip()) or "Done."
    except Exception as e:
        import logs
        logs.error(f"action {name}: {type(e).__name__}: {e}")
        return f"NOT done: {e}"


def check(names=None) -> list[tuple[str, bool | None, str]]:
    """Really look, all at once. (name, ok, text)"""
    names = [n for n in STATUS if not names or n in names]
    out = {}

    def one(n):
        try:
            out[n] = STATUS[n]()
        except Exception as e:
            out[n] = (False, f"check failed: {type(e).__name__}: {str(e)[:120]}")
    jobs = [threading.Thread(target=one, args=(n,), daemon=True) for n in names]
    for j in jobs:
        j.start()
    end = time.time() + 12
    for j in jobs:
        j.join(max(0.0, end - time.time()))
    return [(n, *out.get(n, (False, "did not answer in time"))) for n in names]


def report(names=None) -> str:
    return "; ".join(f"{n}: {'' if ok else 'OFF, ' if ok is None else 'PROBLEM, '}{text}" for n, ok, text in check(names))


def features() -> list[tuple[str, str]]:
    first = lambda s: s.replace("\n", " ").split(". ")[0].strip().rstrip(".")[:130]
    return [(t["name"], first(t["description"])) for t in TOOLS if t["name"] not in ("app_control",)]


def knowledge() -> str:
    """Goes into the instructions of both identities."""
    import theme
    acts = "; ".join(f"{n} ({a['about']})" for n, a in ACTIONS.items())
    return (f"YOURSELF (from the live feature list; this is everything you have, never claim more):\n"
            f"- Identity now: {theme.me()['name']}. The other: {'VENGEANCE' if theme.current() == 'jarvis' else 'JARVIS'}. "
            f"One assistant with one shared memory.\n"
            f"- Tools: {', '.join(n for n, _ in features())}.\n"
            f"- app_control controls YOU, this program, never the PC: {acts}.\n"
            f"- Asked what you can do, or about your state, camera, microphone, memory use, logs, errors or settings: use "
            f"app_control and answer from its result. Say something worked only if the result says so; a result that "
            f"starts with NOT done or PROBLEM means it did not.\n" + _brain() + _added())


def _brain() -> str:
    import providers
    names = [p["name"] for p in providers.load() if providers.ready(p)]
    return (f"- Your voice runs on Gemini Live. Agents, research and planning use: {', '.join(names) or 'nothing yet'} (Settings, Brain).\n"
            f"- Something the workshop only found, planned or is building is NOT an ability of yours yet.\n")


def _added() -> str:
    import plugins
    text = plugins.knowledge()
    return text and "- ABILITIES THAT WERE ADDED TO YOU:\n" + text
