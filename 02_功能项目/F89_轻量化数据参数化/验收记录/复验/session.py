"""Non-interactive B33 verification. Run under a timeout, in a dedicated CATIA session."""

import sys, json, shutil, os, time, traceback, subprocess, hashlib
from pathlib import Path
import win32com.client
import numpy as np

project = Path(__file__).resolve().parents[2]
rec = project / "验收记录"
t = Path(sys.argv[1]).resolve()
assert t.is_relative_to(Path(os.environ["TEMP"]).resolve())
data = t / "inputs"
v02 = sys.argv[2] == "old"
src = rec / "v0.2归档" if v02 else project / "源码"
sys.path.insert(0, str(src))
import F89_LightweightToBRep as f

a = win32com.client.GetActiveObject("CATIA.Application")
log = t / "readbacks"
shots = t / "views"
parts = t / "parts"
for folder in (log, parts, shots):
    folder.mkdir(exist_ok=True)


def save(key, obj):
    (log / (key + ".json")).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def call(key, *args):
    return f.invoke(a, key, *args)


def close(doc):
    prior = a.DisplayFileAlerts
    try:
        a.DisplayFileAlerts = False
        doc.Close()
    finally:
        a.DisplayFileAlerts = prior


def vb(code, func, *args):
    module = t / "F89_Test.CATScript"
    module.write_bytes(('Language="VBSCRIPT"\n' + code.strip() + "\n").replace("\n", "\r\n").encode("ascii"))
    return a.SystemService.ExecuteScript(str(t), 1, module.name, func, args)


def view(doc, key):
    doc.Activate()
    assert a.ActiveDocument.Name == doc.Name
    result = vb(
        """
Function Capture(file, name)
    Dim viewer, vp, sel, doc, feature
    Set doc = CATIA.ActiveDocument
    If doc.Name <> name Then Capture = "wrong active document" : Exit Function
    Set sel = doc.Selection
    sel.Clear
    On Error Resume Next
    Set feature = doc.Part.HybridBodies.Item("F89_DetectedFeatures")
    If Err.Number = 0 Then
        sel.Add feature
        sel.VisProperties.SetShow 1
        sel.Clear
    End If
    Err.Clear
    On Error GoTo 0
    Set viewer = CATIA.ActiveWindow.ActiveViewer
    Set vp = viewer.Viewpoint3D
    vp.PutSightDirection Array(-0.53,-0.65,-0.55)
    vp.PutUpDirection Array(-0.35,-0.427,0.834)
    viewer.Viewpoint3D = vp
    viewer.RenderingMode = 1
    viewer.Reframe
    If InStr(file, "_detail") > 0 Then
        viewer.ZoomIn
        viewer.ZoomIn
        If InStr(file, "case10") > 0 Then
            viewer.ZoomIn
            viewer.ZoomIn
        End If
    End If
    viewer.Update
    viewer.CaptureToFile 5, file
    Capture = CStr(viewer.Width) & "x" & CStr(viewer.Height)
End Function
""",
        "Capture",
        str(shots / (key + ".jpg")),
        doc.Name,
    )
    assert (shots / (key + ".jpg")).stat().st_size > 5000, result
    print("view", key, result, flush=True)


def mesh_view(path, key):
    mesh = f.clean_mesh(f.read_meshes(path)[0][1])[0]
    wrl = t / (path.stem + "_Input.wrl")
    xyz = ",\n".join(" ".join("%.10g" % v for v in row) for row in mesh.vertices * 0.001)
    ids = ",\n".join("%d %d %d -1" % tuple(row) for row in mesh.faces)
    lines = ",\n".join("%d %d -1" % tuple(row) for row in mesh.edges_unique)
    wrl.write_text(
        "#VRML V2.0 utf8\nShape { appearance Appearance { material Material { diffuseColor 0.5 0.74 0.91 } } geometry IndexedFaceSet { solid FALSE creaseAngle 0 coord DEF V Coordinate { point ["
        + xyz
        + "] } coordIndex ["
        + ids
        + "] } }\nShape { appearance Appearance { material Material { emissiveColor 0.09 0.19 0.29 } } geometry IndexedLineSet { coord USE V coordIndex ["
        + lines
        + "] } }",
        encoding="ascii",
    )
    doc = a.Documents.Add("Product")
    try:
        doc.Product.PartNumber = "F89_InputMesh"
        msg = vb(
            """
Function LoadMesh(path)
    CATIA.ActiveDocument.Product.Products.AddComponentsFromFiles Array(path), "All"
    LoadMesh = CStr(CATIA.ActiveDocument.Product.Products.Count)
End Function
""",
            "LoadMesh",
            str(wrl),
        )
        assert msg == "1", msg
        view(doc, key + "_before")
    finally:
        close(doc)


names = {
    "1": "MechBlock",
    "2": "OpenBracket",
    "3": "FreeformHood",
    "4": "Supplier",
    "5": "Filleted",
    "6a": "Touching",
    "6b": "Mixed",
    "7": "FreeformWith",
    "8": "High",
    "9": "DieCast",
    "10": "Rubber",
}


def source(key):
    return next(data.glob("F89_" + names[key] + "*." + ("CATProduct" if key in ("4", "6a") else "stl")))


def read(doc, full=True):
    name = doc.Name
    info = doc.Part.Parameters.RootParameterSet.ParameterSets.Item("F89_ConversionInfo").DirectParameters
    values = {}
    for i in range(1, info.Count + 1):
        p = info.Item(i)
        values[p.Name.split("\\")[-1]] = p.ValueAsString()
    out = {"measure": list(map(float, call("MeasureResult", name).split("|"))), "parameters": values}
    if full:
        out["bounds"] = list(map(float, call("MeasureBounds", name).split("|")))
    return out


def old(key):
    res = f.convert(source(key), app=a)[0]
    print(key, res["document"], res["OutputFaces"])
    doc = a.Documents.Item(res["document"])
    try:
        path = parts / f"F89_v02_{key}_AB.CATPart"
        assert not path.exists()
        doc.SaveAs(str(path))
        view(doc, "case" + key + "_v02")
        res["spa"] = read(doc, False)
        save("v02_" + key, res)
    finally:
        close(doc)


def assembly(key, detail=False):
    doc = a.Documents.Open(str(source(key)))
    try:
        product = doc.Product
        children = product.Products
        links = []
        for i in range(1, children.Count + 1):
            child = children.Item(i)
            ref = child.ReferenceProduct
            path = Path(ref.GetMasterShapeRepresentationPathName())
            target = (data / path.name).resolve()
            assert target.is_file() and target.parent == data
            if path.resolve() != target:
                ref.RemoveMasterShapeRepresentation()
                ref.AddMasterShapeRepresentation(str(target))
            real = Path(ref.GetMasterShapeRepresentationPathName())
            assert real.resolve() == target, real
            links.append(str(real))
        assert len(links) == 2
        view(doc, "case" + key + "_before")
        doc.Selection.Clear()
        doc.Selection.Add(product)
        selected = f.selection_sources(a)
        print("linked", links, selected)
        assert {path.resolve() for _, path, _ in selected} == set(map(Path, links))
        save(
            "links_" + key,
            dict(paths=links, selected=[(n, str(path), matrix.tolist()) for n, path, matrix in selected]),
        )
        if detail:
            return
        res = f.convert(app=a, selected=True)[0]
        test_result(key, res)
        doc.Activate()
        doc.Selection.Clear()
        doc.Selection.Add(product)
        separate = f.convert(app=a, selected=True, per_component=True)
        try:
            assert len(separate) == 2
            for r in separate:
                r["spa"] = read(a.Documents.Item(r["document"]))
            save("split_" + key, separate)
        finally:
            for r in separate:
                call("CloseResult", r["document"])
        if key == "4":
            doc.Activate()
            doc.Selection.Clear()
            doc.Selection.Add(children.Item(2))
            one = f.convert(app=a, selected=True)[0]
            try:
                one["spa"] = read(a.Documents.Item(one["document"]))
                save("single_4", one)
            finally:
                call("CloseResult", one["document"])
    finally:
        close(doc)


pockets = {
    "1": (8, 8, 20),
    "4": (12, 12, 20),
    "5": (48, 18, 16),
    "6a": (10, 10, 15),
    "6b": (10, 10, 15),
    "8": (32, 15, 20),
    "9": (0, 0, 29.25),
    "10": (29, 0, 10.25),
}
expected = {
    "1": 84978.761403,
    "2": 2100.0,
    "3": 9784.633785,
    "4": 87539.823182,
    "5": 89759.042968,
    "6a": 29250.0,
    "6b": 18000.0,
    "7": 9351.892689,
    "8": 190994.690351,
    "9": 105381.84338643416,
    "10": 44429.57720089105,
}


def test_result(key, res, tag="v03", capture=True):
    doc = a.Documents.Item(res["document"])
    stem = f"F89_{tag}_{key}_{source(key).stem[4:]}"
    path = parts / (stem + ".CATPart")
    print(key, tag, res["OutputType"], res["OutputFaces"], res["document"], flush=True)
    try:
        assert not path.exists(), path
        doc.SaveAs(str(path))
        if capture:
            view(doc, "case" + key + ("_after" if tag == "v03" else "_" + tag))
        res["spa"] = read(doc)
        print("measured", res["spa"]["measure"], res["spa"]["bounds"], flush=True)
        save(tag + "_" + key, res)
        name = doc.Name
        pars = res["spa"]["parameters"]
        if tag != "native":
            for k in ["DetectedTori", "DetectedSpheres", "DetectedFreeformPatches", "OutputFaces"]:
                assert int(pars[k]) == res[k], (pars, k)
            if key == "1":
                res["axis_mm"] = float(call("AxisLength", name, "Cyl_1_Axis"))
        measure = res["spa"]["measure"][0 if key in pockets else 1]
        assert abs(measure / expected[key] - 1) < 0.005, (measure, expected[key])
        if key in pockets:
            res["pocket"] = list(map(float, call("TestPocket", name, *pockets[key]).split("|")))
            assert 0 < res["pocket"][1] < res["pocket"][0] - 0.01, res["pocket"]
        if key in ("3", "7"):
            res["offset_area"] = float(call("TestSurfaceEdit", name, "offset"))
            assert res["offset_area"] > 0
        if key in ("2", "3", "6b", "7"):
            res["thick_volume"] = float(call("TestSurfaceEdit", name, "thick"))
            assert res["thick_volume"] > res["spa"]["measure"][0]
        print("edit", res.get("pocket"), res.get("offset_area"), res.get("thick_volume"))
        save(tag + "_" + key, res)
    finally:
        close(doc)
    doc = a.Documents.Open(str(path))
    try:
        res["reopened"] = read(doc, False)
        assert np.allclose(res["spa"]["measure"], res["reopened"]["measure"], rtol=1.0e-7)
        res["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        res["file"] = path.name
        res["pass"] = True
        save(tag + "_" + key, res)
        print("verified", key)
    finally:
        close(doc)


def frozen(key):
    pkg = t / "Portable F89"
    engine = pkg / "runtime/F89_Engine/F89_Engine.exe"
    env = os.environ.copy()
    for k in list(env):
        if k.upper().startswith(("PYTHON", "F89_", "CONDA", "VIRTUAL_ENV", "_PYI")):
            del env[k]
    env["PATH"] = os.environ["SystemRoot"] + r"\System32;" + os.environ["SystemRoot"]

    def run(*args):
        result = subprocess.run([engine, *args], cwd=pkg, env=env, capture_output=True, timeout=180)
        stdout = result.stdout.decode("utf8", "replace").replace("\r\n", "\n")
        stderr = result.stderr.decode("utf8", "replace")
        (t / ("isolated_" + key + ".log")).write_text(stdout + "\n" + stderr, encoding="utf8")
        if result.returncode:
            raise RuntimeError(stderr[-1200:])
        return stdout

    if key == "check":
        info = json.loads(run("--self-check"))
        assert info["frozen"] and Path(info["bridge_dir"]) == pkg and info["bridge_exists"]
        info.update(
            path=env["PATH"],
            pythonhome=env.get("PYTHONHOME"),
            pythonpath=env.get("PYTHONPATH"),
            project_dir=env.get("F89_PROJECT_DIR"),
            roots=[p.name for p in pkg.iterdir()],
        )
        save("standalone", info)
        print(info)
        return
    out = run("--file", source(key), "--yes")
    res = json.loads(out[out.index("[\n  {") :])[0]
    test_result(key, res, "portable", False)


def native(key):
    path = (
        source(key)
        if key != "3w" and key != "4c"
        else next(data.glob("*.wrl" if key == "3w" else "*BasePlate.cgr"))
    )
    msg = a.SystemService.ExecuteScript(
        str(src), 1, "F89_LightweightToBRep_Native.CATScript", "ConvertLightweightNoUI", (str(path), "")
    )
    print("native", msg)
    assert not msg.startswith("ERROR|"), msg
    name, kind, tri, faces, pct, sec = msg.split("|")
    res = dict(
        document=name,
        OutputType=kind,
        InputTriangles=int(tri),
        OutputFaces=int(faces),
        FaceReductionPct=float(pct),
        total_s=float(sec),
    )
    if key in ("3w", "4c"):
        doc = a.Documents.Item(name)
        try:
            res["spa"] = read(doc)
            save("native_" + key, res)
        finally:
            close(doc)
    else:
        test_result(key, res, "native", key == "1")


if __name__ == "__main__":
    print(
        "session",
        a.SystemConfiguration.Release,
        a.SystemConfiguration.ServicePack,
        a.Windows.Count,
        a.Documents.Count,
    )
    for key in sys.argv[3:]:
        try:
            print("start", key, flush=True)
            if sys.argv[2] == "old":
                old(key)
            elif sys.argv[2] == "view":
                mesh_view(source(key), "case" + key)
            elif sys.argv[2] == "links":
                assembly(key, True)
            elif sys.argv[2] == "run":
                if key in ("4", "6a"):
                    assembly(key)
                else:
                    test_result(key, f.convert(source(key), app=a)[0])
            elif sys.argv[2] == "detail":
                mesh_view(source(key), "case"+key+"_detail")
                for version in ("v02","v03"):
                    path = next(parts.glob("F89_"+version+"_"+key+"_*.CATPart"))
                    doc = a.Documents.Open(str(path))
                    try:
                        view(doc,"case"+key+"_detail_"+version)
                    finally:
                        close(doc)
            elif sys.argv[2] == "native":
                native(key)
            elif sys.argv[2] == "frozen":
                frozen(key)
        except Exception:
            traceback.print_exc()
    print("end", a.Windows.Count, a.Documents.Count)
