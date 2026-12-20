"""Ask the Claude desktop app a question, press Enter, and hand Claude's reply back.

The reply is read from the chat record Claude Code keeps on this PC.

Existing chats are listed in config/claude_chats.json as "name": "link".
"""
import difflib
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote

# The folder new Claude Code chats open in. Change it to your own project if you like.
_FOLDER = Path(__file__).resolve().parent.parent
_CHATS = Path(__file__).resolve().parent.parent / "config" / "claude_chats.json"
_RECORDS = Path.home() / ".claude" / "projects"
REPLY_LIMIT = 15 * 60
_EMPTY = "jarvis-nothing-copied"
_FILLER = {"the", "tab", "chat", "session", "claude", "code", "in", "on", "my"}


def build_link(question: str) -> str:
    link = "claude://code/new?q=" + quote(question, safe="")
    if _FOLDER.is_dir():
        link += "&folder=" + quote(str(_FOLDER), safe="")
    return link


def load_chats() -> dict:
    try:
        chats = json.loads(_CHATS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in chats.items() if str(v).startswith("claude://")}


def find_chat(name: str, chats: dict):
    """The saved chat whose title best matches the spoken name, or None if unclear."""
    def words(s):
        return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in _FILLER]
    want = words(name)
    if not want:
        return None
    scored = []
    for title in chats:
        have = words(title)
        hits = sum(bool(difflib.get_close_matches(w, have, 1, 0.75)) for w in want) / len(want)
        scored.append((hits, difflib.SequenceMatcher(None, " ".join(want), " ".join(have)).ratio(), title))
    scored.sort(reverse=True)
    if not scored or scored[0][0] < 0.6:
        return None
    return scored[0][2]


def _squash(s: str) -> str:
    return " ".join((s or "").split())


def _box_text() -> str:
    """What is in the focused text box, read by select-all and copy."""
    import pyautogui
    import pyperclip
    pyperclip.copy(_EMPTY)
    pyautogui.hotkey("ctrl", "a")
    pyautogui.hotkey("ctrl", "c")
    time.sleep(0.25)
    return _squash(pyperclip.paste())


def _type_and_send(question: str, prefilled: bool) -> str:
    """'sent', or why not. Enter is pressed only when the message box holds exactly the question,
    so it can never answer a permission prompt or send another draft."""
    import pyautogui
    import pyperclip
    from actions.operate_screen import _foreground_process

    end = time.time() + 10
    while _foreground_process() != "claude.exe":
        if time.time() > end:
            return "Claude did not come to the front"
        time.sleep(0.2)
    why = "the message box was not ready"
    for attempt in range(5):
        time.sleep(1.0)
        if _foreground_process() != "claude.exe":
            return "Claude is no longer in front"
        text = _box_text()
        if text in ("", _EMPTY) or not text.replace(question, "").strip():
            # Empty, not focused yet, or only copies of this same question: (re)write it.
            if text != question:
                if prefilled and attempt < 2:
                    continue
                pyperclip.copy(question)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.3)
                text = _box_text()
            if text == question and _foreground_process() == "claude.exe":
                pyautogui.hotkey("ctrl", "end")
                pyautogui.press("enter")
                return "sent"
        else:
            why = "the message box is not selected, or already has other text in it"
    return why


def _sizes() -> dict:
    return {p: p.stat().st_size for p in _RECORDS.glob("*/*.jsonl")}


def _new_lines(path: Path, start: int):
    with open(path, "rb") as f:
        f.seek(start)
        data = f.read()
    for line in data[:data.rfind(b"\n") + 1].splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and not d.get("isSidechain"):
            yield d


def _texts(d) -> str:
    c = (d.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


def read_reply(path: Path, start: int, question: str):
    """(question seen, finished reply or None) from the part of the record after `start`."""
    seen, by_id = False, {}
    for d in _new_lines(path, start):
        if d.get("type") == "user" and not seen:
            seen = _squash(_texts(d)).startswith(question)
        elif seen and d.get("type") == "assistant":
            m = d.get("message") or {}
            parts = by_id.setdefault(m.get("id"), [])
            if _texts(d):
                parts.append(_texts(d))
            if parts and m.get("stop_reason") in ("end_turn", "stop_sequence", "max_tokens"):
                return True, "\n".join(parts)
    return seen, None


def _watch(question: str, before: dict, on_event):
    start, path, warned = time.time(), None, False
    while time.time() - start < REPLY_LIMIT:
        time.sleep(0.7)
        try:
            if path is None:
                for p, size in _sizes().items():
                    if size > before.get(p, 0) and read_reply(p, before.get(p, 0), question)[0]:
                        path = p
                        break
            if path is not None:
                reply = read_reply(path, before.get(path, 0), question)[1]
                if reply:
                    return on_event("reply", reply)
        except OSError:
            continue
        waited = time.time() - start
        if path is None and waited > 45:
            return on_event("problem", "I could not confirm that Claude received the question. Please check the Claude window.")
        if path is not None and not warned and waited > 90:
            warned = True
            on_event("problem", "Claude is still working. It may be waiting for you to allow something on screen.")
    on_event("problem", "Claude has not finished after fifteen minutes. Please check the Claude window.")


def ask_claude(parameters=None, player=None, on_event=None) -> str:
    import pyperclip
    p = parameters or {}
    question = _squash(p.get("question"))[:4000]
    chat = (p.get("chat") or "").strip()
    if not question and not chat:
        return "No question was given. Ask the user what to ask Claude."
    if player:
        player.write_log(f"[ask_claude] {chat + ': ' if chat else ''}{question}")
    link, where = build_link(question), "a new Claude chat"
    if chat:
        chats = load_chats()
        title = find_chat(chat, chats)
        if not title:
            return f"No saved Claude chat matches '{chat}'. Saved chats: {', '.join(chats) or 'none'}. Ask which one."
        link, where = chats[title], f"the Claude chat '{title}'"
    before = _sizes()
    os.startfile(link)
    if not question:
        return f"Opened {where}."
    try:
        clip = pyperclip.paste()
    except Exception:
        clip = None
    status = _type_and_send(question, prefilled=not chat)
    if status != "sent":
        pyperclip.copy(question)
        return (f"Opened {where}, but the question was NOT sent: {status}. It is copied: the user can click the "
                f"message box, press Ctrl+V, then Enter.")
    if clip is not None:
        pyperclip.copy(clip)
    if on_event:
        threading.Thread(target=_watch, args=(question, before, on_event), daemon=True).start()
    return f"Sent to {where}. Claude is answering now. The reply will be read out when it arrives; do not guess it."
