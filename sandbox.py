"""Running programs that an AI wrote. Two layers: read() looks at the code before anything runs, and start() runs it as a
"low" process: Windows lets it write only into its own folder, it gets none of Jarvis's keys, and it ends with its time.
Windows still lets such a process read files and use the network, so read() reports what the code wants to do."""
import ast
import importlib.util
import msvcrt
import os
import subprocess
import sys
import threading
from pathlib import Path

PYTHON = Path(sys.base_prefix) / "python.exe"
WANTS = {  # module -> what it lets a program do
    "network": "requests urllib http socket ssl aiohttp httpx websocket websockets ftplib smtplib imaplib poplib telnetlib xmlrpc webbrowser",
    "programs": "subprocess multiprocessing pywinauto win32process win32com comtypes",
    "mouse and keyboard": "pyautogui keyboard mouse pynput win32api win32gui pygetwindow",
    "clipboard": "pyperclip win32clipboard",
    "screen": "mss PIL.ImageGrab",
    "sound": "sounddevice pyaudio winsound pycaw",
    "camera": "cv2",
    "windows": "PyQt6 tkinter PyQt5 PySide6",
}
MODULES = {m: k for k, ms in WANTS.items() for m in ms.split()}
NEVER = {"ctypes", "winreg", "_winapi", "importlib", "imp", "code", "codeop", "marshal", "pickle", "shelve", "win32crypt", "win32security",
         "win32service", "win32ts", "nt", "_ctypes", "pip", "ensurepip", "builtins", "gc", "win32cred"}
OURS = {"registry", "main", "tools", "appactions", "appstate", "providers", "or_client", "standby", "startup_windows", "sandbox", "plugins",
        "agents", "features", "missions", "workflows", "filesafe", "diagnostics", "memory", "actions", "config", "ui"}
CALLS = {"eval", "exec", "compile", "__import__", "globals", "vars", "breakpoint"}
DELETES = {"remove", "unlink", "rmdir", "rmtree", "removedirs", "send2trash", "move", "rename", "replace"}
SECRET = ("api_keys", "providers.json", "long_term.json", "\\.ssh", "\\login data", "chrome\\user data", "\\credentials", "schtasks", "\\startup", "\\start menu",
          "currentversion\\run", "bcdedit", "reg add", "powershell", "vssadmin", "format c:")


def read(code: str, name: str = "", own: set | None = None, plugin=False) -> dict:
    """What a Python file wants: dict(never=[why it must not run], wants={...}, missing=[packages that are not installed])"""
    never, wants, missing = [], set(), set()
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as e:
        return dict(never=[f"{name}: not valid Python ({e})"], wants=set(), missing=set())
    own = own or set()
    for n in ast.walk(tree):
        at = f"{name} line {getattr(n, 'lineno', 0)}"
        mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) and not n.level else []
        if isinstance(n, ast.ImportFrom) and not n.level:
            mods += [f"{n.module}.{a.name}" for a in n.names if f"{n.module}.{a.name}" in MODULES]
        for m in mods:
            top = m.split(".")[0]
            if top in own:
                continue
            if top in NEVER or plugin and top in OURS:
                never.append(f"{at}: uses {top}")
            elif m in MODULES or top in MODULES:
                wants.add(MODULES.get(m) or MODULES[top])
            if top not in sys.stdlib_module_names and top not in OURS and not _there(top):
                missing.add(top)
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name):
                if f.id in CALLS:
                    never.append(f"{at}: uses {f.id}()")
                if f.id == "open" and _writes(n):
                    wants.add("writes files")
                if f.id in ("getattr", "setattr") and len(n.args) > 1 and not isinstance(n.args[1], ast.Constant):
                    never.append(f"{at}: hides what it calls ({f.id})")
            elif isinstance(f, ast.Attribute):
                on = f.value.id if isinstance(f.value, ast.Name) else ""
                if on == "os" and f.attr in ("system", "popen", "startfile") or f.attr.startswith(("spawn", "exec")) and on == "os":
                    wants.add("programs")
                if f.attr in DELETES and (on in ("os", "shutil", "send2trash") or f.attr in ("unlink", "rmdir", "rmtree")):
                    wants.add("deletes or moves files")
                if f.attr in ("write_text", "write_bytes", "mkdir", "makedirs", "copy", "copy2", "copytree") or f.attr == "open" and _writes(n):
                    wants.add("writes files")
        if isinstance(n, ast.Attribute) and n.attr in ("__subclasses__", "__globals__", "__builtins__", "__code__", "__bases__", "__mro__"):
            never.append(f"{at}: uses {n.attr}")
        if isinstance(n, ast.Name) and n.id == "__builtins__":
            never.append(f"{at}: uses __builtins__")
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 400:
            low = n.value.lower().replace("/", "\\")
            bad = next((s for s in SECRET if s.replace("/", "\\") in low), None)
            if bad:
                never.append(f"{at}: mentions '{bad}'")
    return dict(never=never, wants=wants, missing=missing)


def _writes(call) -> bool:
    mode = next((k.value for k in call.keywords if k.arg == "mode"), None)
    args = call.args[1:2] if isinstance(call.func, ast.Name) else call.args[:1]
    mode = mode or (args[0] if args else None)
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and any(c in mode.value for c in "wax+") or (
        mode is not None and not isinstance(mode, ast.Constant))


def _there(top: str) -> bool:
    try:
        return importlib.util.find_spec(top) is not None
    except (ValueError, ImportError):
        return False


def read_folder(folder: Path, plugin=False) -> dict:
    """All Python files of a folder together."""
    files = [f for f in folder.rglob("*.py") if "tmp" not in f.relative_to(folder).parts]
    own = {f.stem for f in files} | {f.relative_to(folder).parts[0] for f in files if len(f.relative_to(folder).parts) > 1}
    out = dict(never=[], wants=set(), missing=set())
    for f in files:
        r = read(f.read_text(encoding="utf-8", errors="replace"), f.relative_to(folder).as_posix(), own, plugin)
        out["never"] += r["never"]
        out["wants"] |= r["wants"]
        out["missing"] |= r["missing"]
    return out


# --- running ------------------------------------------------------------------------------------------------------------
class Run:
    """A program in its own closed job: when Jarvis ends or kill() is called, everything it started ends too."""

    def __init__(self, args, cwd: Path, low=True, memory=600, extra=None):
        import win32api
        import win32con
        import win32job
        import win32pipe
        import win32process
        import win32security
        cwd = Path(cwd)
        tmp = cwd / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        if low:  # the folder, and only it, may be written by a low process
            subprocess.run(["icacls", str(cwd), "/setintegritylevel", "(OI)(CI)L", "/T", "/C", "/Q"], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        win = os.environ.get("SystemRoot", r"C:\Windows")
        env = {"SystemRoot": win, "SystemDrive": win[:2], "PATH": f"{PYTHON.parent};{win}\\System32;{win}", "TEMP": str(tmp), "TMP": str(tmp),
               "USERPROFILE": str(cwd) if low else os.environ["USERPROFILE"], "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1",
               "OPENBLAS_NUM_THREADS": "1", "PYTHONUNBUFFERED": "1", "QT_QPA_FONTDIR": f"{win}\\Fonts", **(extra or {})}
        share = win32security.SECURITY_ATTRIBUTES()
        share.bInheritHandle = True
        in_r, in_w = win32pipe.CreatePipe(share, 0)
        out_r, out_w = win32pipe.CreatePipe(share, 0)
        for h in (in_w, out_r):
            win32api.SetHandleInformation(h, win32con.HANDLE_FLAG_INHERIT, 0)
        si = win32process.STARTUPINFO()
        si.dwFlags = win32con.STARTF_USESTDHANDLES
        si.hStdInput, si.hStdOutput, si.hStdError = in_r, out_w, out_w
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.MAXIMUM_ALLOWED)
        token = win32security.DuplicateTokenEx(token, win32security.SecurityImpersonation, win32con.MAXIMUM_ALLOWED, win32security.TokenPrimary)
        if low:
            win32security.SetTokenInformation(token, win32security.TokenIntegrityLevel, (win32security.ConvertStringSidToSid("S-1-16-4096"), 0x20))
        self.job = win32job.CreateJobObject(None, "")
        info = win32job.QueryInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation)
        info["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY \
            | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        info["BasicLimitInformation"]["ActiveProcessLimit"] = 12
        info["JobMemoryLimit"] = memory << 20
        win32job.SetInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation, info)
        self.h, thread, self.pid, _ = win32process.CreateProcessAsUser(
            token, None, subprocess.list2cmdline([str(a) for a in args]), None, None, True,
            win32con.CREATE_SUSPENDED | win32con.CREATE_NO_WINDOW | win32con.CREATE_UNICODE_ENVIRONMENT | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
            env, str(cwd), si)
        win32job.AssignProcessToJobObject(self.job, self.h)
        win32process.ResumeThread(thread)
        thread.Close()
        in_r.Close()
        out_w.Close()
        self.stdin = os.fdopen(msvcrt.open_osfhandle(in_w.Detach(), 0), "w", encoding="utf-8", newline="\n")
        self.stdout = os.fdopen(msvcrt.open_osfhandle(out_r.Detach(), os.O_RDONLY), "r", encoding="utf-8", errors="replace")

    def alive(self) -> bool:
        import win32event
        return win32event.WaitForSingleObject(self.h, 0) != 0

    def code(self) -> int:
        import win32process
        return win32process.GetExitCodeProcess(self.h)

    def kill(self) -> None:
        import win32job
        try:
            win32job.TerminateJobObject(self.job, 1)
        except Exception:
            pass

    def send(self, line: str) -> None:
        self.stdin.write(line + "\n")
        self.stdin.flush()


def run(args, cwd: Path, seconds=60, low=True, memory=600, stop=None, extra=None) -> tuple[int, str]:
    """(exit code, what it printed). 124 = it took too long and was ended."""
    import win32event
    p, out = Run(args, cwd, low, memory, extra), []
    p.stdin.close()

    def pump():
        got = 0
        for line in p.stdout:
            got += len(line)
            if got < 200_000:
                out.append(line)
    t = threading.Thread(target=pump, daemon=True)
    t.start()
    for _ in range(int(seconds * 5)):
        if win32event.WaitForSingleObject(p.h, 200) == 0:
            break
        if stop and stop():
            p.kill()
            return 125, "stopped"
    else:
        p.kill()
        t.join(2)
        return 124, "".join(out) + f"\nended: it took longer than {seconds} seconds"
    code = p.code()
    p.kill()  # nothing it left behind may go on
    t.join(3)
    return code, "".join(out)
