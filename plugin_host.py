"""Runs one plugin in a process of its own, so a fault in it cannot touch Jarvis. Started by plugins.py and by the tests:
python plugin_host.py <plugin folder> [--describe]. Talks in lines of JSON that start with a mark; everything else is a log."""
import json
import sys
import threading

MARK = "\x1eJ "
lock = threading.Lock()


def tell(**d):
    with lock:
        sys.__stdout__.write(MARK + json.dumps(d, default=str) + "\n")
        sys.__stdout__.flush()


def main():
    sys.stdout = sys.stderr
    sys.path.insert(0, sys.argv[1])
    try:
        import plugin
        tell(ready=True, tools=plugin.TOOLS, notes=str(getattr(plugin, "NOTES", ""))[:1200], background=callable(getattr(plugin, "watch", None)))
    except BaseException as e:
        return tell(ready=False, error=f"{type(e).__name__}: {e}")
    if "--describe" in sys.argv:
        return
    if callable(getattr(plugin, "watch", None)):
        threading.Thread(target=plugin.watch, daemon=True).start()
    for line in sys.stdin:
        q = json.loads(line)
        try:
            tell(id=q["id"], result="pong" if q["tool"] == "" else str(plugin.run(q["tool"], q["args"])))
        except Exception as e:
            tell(id=q["id"], error=f"{type(e).__name__}: {e}")


main()
