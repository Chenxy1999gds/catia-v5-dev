"""Run in the same isolated scratch tree as session.py. No CATMain or modal calls."""

from pathlib import Path
import sys, hashlib, os, json, shutil, subprocess, re
import numpy as np
import trimesh
from session import a, src, project, t, data, call, vb, save, f, source, close, rec


def macros():
    results = {}
    launcher = "F89_StartPython.CATScript"

    def execute(name, fn, *args):
        return a.SystemService.ExecuteScript(str(src), 1, name, fn, args)

    for script in sorted(src.glob("*.CATScript")):
        raw = script.read_bytes()
        code = raw.decode("ascii")
        assert raw.startswith(b'Language="VBSCRIPT"\r\n') and not re.search(r"(?<!\r)\n|\r(?!\n)", code)
        version = "v0.2" if "Native" in script.name else "v0.3"
        assert f'Const SCRIPT_VERSION = "{version}"' in code
        assert not re.search(r"\bAs\s+Selection\b", code, re.I) and re.search(
            r"Dim [^\n]*\bsel\b", code, re.I
        )
        assert execute(script.name, "Probe", "") == version
        results[script.name] = dict(
            version=version, sha256=hashlib.sha256(raw).hexdigest(), ascii=True, crlf=True
        )
    save("probes", results)
    print("probes", results)

    def resolve(d):
        return execute(launcher, "ResolveLaunchCommand", str(d), False)

    root = t / "discovery"
    root.mkdir(exist_ok=True)
    records = {}

    def test(case, d, expected=None):
        text = resolve(d)
        print(case, text)
        if expected:
            kind = "python" if expected.name.lower() == "python.exe" else "exe"
            assert text.startswith("OK|" + kind + '|"' + str(expected) + '"'), (text, expected)
            if kind == "python":
                assert ' -B -X utf8 "' in text and 'F89_LightweightToBRep.py"' in text
            assert text.endswith('--from-catia --bridge-dir "' + str(d) + '"')
        else:
            assert text.startswith("ERROR|")
        records[case] = text

    def package(case, python=False):
        d = root / case / "unit" / "macro"
        d.mkdir(parents=True, exist_ok=True)
        for name in (launcher, "F89_CatiaBridge.CATScript"):
            shutil.copy2(src / name, d)
        if python:
            shutil.copy2(src / "F89_LightweightToBRep.py", d)
        return d

    def stub(target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch()
        return target

    def swap(name, value):
        return vb(
            """
Function EnvForTest(key,value)
    Dim env, shell
    Set shell = CreateObject("WScript.Shell")
    Set env = shell.Environment("PROCESS")
    EnvForTest = env.Item(key)
    If value = "" Then
        env.Remove key
    Else
        env.Item(key) = value
    End If
End Function
""",
            "EnvForTest",
            name,
            str(value),
        )

    dummy = root / "memory" / "CATIA_F89" / "runtime_path.txt"
    dummy.parent.mkdir(parents=True, exist_ok=True)
    pkg = t / "Portable F89"
    rel = "runtime/F89_Engine/F89_Engine.exe"
    old = {}
    try:
        for key, value in [
            ("F89_HOME", ""),
            ("F89_ENGINE_EXE", ""),
            ("F89_PROJECT_DIR", ""),
            ("LOCALAPPDATA", root / "memory"),
        ]:
            old[key] = swap(key, value)
        test("flat", pkg, pkg / rel)
        test("development", src, project / rel)
        for name, relative in [
            ("shared", "../_runtime/F89_Engine/F89_Engine.exe"),
            ("grand_shared", "../../_runtime/F89_Engine/F89_Engine.exe"),
            ("venv", "../.venv/Scripts/python.exe"),
            ("portable_python", "runtime/python/python.exe"),
            ("shared_python", "../../_runtime/python/python.exe"),
            ("near", "F89_Engine/F89_Engine.exe"),
            ("sibling", "F89_Engine.exe"),
        ]:
            d = package(name, "python.exe" in relative)
            exe = stub((d / relative).resolve())
            test(name, d, exe)
        old["PATH"] = swap("PATH", root / "path_python")
        old["PATHEXT"] = swap("PATHEXT", ".COM;.EXE;.BAT")
        path_python = stub(root / "path_python/python.exe")
        test("path_python", package("frompath", True), path_python)
        test("missing", package("none"))
        test("missing_bridge", root / "absent")
        engine = stub(root / "saved" / "F89_Engine.exe")
        dummy.write_text(str(engine) + "\n", encoding="utf-16")
        test("memory", package("remember"), engine)
        test("new_package_over_memory", pkg, pkg / rel)
        dummy.write_text(str(pkg / rel) + "\n", encoding="utf-16")
        fallback = resolve("")
        assert fallback.startswith("OK|exe|") and str(pkg) in fallback, fallback
        records["memory_without_library"] = fallback
        swap("F89_HOME", pkg)
        assert resolve("") == records["flat"]
        records["home"] = resolve("")
        swap("F89_HOME", "")
        swap("F89_PROJECT_DIR", project)
        assert resolve("") == records["development"]
        records["project_dir"] = resolve("")
        swap("F89_ENGINE_EXE", engine)
        test("explicit_engine", pkg, engine)
    finally:
        for key, value in reversed(list(old.items())):
            swap(key, value)
    records["library_without_override"] = resolve("")
    save("launch", records)


def negative():
    baseline = a.Documents.Count
    results = {}
    for name, blob in [
        ("empty.stl", ""),
        ("bad.xyz", "invalid"),
        (
            "line.stl",
            "solid f\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 2 0 0\nendloop\nendfacet\nendsolid f\n",
        ),
    ]:
        path = t / name
        path.write_text(blob, encoding="ascii")
        try:
            f.convert(path, app=a)
        except (ValueError, RuntimeError) as exc:
            results[name] = {"python": str(exc)}
        else:
            raise AssertionError(name)
        msg = a.SystemService.ExecuteScript(
            str(src), 1, "F89_LightweightToBRep_Native.CATScript", "ConvertLightweightNoUI", (str(path), "")
        )
        assert msg.startswith("ERROR|"), msg
        results[name]["native"] = msg
    for key, text in [
        ("enter", "\n"),
        ("eof", ""),
        ("conflict", "y facets surface-fit\n"),
        ("invalid", "y no-such-option\n"),
    ]:
        proc = subprocess.run(
            [sys.executable, "-B", src / "F89_LightweightToBRep.py", "--file", source("1")],
            input=text,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        assert proc.returncode == 0 and "已取消" in proc.stdout, (proc.stdout, proc.stderr)
        results[key] = proc.stdout
    bad = trimesh.Trimesh(
        [[0, 0, 0], [4, 0, 0], [0, 3, 0], [0, -3, 0], [0, 0, 3]],
        [[0, 1, 2], [1, 0, 3], [0, 1, 4]],
        process=False,
    )
    for name, action in [
        ("nonmanifold", lambda: f.clean_mesh(bad)),
        ("zero_safety", lambda: f.reconstruct(bad, safety=0)),
        ("no_selection", lambda: f.convert(app=a, selected=True)),
        ("duplicate", lambda: f.clean_mesh(trimesh.util.concatenate([bad, bad]), repair=False)),
    ]:
        try:
            action()
        except (ValueError, RuntimeError) as exc:
            results[name] = str(exc)
        else:
            raise AssertionError(name)
    assert a.Documents.Count == baseline
    results["documents_before_after"] = [baseline, a.Documents.Count]
    save("negative", results)
    print(results)


def bridge_rows():
    mesh = f.read_meshes(source("1"))[0][1]
    shape, info = f.reconstruct(mesh)
    path = t / "legacy.stp"
    f.write_step(shape, path)
    # v0.2 parameter vector and untagged 7/8/9-column cylinder records.
    payload = [str(source("1")), "STL", "analytic_brep", "Solid", 564, 12, 97.87, 11, 1, 0.0, 0, 0, 1, 0]
    rows = "\n".join(["1 1 0 0 0 1 3", "2 2 0 0 0 1 4 12", "3 3 0 0 0 1 5 20 45"])
    name = call("ImportStep", str(path), "F89_Compatibility", payload, rows)
    doc = a.Documents.Item(name)
    try:
        from session import read

        res = read(doc, False)
        params = res["parameters"]
        assert all(
            int(params[key]) == 0 for key in ["DetectedTori", "DetectedSpheres", "DetectedFreeformPatches"]
        )
        assert float(params["Cyl_3_Arc_deg"]) == 45
        save("legacy", res)
    finally:
        close(doc)


if __name__ == "__main__":
    for fn in [macros, negative, bridge_rows]:
        print("start", fn.__name__, flush=True)
        fn()
    print("finished", a.Windows.Count, a.Documents.Count)
