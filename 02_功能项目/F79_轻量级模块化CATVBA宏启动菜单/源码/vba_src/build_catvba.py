"""Build a fresh CATIA V5 VBA library using the running application's own APC host."""
import gc
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import win32com.client as win32

HERE = Path(__file__).resolve().parent
NAME = "F79_MacroMenu"
TARGET = HERE.parent / (NAME + ".catvba")
FILES = ("F79_MenuView.frm", "F79_MenuModel.bas", "F79_ButtonEvent.cls",
         "F79_ToolEvent.cls", "F79_Tool_DocInfo.bas")
EXPECTED = {Path(name).stem: {".frm": 3, ".cls": 2, ".bas": 1}[Path(name).suffix] for name in FILES}


def host(app, name="Apc"):
    code = ('Function F79Host()' + '\r\n' +
            'Set F79Host = CreateObject("MSAPC.' + name + '.7.1")\r\nEnd Function')
    return app.SystemService.Evaluate(code, 0, "F79Host", ())


def check(p):
    actual = {c.Name: c.Type for c in p.ProjectItems.VBComponents}
    if actual != EXPECTED or p.Name != NAME:
        raise ValueError((p.Name, actual))
    print("Components", actual, flush=True)
    if not p.Compile():
        raise RuntimeError("IApcProject.Compile failed: " + str(p.ParseLineError))
    print("Compiled", p.Compiled, flush=True)
    return actual


def inspect(app, path):
    ap, glob = host(app), host(app, "ApcGlobal")
    storage = glob.OpenStorage(str(path))
    sub = storage.OpenStorage("apc")
    p = ap.Projects.Open(0, sub)
    try:
        return check(p)
    finally:
        p.Close(False)


def build(folder):
    app = win32.GetActiveObject("CATIA.Application")
    ap, glob = host(app), host(app, "ApcGlobal")
    before = ap.Projects.Count
    if any(p.Name.lower() == NAME.lower() for p in ap.Projects):
        raise RuntimeError("F79 is in use. Close the loaded F79 library before rebuilding.")
    print("CATIA", app.SystemConfiguration.Release, app.SystemConfiguration.ServicePack,
          "VBA", ap.VBAVersion, "APC projects", before, flush=True)
    for name in FILES + ("F79_MenuView.frx",):
        raw = (HERE / name).read_bytes()
        if not name.endswith(".frx"):
            raw.decode("ascii")
            if b"\n" in raw.replace(b"\r\n", b"") or b"\r" in raw.replace(b"\r\n", b""):
                raise ValueError(name + " must use CRLF")
        (folder / name).write_bytes(raw)
    out = folder / TARGET.name
    p = ap.Projects.Add(0, NAME)
    try:
        p.DisplayName = str(out)
        for name in FILES:
            print("Import", name, flush=True)
            p.ProjectItems.VBComponents.Import(str(folder / name))
        print("References", [r.Name for r in p.VBProject.References], flush=True)
        check(p)
        storage = glob.CreateStorage(str(out))
        sub = storage.CreateStorage("apc")
        p.SaveAs(sub)
        sub.Commit()
        storage.Commit()
    finally:
        p.Close(False)
    p = sub = storage = None
    gc.collect()
    inspect(app, out)
    if ap.Projects.Count != before:
        raise RuntimeError("APC project count did not recover")
    shutil.copyfile(out, TARGET)
    print("SHA-256", hashlib.sha256(TARGET.read_bytes()).hexdigest(), "projects", ap.Projects.Count)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        build(Path(sys.argv[2]))
    else:
        temp = Path(tempfile.mkdtemp(prefix="F79_build_"))
        try:
            subprocess.run([sys.executable, "-B", __file__, "--worker", str(temp)], check=True, timeout=90)
        finally:
            shutil.rmtree(temp)
