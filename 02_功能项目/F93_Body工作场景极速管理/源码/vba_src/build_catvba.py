"""Assemble F93 in CATIA's own APC host. No external template, no Office automation."""
from pathlib import Path
import gc
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import win32com.client as win32

HERE = Path(__file__).resolve().parent
NAME = "F93_BodyScenes"
TARGET = HERE.parent / (NAME + ".catvba")
FILES = ("F93_ScenePanel.frm", "F93_SceneEngine.bas")
EXPECTED = {Path(f).stem: 3 if f.endswith(".frm") else 1 for f in FILES}
ENTRIES = ("CATMain", "ProbeVersion", "ListScenesSilent", "RunSceneActionSilent",
           "BenchmarkCompareSilent", "ProbePanelSilent")


def host(app, name="Apc"):
    code = 'Function Host()\r\nSet Host=CreateObject("MSAPC.' + name + '.7.1")\r\nEnd Function'
    return app.SystemService.Evaluate(code, 0, "Host", ())


def source(file):
    data = (HERE / file).read_bytes()
    if re.search(rb"(?<!\r)\n|\r(?!\n)", data):
        raise ValueError(file + " must use CRLF")
    return data.decode("ascii").split("Option Explicit", 1)[1].strip()


def check(p):
    components = p.ProjectItems.VBComponents
    actual = {c.Name: c.Type for c in components}
    if actual != EXPECTED or p.Name != NAME:
        raise ValueError((p.Name, actual))
    for file in FILES:
        module = components.Item(Path(file).stem).CodeModule
        text = module.Lines(1, module.CountOfLines)
        if file.endswith(".bas"):
            for proc in ENTRIES:
                if not re.search(r"(?im)^Public (?:Sub|Function) " + proc + r"\(", text):
                    raise ValueError("Missing entry " + proc)
        normalized = lambda s: "\n".join(line.strip().lower() for line in s.splitlines() if line.strip())
        if normalized(text) != normalized("Option Explicit\r\n" + source(file)):
            raise ValueError("Code differs: " + file)
    if not p.Compile():
        raise RuntimeError("IApcProject.Compile failed: " + str(p.ParseLineError))
    print("Compiled", p.Compiled, actual, "entries", ENTRIES, flush=True)


def inspect(app, path):
    ap, glob = host(app), host(app, "ApcGlobal")
    store = glob.OpenStorage(str(path))
    sub = store.OpenStorage("apc")
    p = ap.Projects.Open(0, sub)
    try:
        check(p)
    finally:
        p.Close(False)


def build(folder):
    app = win32.GetActiveObject("CATIA.Application")
    ap, glob = host(app), host(app, "ApcGlobal")
    before = ap.Projects.Count
    if any(p.Name.lower() == NAME.lower() for p in ap.Projects):
        raise RuntimeError("Close F93 before rebuilding")
    out = folder / TARGET.name
    print("CATIA", app.SystemConfiguration.Release, "VBA", ap.VBAVersion)
    p = ap.Projects.Add(0, NAME)
    try:
        p.DisplayName = str(out)
        for file in FILES:
            name = Path(file).stem
            component = p.ProjectItems.VBComponents.Add(EXPECTED[name])
            component.Name = name
            mod = component.CodeModule
            if mod.CountOfLines:
                mod.DeleteLines(1, mod.CountOfLines)
            mod.AddFromString("Option Explicit\r\n" + source(file) + "\r\n")
            component = mod = None
        print("References", [r.Name for r in p.VBProject.References], flush=True)
        check(p)
        store = glob.CreateStorage(str(out))
        sub = store.CreateStorage("apc")
        p.SaveAs(sub)
        sub.Commit()
        store.Commit()
    finally:
        p.Close(False)
    p = sub = store = None
    gc.collect()
    inspect(app, out)
    if ap.Projects.Count != before:
        raise RuntimeError("APC project count did not recover")
    shutil.copyfile(out, TARGET)
    print("SHA-256", hashlib.sha256(TARGET.read_bytes()).hexdigest())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        build(Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory(prefix="F93_build_") as folder:
            subprocess.run([sys.executable, "-B", "-u", __file__, "--worker", folder],
                           check=True, timeout=90)
