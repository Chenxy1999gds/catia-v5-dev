"""F33 | build and inspect in an isolated CATIA B33 session. Python 3.12 x64."""

import gc
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import win32com.client as win32
import win32process

HERE = Path(__file__).resolve().parent
NAME = "F33_PlasticToleranceAnnotator"
TARGET = HERE.parent / (NAME + ".catvba")
FILES = ("F33_TolView.frm", "F33_TolTables.bas", "F33_TolEvents.cls", "F33_TolCore.bas")
EXPECTED = {Path(f).stem: {".bas": 1, ".frm": 3, ".cls": 2}[Path(f).suffix] for f in FILES}


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def host(app, name="Apc"):
    code = 'Function F33Host()\r\nSet F33Host = CreateObject("MSAPC.' + name + '.7.1")\r\nEnd Function'
    return app.SystemService.Evaluate(code, 0, "F33Host", ())


# Local adaptation of the F79 CATSTART / ROT handshake.
def isolated(original, folder):
    """Start a dedicated visible B33 session. Pass its COM reference via a temporary ROT moniker."""
    import pythoncom
    import win32process

    def pid(app):
        return win32process.GetWindowThreadProcessId(host(app).hWnd)[1]

    baseline = set(win32process.EnumProcesses())
    if original is None:
        env = Path(
            os.getenv("CATEnvName", r"D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt")
        )
        install = Path(os.getenv("CATInstallPath", r"D:\Program Files\Dassault Systemes\B33\win_b64"))
    else:
        env = Path(original.SystemService.Environ("CATEnvName"))
        install = Path(original.SystemService.Environ("CATInstallPath"))
    exe = install / "code/bin/CATSTART.exe"
    require(env.is_file() and exe.is_file(), (env, exe))
    keyfile = folder / "session.txt"
    keyfile.write_text("F33", encoding="ascii")
    bridge = folder / "F33_Session.CATScript"
    bridge.write_bytes(
        (
            'Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.1"\r\n'
            "Sub CATMain()\r\nOn Error Resume Next\r\nDim broker\r\n"
            'Set broker = GetObject(CATIA.SystemService.Environ("F33_ROT_FILE"))\r\n'
            'broker.Add "CATIA", CATIA\r\nEnd Sub\r\n'
        ).encode("ascii")
    )
    obj = win32.Dispatch("Scripting.Dictionary")
    rot = pythoncom.GetRunningObjectTable()
    cookie = rot.Register(1, obj._oleobj_, pythoncom.CreateFileMoniker(str(keyfile)))
    try:
        start = [
            str(exe),
            "-run",
            'CNEXT.exe -macro "' + str(bridge) + '"',
            "-env",
            env.stem,
            "-direnv",
            str(env.parent),
            "-nowindow",
        ]
        child_env = dict(os.environ, __COMPAT_LAYER="RunAsInvoker", F33_ROT_FILE=str(keyfile))
        child_env.pop("F33_STD_CONFIG", None)
        proc = subprocess.Popen(start, cwd=folder, env=child_env, creationflags=subprocess.CREATE_NO_WINDOW)
        until = time.monotonic() + 80
        while not obj.Exists("CATIA"):
            pythoncom.PumpWaitingMessages()
            time.sleep(0.15)
            if time.monotonic() > until:
                raise TimeoutError("No session handshake, CATSTART exit=" + str(proc.poll()))
        app = obj.Item("CATIA")
        original_pid = pid(original) if original is not None else None
        require(pid(app) not in baseline and pid(app) != original_pid, "Refuse to use existing process")
        print("Original CATIA PID", original_pid, "isolated CATIA PID", pid(app), flush=True)
        (folder / "pid").write_text(str(pid(app)))
        return app
    finally:
        rot.Revoke(cookie)
        obj.RemoveAll()


def quit_session(app, folder):
    pid = int((folder / "pid").read_text())
    app.Quit()
    for _ in range(120):
        if pid not in win32process.EnumProcesses():
            return pid
        time.sleep(0.1)
    raise RuntimeError(("Session did not exit", pid))


def sources(fault=False):
    result = {}
    require(not list(HERE.glob("*.frx")), "Unexpected FRX")
    for name in FILES:
        data = (HERE / name).read_bytes()
        cr = data.replace(b"\r\n", b"")
        require(b"\n" not in cr and b"\r" not in cr and data.endswith(b"\r\n"), name)
        s = data.decode("ascii")
        require(".frx" not in s.lower(), name)
        if fault and name.endswith("Core.bas"):
            marker = "' M6_INJECT_AFTER_WRITE"
            require(s.count(marker) == 1, "Missing fault location")
            s = s.replace(marker, 'If done = 3 Then Err.Raise 513, "M6", "Injected after third write"')
        result[name] = s
    return result


def body(s):
    return s[s.index("' F33 |") :].replace("\r\n", "\n").rstrip()


def check(p, src):
    components = p.ProjectItems.VBComponents
    require({c.Name: c.Type for c in components} == EXPECTED and p.Name == NAME, p.Name)
    result = {}
    for f, s in src.items():
        cm = components.Item(Path(f).stem).CodeModule
        actual = cm.Lines(1, cm.CountOfLines)
        if body(actual) != body(s):
            import difflib

            raise ValueError(
                list(difflib.unified_diff(body(s).splitlines(), body(actual).splitlines()))[:20]
            )
        result[f] = dict(equal=True, lines=cm.CountOfLines, sha256=sha(HERE / f))
    require(p.Compile() and p.Compiled, ("Compile", str(p.ParseLineError)))
    return dict(
        modules=result, compiled=bool(p.Compiled), references=[r.Name for r in p.VBProject.References]
    )


def inspect(app, path, fault=False):
    storage = host(app, "ApcGlobal").OpenStorage(str(path))
    sub = storage.OpenStorage("apc")
    p = host(app).Projects.Open(0, sub)
    try:
        return check(p, sources(fault))
    finally:
        p.Close(False)


def build(app, folder, fault=False):
    folder.mkdir(exist_ok=True)
    ap, glob = host(app), host(app, "ApcGlobal")
    before = ap.Projects.Count
    require(not any(p.Name == NAME for p in ap.Projects), "Unload F33 first")
    src = sources(fault)
    out = folder / TARGET.name
    p = ap.Projects.Add(0, NAME)
    try:
        p.DisplayName = str(out)
        components = p.ProjectItems.VBComponents
        for f, s in src.items():
            if f.endswith(".frm"):
                form = components.Add(3)
                form.Name = Path(f).stem
                form.CodeModule.AddFromString(body(s).replace("\n", "\r\n"))
            else:
                (folder / f).write_bytes(s.encode("ascii"))
                components.Import(str(folder / f))
        print("Checking", p.Name, flush=True)
        check(p, src)
        storage = glob.CreateStorage(str(out))
        sub = storage.CreateStorage("apc")
        p.SaveAs(sub)
        sub.Commit()
        storage.Commit()
    finally:
        p.Close(False)
    p = components = form = sub = storage = None
    gc.collect()
    result = inspect(app, out, fault)
    require(ap.Projects.Count == before, "APC count changed")
    print("Reopened", result, sha(out), flush=True)
    return out, result


def main(folder):
    app = isolated(None, folder)
    try:
        out, _ = build(app, folder)
        shutil.copyfile(out, TARGET)
        require(sha(out) == sha(TARGET), "Copy failed")
    finally:
        quit_session(app, folder)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        main(Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory(prefix="F33_build_") as temp:
            subprocess.run([sys.executable, "-B", __file__, "--worker", temp], check=True, timeout=150)
