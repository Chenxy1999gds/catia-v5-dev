"""F79 v0.1. Run with python -B f79_machine.py from a clean CATIA V5 session."""
import hashlib
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / "测试样件"
SRC = ROOT / "源码"
sys.path.insert(0, str(SRC / "vba_src"))
import build_catvba as builder
import win32com.client as win32

PART = "F79_DemoPart.CATPart"
ASSY = "F79_DemoAssy.CATProduct"
AFTER = "F79_DemoPart_AfterMenuRun.CATPart"
NAME = builder.TARGET.name
CONFIG = "F79_DemoMenu.ini"
MARKER = "Demo_AddMarkerPad.CATScript"
PARAM = "Demo_AddMarkerPad v0.1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, evidence):
    if not ok:
        raise AssertionError(evidence)


def same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def evaluate(app, body, *args):
    vbs = "Function F79Task(" + ",".join("a%d" % i for i in range(len(args))) + ")\n"
    vbs += body.strip() + "\nEnd Function"
    return app.SystemService.Evaluate(vbs.replace("\n", "\r\n"), 0, "F79Task", args)


def eligible_session(app):
    if app.Documents.Count == 0:
        return "empty"
    if app.Documents.Count == 1:
        d = app.ActiveDocument
        if (d.Name == "Product1.CATProduct" and not d.Path and d.Saved and
                d.Product.Products.Count == 0 and d.Product.PartNumber == "Product1" and
                app.Windows.Count == 1):
            return "default"
    raise RuntimeError("CATIA session busy; leaving pre-existing documents untouched: " +
                       str([d.Name for d in app.Documents]))


def create_fixtures(app, folder):
    require(not any((BASE / n).exists() for n in (PART, ASSY)), "Existing baselines are read-only")
    eligible_session(app)
    part = assy = None
    try:
        part = app.Documents.Add("Part")
        part.Product.PartNumber = Path(PART).stem
        evaluate(app, """
Set doc = a0
Set p = doc.Part
Set b = p.MainBody
b.Name = "PartBody"
Set sk = b.Sketches.Add(p.OriginElements.PlaneXY)
sk.Name = "BaseProfile"
sk.SetAbsoluteAxisData Array(0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0,0.0)
Set f = sk.OpenEdition()
v = Array(-50,-30,50,-30,50,30,-50,30)
For i = 0 To 6 Step 2
    j = (i+2) Mod 8
    Set segment = f.CreateLine(v(i),v(i+1),v(j),v(j+1))
Next
sk.CloseEdition
p.Update
p.InWorkObject = sk
Set pad = p.ShapeFactory.AddNewPad(sk,20.0)
pad.Name = "F79_Base"
p.Update
Set hb = p.HybridBodies.Add()
hb.Name = "RefPoints"
For i = 1 To 3
    Set pt = p.HybridShapeFactory.AddNewPointCoord((i-2)*35,18,20)
    pt.Name = "Ref_" & i
    hb.AppendHybridShape pt
Next
Set axes = p.AxisSystems.Add()
axes.Name = "F79_Datum"
axes.Type = 0
axes.OriginType = 1
axes.PutOrigin Array(-50.0,-30.0,0.0)
p.InWorkObject = pad
p.Update
Set sel = doc.Selection
sel.Clear
sel.Add pad
sel.VisProperties.SetRealColor 118,169,206,1
sel.Clear
sel.Add hb
sel.Add axes
sel.Add p.OriginElements.PlaneXY
sel.Add p.OriginElements.PlaneYZ
sel.Add p.OriginElements.PlaneZX
sel.VisProperties.SetShow 1
sel.Clear
F79Task = pad.Name
""", part)
        p = part.Part
        require(p.MainBody.Shapes.Item(1).Name == "F79_Base" and
                p.HybridBodies.Item("RefPoints").HybridShapes.Count == 3 and
                p.AxisSystems.Count == 1, "baseline structure")
        part.SaveAs(str(folder / PART))
        assy = app.Documents.Add("Product")
        assy.Product.PartNumber = Path(ASSY).stem
        child = assy.Product.Products.AddExternalComponent(part)
        child.Name = "F79_DemoPart.1"
        assy.Product.Update()
        assy.SaveAs(str(folder / ASSY))
        require(same(child.ReferenceProduct.Parent.FullName, folder / PART), "fixture link mismatch")
    finally:
        if assy is not None:
            assy.Close()
        if part is not None:
            part.Close()
    for n in (PART, ASSY):
        shutil.copyfile(folder / n, BASE / n)
    for path in BASE.rglob("*"):
        if path.is_file():
            path.chmod(stat.S_IREAD)
            print("Read-only baseline", path.name, sha(path))
    print("Fixtures complete", eligible_session(app))


def isolated(original, folder):
    """Start a dedicated visible B33 session. Pass its COM reference via a temporary ROT moniker."""
    import pythoncom
    import win32process
    def pid(app):
        return win32process.GetWindowThreadProcessId(builder.host(app).hWnd)[1]
    baseline = set(win32process.EnumProcesses())
    if original is None:
        env = Path(os.getenv("CATEnvName", r"D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt"))
        install = Path(os.getenv("CATInstallPath", r"D:\Program Files\Dassault Systemes\B33\win_b64"))
    else:
        env = Path(original.SystemService.Environ("CATEnvName"))
        install = Path(original.SystemService.Environ("CATInstallPath"))
    exe = install / "code/bin/CATSTART.exe"
    require(env.is_file() and exe.is_file(), (env, exe))
    keyfile = folder / "session.txt"
    keyfile.write_text("F79", encoding="ascii")
    bridge = folder / "F79_Session.CATScript"
    bridge.write_bytes(('Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.1"\r\n'
                        'Sub CATMain()\r\nOn Error Resume Next\r\nDim broker\r\n'
                        'Set broker = GetObject(CATIA.SystemService.Environ("F79_ROT_FILE"))\r\n'
                        'broker.Add "CATIA", CATIA\r\nEnd Sub\r\n').encode("ascii"))
    obj = win32.Dispatch("Scripting.Dictionary")
    rot = pythoncom.GetRunningObjectTable()
    cookie = rot.Register(1, obj._oleobj_, pythoncom.CreateFileMoniker(str(keyfile)))
    try:
        start = [str(exe), "-run", 'CNEXT.exe -macro "' + str(bridge) + '"',
                 "-env", env.stem, "-direnv", str(env.parent), "-nowindow"]
        child_env = dict(os.environ, F79_ROT_FILE=str(keyfile))
        child_env.pop("F79_MENU_CONFIG", None)
        proc = subprocess.Popen(start, cwd=folder, env=child_env,
                                creationflags=subprocess.CREATE_NO_WINDOW)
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
        return app
    finally:
        rot.Revoke(cookie)
        obj.RemoveAll()


def volume(doc):
    body = doc.Part.MainBody
    spa = doc.GetWorkbench("SPAWorkbench")
    return spa.GetMeasurable(doc.Part.CreateReferenceFromObject(body)).Volume * 1e9


def camera(app, init=False):
    setup = """
v.RenderingMode = 1
vp.ProjectionMode = 1
vp.PutSightDirection Array(-1.0,1.0,-1.0)
vp.PutUpDirection Array(-1.0,1.0,2.0)
v.Reframe
vp.Zoom = vp.Zoom * 0.92
v.Update
""" if init else ""
    return evaluate(app, """Set v = CATIA.ActiveWindow.ActiveViewer
Set vp = v.Viewpoint3D
Dim a(2), b(2), c(2)
""" + setup + """
vp.GetSightDirection a
vp.GetUpDirection b
vp.GetOrigin c
F79Task = Join(a,",") & "|" & Join(b,",") & "|" & Join(c,",") & "|" & vp.Zoom
""")


def capture(app, file):
    from PIL import Image
    v = app.ActiveWindow.ActiveViewer
    v.Update()
    time.sleep(0.25)
    v.CaptureToFile(5, str(file))
    with Image.open(file) as img:
        require(img.format == "JPEG" and img.width > 500, (img.format, img.size))
        pixels = img.convert("RGB")
        data = pixels.get_flattened_data() if hasattr(pixels, "get_flattened_data") else pixels.getdata()
        red = sum(1 for r, g, b in data if r > 120 and r > 1.8 * g and r > 1.8 * b)
        print(file.name, img.size, "red pixels", red, "sha256", sha(file))
        return red


def read_pad(doc):
    body = doc.Part.MainBody
    require(body.Shapes.Count == 2, body.Shapes.Count)
    pad = body.Shapes.Item("F79_MarkerPad")
    value = doc.Part.Parameters.Item("F79_LastMacroRun").Value
    require(pad.Name == "F79_MarkerPad" and value == PARAM, (pad.Name, value))
    return pad.Name, value, volume(doc)


def expect(result, *tokens):
    for token in tokens:
        require(token in result, (token, result))


def extra_sources(app, folder, load, run):
    # The temporary external library never goes into the deliverable or mock release.
    ap, glob = builder.host(app), builder.host(app, "ApcGlobal")
    extra = folder / "external"
    extra.mkdir()
    external = extra / "ThirdParty.catvba"
    proj = ap.Projects.Add(0, "F79_ExternalTest")
    try:
        mod = proj.ProjectItems.VBComponents.Add(1)
        mod.Name = "ThirdParty"
        mod.CodeModule.AddFromString('Public Function EchoSilent() As String\r\n'
                                     'EchoSilent = "external-vba"\r\nEnd Function\r\n'
                                     'Public Sub CATMain()\r\nEnd Sub')
        require(proj.Compile(), "external fixture compile")
        storage = glob.CreateStorage(str(external))
        sub = storage.CreateStorage("apc")
        proj.SaveAs(sub)
        sub.Commit()
        storage.Commit()
    finally:
        proj.Close(False)
    mod = sub = storage = proj = None
    tagged = folder / "tags"
    tagged.mkdir()
    for name, enc in (("HeaderA", "utf-8"), ("HeaderB", "gbk")):
        (tagged / (name + ".catvbs")).write_bytes(
            ("' {Gp:7} {Ep:Check} {Caption:头部标题} {ControlTipText:中文说明}\r\n"
             "' {Order:9} {DocTypes:CATDrawing} {BackColor:#0000FF}\r\n"
             "Function Check()\r\nCheck = 7\r\nEnd Function\r\n").encode(enc))
    for name in ("测试样件", "验收记录", "vba_src", "level1/level2", "hidden"):
        skip = tagged / name
        skip.mkdir(parents=True)
        (skip / "Excluded.catvbs").write_text("' skipped", encoding="ascii")
    import win32api
    win32api.SetFileAttributes(str(tagged / "hidden"), stat.FILE_ATTRIBUTE_HIDDEN)
    sample = folder / "extras.ini"
    sample.write_text("[Settings]\nAutoScanDir=external;tags\nIncludeInternalVBA=False\n"
                      "[Macro.External]\nType=CATVBA\nModule=ThirdParty\nEntry=EchoSilent\n"
                      "Path=" + str(external) + "\n", encoding="utf-8")
    out = load(sample)
    expect(out, "|Count=4|INI=1|SCAN=3|VBA=0|Dup=0|Warnings=0|", "GROUP|7|分组 7",
           "ITEM|ThirdParty|SCAN|51|", "ThirdParty|CATMain|All|", "ITEM|External|INI|51|")
    require(out.count("|7|头部标题|中文说明|") == 2 and
            out.count("||Check|CATDrawing|16711680|9") == 2 and "Excluded" not in out, out)
    try:
        answer = run("ExecuteMenuItemSilent", str(sample), "External")
        require(answer == "OK|external-vba", answer)
        print("M2 extra: two tag encodings, multi-root, exclusions, external CATVBA", answer)
    finally:
        for project in list(ap.Projects):
            if same(project.DisplayName, external):
                project.Close(False)


def option_b_sources(folder, lib, load, run):
    case = folder / "option_b"
    case.mkdir()
    scan = case / "scan"
    scan.mkdir()
    ini = case / "case.ini"

    def settings(body):
        ini.write_text("[Settings]\nIncludeInternalVBA=False\n" + body, encoding="utf-8")
        return load(ini)

    script = 'Language="VBSCRIPT"\nPublic Sub CATMain()\nEnd Sub\n'
    (scan / "Tool.CATScript").write_text(script, encoding="ascii")
    base = ("AutoScanDir=scan\n[Macro.Tool]\nPath=explicit1.catvbs\n"
            "[Macro.Tool_2]\nPath=explicit2.catvbs\n")
    out = settings(base)
    expect(out, "|Count=3|INI=2|SCAN=1|VBA=0|Dup=0|Warnings=0|", "ITEM|Tool|INI|",
           "ITEM|Tool_2|INI|", "ITEM|Tool_3|SCAN|")
    # A sparse occupied suffix would also collide with the old Count+1 rule.
    out = settings(base + "[Macro.Tool_4]\nPath=explicit4.catvbs\n")
    expect(out, "|Count=4|INI=3|SCAN=1|VBA=0|Dup=0|Warnings=0|", "ITEM|Tool_3|SCAN|")
    print("M2 collisions: Tool, Tool_2 -> Tool_3; sparse Tool_4 preserved")

    helper = scan / "Helper.catvbs"
    helper.write_text("' {Ep:HelperOnly}\nPrivate Sub HelperOnly()\nEnd Sub\n", encoding="ascii")
    out = settings("AutoScanDir=scan\n")
    expect(out, "|Count=1|INI=0|SCAN=1|VBA=0|Dup=0|Warnings=1|",
           "WARN|跳过脚本，找不到公有入口 HelperOnly", "Helper.catvbs")
    require("ITEM|Helper|" not in out and out.count("WARN|") == 1, out)
    settings("[Macro.PrivateProbe]\nType=CATVBS\nPath=scan/Helper.catvbs\nEntry=HelperOnly\n")
    answer = run("ExecuteMenuItemSilent", str(ini), "PrivateProbe")
    require(answer == "ERR|找不到脚本入口 HelperOnly", answer)
    print("M2 private: 1 warning, dispatch:", answer)
    helper.write_text("Function NotAnEntry()\nEnd Function\n", encoding="ascii")
    expect(settings("AutoScanDir=scan\n"), "Warnings=1|", "找不到公有入口 CATMain")
    helper.unlink()

    big = case / "large"
    big.mkdir()
    for index, (lines, cut) in enumerate(((False, 1), (False, 2), (True, 1))):
        label = "中文长标题" + str(index)
        prefix = ("' {Caption:" + label + "} {Ep:LongEntry}" + ("\r\n' " if lines else "")).encode("utf-8")
        blob = prefix + b"x" * (65536 - cut - len(prefix)) + "汉".encode("utf-8")
        blob += b"\r\n" + b"' padding\r\n" * 22000 + b"Public Function LongEntry()\r\nEnd Function\r\n"
        (big / ("Long%d.catvbs" % index)).write_bytes(blob)
    start = time.perf_counter()
    out = settings("AutoScanDir=large\n")
    expect(out, "|Count=3|INI=0|SCAN=3|VBA=0|Dup=0|Warnings=0|", "中文长标题0", "中文长标题1", "中文长标题2")
    print("M2 long header UTF-8", [p.stat().st_size for p in sorted(big.iterdir())],
          "bytes, 3/3, %.3fs" % (time.perf_counter() - start))

    nested = case / "depth"
    cursor = nested
    for level in range(5):
        cursor.mkdir()
        (cursor / ("Depth%d.CATScript" % level)).write_text(script, encoding="ascii")
        cursor = cursor / "nested"
    for depth in range(4):
        out = settings("AutoScanDir=depth\nScanDepth=%d\n" % depth)
        expect(out, "|SCAN=%d|" % (depth + 1), "|Warnings=0|", "ITEM|Depth%d|" % depth)
        require("ITEM|Depth%d|" % (depth + 1) not in out, out)
    print("M2 ScanDepth=0..3 -> 1,2,3,4 scripts")

    # Outside the baseline folders. Only this temporary child of the simulated release is touched.
    friendly = lib.parent.parent / "F02_示例中文目录"
    friendly.mkdir()
    demo = friendly / "Demo.CATScript"
    try:
        demo.write_text(script.replace("Public Sub", 'Const SCRIPT_VERSION = "v2.7"\nPublic Sub'), encoding="ascii")
        out = load("")
        expect(out, "Encoding=NONE|Count=4|INI=0|SCAN=3|VBA=1|Dup=0|Warnings=0|",
               "ITEM|Demo|SCAN|51|F02_示例中文目录|Demo v2.7|CATSCRIPT|")
        print("M2 friendly: F02_示例中文目录 / Demo v2.7")
    finally:
        demo.unlink(missing_ok=True)
        friendly.rmdir()


def option_b_settings(folder, load, run):
    ini = folder / "invalid.ini"
    bad = {"ShowMode": "Modl", "CloseOnRun": "flase", "IncludeInternalVBA": "ok",
           "AutoSelectGroupByDoc": "9", "DisableIncompatible": "enabled", "Columns": "5",
           "ButtonWidth": "59", "ButtonHeight": "73", "MaxVisibleRows": "1.5", "ScanDepth": "4"}
    ini.write_text("[Settings]\n" + "".join(k + "=" + v + "\n" for k, v in bad.items()), encoding="utf-8")
    out = load(ini)
    expect(out, "|Warnings=10|", "SETTINGS|ShowMode=Modeless|CloseOnRun=True|IncludeInternalVBA=True|"
           "AutoSelectGroupByDoc=True|DisableIncompatible=False|Columns=1|ButtonWidth=190|"
           "ButtonHeight=24|MaxVisibleRows=10|ScanDepth=1")
    for k, v in bad.items():
        require(out.count("WARN|设置值无效 " + k + "=" + v + " 已恢复默认值 ") == 1, out)
    snap = run("VerifyFormBuildSilent", str(ini), "")
    expect(snap, "OK|", "|Warnings=10|TipLog=True|", "|FormsDelta=0")
    print("M7 bad settings 10/10, tooltip verified", out.splitlines()[1])
    for true, false in (("tRuE", "FALSE"), ("Yes", "no"), ("on", "off"), ("1", "0")):
        ini.write_text("[Settings]\nShowMode=mOdAl\nCloseOnRun=" + false + "\nIncludeInternalVBA=" + true +
                       "\nAutoSelectGroupByDoc=" + false + "\nDisableIncompatible=" + true +
                       "\nColumns=2\nButtonWidth=420\nButtonHeight=16\nMaxVisibleRows=30\nScanDepth=3\n", encoding="ascii")
        expect(load(ini), "|Warnings=0|", "SETTINGS|ShowMode=Modal|CloseOnRun=False|IncludeInternalVBA=True|"
               "AutoSelectGroupByDoc=False|DisableIncompatible=True|Columns=2|ButtonWidth=420|"
               "ButtonHeight=16|MaxVisibleRows=30|ScanDepth=3")
    print("M7 valid aliases 8/8, numeric boundaries PASS")


def form_result(run, path, word):
    snap = run("VerifyFormBuildSilent", str(path), word)
    require(snap.startswith("OK|"), snap)
    fields = dict(kv.split("=", 1) for kv in snap.split("|")[1:])
    expected = {"Reused": "True", "Checks": "6", "Overlap": "0", "Overflow": "0",
                "SingleInstance": "1", "Refresh": "True", "FormsDelta": "0", "Guard": "BlockedAndReset"}
    for k, v in expected.items():
        require(fields.get(k) == v, (k, snap))
    require(float(fields["CenterError"]) <= 1 and
            (fields["Visible"] == "0" or float(fields["MinGap"]) >= 3.9), snap)
    return fields


def option_b_form(run, ini, demo, text):
    names = "零件与几何,装配体,工程图,通用工具,异常演示"
    for word, n, counts, active in (("", 9, "4,1,0,2,2", "51"), ("标记", 2, "2,0,0,0,0", "1"),
                                    ("pRoBe", 1, "0,0,0,1,0", "51"), ("当前 CATIA", 1, "0,0,0,1,0", "51"),
                                    ("not-found", 0, "0,0,0,0,0", "51"), ("  ", 9, "4,1,0,2,2", "51"),
                                    ("测试", 2, "0,0,0,0,2", "71")):
        f = form_result(run, ini, word)
        tabs = ",".join("%s (%s)" % p for p in zip(names.split(","), counts.split(","))) if word.strip() else names
        expected = {"Pages": "5", "Total": "9", "Visible": str(n), "Counts": counts, "Tabs": tabs,
                    "Controls": "4,1,0,2,2", "ClearTabs": names, "ClearVisible": "9",
                    "ClearCounts": "4,1,0,2,2", "ClearScroll": "True", "Active": active, "Start": "51",
                    "Scroll": str(not word.strip()), "Disabled": "0"}
        for k, v in expected.items():
            require(f.get(k) == v, (k, v, f))
        if not word:
            require(f["First"] == "添加红色标记凸台" and f["Heights"].startswith("Pg_1="), f)
            print("M3 initial", f)
        print("M3", repr(word), n, f["Tabs"], "page", f["Active"], "margin", f["MinGap"], "centering", f["CenterError"])
    double = demo / "double.ini"
    double.write_text(text.replace("Columns=1", "Columns=2"), encoding="utf-8")
    f = form_result(run, double, "")
    require(f["Visible"] == "9" and f["Scroll"] == "False", f)
    wide = demo / "wide.ini"
    wide.write_text(text.replace("Columns=1", "Columns=2").replace("ButtonWidth=264", "ButtonWidth=420")
                    .replace("MaxVisibleRows=3", "MaxVisibleRows=1").replace("ButtonHeight=26", "ButtonHeight=48"),
                    encoding="utf-8")
    f = form_result(run, wide, "")
    require(f["Visible"] == "9" and f["Scroll"] == "True", f)
    print("M3 wide 2 columns / scroll: min gap", f["MinGap"], "centering", f["CenterError"])
    off = demo / "off.ini"
    off.write_text(text.replace("[Settings]", "[Settings]\nAutoSelectGroupByDoc=Off"), encoding="utf-8")
    require(form_result(run, off, "")["Start"] == "1", "AutoSelectGroupByDoc=Off")
    fallback = demo / "fallback.ini"
    fallback.write_text("[Settings]\nIncludeInternalVBA=False\n[Macro.Fallback]\nGroup=11\nPath=Demo_DocProbe.catvbs\n",
                        encoding="utf-8")
    require(form_result(run, fallback, "")["Start"] == "11", "empty preferred page fallback")
    print("M3 reuse, clear, titles, single-instance, refresh and fallback PASS")


def document_pages(run, ini, state):
    expected = {"Empty": ("51", 5), "Part": ("1", 1), "Product": ("11", 4)}
    group, disabled = expected[state]
    grey = ini.parent / "grey.ini"
    grey.write_text(ini.read_text("utf-8").replace("[Settings]", "[Settings]\nDisableIncompatible=True"),
                    encoding="utf-8")
    normal = form_result(run, ini, "")
    shaded = form_result(run, grey, "")
    require(normal["Active"] == group == shaded["Active"] and normal["Disabled"] == "0", (normal, shaded))
    require(shaded["Disabled"] == str(disabled), shaded)
    ids = set(shaded["GreyIDs"].split(","))
    require(("Marker" in ids) == (state != "Part") and ("ProductCheck" in ids) == (state != "Product"), shaded)
    print("M3", state, "page", group, "disabled default=0, opt-in", disabled, shaded["GreyIDs"])


def checks(app, folder, lib, demo):
    def run(proc, *args):
        return app.SystemService.ExecuteScript(str(lib), 2, "F79_MenuModel", proc, args)

    def load(path, scan="", internal=True):
        return run("LoadMenuCatalogSilent", str(path), str(scan), internal)

    ini = demo / CONFIG

    def launch(key):
        return run("ExecuteMenuItemSilent", str(ini), key)

    require(sha(builder.TARGET) == sha(lib), "library changed in transit")
    builder.inspect(app, lib)
    for filename in builder.FILES:
        data = (builder.HERE / filename).read_bytes()
        require(data.isascii() and b"System.Collections" not in data and
                not any(ch in data.replace(b"\r\n", b"") for ch in (b"\n", b"\r")), filename)
    body = (builder.HERE / "F79_MenuView.frm").read_text("ascii").split("Public Sub ApplyFilter(", 1)[1].split("End Sub", 1)[0]
    require(all(token not in body for token in ("Pages.Clear", "ReleaseButtons", "Controls.Add", "CreateButtons")), body)
    raw = (demo / MARKER).read_bytes()
    require(raw.isascii() and raw.startswith(b'Language="VBSCRIPT"\r\n') and
            b'Const SCRIPT_VERSION = "v0.1"\r\n' in raw and
            not any(ch in raw.replace(b"\r\n", b"") for ch in (b"\r", b"\n")), "CATScript bytes")
    require(run("ProbeVersion") == "v0.1", "native version")
    print("M1 PASS", sha(lib), sha(demo / MARKER), "ASCII CRLF lines", raw.count(b"\r\n"), "v0.1")

    text = ini.read_bytes().decode("utf-8")
    for enc, label in (("utf-8", "UTF-8"), ("utf-8-sig", "UTF-8-BOM"), ("gbk", "GBK")):
        variant = demo / (enc + ".ini")
        variant.write_bytes(text.encode(enc))
        out = load(variant)
        expect(out, "OK|Encoding=" + label + "|Count=9|INI=7|SCAN=1|VBA=1|Dup=1|Warnings=0|",
               "GROUP|1|零件与几何", "GROUP|71|异常演示", "ITEM|Marker|INI|1|添加红色标记凸台|在样件顶面添加红色圆柱并写入运行记录|",
               "ITEM|Demo_DocProbe|SCAN|51|Document Probe|Active document statistics|",
               "ITEM|F79_Tool_DocInfo|VBA|51|文档与环境诊断|查看当前 CATIA 文档类型、路径与结构统计|",
               "||RunSilent|PartDocument|13883903|10", "||PartProbe|CATPart|15461355|20")
        print("M2", out.split("|Config=")[0])
    expect(load(ini, demo, False), "|Count=8|INI=7|SCAN=1|VBA=0|Dup=1|Warnings=0|")
    extra_sources(app, folder, load, run)
    option_b_sources(folder, lib, load, run)
    print("M2 PASS")
    option_b_form(run, ini, demo, text)

    def gates(state):
        print("M6 state", state)
        before = [(d.FullName, d.Saved) for d in app.Documents]
        document_pages(run, ini, state)
        for spec, item, allowed in (("PartDocument", "PartCheck", state == "Part"),
                                    ("ProductDocument", "ProductCheck", state == "Product"),
                                    ("All", "Demo_DocProbe", True)):
            reason = run("CheckMacroEligibilitySilent", spec)
            actual = launch(item)
            print(" ", spec, reason, actual)
            require(reason.startswith("OK|" if allowed else "DENY|当前"), reason)
            require(actual.startswith("OK|" if allowed else "ERR|DENY|当前"), actual)
            if allowed:
                expect(actual, {"Part": PART, "Product": ASSY, "Empty": "NoDocument"}[state])
        if state != "Part":
            require(launch("Marker").startswith("ERR|DENY|当前"), "Marker should be blocked")
        require([(d.FullName, d.Saved) for d in app.Documents] == before, "A probe modified the session")

    require(app.Documents.Count == 0, "Expected empty dedicated session")
    gates("Empty")
    partpath = folder / "part" / PART
    partpath.parent.mkdir()
    shutil.copyfile(BASE / PART, partpath)
    doc = app.Documents.Open(str(partpath))
    require(same(doc.FullName, partpath), doc.FullName)
    require(doc.Part.HybridBodies.Item("RefPoints").HybridShapes.Count == 3 and
            doc.Part.AxisSystems.Count == 1 and doc.Part.MainBody.Shapes.Count == 1, "part structure")
    gates("Part")
    require(run("CheckMacroEligibilitySilent", "CATDrawing,CATPart").startswith("OK|"), "aliases")
    before = volume(doc)
    require(abs(before - 120000) < 0.01, before)
    pose = camera(app, True)
    pre = capture(app, folder / "M4_before.jpg")
    require(same(app.ActiveDocument.FullName, partpath), "Active document changed")
    result = launch("Marker")
    print("M4 dispatch", result)
    expect(result, "OK|F79_MarkerPad|" + PARAM)
    pad, value, after = read_pad(doc)
    delta = after - before
    error = abs(delta - math.pi * 12**2 * 16)
    print("M4 SPA", before, after, "delta", delta, "error", error, "pose", pose)
    require(error < 0.01, error)
    require(pose == camera(app), ("view changed", pose, camera(app)))
    post = capture(app, folder / "M4_after.jpg")
    require(post > pre + 300, (pre, post))
    print("M4 visual PASS")
    ext, embedded = launch("Demo_DocProbe"), launch("F79_Tool_DocInfo")
    print("M5", ext, embedded)
    expect(ext, "OK|" + PART + "|PartDocument|Shapes=2")
    expect(embedded, "OK|CATIA V5 B33 SP4", "名称=" + PART, "类型=PartDocument", "主实体特征=2", "路径=" + str(partpath))
    print("M5 PASS")
    doc.Save()
    doc.Close()
    shutil.copyfile(partpath, folder / AFTER)
    copy = app.Documents.Open(str(folder / AFTER))
    require(same(copy.FullName, folder / AFTER), copy.FullName)
    reopened = read_pad(copy)
    require(abs(reopened[2] - after) < 0.01, reopened)
    copy.Close()
    print("M4 PASS reopen", reopened, sha(folder / AFTER))

    assembly = folder / "assembly"
    assembly.mkdir()
    for n in (PART, ASSY):
        shutil.copyfile(BASE / n, assembly / n)
    part = app.Documents.Open(str(assembly / PART))
    product = app.Documents.Open(str(assembly / ASSY))
    link = product.Product.Products.Item(1).ReferenceProduct.Parent.FullName
    require(same(link, assembly / PART) and same(product.FullName, assembly / ASSY), link)
    print("M6 assembly link", link)
    gates("Product")
    require(run("CheckMacroEligibilitySilent", "CATProduct").startswith("OK|"), "CATProduct")
    require(part.Part.MainBody.Shapes.Count == 1 and product.Product.Products.Count == 1, "unexpected edit")
    print("M3 PASS")
    print("M6 PASS")
    saved = (part.Saved, product.Saved)
    option_b_settings(folder, load, run)
    for key, reason in (("Missing", "脚本文件不存在"), ("Invalid", "找不到脚本入口")):
        err = launch(key)
        print("M7", key, err)
        require(err.startswith("ERR|" + reason), err)
    broken = demo / "broken.ini"
    broken.write_bytes((text + "\r\nbroken line\r\n").encode("utf-8"))
    damaged = load(broken)
    expect(damaged, "Count=9|", "Warnings=1|", "WARN|配置行无效，已跳过", "broken line")
    print("M7", damaged.splitlines()[-1])
    default = load("")
    print("M7", default.splitlines()[0])
    expect(default, "Encoding=NONE|Count=3|INI=0|SCAN=2|VBA=1|Dup=0|Warnings=0|",
           "Origin=无配置，自动发现", "ITEM|Demo_AddMarkerPad|SCAN|", "ITEM|Demo_DocProbe|SCAN|",
           "ITEM|F79_Tool_DocInfo|VBA|")
    require(saved == (part.Saved, product.Saved), "M7 unexpected edit")
    product.Close()
    part.Close()
    print("M7 PASS")
    output = lib.with_suffix(".ini")
    require(run("ExportTemplateConfigSilent", str(output)) == "OK|" + str(output), "template export")
    raw = output.read_bytes()
    require(not raw.startswith(b"\xef\xbb\xbf"), "template BOM")
    expect(raw.decode("utf-8"), "宏启动菜单配置", "51=通用工具", "[Macro.Example]", "ShowMode=Modeless",
           "AutoSelectGroupByDoc=True", "DisableIncompatible=False", "ScanDepth=1")
    back = load("")
    expect(back, "Encoding=UTF-8|Count=3|INI=0|SCAN=2|VBA=1|Dup=0|Warnings=0|", "Config=" + str(output))
    print("M8 template", len(raw), "bytes", back.splitlines()[0])


def verify(original, folder):
    paths = [p for p in BASE.rglob("*") if p.is_file()]
    hashes = {p: sha(p) for p in paths}
    for p in paths:
        require(p.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY, p)
        print("Baseline", p.name, hashes[p])
    release = folder / "mock_release"
    lib = release / "F79" / NAME
    lib.parent.mkdir(parents=True)
    shutil.copyfile(builder.TARGET, lib)
    demo = release / "demo_macros"
    shutil.copytree(BASE / "demo_macros", demo, copy_function=shutil.copyfile)
    import win32process
    app = isolated(original, folder)
    session_pid = win32process.GetWindowThreadProcessId(builder.host(app).hWnd)[1]
    try:
        ap = builder.host(app)
        require(app.Visible and app.Documents.Count == 0 and ap.Projects.Count == 0, "Dedicated session not empty")
        require((app.SystemConfiguration.Release, app.SystemConfiguration.ServicePack) == (33, 4), "B33 SP4")
        print("B33 SP4 VBA", ap.VBAVersion)
        app.DisplayFileAlerts = False
        try:
            checks(app, folder, lib, demo)
        finally:
            for doc in reversed(list(app.Documents)):
                if Path(doc.FullName).is_relative_to(folder):
                    doc.Close()
            for project in list(ap.Projects):
                if same(project.DisplayName, lib) or same(project.DisplayName, folder / "external/ThirdParty.catvba"):
                    project.Close(False)
            print("Cleanup: documents", app.Documents.Count, "APC projects", ap.Projects.Count)
            require(app.Documents.Count == 0 and ap.Projects.Count == 0, "Session did not recover")
    finally:
        app.Quit()
        for _ in range(100):
            if session_pid not in win32process.EnumProcesses():
                break
            time.sleep(0.15)
        require(session_pid not in win32process.EnumProcesses(), "CATIA did not exit")
        print("Isolated CATIA exited", session_pid)
    require(hashes == {p: sha(p) for p in paths}, "Read-only baseline changed")
    for name in ("M4_before.jpg", "M4_after.jpg", AFTER):
        dest = HERE / ("机验产物" if name == AFTER else "机验截图") / name
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(folder / name, dest)
        require(sha(dest) == sha(folder / name), dest)
    if original is not None:
        print("Original session F79 projects:",
              [p.DisplayName for p in builder.host(original).Projects if p.Name == builder.NAME])
    print("M8 PASS; M1-M8 PASS")


def run_worker(mode, folder):
    import pythoncom
    try:
        app = win32.GetActiveObject("CATIA.Application")
    except pythoncom.com_error as exc:
        if exc.hresult != -2147221021 or mode == "--create-fixtures":
            raise
        verify(None, folder)
        return
    cfg = app.SystemConfiguration
    print("CATIA B%d SP%d" % (cfg.Release, cfg.ServicePack), flush=True)
    require((cfg.Release, cfg.ServicePack) == (33, 4), "Expected B33 SP4")
    if mode == "--create-fixtures":
        create_fixtures(app, folder)
    else:
        verify(app, folder)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        run_worker(sys.argv[2], Path(sys.argv[3]))
        return
    mode = sys.argv[1] if len(sys.argv) == 2 else "--verify"
    require(mode in ("--verify", "--create-fixtures"), "Unknown mode")
    folder = Path(tempfile.mkdtemp(prefix="F79_machine_"))
    try:
        subprocess.run([sys.executable, "-B", "-u", __file__, "--worker", mode, str(folder)],
                       check=True, timeout=150)
    finally:
        for i in range(60):
            try:
                shutil.rmtree(folder)
                print("Temporary directory removed", folder, not folder.exists())
                break
            except PermissionError:
                if i == 59:
                    raise
                time.sleep(0.25)


if __name__ == "__main__":
    main()
