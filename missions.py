"""Mission mode: a goal becomes a checklist, the user agrees to it, then the steps run one after the other.

Agreeing to a plan is not permission for everything in it: a step that tools.risky_step() calls sensitive stops the
mission and asks for its own yes. Kept in memory/missions.json, so an unfinished mission is there after a restart."""
import copy
import json
import re
import threading
import time
from pathlib import Path

import appstate
import logs
import registry

FILE = Path(__file__).resolve().parent / "memory" / "missions.json"
KEEP = 40
# Not in missions: they need the talking model itself, or would end or rearrange Jarvis in the middle.
NOT_HERE = {"mission", "workflow", "save_memory", "recall_memory", "shutdown_jarvis", "change_voice", "app_control", "ask_claude"}
AGAIN = {"web_search", "open_app", "browser_control", "weather_report", "screen_process", "flight_finder"}  # harmless to repeat
OPEN = ("planned", "running", "paused", "waiting", "stuck")
_lock = threading.RLock()
_go = threading.Event()
_thread = None
_data = None


# --- storage ---------------------------------------------------------------------------------------------------
def _all() -> dict:
    global _data
    with _lock:
        if _data is None:
            try:
                _data = json.loads(FILE.read_text(encoding="utf-8"))
                now = _data.get("now")
                if now and now["state"] == "running":  # Jarvis was closed in the middle of it
                    now["state"] = "paused"
                    now["note"] = "Jarvis was closed while this was running; the step he was at may be half done"
            except (OSError, ValueError, KeyError, AttributeError):
                _data = {"now": None, "past": []}
        return _data


def _save():
    with _lock:
        appstate.write_json(FILE, _all())
    if registry.ui:
        registry.ui.refresh_work()


def current() -> dict | None:
    m = _all()["now"]
    return m if m and m["state"] in OPEN else None


def history() -> list[dict]:
    return list(reversed(_all()["past"]))


def last() -> dict | None:
    return current() or (history() or [None])[0]


def progress() -> float:
    """0 to 1 for the orb, or -1 when no mission runs."""
    m = _data and _data["now"]
    return m["at"] / max(1, len(m["steps"])) if m and m["state"] == "running" else -1.0


# --- planning --------------------------------------------------------------------------------------------------
PLAN = """You turn a goal into a checklist for an assistant on a Windows PC. Use ONLY the tools below and only their arguments.

Rules:
- The fewest steps that reach the goal, at most 8. One action per step, in the right order.
- Do only what was asked. Never add steps that delete, send, buy, install or change settings unless the goal says so.
- Do not invent names of files, folders, people or projects. If the goal leaves something open that you must know, return no
  steps and put one short question in "ask".
- content and message_text may contain {{step2}}: it is replaced by the result of step 2 (only earlier steps).
- To look at the screen between steps, use screen_process with a question. Only when the next step depends on it.
- file paths may start with desktop, documents, downloads, pictures, music, videos or home.

Return ONLY JSON: {"title": "three to five words", "ask": "", "steps": [{"tool": "...", "args": {...}, "about": "what it does, in plain words"}]}

TOOLS:
"""


def _tool_list() -> str:
    out = []
    for t in registry.TOOLS:
        if t["name"] in NOT_HERE:
            continue
        p = t["parameters"].get("properties", {})
        need = t["parameters"].get("required", [])
        args = "; ".join(f"{k}{'*' if k in need else ''}: " + ("one of " + ", ".join(v["enum"]) if v.get("enum") else
                                                               v.get("description", v["type"])[:90]) for k, v in p.items())
        out.append(f"{t['name']} - {' '.join(t['description'].split())[:200]}\n   {args}")
    return "\n".join(out)


def _wrong(step: dict, n: int) -> str:
    """Why a planned step cannot run, or ''."""
    t = next((t for t in registry.TOOLS if t["name"] == step.get("tool")), None)
    if not t or t["name"] in NOT_HERE:
        return f"step {n}: there is no tool {step.get('tool')}"
    args, props = step.get("args"), t["parameters"].get("properties", {})
    if not isinstance(args, dict):
        return f"step {n}: args must be an object"
    for k, v in args.items():
        if k not in props:
            return f"step {n}: {t['name']} has no argument {k}"
        if props[k].get("enum") and v not in props[k]["enum"]:
            return f"step {n}: {k} cannot be {v}"
        for ref in re.findall(r"\{\{(.*?)\}\}", str(v)):
            m = re.fullmatch(r"step(\d+)", ref)
            if k not in ("content", "message_text") or not m or not 0 < int(m[1]) < n:
                return f"step {n}: {{{{{ref}}}}} cannot be used in {k}"
    lost = [k for k in t["parameters"].get("required", []) if args.get(k) in (None, "")]
    return f"step {n}: {t['name']} needs {lost[0]}" if lost else ""


def _ask_model(text: str) -> dict:
    from google import genai
    from google.genai import types
    keys = json.loads((Path(__file__).resolve().parent / "config" / "api_keys.json").read_text(encoding="utf-8"))
    c = genai.Client(api_key=keys["gemini_api_key"],
                     http_options=types.HttpOptions(timeout=25000, retry_options=types.HttpRetryOptions(attempts=1)))
    problem = None
    for model in ("gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.1-flash-lite"):
        try:
            r = c.models.generate_content(model=model, contents=text, config=types.GenerateContentConfig(
                system_instruction=PLAN + _tool_list(), temperature=0, response_mime_type="application/json"))
            return json.loads(r.text)
        except Exception as e:
            problem = e
            logs.add(f"planning with {model}: {e}")
    try:
        from or_client import client
        return client.chat_json(text, system=PLAN + _tool_list())
    except Exception as e:
        raise RuntimeError(f"no plan could be made: {problem or e}"[:200])


def make_steps(goal: str, extra: str = "") -> tuple[str, list[dict], str]:
    """(title, steps, question). Checked against the real tools; one chance to repair a wrong plan."""
    now = time.strftime("%A %Y-%m-%d %H:%M")
    text = f"Now: {now}\nGoal: {goal}\n{extra}"
    for turn in range(2):
        d = _ask_model(text)
        steps = d.get("steps") if isinstance(d, dict) else None
        steps = steps if isinstance(steps, list) else []
        if not steps:
            return "", [], str((d or {}).get("ask") or "What exactly should I do?")[:200] if isinstance(d, dict) else "What exactly should I do?"
        bad = [w for i, s in enumerate(steps, 1) if (w := _wrong(s if isinstance(s, dict) else {}, i))]
        if len(steps) > 10:
            bad.append("too many steps")
        if not bad:
            return (str(d.get("title") or goal)[:50],
                    [dict(tool=s["tool"], args=s["args"], about=str(s.get("about") or s["tool"])[:140]) for s in steps], "")
        text += f"\nYour last plan was wrong ({'; '.join(bad)[:400]}). Plan again."
    raise RuntimeError("the plan did not fit my tools: " + bad[0])


def _fresh(steps: list[dict]) -> list[dict]:
    return [dict(copy.deepcopy(s), state="todo", result="") for s in steps]


def begin(title: str, goal: str, steps: list[dict], agreed: bool = False, workflow: str = "") -> dict:
    with _lock:
        if current():
            raise RuntimeError(f"the mission '{current()['title']}' is not finished. Finish or cancel it first")
        m = dict(title=title, goal=goal, steps=_fresh(steps), at=0, state="planned", workflow=workflow, note="",
                 id=time.strftime("%Y%m%d-%H%M%S"), start=time.strftime("%Y-%m-%d %H:%M"))
        _all()["now"] = m
        logs.add(f"mission '{title}' with {len(steps)} steps")
        if agreed:
            _run()
        else:
            _ask()
        _save()
        return m


# --- running ---------------------------------------------------------------------------------------------------
def _step_args(m: dict, s: dict) -> dict:
    """With the results of earlier steps filled in."""
    def fill(v):
        return re.sub(r"\{\{step(\d+)\}\}", lambda x: m["steps"][int(x[1]) - 1]["full"] if "full" in m["steps"][int(x[1]) - 1]
                      else m["steps"][int(x[1]) - 1]["result"], v) if isinstance(v, str) else v
    return {k: fill(v) if k in ("content", "message_text") else v for k, v in s["args"].items()}


def asking() -> str:
    """What the user is asked right now. A yes counts for exactly this text."""
    m = current()
    if not m:
        return ""
    if m["state"] == "planned":
        return f"start the mission '{m['title']}' ({len(m['steps'])} steps)"
    if m["state"] == "waiting":
        return m["note"]
    return ""


def _ask():
    if registry.live and asking():
        registry.live.expect("mission", asking())


def _tell(text: str):
    if registry.live:
        registry.live.say_later(f"[Mission update. Tell the user in one or two short sentences; call no tools now.] {text}")


def _run():
    global _thread
    m = current()
    m["state"], m["note"] = "running", ""
    _go.set()
    if not (_thread and _thread.is_alive()):
        _thread = threading.Thread(target=_work, name="mission", daemon=True)
        _thread.start()


def _end(m, state):
    with _lock:
        m["state"], m["end"] = state, time.strftime("%Y-%m-%d %H:%M")
        for s in m["steps"]:
            s.pop("full", None)
            s.pop("yes", None)
            if s["state"] == "doing":
                s["state"] = "todo"
        d = _all()
        d["past"], d["now"] = (d["past"] + [m])[-KEEP:], None
        logs.add(f"mission '{m['title']}' {state}")
        _save()


def _work():
    import tools
    while True:
        with _lock:
            m = current()
            if not m or m["state"] != "running":
                _go.clear()
                m = None
        if m is None:
            if not _go.wait(30):
                return
            continue
        if m["at"] >= len(m["steps"]):
            skipped = sum(s["state"] == "skipped" for s in m["steps"])
            _end(m, "done")
            _tell(f"The mission '{m['title']}' is finished{f', {skipped} steps were skipped' if skipped else ''}. "
                  f"Last result: {m['steps'][-1]['result'][:300]}")
            continue
        s = m["steps"][m["at"]]
        n = m["at"] + 1
        try:
            args = _step_args(m, s)
            risk = tools.risky_step(s["tool"], args)
            if risk and s.get("yes") != risk:
                with _lock:
                    if m["state"] != "running":
                        continue
                    m["state"], m["note"] = "waiting", risk
                    _ask()
                    _save()
                _tell(f"Step {n} of '{m['title']}' needs their yes before it happens: {risk}. Ask them.")
                continue
            s["state"] = "doing"
            _save()
            result = ""
            for turn in range(2 if s["tool"] in AGAIN else 1):
                try:
                    result = str(tools.call(s["tool"], copy.deepcopy(args), ui=registry.ui,
                                            speak=getattr(registry.live, "speak", None), live=registry.live, approved=bool(risk)))
                except Exception as e:
                    result = f"Tool '{s['tool']}' failed: {type(e).__name__}: {e}"
                if not tools.failed(result):
                    break
                time.sleep(1.5)
        except Exception as e:
            result = f"NOT done: {e}"
        with _lock:
            s.pop("yes", None)  # one yes, one time
            s["result"], s["full"] = result[:500], result[:20000]
            if not current():  # cancelled meanwhile
                continue
            if tools.failed(result):
                s["state"] = "failed"
                m["state"], m["note"] = "stuck", result[:300]
                logs.error(f"mission step {n} {s['tool']}: {result[:200]}")
            else:
                s["state"] = "done"
                m["at"] += 1
            stuck = m["state"] == "stuck"
            _save()
        if stuck:
            _tell(f"Step {n} of '{m['title']}' did not work: {s['about']}. Reason: {result[:250]}. "
                  "Ask: try again, skip it, plan differently, or cancel?")


# --- what the user can do --------------------------------------------------------------------------------------
def approve() -> str:
    """The user said yes to asking(). main.py or a click in the window has checked that."""
    with _lock:
        m = current()
        if not m or m["state"] not in ("planned", "waiting"):
            return "NOT done: nothing is waiting for a yes."
        if m["state"] == "waiting":
            m["steps"][m["at"]]["yes"] = m["note"]
        _run()
        _save()
        return (f"The mission '{m['title']}' runs by itself now. Do NONE of its steps yourself and guess no results. "
                "Say only that it has started; you will be told when it is finished or needs something.")


def pause() -> str:
    with _lock:
        m = current()
        if not m or m["state"] != "running":
            return "NOT done: no mission is running."
        m["state"] = "paused"
        _save()
        return "Paused. A step that has begun is still finished."


def resume() -> str:
    with _lock:
        m = current()
        if not m or m["state"] != "paused":
            return "NOT done: no mission is paused." + (f" This one is {m['state']}." if m else "")
        _run()
        _save()
        return f"Going on with step {min(m['at'] + 1, len(m['steps']))} of {len(m['steps'])}."


def cancel() -> str:
    with _lock:
        m = current()
        if not m:
            return "NOT done: there is no mission."
        done = sum(s["state"] == "done" for s in m["steps"])
        _end(m, "cancelled")
        return f"Cancelled '{m['title']}'. {done} of {len(m['steps'])} steps had been done; they are not undone."


def retry() -> str:
    with _lock:
        m = current()
        if not m or m["state"] != "stuck":
            return "NOT done: no step has failed."
        _run()
        _save()
        return f"Trying step {m['at'] + 1} again."


def skip() -> str:
    with _lock:
        m = current()
        if not m or m["state"] not in ("stuck", "waiting", "paused") or m["at"] >= len(m["steps"]):
            return "NOT done: there is no step to skip."
        m["steps"][m["at"]].update(state="skipped", result="skipped", full="")
        m["at"] += 1
        _run()
        _save()
        return "Skipped. Going on."


def replan() -> str:
    m = current()
    if not m or m["state"] != "stuck":
        return "NOT done: no step has failed."
    done = "\n".join(f"- {s['about']}" for s in m["steps"][:m["at"]] if s["state"] == "done") or "- nothing"
    bad = m["steps"][m["at"]]
    title, steps, ask = make_steps(m["goal"], f"Already done, do not repeat:\n{done}\nThis step failed: {bad['about']} ({bad['tool']}): "
                                              f"{bad['result'][:300]}\nPlan only what is left, another way. No {{{{stepN}}}} from before.")
    if ask:
        return f"NOT done: {ask}"
    with _lock:
        if current() is not m or m["state"] != "stuck":
            return "NOT done: the mission changed meanwhile."
        _end(m, "replanned")
        m = begin(title, m["goal"], steps)
    return tell_plan(m)


def tell_plan(m: dict) -> str:
    import tools
    out = []
    for i, s in enumerate(m["steps"], 1):
        risk = "" if "{{" in json.dumps(s["args"]) and s["tool"] == "file_controller" else tools.risky_step(s["tool"], s["args"])
        out.append(f"{i}. {s['about']}" + (" (asks again before this step)" if risk else ""))
    return (f"Plan '{m['title']}', nothing has started: " + " ".join(out) +
            " Read it briefly and ask if you may start. After a clear yes call mission approve.")


def status() -> str:
    m = current()
    if not m:
        p = history()
        return "No mission is active." + (f" The last one, '{p[0]['title']}', was {p[0]['state']} on {p[0].get('end', '?')}." if p else "")
    s = m["steps"][min(m["at"], len(m["steps"]) - 1)]
    return (f"'{m['title']}' is {m['state']}: {sum(x['state'] == 'done' for x in m['steps'])} of {len(m['steps'])} steps done. "
            f"Now: {s['about']}." + (f" {m['note']}" if m["note"] else ""))


def tool(action: str, goal: str = "") -> str:
    if action == "plan":
        if not goal.strip():
            return "NOT done: ask what the goal is."
        if current():
            return f"NOT done: {status()} Ask if it should be cancelled first."
        title, steps, ask = make_steps(goal)
        return f"No plan yet. Ask the user: {ask}" if ask else tell_plan(begin(title, goal, steps))
    if action == "history":
        return "; ".join(f"{m['start']}: {m['title']}, {m['state']}" for m in history()[:10]) or "No missions yet."
    f = dict(approve=approve, status=status, pause=pause, resume=resume, cancel=cancel, retry=retry, skip=skip, replan=replan).get(action)
    return f() if f else f"NOT done: missions cannot {action}."
