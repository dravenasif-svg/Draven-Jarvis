"""What the voice can ask of the workshop: sub-agents, added abilities and the search for new ones."""
import agents
import features
import plugins
import registry


def tool(action: str, what: str = "") -> str:
    show = lambda page: registry.ui and registry.ui.open_window("workshop", page)
    if action in ("build", "improve"):
        if len(what.split()) < 2:
            return "NOT done: ask the user what exactly it should do."
        try:
            agents.start(what, "project" if action == "build" else "ability")
        except RuntimeError as e:
            return f"NOT done: {e}."
        show("agents")
        return "I am making the plan now, nothing is started. Say only that you are planning; you are told when it is ready."
    if action == "approve":
        return agents.approve()
    if action == "cancel":
        return agents.cancel()
    if action == "status":
        return agents.status()
    if action == "scan":
        show("features")
        return features.start()
    if action == "stop_scan":
        return features.stop()
    if action == "found":
        show("features")
        rows = features.rows()
        return "; ".join(f"{f['name']}: {f['does']} ({features.STATES[f['state']]}, effort {f['effort']}, fits {f['fits']})" for f in rows[:8]) or (
            "Nothing yet. A scan has to run first." if not features._all()["last"] else "Nothing that I do not have already.")
    if action == "implement":
        said = features.implement(what)
        if not said.startswith("NOT"):
            show("agents")
        return said
    if action == "start_project":
        return agents.launch(what)
    if action == "abilities":
        show("abilities")
        return "; ".join(f"{p['title']}: {p['about']} ({'on' if p.get('on', True) else 'off'}, {p.get('tested')})" for p in plugins.load()) or "No abilities were added yet."
    if action in ("turn_on", "turn_off"):
        return plugins.turn(what, action == "turn_on")
    if action == "remove":
        return plugins.remove(what)
    if action == "restore":
        return plugins.restore(what)
    if action == "open":
        show(what)
        return "The workshop is open."
    return f"NOT done: the workshop has no action {action}."
