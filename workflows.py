"""The user's own routines: a name and the steps for it, kept in config/workflows.json. They run as a mission, so they show
their progress, can be paused, and stop to ask before every sensitive step."""
import difflib
import json
import time
from pathlib import Path

import appstate
import missions
import registry

FILE = Path(__file__).resolve().parent / "config" / "workflows.json"


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    appstate.write_json(FILE, d)
    if registry.ui:
        registry.ui.refresh_work()


def find(name: str) -> str | None:
    """The saved name that is meant: speech recognition does not always write it the same way."""
    names, low = list(load()), " ".join(name.lower().split())
    for w in ("workflow", "routine"):
        low = low.replace(w, "").strip()
    exact = [n for n in names if n.lower() == low]
    part = [n for n in names if low and (low in n.lower() or n.lower() in low)]
    near = difflib.get_close_matches(low, [n.lower() for n in names], 1, 0.75)
    return exact[0] if exact else part[0] if len(part) == 1 else next((n for n in names if near and n.lower() == near[0]), None)


def put(name: str, steps: list[dict], about: str = "") -> None:
    d = load()
    d[name] = dict(about=about, steps=[{k: s[k] for k in ("tool", "args", "about")} for s in steps], updated=time.strftime("%Y-%m-%d"))
    _save(d)


def show(name: str) -> str:
    return f"{name}: " + " ".join(f"{i}. {s['about']}." for i, s in enumerate(load()[name]["steps"], 1))


def run(name: str) -> str:
    w = load()[name]
    bad = [x for i, s in enumerate(w["steps"], 1) if (x := missions._wrong(s, i))]
    if bad:
        return f"NOT done: {bad[0]}. Edit the workflow."
    missions.begin(name, w.get("about") or name, w["steps"], agreed=True, workflow=name)
    return (f"Runs by itself now: {show(name)} Do NONE of these steps yourself. Say only that it has started; "
            "you will be told when it is finished or when a step needs a yes.")


def create(name: str, details: str) -> str:
    name = " ".join(name.split())[:40]
    if not name or not details.strip():
        return "NOT done: ask for a name and what it should do."
    if name in load():
        return f"NOT done: there already is a workflow {name}. Edit it, or choose another name."
    _, steps, ask = missions.make_steps(details, "This is saved as a routine and run again and again.")
    if ask:
        return f"NOT done: {ask}"
    put(name, steps, details)
    return f"Saved, not run. {show(name)} Read the steps to the user and ask if something should change."


def edit(name: str, details: str) -> str:
    w = load()[name]
    old = json.dumps(w["steps"], ensure_ascii=False)
    _, steps, ask = missions.make_steps(f"{w.get('about') or name}", f"The routine now: {old}\nChange it like this: {details}\n"
                                        "Keep every other step exactly as it is.")
    if ask:
        return f"NOT done: {ask}"
    put(name, steps, f"{w.get('about') or name}. Changed: {details}"[:600])
    return f"Changed. {show(name)}"


def delete(name: str) -> str:
    d = load()
    del d[name]
    _save(d)
    return f"Deleted the workflow {name}."


def tool(action: str, name: str = "", details: str = "") -> str:
    names = list(load())
    if action == "list":
        return f"Saved workflows: {', '.join(names)}." if names else "No workflows yet. The user can say what one should do."
    if action == "create":
        return create(name, details)
    if action == "save_mission":
        m = missions.last()
        if not m or not name.strip():
            return "NOT done: " + ("ask for a name." if m else "there is no mission to save.")
        if name in load():
            return f"NOT done: there already is a workflow {name}."
        put(name.strip()[:40], m["steps"], m["goal"])
        return f"Saved. {show(name.strip()[:40])}"
    found = find(name)
    if not found:
        return f"NOT done: there is no workflow '{name}'. There are: {', '.join(names) or 'none'}."
    if action == "delete" and found.lower() != " ".join(name.lower().split()):
        return f"NOT done: say the exact name. Did you mean {found}?"
    if action == "edit" and not details.strip():
        return "NOT done: ask what should change."
    f = dict(run=lambda: run(found), show=lambda: show(found), edit=lambda: edit(found, details), delete=lambda: delete(found)).get(action)
    return f() if f else f"NOT done: workflows cannot {action}."
