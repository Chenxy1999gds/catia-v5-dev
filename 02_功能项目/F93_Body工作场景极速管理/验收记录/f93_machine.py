"""F93 • B33 SP4 fixture creation and isolated native CATVBA regression suite."""
from pathlib import Path
import datetime as dt
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import win32com.client as win32

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / "测试样件"
LIB = ROOT / "源码/F93_BodyScenes.catvba"
BENCH = "F93_MultiBody_Benchmark150.CATPart"
LEGACY = "F93_LegacyCompat_v1.CATPart"
PARAM = "BodyScenes_Catalog_v1"
SETS = "CATIAVBSelectionSetsImpl"
ALL = set(range(1, 151))
EMPTY = {32, 47, 62}
HIDDEN = {1, 15, 136, 150}
OPS = {117: "Add", 118: "Remove", 119: "Assemble"}
GLYPHS = ["####.####.####", "#....#..#....#", "#....#..#....#",
          "###..####.####", "#.......#....#", "#.......#....#", "#....####.####"]
A = {i * 15 + j + 1 for i, row in enumerate(GLYPHS, 1) for j, ch in enumerate(row) if ch == "#"}
B = {i for i in ALL - A - EMPTY if (i-1) // 15 in (0, 9) or (i-1) % 15 in (0, 14) or i in OPS}
C = {1, 15, 32, 47, 62, 117, 118, 119, 136, 150}


def check(ok, detail):
    if not ok:
        raise AssertionError(detail)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ev(app, body, *args):
    code = "Function Test(" + ",".join("a%d" % i for i in range(len(args))) + ")\n" + body + "\nEnd Function"
    return app.SystemService.Evaluate(code.replace("\n", "\r\n"), 0, "Test", args)


PAD = """
Set p=a0.Part
Set b=a1
p.InWorkObject=b
Set sk=b.Sketches.Add(p.OriginElements.PlaneXY)
sk.SetAbsoluteAxisData Array(0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0,0.0)
Set f=sk.OpenEdition()
x=CDbl(a2):y=CDbl(a3):dx=CDbl(a4):dy=CDbl(a5)
v=Array(x,y,x+dx,y,x+dx,y+dy,x,y+dy)
For i=0 To 6 Step 2
    j=(i+2) Mod 8
    Set segment=f.CreateLine(v(i),v(i+1),v(j),v(j+1))
Next
sk.CloseEdition
p.UpdateObject sk
p.InWorkObject=sk
Set pad=p.ShapeFactory.AddNewPad(sk,CDbl(a6))
p.UpdateObject pad
Set Test=pad"""


def frame(app):
    ev(app, """CATIA.ActiveWindow.Layout=1
Set v=CATIA.ActiveWindow.ActiveViewer
v.RenderingMode=1
Set vp=v.Viewpoint3D
vp.ProjectionMode=1
vp.PutSightDirection Array(-0.11,0.4,-1.0)
vp.PutUpDirection Array(-0.044,1.0121,0.4)
v.Reframe
vp.Zoom=vp.Zoom*0.95
v.Update
Test=vp.Zoom""")


def select(doc, group):
    sel = doc.Selection
    sel.Clear()
    for x in group:
        sel.Add(x)
    return sel


def create(app, folder, legacy=False):
    name = LEGACY if legacy else BENCH
    doc = app.Documents.Add("Part")
    old = app.RefreshDisplay
    try:
        doc.Product.PartNumber = Path(name).stem
        p = doc.Part
        app.RefreshDisplay = False
        bodies = {}
        for i in range(1, 9 if legacy else 151):
            b = p.MainBody if i == 1 else p.Bodies.Add()
            bodies[i] = b
            b.Name = f"Block_{i:03}"
            if i in EMPTY:
                continue
            row, col = divmod(i-1, 4 if legacy else 15)
            x, y = col * 24, -row * 24
            w, h, z = (16, 16, 12) if i in OPS else (16+i % 4, 16+i % 3, 7+(i*7) % 9)
            pad = ev(app, PAD, doc, b, x, y, w, h, z)
            pad.Name = f"Pad_{i:03}"
            if i in OPS:
                child = p.Bodies.Add()
                child.Name = "Tool_" + OPS[i]
                ev(app, PAD, doc, child, x+9, y+4, 11, 8, 17)
                ev(app, "Set p=a0.Part\np.InWorkObject=a1\nSet op=p.ShapeFactory.AddNew" +
                   OPS[i] + "(a2)\np.UpdateObject op\nTest=op.Name", doc, b, child)
            color = (35, 200, 183) if i in A else ((255, 164, 70) if i in B else (144, 177, 215))
            sel = select(doc, [b])
            sel.VisProperties.SetRealColor(*color, 1)
            sel.Clear()
            if i % 25 == 0:
                print("Built", i, flush=True)
        p.InWorkObject = p.MainBody
        p.Update()
        sel = select(doc, [p.OriginElements.PlaneXY, p.OriginElements.PlaneYZ, p.OriginElements.PlaneZX])
        sel.VisProperties.SetShow(1)
        sel.Clear()
        if legacy:
            sets = doc.Product.GetItem(SETS)
            for key, ids in [("BodyScene_rad101_tmp", [1, 3, 5]), ("BodyScene_rad102_tmp", [2, 8]),
                             ("BodyScene_rad103_tmp", [4, 6])]:
                sets.CreateSelectionSet(key)
                select(doc, [bodies[i] for i in ids])
                sets.AddCSOIntoSelectionSet(key)
                sel.Clear()
            select(doc, [bodies[8]]).Delete()
            p.Update()
            check(p.Bodies.Count == 7, "legacy deletion")
            catalog = ('<BodyScenes version="1" active="BodyScene_rad001_tmp" backup="BodyScene_rad103_tmp" previous="">'
                       '<scene key="BodyScene_rad001_tmp" name="旧版正常" set="BodyScene_rad101_tmp"/>'
                       '<scene key="BodyScene_rad002_tmp" name="已删成员" set="BodyScene_rad102_tmp"/>'
                       '<scene key="BodyScene_rad003_tmp" name="缺失集合" set="BodyScene_rad404_tmp"/>'
                       '</BodyScenes>')
            p.Parameters.CreateString(PARAM, catalog)
        else:
            check(p.Bodies.Count == 153, p.Bodies.Count)
            select(doc, [bodies[i] for i in HIDDEN]).VisProperties.SetShow(1)
            sel.Clear()
        app.RefreshDisplay = True
        frame(app)
        doc.SaveAs(str(folder / name))
        print(name, sha(folder / name), flush=True)
    finally:
        app.RefreshDisplay = old
        doc.Close()


def fixtures(app, folder):
    for name in (BENCH, LEGACY):
        check(not (BASE / name).exists(), "Refusing to overwrite baseline " + name)
    create(app, folder)
    create(app, folder, True)
    for name in (BENCH, LEGACY):
        shutil.copyfile(folder / name, BASE / name)
        (BASE / name).chmod(stat.S_IREAD)


# Independent oracle executed through SystemService.Evaluate, outside the VBA under test.
FLAGS = """
Set s=a0.Selection
h=CATIA.HSOSynchronized
r=CATIA.RefreshDisplay
On Error Resume Next
CATIA.HSOSynchronized=False
CATIA.RefreshDisplay=False
s.Clear
For Each b In a0.Part.Bodies
    s.Add b
    v=-1
    n=s.VisProperties.GetShow(v)
    If Err.Number<>0 Or n<>0 Or v=-1 Then
        Test="ERROR|"&Err.Description
        Exit For
    End If
    Test=Test&b.Name&":"&CInt(b.InBooleanOperation)&":"&v&";"
    s.Clear
Next
s.Clear
CATIA.HSOSynchronized=h
CATIA.RefreshDisplay=r"""


def flags(app, doc):
    data = ev(app, FLAGS, doc)
    check("ERROR" not in data, data)
    rows = [s.split(":") for s in data.split(";") if s]
    tops = {int(name[-3:]): int(v) for name, nested, v in rows if nested == "0"}
    kids = {name: int(v) for name, nested, v in rows if nested != "0"}
    check(set(tops) == (ALL if len(rows) > 7 else set(range(1, 8))), rows)
    check(all(v in [0, 1] for v in tops.values()), rows)
    return {i for i, v in tops.items() if v == 0}, kids


def names(app, doc):
    text = ev(app, """Dim keys(0)
a0.GetListOfSelectionSet keys
Test=Join(keys,"|")""", doc.Product.GetItem(SETS))
    return sorted(text.split("|")) if text else []


def xml(doc):
    return doc.Part.Parameters.Item(PARAM).Value


def members(doc, key):
    s = select(doc, [])
    doc.Product.GetItem(SETS).PutSelectionSetIntoCSO(key)
    values = [s.Item2(i+1).Value for i in range(s.Count2)]
    check(not any(b.InBooleanOperation for b in values), key)
    s.Clear()
    return {int(b.Name[-3:]) for b in values}


def volumes(doc):
    spa = doc.GetWorkbench("SPAWorkbench")
    values = []
    for i in OPS:
        b = doc.Part.Bodies.Item(f"Block_{i:03}")
        values.append(round(spa.GetMeasurable(doc.Part.CreateReferenceFromObject(b)).Volume*1e9, 3))
    check(values == [3896, 2400, 3896], values)
    return values


def capture(app, path):
    from PIL import Image
    v = app.ActiveWindow.ActiveViewer
    v.Update()
    time.sleep(.22)
    v.CaptureToFile(5, str(path))
    with Image.open(path) as img:
        check(img.format == "JPEG" and img.width > 500 and img.height > 350, img.size)
        img.load()
        check(len(img.getcolors(maxcolors=2**20) or []) > 100, "Blank image")
        print("JPG", path.name, img.size, sha(path), flush=True)
        return hashlib.sha256(img.tobytes()).hexdigest()


def fields(result):
    return dict(part.split("=", 1) for part in result.split("|")[1:] if "=" in part)


def probe_search(app, doc, folder):
    s = doc.Selection
    queries = {}
    for q in ("CATPrtSearch.BodyFeature&Visibility=Shown,all", "CATPrtSearch.BodyFeature.Visibility=Shown,all",
              "CATPrtSearch.BodyFeature&Visibility=Hidden,all"):
        s.Clear()
        s.Search(q)
        hits = [s.Item2(i+1).Value for i in range(s.Count2)]
        top = {int(b.Name[-3:]) for b in hits if not b.InBooleanOperation}
        sub = sorted(b.Name for b in hits if b.InBooleanOperation)
        queries[q] = [len(hits), len(top), sorted(top & EMPTY), sub]
        check(top == (HIDDEN if "Hidden" in q else ALL - HIDDEN), queries)
        check(len(sub) == (0 if "Hidden" in q else 3), queries)
        s.Clear()
    sets = doc.Product.GetItem(SETS)
    sets.CreateSelectionSet("F93_ProbeEmpty")
    for name in ("F93_ProbeEmpty", "F93_ProbeMissing"):
        outcome = ev(app, """On Error Resume Next
Set s=a0.Selection
s.Clear
a1.PutSelectionSetIntoCSO a2
n=Err.Number
Test=n&"|"&s.Count2
s.Clear""", doc, sets, name)
        queries[name] = (outcome, name in names(app, doc))
        check(outcome == "0|0" and queries[name][1] == (name == "F93_ProbeEmpty"), queries)
    sets.DeleteSelectionSet("F93_ProbeEmpty")
    before = capture(app, folder / "M3_Boolean_before.jpg")
    v = volumes(doc)
    kids = [doc.Part.Bodies.Item("Tool_" + op) for op in OPS.values()]
    select(doc, kids).VisProperties.SetShow(1)
    s.Clear()
    after = capture(app, folder / "M3_Boolean_after.jpg")
    check(volumes(doc) == v and flags(app, doc)[0] == ALL - HIDDEN, "Boolean changed")
    check(all(x == 1 for x in flags(app, doc)[1].values()), "Boolean child hide")
    queries["samePixels"] = before == after
    queries["volumeMm3"] = v
    select(doc, kids).VisProperties.SetShow(0)
    s.Clear()
    print("Search", queries)
    return queries


def run_suite(app, folder, result):
    import build_catvba as builder
    engine = (LIB.parent / "vba_src/F93_SceneEngine.bas").read_text("ascii")
    prod = engine.split("' Reference implementation")[0]
    check("GetShow(" not in prod and ".Bodies.Item" not in prod and " In doc.Part.Bodies" not in prod, "Full scan")
    check(prod.count(".SetShow ") == 1, "SetShow must use Paint")
    check("Public Const SCRIPT_VERSION As String = \"v0.1\"" in prod, "Version")
    builder.inspect(app, LIB)
    def run(proc, *args):
        return app.SystemService.ExecuteScript(str(LIB), 2, "F93_SceneEngine", proc, args)
    check(run("ProbeVersion") == "v0.1", "version")
    result["M1"] = sha(LIB)
    print("M1", result["M1"])
    for name in (BENCH, LEGACY):
        shutil.copyfile(BASE / name, folder / name)
        check(sha(BASE / name) == sha(folder / name), name)
    doc = app.Documents.Open(str(folder / BENCH))
    check(Path(doc.FullName) == folder / BENCH, doc.FullName)
    check(doc.Part.Bodies.Count == 153 and len(flags(app, doc)[1]) == 3, "153 raw")
    check(flags(app, doc)[0] == ALL - HIDDEN, "initial flags")
    # Isolate the native visibility dirty flag from every F93 write and panel action.
    saved_test = [bool(doc.Saved)]
    s = doc.Selection
    s.Clear()
    s.Search("CATPrtSearch.BodyFeature&Visibility=Shown,all")
    saved_test.append(bool(doc.Saved))
    s.VisProperties.SetShow(1)
    s.Clear()
    saved_test.append(bool(doc.Saved))
    print("Native Saved flags", saved_test)
    result["nativeSaved"] = saved_test
    doc.Close()
    doc = app.Documents.Open(str(folder / BENCH))
    verify_before = flags(app, doc)[0]
    check(verify_before == ALL-HIDDEN, "control leaked into baseline")
    frame(app)
    ev(app, """Set v=CATIA.ActiveWindow.ActiveViewer
Set vp=v.Viewpoint3D
Dim t(2)
vp.GetSightDirection t
f=vp.FocusDistance
vp.PutOrigin Array(176.5-t(0)*f,-99.0-t(1)*f,7.5-t(2)*f)
vp.Zoom=vp.Zoom*1.72
v.Update
Test=vp.Zoom""")
    result["search"] = probe_search(app, doc, folder)
    log = result["actions"] = []
    def listing():
        return ET.fromstring(run("ListScenesSilent", doc))
    def verify(expected):
        actual, kids = flags(app, doc)
        check(actual == expected, (doc.Name, "extra", sorted(actual-expected), "missing", sorted(expected-actual)))
        return kids
    def act(action, key="", label="", expected=None, error=None, mode=None, snap=None):
        old = app.HSOSynchronized, app.RefreshDisplay
        answer = run("RunSceneActionSilent", doc, action, key, label)
        print(action, key, label, answer, flush=True)
        check(answer.startswith("ERR|code=" + error + "|" if error else "OK|"), answer)
        info = fields(answer)
        check((app.HSOSynchronized, app.RefreshDisplay) == old, "Lock mismatch")
        check(info["partBodyLoops"] == info["getShowCalls"] == "0" and int(info["setShowCalls"]) <= 2, info)
        if action == "switch":
            check(info["selAdds"] == "0", info)
        if action in ("show_all", "hide_all"):
            check(info["searches"] == "1" and int(info["setShowCalls"]) <= 1, info)
        if error or action in ("new", "update", "delete", "rename"):
            check(info["setShowCalls"] == "0", info)
        if mode:
            check(info["snapshot"] == mode, info)
        if snap is not None:
            check(int(info["snapshotItems"]) == snap, info)
        if expected is not None:
            verify(expected)
        log.append(dict(action=action, target=key, label=label, response=answer,
                        checked=0 if expected is None else (7 if "Legacy" in doc.Name else 150),
                        visible=sorted(expected) if expected is not None else None))
        return info
    def check_scene(name, ids):
        row = next(n for n in listing() if n.get("name") == name)
        check(int(row.get("count")) == len(ids), row.attrib)
        check(members(doc, row.get("set")) == ids, row.attrib)
        return row.get("key")
    def arrange(ids):
        sel = doc.Selection
        ev(app, """Set s=a0.Selection
CATIA.HSOSynchronized=False
CATIA.RefreshDisplay=False
s.Clear
s.Search "CATPrtSearch.BodyFeature&Visibility=Shown,all"
If s.Count2 Then s.VisProperties.SetShow 1
s.Clear
For Each name In Split(a1,",")
    s.Add a0.Part.Bodies.Item(name)
Next
If s.Count2 Then s.VisProperties.SetShow 0
s.Clear
CATIA.HSOSynchronized=True
CATIA.RefreshDisplay=True""", doc, ",".join(f"Block_{i:03}" for i in sorted(ids)))
        check(sel.Count2 == 0, "arrange selection")
        verify(ids)
    check(listing().get("sceneCount") == "0", "unexpected catalog")
    act("new", label="初始组合", expected=ALL-HIDDEN)
    check_scene("初始组合", ALL-HIDDEN)
    check(listing().get("topCount") == "150", "top count")
    act("hide_all", expected=set())
    act("new", label="空场景", expected=set())
    check_scene("空场景", set())
    act("show_all", expected=ALL)
    act("new", label="全部", expected=ALL)
    check_scene("全部", ALL)
    capture(app, folder / "M8_All.jpg")
    act("switch", "空场景", expected=set(), mode="ALL_SHOWN", snap=0)
    act("back", expected=ALL, mode="ALL_SHOWN")
    act("hide_all", expected=set())
    act("switch", "全部", expected=ALL, mode="ALL_HIDDEN", snap=0)
    act("back", expected=set(), mode="ALL_HIDDEN")
    act("switch", "初始组合", expected=ALL-HIDDEN)
    act("switch", "空场景", expected=set(), mode="HIDE_LIST", snap=7)
    act("back", expected=ALL-HIDDEN, mode="HIDE_LIST")
    check(volumes(doc) == result["search"]["volumeMm3"], "parent volume")
    result["M3"] = "PASS"
    print("M3 PASS")
    start = len(log)
    for label, ids in [("A", A), ("B", B), ("C", C), ("草稿", C)]:
        arrange(ids)
        act("new", label=label, expected=ids)
        check_scene(label, ids)
    act("new", label="a", expected=C, error="DUPLICATE")
    act("switch", "A", expected=A, mode="SHOW_LIST", snap=len(C))
    act("update", "草稿", expected=A)
    k = check_scene("草稿", A)
    act("rename", k, "装配 & 复核 <1>", expected=A)
    check(check_scene("装配 & 复核 <1>", A) == k, "rename changed key")
    act("switch", "B", expected=B)
    act("switch", k, expected=A)
    act("delete", k, expected=A)
    check(len(listing()) == len(names(app, doc)) == 6, "orphan selection set")
    act("switch", k, expected=A, error="SCENE")
    panel = run("ProbePanelSilent", doc, "初始")
    check("matches=1" in panel and "150 个顶层 Body" in panel and "146 个 Body" in panel, panel)
    result["M2"] = {"steps":len(log)-start, "panel":panel, "A":len(A), "B":len(B), "C":len(C)}
    print("M2 PASS", result["M2"])

    for i in sorted(A)[:5]:
        doc.Part.Bodies.Item(f"Block_{i:03}").Name = f"Renamed_{i:03}"
    act("reset_undo", expected=A)
    doc.Save()
    before = names(app, doc), xml(doc)
    saved0 = bool(doc.Saved)
    act("switch", "A", expected=A)
    capture(app, folder / "M8_A.jpg")
    select(doc, [doc.Part.Bodies.Item("Block_003").Shapes.Item(1)])
    act("switch", "B", expected=B, mode="SHOW_LIST", snap=len(A))
    capture(app, folder / "M8_B.jpg")
    act("switch", "C", expected=C, mode="SHOW_LIST", snap=len(B))
    act("back", expected=B)
    capture(app, folder / "M8_Back_B.jpg")
    check(sha(folder / "M8_Back_B.jpg") == sha(folder / "M8_B.jpg"), "B and restored B screenshots differ")
    act("back", expected=A)
    check(before == (names(app, doc), xml(doc)), "Changed sets or XML")
    result["M5"] = dict(renamed=sorted(A)[:5], sets=before[0], xmlSHA256=hashlib.sha256(before[1].encode()).hexdigest(),
                        savedBefore=saved0, savedAfter=bool(doc.Saved))
    print("M5 PASS", result["M5"])
    depth = listing().get("undoDepth")
    bench = doc
    doc = app.Documents.Open(str(folder / LEGACY))
    check(Path(doc.FullName) == folder / LEGACY, doc.FullName)
    legacyBefore = names(app, doc), xml(doc)
    check(len(listing()) == 3 and listing().get("undoDepth") == "0", "legacy isolation")
    check(run("RunSceneActionSilent", bench, "hide_all", "", "").startswith("ERR|code=DOCUMENT|"), "wrong doc")
    act("back", expected={4, 6})
    act("back", expected={4, 6}, error="NO_UNDO")
    act("switch", "旧版正常", expected={1, 3, 5})
    act("switch", "已删成员", expected={2})
    act("switch", "缺失集合", expected={2}, error="SET_MISSING")
    check((names(app, doc), xml(doc)) == legacyBefore, "legacy mutation")
    check(listing().get("undoDepth") == "2", "error pushed snapshot")
    act("switch", "旧版正常", expected={1, 3, 5})
    doc.SaveAs(str(folder / "F93_Legacy_After.CATPart"))
    doc.Close()
    doc = bench
    doc.Activate()
    check(listing().get("undoDepth") == depth, "mixed document stacks")
    verify(A)
    result["M4"] = "PASS"
    print("M4 PASS")
    act("verify_locks", expected=A)
    act("switch", "invalid-key", error="SCENE", expected=A)
    check(app.HSOSynchronized and app.RefreshDisplay, "locks not True")
    app.HSOSynchronized = False
    try:
        act("switch", "invalid-HSO", error="SCENE")
    finally:
        app.HSOSynchronized = True
    app.RefreshDisplay = False
    try:
        act("switch", "missing-again", error="SCENE", expected=A)
    finally:
        app.RefreshDisplay = True
    act("reset_undo", expected=A)
    for i in range(21):
        act("switch", "C" if i % 2 == 0 else "A", expected=C if i % 2 == 0 else A)
    check(listing().get("undoDepth") == "20", "undo limit")
    act("reset_undo", expected=C)
    act("back", expected=C, error="NO_UNDO")
    result["M6"] = [bool(app.HSOSynchronized), bool(app.RefreshDisplay)]
    print("M6 PASS")
    act("show_all", expected=ALL)
    act("hide_all", expected=set())
    act("isolate_selected", expected=set(), error="NO_BODY")
    select(doc, [doc.Part.OriginElements.PlaneXY])
    act("isolate_selected", expected=set(), error="NO_BODY")
    sel = select(doc, [doc.Part.Bodies.Item(f"Block_{i:03}") for i in [1, 15, 136, 150, 32]])
    for i in OPS:
        sel.Add(doc.Part.Bodies.Item(f"Block_{i:03}").Shapes.Item(1))
    sel.Add(doc.Part.Bodies.Item("Block_117"))
    act("isolate_selected", expected=C - {47, 62})
    capture(app, folder / "M8_Only.jpg")
    select(doc, [doc.Part.Bodies.Item("Tool_Remove").Shapes.Item(1)])
    act("isolate_selected", expected={118})
    check(volumes(doc) == result["search"]["volumeMm3"], "Boolean parent volumes")
    act("switch", "A", expected=A)
    check((names(app, doc), xml(doc)) == before, "quick actions changed scene data")
    result["M8"] = "PASS"
    print("M8 PASS")
    print("M7 start", flush=True)
    compare = run("BenchmarkCompareSilent", doc, "A", "B", 3)
    print("M7", compare, flush=True)
    check(compare.startswith("OK|"), compare)
    result["M7"] = comparison = fields(compare)
    check(comparison["matched"] == "6" and comparison["checkedPerStep"] == "153", compare)
    check(float(comparison["speedup"]) > 1, compare)
    verify(A)
    check((names(app, doc), xml(doc)) == before, "benchmark leaked backup or changed catalog")
    check(app.HSOSynchronized and app.RefreshDisplay, "post benchmark locks")
    doc.SaveAs(str(folder / "F93_150_After.CATPart"))
    doc.Close()
    doc = app.Documents.Open(str(folder / "F93_150_After.CATPart"))
    verify(A)
    check(listing().get("undoDepth") == "0", "Closed document retained undo")
    act("switch", "B", expected=B)
    act("switch", "A", expected=A)
    act("switch", "空场景", expected=set())
    doc.Close()


def isolated(folder, builder):
    """Use a fresh interactive B33 process. Exchange only its COM reference via a private temporary moniker."""
    import pythoncom
    import win32process
    env = Path(os.getenv("CATEnvName", r"D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt"))
    exe = Path(os.getenv("CATInstallPath", r"D:\Program Files\Dassault Systemes\B33\win_b64")) / "code/bin/CATSTART.exe"
    check(env.is_file() and exe.is_file(), (env, exe))
    token = folder / "F93_session.txt"
    token.write_text("F93", encoding="ascii")
    macro = folder / "F93_Handshake.CATScript"
    macro.write_bytes(('Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.1"\r\n'
                       'Sub CATMain()\r\nOn Error Resume Next\r\nDim bag\r\n'
                       'Set bag = GetObject(CATIA.SystemService.Environ("F93_SESSION_FILE"))\r\n'
                       'bag.Add "app", CATIA\r\nEnd Sub\r\n').encode("ascii"))
    broker = win32.Dispatch("Scripting.Dictionary")
    rot = pythoncom.GetRunningObjectTable()
    ticket = rot.Register(1, broker._oleobj_, pythoncom.CreateFileMoniker(str(token)))
    before = set(win32process.EnumProcesses())
    try:
        child = dict(os.environ, F93_SESSION_FILE=str(token), __COMPAT_LAYER="RunAsInvoker")
        args = [str(exe), "-run", 'CNEXT.exe -macro "' + str(macro) + '"', "-env", env.stem,
                "-direnv", str(env.parent), "-nowindow"]
        proc = subprocess.Popen(args, env=child, cwd=folder, creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + 85
        while not broker.Exists("app"):
            pythoncom.PumpWaitingMessages()
            time.sleep(.15)
            if time.monotonic() > deadline:
                raise TimeoutError("No CATIA handshake, CATSTART exit=" + str(proc.poll()))
        app = broker.Item("app")
        pid = win32process.GetWindowThreadProcessId(builder.host(app).hWnd)[1]
        check(pid not in before, "Refusing to use pre-existing session")
        print("Isolated CATIA", pid, folder, flush=True)
        return app, pid
    finally:
        rot.Revoke(ticket)
        broker.RemoveAll()


def worker(mode, folder):
    sys.path.insert(0, str(LIB.parent / "vba_src"))
    import build_catvba as builder
    import win32process
    app, pid = isolated(folder, builder)
    ap = builder.host(app)
    check(app.Visible and not app.Documents.Count and not ap.Projects.Count, "Expected empty dedicated session")
    try:
        check((app.SystemConfiguration.Release, app.SystemConfiguration.ServicePack) == (33, 4), "B33 SP4")
        app.DisplayFileAlerts = False
        app.HSOSynchronized = True
        app.RefreshDisplay = True
        if mode == "--create-fixtures":
            fixtures(app, folder)
            return
        paths = [BASE / BENCH, BASE / LEGACY]
        check(all(not p.stat().st_mode & stat.S_IWRITE for p in paths), "baseline must be read-only")
        hashes = {p.name:sha(p) for p in paths + [LIB]}
        result = dict(date=dt.datetime.now().isoformat(timespec="seconds"), pid=pid, environment="V5-6R2023 B33 SP4",
                      vba=ap.VBAVersion, baseline=hashes)
        run_suite(app, folder, result)
        check(hashes == {p.name:sha(p) for p in paths + [LIB]}, "input file changed")
        check(all(not p.stat().st_mode & stat.S_IWRITE for p in paths), "read-only flag changed")
    finally:
        for d in reversed(list(app.Documents)):
            if Path(d.FullName).is_relative_to(folder):
                d.Close()
        for project in list(ap.Projects):
            if project.Name == builder.NAME:
                project.Close(False)
        check(not app.Documents.Count and not ap.Projects.Count, "Unexpected documents or VBA projects")
        app.Quit()
        for _ in range(100):
            if pid not in win32process.EnumProcesses():
                break
            time.sleep(.15)
        check(pid not in win32process.EnumProcesses(), "Test session still active")
    result["outputs"] = {}
    for src in [*folder.glob("*.jpg"), *folder.glob("*_After.CATPart")]:
        dest = HERE / ("机验截图" if src.suffix == ".jpg" else "机验产物") / src.name
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(src, dest)
        check(sha(src) == sha(dest), dest)
        result["outputs"][src.name] = sha(dest)
    (HERE / "机验数据.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("M1-M8 PASS", result["M1"], flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        worker(sys.argv[2], Path(sys.argv[3]))
    else:
        mode = sys.argv[1] if len(sys.argv) == 2 else "--verify"
        check(mode in ("--verify", "--create-fixtures"), "unknown mode")
        folder = Path(tempfile.mkdtemp(prefix="F93_machine_"))
        try:
            subprocess.run([sys.executable, "-B", "-u", __file__, "--worker", mode, str(folder)],
                           check=True, timeout=480)
        except Exception:
            print("Failed run retained in", folder)
            raise
        else:
            shutil.rmtree(folder)
