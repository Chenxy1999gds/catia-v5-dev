"""F33 B33 SP4. Run py -3.12 -B f33_machine.py. --fixtures is first creation only."""

import csv
from contextlib import contextmanager
from datetime import datetime
import json
import math
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time

import pythoncom
from PIL import Image, ImageStat, ImageChops

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE, DATA, SHOTS, OUT = ROOT / "测试样件", HERE / "机验数据", HERE / "机验截图", HERE / "机验产物"
sys.path.insert(0, str(ROOT / "源码/vba_src"))
import build_catvba as build
from build_catvba import sha, require, host, TARGET

PART = "F33_PlasticBracket_Sample.CATPart"
DRAW = "F33_PlasticBracket_Sample.CATDrawing"
INI = "F33_EnterpriseCustom_Demo.ini"
AUDIT = "F33_ISO20457_TG6.csv"
NOTE = "F33_GeneralTolNote"
FILES = [PART, DRAW, INI]


def record(tag, **result):
    result.update(at=datetime.now().astimezone().isoformat(), macro=sha(TARGET), group=tag)
    (DATA / (tag + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(tag, "recorded", flush=True)


def evaluate(app, body, *args):
    code = "Function ReadBack(" + ",".join("a%d" % i for i in range(len(args))) + ")\n"
    code += body.strip() + "\nEnd Function"
    return app.SystemService.Evaluate(code.replace("\n", "\r\n"), 0, "ReadBack", args)


def call(app, name, *args, lib=TARGET):
    result = app.SystemService.ExecuteScript(str(lib), 2, "F33_TolCore", name, args)
    print(name, str(result)[:320], flush=True)
    return result


def make_part(app, folder):
    doc = app.Documents.Add("Part")
    doc.Product.PartNumber = Path(PART).stem
    part = doc.Part
    body = part.MainBody
    body.Name = "Injection molded bracket"
    part.InWorkObject = body
    sketch = body.Sketches.Add(part.OriginElements.PlaneXY)
    sketch.Name = "Outline R3 C2 notch and 0.8 step"
    factory = sketch.OpenEdition()
    points = [
        (0, 57),
        (0, 0),
        (118, 0),
        (120, 2),
        (120, 45),
        (105, 60),
        (80, 60),
        (80, 59.2),
        (77.5, 59.2),
        (77.5, 60),
        (60, 60),
        (60, 50),
        (45, 50),
        (45, 60),
        (3, 60),
    ]
    for a, b in zip(points, points[1:]):
        factory.CreateLine(*a, *b)
    factory.CreateCircle(3, 57, 3, math.pi / 2, math.pi)
    for x in (18, 53, 93):
        factory.CreateClosedCircle(x, 25, 6)
    sketch.CloseEdition()
    part.Update()
    part.InWorkObject = sketch
    pad = part.ShapeFactory.AddNewPad(sketch, 25.0)
    pad.Name = "Housing 120 x 60 x 25 - three D12 bores"
    part.Update()
    require(part.IsUpToDate(pad), "base pad")
    doc.SaveAs(str(folder / PART))
    return doc


def label(view, text, x, y, size=3.5, anchor=2):
    t = view.Texts.Add(text, x, y)
    t.AnchorPosition = anchor
    t.SetFontName(0, 0, "Arial")
    t.SetFontSize(0, 0, float(size))
    return t


def line_dim(v, name, xy, pos, rep=1):
    line = v.Factory2D.CreateLine(*xy)
    d = v.Dimensions.Add(2, (line,), tuple(map(float, xy[:2])), rep)
    return place(d, name, pos)


def place(d, name, pos):
    d.Name = name
    d.MoveValue(*pos, 0, 0)
    return d


def distance(v, name, a, b, pos, vertical=False):
    pts = tuple(v.Factory2D.CreatePoint(*pt) for pt in (a, b))
    d = v.Dimensions.Add(0, pts, tuple(map(float, a + b)), 2 if vertical else 1)
    return place(d, name, pos)


def paint(doc, dim, color):
    sel = doc.Selection
    sel.Clear()
    sel.Add(dim)
    sel.VisProperties.SetRealColor(*color, 0)
    sel.Clear()


def frame(sheet, page):
    sheet.PaperSize, sheet.Orientation = 5, 1
    bg = sheet.Views.Item(2)
    bg.Activate()
    for xy in [
        (10, 10, 410, 10),
        (410, 10, 410, 287),
        (410, 287, 10, 287),
        (10, 287, 10, 10),
        (10, 262, 410, 262),
        (10, 34, 410, 34),
        (260, 10, 260, 34),
        (353, 10, 353, 34),
    ]:
        bg.Factory2D.CreateLine(*xy)
    label(bg, "F33    /    PLASTIC BRACKET" if page == 1 else "F33    /    RANGE CHECK", 18, 275, 5.8)
    label(bg, "ISO     /     mm          0%d    of    02" % page, 401, 275, 4, 8)
    label(bg, "TOLERANCE STUDY", 267, 25, 4)
    label(bg, "B33 SP4     /     REV 0.1", 267, 17, 3)
    if page == 1:
        line_dim(bg, "BG_Control", (365, 15, 395, 15), (380, 25))
    else:
        label(bg, "LIMITS", 364, 22, 4)
    bg.SaveEdition()


def working(sheet, name, x, y, scale=1.0, part=None, top=False):
    v = sheet.Views.Add(name)
    if part is not None:
        g = v.GenerativeBehavior
        g.Document = part
        g.DefineFrontView(1.0, 0.0, 0.0, 0.0, float(not top), float(top))
        g.Update()
    v.Activate()
    v.Scale = scale
    v.xAxisData, v.yAxisData = x, y
    v.FrameVisualization = False
    return v


def make_drawing(app, folder, part):
    doc = app.Documents.Add("Drawing")
    doc.Standard = 1
    s = doc.Sheets.Item(1)
    s.Name = "Sheet.1"
    frame(s, 1)
    front = working(s, "Front View", 73, 110, 1.5, part)
    f = front.Factory2D
    distance(front, "W120", (0, 0), (120, 2), (60, -35))
    paint(doc, distance(front, "NW60", (0, 0), (3, 60), (-28, 30), True), (0, 0, 255))
    distance(front, "W45", (0, 57), (45, 60), (22, 77))
    distance(front, "W15", (45, 60), (60, 60), (52, 77))
    distance(front, "W2_5", (77.5, 60), (80, 60), (82, 81))
    distance(front, "W0_8", (80, 60), (80, 59.2), (101, 68), True)
    hole = f.CreateClosedCircle(93, 25, 6)
    place(front.Dimensions.Add(9, (hole,), (99.0, 25.0), 3), "D12", (132, 31))
    paint(doc, distance(front, "Green35", (18, 25), (53, 25), (35, 10)), (0, 255, 0))
    distance(front, "Basic50", (45, 0), (45, 50), (67, 27), True).ValueFrame = 5
    distance(front, "Ref18", (0, 0), (18, 25), (9, -16)).GetValue().SetBaultText(1, "(", ")", "", "")
    distance(front, "Existing40", (53, 25), (93, 25), (73, -16)).SetTolerances(
        1, "TOL_NUM2", "", "", 0.05, -0.05, 0
    )
    ramp = f.CreateLine(120, 45, 105, 60)
    base = f.CreateLine(120, 45, 120, 67)
    place(front.Dimensions.Add(4, (ramp, base), (110.0, 55.0, 120.0, 63.0), 3), "Angle45", (112, 66))
    circle = f.CreateCircle(3, 57, 3, math.pi / 2, math.pi)
    place(front.Dimensions.Add(5, (circle,), (1.0, 59.0), 3), "R3", (-13, 67))
    edge = f.CreateLine(0, 0, 118, 0)
    bevel = f.CreateLine(118, 0, 120, 2)
    place(front.Dimensions.Add(14, (edge, bevel), (110.0, 0.0, 119.0, 1.0), 3), "C2", (135, -12))
    front.SaveEdition()
    top = working(s, "Top View", 310, 133, 0.60, part, True)
    paint(doc, distance(top, "NW25", (120, 0), (120, 25), (146, 12), True), (0, 0, 255))
    top.SaveEdition()
    main = s.Views.Item(1)
    main.Activate()
    label(main, "01    /    FRONT      3 : 2", 20, 246, 3.6)
    label(main, "02    /    TOP      3 : 5", 320, 183, 3.6)
    label(main, "BLUE      /    NW", 321, 92, 3.4)
    label(main, "GREEN   /    PROTECTED", 321, 81, 3.4)
    label(main, "BLACK   /    W", 321, 70, 3.4)
    main.SaveEdition()
    s.Update()
    other = doc.Sheets.Add("Sheet.2")
    frame(other, 2)
    v = working(other, "Length limits", 85, 78, 0.55)
    for length, y in [(200, 215), (300, 110), (450, 0)]:
        obj = line_dim(v, "Range%d" % length, (0, y, length, y), (length / 2, y + 32))
        if length == 300:
            paint(doc, obj, (0, 0, 255))
    v.SaveEdition()
    other.Update()
    s.Activate()
    front.Activate()
    app.ActiveWindow.ActiveViewer.Reframe()
    doc.SaveAs(str(folder / DRAW))
    return doc


def links(doc, folder):
    result = {}
    for v in doc.Sheets.Item(1).Views:
        if v.IsGenerative():
            src = Path(v.GenerativeBehavior.Document.Parent.FullName)
            require(src.samefile(folder / PART), src)
            result[v.Name] = str(src)
    require(len(result) == 2, result)
    return result


def items(col):
    return [col.Item(i + 1) for i in range(col.Count)]


def objects(doc):
    return {d.Name: d for sheet in doc.Sheets for v in sheet.Views for d in items(v.Dimensions)}


META = """
Dim t,style,high,low,up,down,mode,pre,post,above,below,r,g,b,inherit,cs,ins
Set sel=CATIA.ActiveDocument.Selection
sel.Clear
sel.Add a0
Set vp=sel.VisProperties
cs=vp.GetRealColor(r,g,b)
ins=vp.GetRealInheritance(2,inherit)
If ins <> 0 Then inherit=0
sel.Clear
up=CDbl(0):down=CDbl(0)
a0.GetTolerances t,style,high,low,up,down,mode
Set valObj=a0.GetValue
valObj.GetBaultText 1,pre,post,above,below
ReadBack=Join(Array(a0.DimType,valObj.Value,a0.ValueFrame,t,Trim(style),high,low,up,down,mode,pre,post,above,below,r,g,b,inherit,cs,ins),"|")
"""


def read(app, dim):
    return parse(evaluate(app, META, dim))


def parse(data):
    a = data.split("|")
    return dict(
        kind=int(a[0]),
        mm=float(a[1]),
        frame=int(a[2]),
        tol=[int(a[3]), *a[4:7], float(a[7]), float(a[8]), int(a[9])],
        bault=a[10:14],
        rgb=list(map(int, a[14:17])),
        inherit=int(a[17]),
        status=a[18:],
    )


def snapshot(app, doc):
    # One in-process loop avoids a drawing repaint per COM round trip.
    # Local out-parameters for each dimension. B33 leaves some values untouched for type 0.
    batch = (
        "Function One(a0)\n"
        + META.replace("ReadBack=", "One=")
        + """
End Function
Function Scan()
Dim sh, vw, di, obj, result, si, vi
For si = 1 To CATIA.ActiveDocument.Sheets.Count
 Set sh=CATIA.ActiveDocument.Sheets.Item(si)
 For vi = 1 To sh.Views.Count
  Set vw=sh.Views.Item(vi)
  For di = 1 To vw.Dimensions.Count
   Set obj = vw.Dimensions.Item(di)
   result = result & obj.Name & "|" & One(obj) & vbLf
  Next
 Next
Next
Scan=result
End Function"""
    )
    sync = app.HSOSynchronized
    app.HSOSynchronized = False
    try:
        data = app.SystemService.Evaluate(batch.replace("\n", "\r\n"), 0, "Scan", ())
        if data is None:
            print("Using indexed readback")
            return {name: read(app, d) for name, d in objects(doc).items()}
        return {row.split("|", 1)[0]: parse(row.split("|", 1)[1]) for row in data.splitlines()}
    finally:
        app.HSOSynchronized = sync


def capture(app, path):
    v = app.ActiveWindow.ActiveViewer
    app.RefreshDisplay = True
    v.Update()
    time.sleep(0.28)
    v.CaptureToFile(5, str(path))
    app.RefreshDisplay = False
    with Image.open(path) as img:
        require(img.format == "JPEG" and img.width > 500 and max(ImageStat.Stat(img).stddev) > 1, path)
        origin = evaluate(app, 'Dim pt(1)\na0.GetOrigin pt\nReadBack=Join(pt,",")', v.Viewpoint2D)
        return dict(
            size=list(img.size),
            sha256=sha(path),
            origin=origin,
            zoom=v.Viewpoint2D.Zoom,
            viewer=v._oleobj_.GetTypeInfo().GetDocumentation(-1)[0],
        )


def make(app, folder):
    part = make_part(app, folder)
    doc = make_drawing(app, folder, part)
    print("links", links(doc, folder), flush=True)
    print(capture(app, SHOTS / "M0_sheet1.jpg"))
    a = read(app, objects(doc)["Angle45"])
    print(a)
    require(abs(a["mm"] - math.pi / 4) < 1e-6, a)
    doc.Close()
    part.Close()
    require(call(app, "ExportStandardTemplateSilent", str(folder / INI)).startswith("OK"), "INI")


DEFAULT = dict(
    std="ISO20457",
    grade="TG6",
    scope="ALL_SHEETS",
    radius=False,
    overwrite=False,
    style="TOL_NUM2",
    rounding="NONE",
    reset=False,
    note=False,
    path="",
    config="",
)
ISO = {
    "W0_8": 0.05,
    "W2_5": 0.07,
    "W15": 0.22,
    "W45": 0.31,
    "W120": 0.57,
    "D12": 0.22,
    "NW25": 0.31,
    "NW60": 0.57,
    "Range200": 0.93,
    "Range300": 1.15,
}
GB = {
    "W0_8": 0.1,
    "W2_5": 0.1,
    "W15": 0.2,
    "W45": 0.3,
    "W120": 0.3,
    "D12": 0.2,
    "NW25": 0.2,
    "NW60": 0.3,
    "Range200": 0.5,
    "Range300": 0.5,
    "Range450": 0.8,
}
BLUE = {"NW25", "NW60", "Range300"}
BLACK = [0, 0, 0]
GREEN = [0, 255, 0]
RGB_BLUE = [0, 0, 255]


def execute(app, preview=False, error=None, lib=TARGET, **options):
    opts = dict(DEFAULT, **options)
    if preview:
        del opts["path"]
    result = call(app, ("Preview" if preview else "Apply") + "TolerancesSilent", *opts.values(), lib=lib)
    require(result.startswith("ERR|code=" + error + "|" if error else "OK|"), result)
    return result


def selection(doc, *names):
    objs = objects(doc)
    sel = doc.Selection
    sel.Clear()
    for name in names:
        sel.Add(objs[name])


@contextmanager
def fixture(app, root, case):
    folder = root / case
    folder.mkdir()
    for n in FILES:
        shutil.copyfile(BASE / n, folder / n)
        (folder / n).chmod(stat.S_IWRITE | stat.S_IREAD)
        require(sha(BASE / n) == sha(folder / n), n)
    part = app.Documents.Open(str(folder / PART))
    try:
        doc = app.Documents.Open(str(folder / DRAW))
        try:
            sources = links(doc, folder)
            require(doc.Saved and doc.Standard == 1 and doc.Sheets.Count == 2, "baseline")
            yield folder, doc, sources
        finally:
            doc.Close()
    finally:
        part.Close()
    require(not app.Documents.Count, case)


def verify(before, after, expected, style="TOL_NUM2", reset=False):
    require(before.keys() == after.keys() and set(expected) <= before.keys(), list(before))
    for name, row in after.items():
        if name not in expected:
            require(row == before[name], (name, "changed", before[name], row))
            continue
        hi = expected[name]
        tol = row["tol"]
        require(
            tol[0] == 1 and tol[1] == style and abs(tol[4] - hi) < 1e-6 and abs(tol[5] + hi) < 1e-6,
            (name, tol, hi),
        )
        require(row["rgb"] == (BLACK if reset else before[name]["rgb"]), row)
        for k in ("kind", "mm", "frame", "bault"):
            require(row[k] == before[name][k], (name, k, row))
    return len(expected)


def notes(doc):
    return [t.Text for t in items(doc.Sheets.ActiveSheet.Views.Item(1).Texts) if t.Name == NOTE]


def dimensions_enum(app):
    lib = pythoncom.LoadTypeLib(str(Path(app.FullName).parent / "DraftingTypeLib.tlb"))
    for i in range(lib.GetTypeInfoCount()):
        t = lib.GetTypeInfo(i)
        if t.GetDocumentation(-1)[0] == "CatDimType":
            vals = [t.GetVarDesc(j) for j in range(t.GetTypeAttr().cVars)]
            return {t.GetDocumentation(v.memid)[0]: v.value for v in vals}
    raise RuntimeError("CatDimType")


def probe_kinds(doc):
    # Probe otherwise absent enum values with real 2D entities after the M0 capture.
    v = working(doc.Sheets.Item(1), "COM API probes", 50, 50)
    f = v.Factory2D
    arc = f.CreateCircle(15, 15, 8, 0.0, math.pi / 2)
    first = f.CreateLine(10, 10, 40, 10)
    second = f.CreateLine(10, 20, 40, 20)
    results = {}
    for kind in [1, 3, 6, 7, 8, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20]:
        try:
            if kind in (1, 15, 20):
                dim = v.Dimensions.Add(kind, (first, second), (15.0, 10.0, 15.0, 20.0), 3)
            else:
                dim = v.Dimensions.Add(kind, (arc,), (23.0, 15.0), 3)
            if dim is None:
                results[kind] = dict(error="DrawingDimensions.Add returned Nothing for this 2D geometry")
            else:
                results[kind] = dict(actual=dim.DimType, value=dim.GetValue().Value)
        except pythoncom.com_error as exc:
            results[kind] = dict(error=str(exc))
    print("DimType Add", results)
    return results


def m0(app, root):
    with fixture(app, root, "probe") as (folder, doc, sources):
        require("|targets=10|" in execute(app, preview=True, note=True), "preview")
        enum = dimensions_enum(app)
        require(list(enum.values()) == list(range(21)), enum)
        views = [[(v.Name, v.ViewType) for v in items(s.Views)] for s in items(doc.Sheets)]
        start = snapshot(app, doc)
        print(views, flush=True)
        require(all(row[:2] == [("Main View", 13), ("Background View", 0)] for row in views), views)
        require(abs(start["Angle45"]["mm"] - math.pi / 4) < 1e-6, "angle")
        require(all(v["status"][0] == "0" for v in start.values()), "real colors")
        require(len(start) == 19 and start["BG_Control"]["kind"] == 2, len(start))
        require(start["Basic50"]["frame"] == 5 and start["Ref18"]["bault"][:2] == ["(", ")"], "guards")
        for name, kind, mm in [
            ("D12", 9, 12),
            ("R3", 5, 3),
            ("C2", 14, 2),
            ("W120", 0, 120),
            ("Angle45", 4, None),
        ]:
            require(
                start[name]["kind"] == kind and (mm is None or abs(start[name]["mm"] - mm) < 1e-6),
                (name, start[name]),
            )
        d = objects(doc)["W120"]
        probes = {}
        for style in ["TOL_NUM2", "ANS_NUM2", "DIN_NUM2", "TOL_1.0", ""]:
            d.SetTolerances(
                int(bool(style)), style, "", "", 0.123 if style else 0.0, -0.123 if style else 0.0, 0
            )
            probes[style or "clear"] = read(app, d)
            print(style, probes[style or "clear"])
        for name, row in probes.items():
            if name != "clear":
                require(row["tol"] == [1, name, "", "", 0.123, -0.123, 0], row)
        require(probes["clear"]["tol"] == [0, "", "", "", 0.0, 0.0, 0], probes)
        app.ActiveWindow.ActiveViewer.Reframe()
        shot = capture(app, SHOTS / "M0_sheet1.jpg")
        extra = probe_kinds(doc)
        record(
            "M0",
            extra=extra,
            release=app.SystemConfiguration.Release,
            sp=app.SystemConfiguration.ServicePack,
            exe=app.FullName,
            links=sources,
            views=views,
            enum=enum,
            original=start,
            probes=probes,
            capture=shot,
        )


def m1(app, root):
    _, check = build.build(app, root / "rebuild")
    final = build.inspect(app, TARGET)
    require(final == check, final)
    version = call(app, "ProbeVersion")
    require(version == "v0.1", version)
    record(
        "M1",
        build=check,
        final=final,
        version=version,
        vba=host(app).VBAVersion,
        python=sys.version,
        ascii=True,
        bom=False,
        crlf=True,
        frx=False,
    )


def shots(app, stage):
    viewer = app.ActiveWindow.ActiveViewer
    viewer.Reframe()
    vp = viewer.Viewpoint2D
    vp.PutOrigin((212.0, 146.0))
    vp.Zoom = round(vp.Zoom, 6)
    viewer.Viewpoint2D = vp
    result = {"full": capture(app, SHOTS / ("M2_sheet1_" + stage + ".jpg"))}
    vp = viewer.Viewpoint2D
    vp.PutOrigin((158.0, 204.0))
    vp.Zoom *= 2.05
    viewer.Viewpoint2D = vp
    result["detail"] = capture(app, SHOTS / ("M2_detail_" + stage + ".jpg"))
    viewer.Reframe()
    return result


def m2(app, root):
    with fixture(app, root, "ISO") as (folder, doc, sources):
        before = snapshot(app, doc)
        require(doc.Saved, "before")
        preview = execute(app, preview=True, note=True)
        saved = doc.Saved
        check = snapshot(app, doc)
        require(
            saved and before == check and notes(doc) == [],
            (
                "preview",
                saved,
                notes(doc),
                [(k, v, check[k]) for k, v in before.items() if v != check[k]][:3],
            ),
        )
        require("|targets=10|W=7|NW=3|skipped=8|" in preview, preview)
        images = {"before": shots(app, "before")}
        path = folder / AUDIT
        result = execute(app, note=True, path=str(path))
        after = snapshot(app, doc)
        verify(before, after, ISO)
        text = notes(doc)
        require(len(text) == 1 and "TG6" in text[0] and "NW" in text[0], text)
        images["after"] = shots(app, "after")
        require(path.read_bytes().startswith(b"\xef\xbb\xbf"), "CSV BOM")
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        require(len(rows) == 18 and len(rows[0]) == 17, len(rows))
        skip = {
            "Green35": "PRESERVED_GREEN",
            "Basic50": "BASIC_FRAME",
            "Ref18": "REFERENCE",
            "Existing40": "EXISTING_TOL",
            "C2": "NON_LINEAR",
            "Angle45": "NON_LINEAR",
            "R3": "RADIUS_EXCLUDED",
            "Range450": "OUT_OF_RANGE",
        }
        for row in rows:
            name = row["DimName"]
            if name in ISO:
                require(
                    row["Action"] == "APPLY"
                    and abs(float(row["NewUp"]) - ISO[name]) < 1e-6
                    and row["MoldClass"] == ("NW" if name in BLUE else "W"),
                    row,
                )
            else:
                require(row["Reason"] == "SKIP_" + skip[name], row)
        doc.Save()
        require(doc.Saved, "Save")
    part = app.Documents.Open(str(folder / PART))
    reopened = app.Documents.Open(str(folder / DRAW))
    try:
        relink = links(reopened, folder)
        final = snapshot(app, reopened)
        require(
            after == final and notes(reopened) == text,
            [(k, v, final[k]) for k, v in after.items() if v != final[k]],
        )
    finally:
        reopened.Close()
        part.Close()
    for n in (DRAW, PART, AUDIT):
        shutil.copyfile(folder / n, OUT / n)
    record(
        "M2",
        preview=preview,
        previewSaved=True,
        previewUnchanged=True,
        result=result,
        links=sources,
        reopenedLinks=relink,
        before=before,
        after=after,
        reopened=final,
        note=text,
        csv=rows,
        shots=images,
        hashes={n: sha(OUT / n) for n in [DRAW, PART, AUDIT]},
    )


def m3(app, root):
    cases = {}
    with fixture(app, root, "options") as (_, doc, _):
        before = snapshot(app, doc)
        selection(doc, "W2_5", "W15", "NW60")
        msg = execute(app, scope="SELECTION", rounding="0.05")
        after = snapshot(app, doc)
        verify(before, after, {"W2_5": 0.05, "W15": 0.20, "NW60": 0.55})
        cases["selection"] = dict(result=msg, after=after)
        doc.Sheets.Item(1).Views.Item(3).Activate()
        msg = execute(
            app,
            scope="ACTIVE_VIEW",
            radius=True,
            overwrite=True,
            reset=True,
            style="ANS_NUM2",
            rounding="0.05",
            note=True,
        )
        view = snapshot(app, doc)
        verify(
            after,
            view,
            {
                "W2_5": 0.05,
                "W0_8": 0.05,
                "W15": 0.2,
                "D12": 0.2,
                "W120": 0.55,
                "W45": 0.30,
                "NW60": 0.55,
                "Existing40": 0.3,
                "R3": 0.05,
            },
            "ANS_NUM2",
            True,
        )
        cases["view"] = dict(result=msg, after=view)
        msg = execute(app, scope="ACTIVE_SHEET", grade="TG4", overwrite=True, rounding="0.01", note=True)
        sheet = snapshot(app, doc)
        verify(
            view,
            sheet,
            {
                "W2_5": 0.03,
                "W0_8": 0.02,
                "W15": 0.09,
                "D12": 0.09,
                "W120": 0.23,
                "W45": 0.13,
                "NW60": 0.15,
                "Existing40": 0.13,
                "NW25": 0.13,
            },
        )
        require(len(notes(doc)) == 1 and "TG4" in notes(doc)[0], notes(doc))
        cases["sheet"] = dict(result=msg, after=sheet, note=notes(doc))
        selection(doc, "W0_8")
        msg = execute(app, scope="SELECTION", grade="TG4", overwrite=True, rounding="0.05")
        floor = snapshot(app, doc)
        verify(sheet, floor, {"W0_8": 0.022})
        cases["floor"] = dict(result=msg, after=floor["W0_8"])
    record("M3", cases=cases)


def m4(app, root):
    result = {}
    with fixture(app, root, "GB") as (folder, doc, _):
        before = snapshot(app, doc)
        msg = execute(app, std="GBT1804", grade="m")
        require("不区分 W/NW" in msg and "|NW=0|" in msg, msg)
        after = snapshot(app, doc)
        verify(before, after, GB)
        result["GB"] = dict(result=msg, after=after)
        path = folder / "export.ini"
        require(call(app, "ExportStandardTemplateSilent", str(path)).startswith("OK|"), "template")
        template = path.read_text(encoding="utf8")
        require(
            not template.startswith("\ufeff")
            and "企业塑料件示例" in template
            and sha(path) == sha(BASE / INI),
            template,
        )
        result["template"] = sha(path)
        for idx, codec in enumerate(["utf-8", "utf-8-sig", "gbk"]):
            custom = folder / (codec + ".ini")
            value = 0.171 + 0.01 * idx
            data = template.replace("50=0.16", "bad line\n50=" + str(value) + "\n50.0=11\n99=-2\n7=oops")
            data += "\n[Standard.ISO20457]\nName=冲突\n"
            custom.write_bytes(data.encode(codec))
            loaded = call(app, "LoadStandardsSilent", str(custom))
            require(
                "count=3" in loaded
                and "Q_ENT_PLASTIC=企业塑料件示例" in loaded
                and "警告" in loaded
                and "冲突" in loaded
                and "bad line" in loaded
                and "99=-2" in loaded,
                loaded,
            )
            selection(doc, "W15", "NW25", "Range450")
            msg = execute(
                app, std="Q_ENT_PLASTIC", grade="G1", scope="SELECTION", overwrite=True, config=str(custom)
            )
            custom_after = snapshot(app, doc)
            verify(after, custom_after, {"W15": value, "NW25": 0.24})
            require("SKIP_OUT_OF_RANGE=1" in msg, msg)
            result[codec] = dict(load=loaded, apply=msg, after=custom_after)
            after = custom_after
        for grade, key in [("v", "W0_8"), ("f", "Range450")]:
            selection(doc, key)
            msg = execute(app, preview=True, std="GBT1804", grade=grade, scope="SELECTION", overwrite=True)
            require(("SKIP_OUT_OF_RANGE=1" if grade == "v" else "±0.3") in msg, msg)
            result["GB_" + grade] = msg
    record("M4", cases=result)


def m5(app, root):
    with fixture(app, root, "mark") as (_, doc, _):
        original = snapshot(app, doc)
        results = {}
        for mode, color in [("NW", RGB_BLUE), ("PRESERVE", GREEN), ("DEFAULT", BLACK)]:
            selection(doc, "W15", "W45")
            msg = call(app, "MarkDimensionsSilent", mode)
            state = snapshot(app, doc)
            require(msg.startswith("OK|modified=2|"), msg)
            for name in state:
                expected = dict(original[name], rgb=color) if name in ("W15", "W45") else original[name]
                require(state[name] == expected, (name, state[name], expected))
            results[mode] = dict(result=msg, readback=state["W15"])
        require(state == original, "DEFAULT")
        execute(app)
        dims = objects(doc)
        protected = ["Green35", "Basic50", "Ref18", "Angle45", "BG_Control", "R3"]
        for name in protected:
            dims[name].SetTolerances(1, "TOL_NUM2", "", "", 0.07, -0.07, 0)
        before = snapshot(app, doc)
        msg = call(app, "ClearTolerancesSilent", "ALL_SHEETS", False, True)
        require(msg.startswith("OK|modified=11|"), msg)
        after = snapshot(app, doc)
        for name, row in after.items():
            if name in ISO or name == "Existing40":
                require(row["tol"][0] == 0 and row["rgb"] == BLACK, row)
            else:
                require(row == before[name], (name, row, before[name]))
        record("M5", mark=results, clear=msg, before=before, after=after)


def m6(app, root):
    errors = {}
    errors["empty"] = execute(app, error="INVALID_DOC")
    shutil.copyfile(BASE / PART, root / PART)
    part = app.Documents.Open(str(root / PART))
    errors["part"] = execute(app, error="INVALID_DOC")
    part.Close()
    with fixture(app, root, "fault") as (folder, doc, _):
        start = snapshot(app, doc)
        for code, kw in [
            ("EMPTY_SELECTION", dict(scope="SELECTION")),
            ("INVALID_STANDARD", dict(std="bad")),
            ("INVALID_GRADE", dict(grade="TG1")),
            ("INVALID_STYLE", dict(style="bad")),
            ("INVALID_ROUND", dict(rounding="0.1")),
            ("INVALID_SCOPE", dict(scope="PAGE")),
            ("INVALID_CSV_PATH", dict(path=str(folder / "absent" / "bad.csv"))),
            ("INVALID_CSV_PATH", dict(path=str(folder / "bad.txt"))),
        ]:
            errors[str(kw)] = execute(app, error=code, **kw)
        views = doc.Sheets.Item(1).Views
        views.Item(2).Activate()
        errors["background"] = execute(app, error="BACKGROUND_VIEW_FORBIDDEN", scope="ACTIVE_VIEW")
        selection(doc, "BG_Control")
        errors["backgroundPick"] = execute(app, error="EMPTY_SELECTION", scope="SELECTION")
        views.Item(3).Activate()
        require(snapshot(app, doc) == start and not notes(doc), "negative gate changed drawing")
        # A sharing violation occurs only at CSV output, after the note and all dimension writes.
        import win32file

        locked = folder / "lock.csv"
        locked.write_bytes(b"original")
        recovery = {}
        for existing in (False, True):
            if existing:
                initial = doc.Sheets.Item(1).Views.Item(1).Texts.Add("KEEP", 20.0, 20.0)
                initial.Name = NOTE
            handle = win32file.CreateFile(
                str(locked),
                win32file.GENERIC_READ,
                win32file.FILE_SHARE_READ,
                None,
                win32file.OPEN_EXISTING,
                0,
                None,
            )
            try:
                failure = execute(app, error="WRITE_FAILED", note=True, path=str(locked), reset=True)
            finally:
                handle.Close()
            require(
                "restored=10/10" in failure
                and snapshot(app, doc) == start
                and notes(doc) == (["KEEP"] if existing else [])
                and locked.read_bytes() == b"original",
                (failure, notes(doc)),
            )
            recovery["update" if existing else "create"] = failure
        doc.Selection.Clear()
        doc.Selection.Add(initial)
        doc.Selection.Delete()
        require(not notes(doc), "test note cleanup")
        for p in list(host(app).Projects):
            p.Close(False)
        fault, _ = build.build(app, root / "injected", True)
        # Overwrite a real, nonzero tolerance before raising the third-write error.
        objects(doc)["W120"].SetTolerances(1, "ANS_NUM2", "", "", 0.088, -0.088, 0)
        before = snapshot(app, doc)
        msg = execute(app, lib=fault, error="WRITE_FAILED", overwrite=True, reset=True, note=True)
        after = snapshot(app, doc)
        require(
            "modified=3|restored=3/3|" in msg
            and "unprocessed=8|" in msg
            and "Injected after third write" in msg
            and before == after
            and not notes(doc),
            msg,
        )
        record(
            "M6",
            lateFailures=recovery,
            errors=errors,
            injectSha=sha(fault),
            result=msg,
            before=before,
            after=after,
            recovered=before == after,
            notes=notes(doc),
        )


def m7(app, root):
    with fixture(app, root, "form") as (folder, doc, _):
        before = snapshot(app, doc)
        result = call(app, "VerifyFormBuildSilent", str(folder / INI))
        require(
            result.startswith("OK|")
            and all(
                s in result
                for s in ["overlap=0|bounds=0|pairs=11|busy=blocked", "|W=7|NW=3|", "FormsDelta=0"]
            ),
            result,
        )
        require(doc.Saved and before == snapshot(app, doc), "form changed drawing")
        record("M7", result=result, saved=doc.Saved)


def m8(app, root):
    evidence = json.loads((DATA / "M2.json").read_text(encoding="utf8"))
    require(evidence["macro"] == sha(TARGET), "stale M2")
    require(all(sha(OUT / n) == h for n, h in evidence["hashes"].items()), "retained hashes")
    part = app.Documents.Open(str(OUT / PART))
    doc = app.Documents.Open(str(OUT / DRAW))
    try:
        retained = links(doc, OUT)
        require(
            snapshot(app, doc) == evidence["reopened"] and notes(doc) == evidence["note"], "retained data"
        )
    finally:
        doc.Close()
        part.Close()
    pairs = {}
    for k, base in [("full", "M2_sheet1_"), ("detail", "M2_detail_")]:
        x, y = [evidence["shots"][stage][k] for stage in ("before", "after")]
        require(all(x[i] == y[i] for i in ("size", "origin", "zoom")), (x, y))
        a, b = [SHOTS / (base + stage + ".jpg") for stage in ("before", "after")]
        require(sha(a) == x["sha256"] and sha(b) == y["sha256"], "shots")
        with Image.open(a) as left, Image.open(b) as right:
            box = ImageChops.difference(left, right).getbbox()
            require(box, "unchanged pixels")
        pairs[k] = dict(before=x, after=y, changedBounds=box)
    (root / "views.json").write_text(json.dumps(dict(retained=retained, pairs=pairs)), encoding="utf8")


def baseline():
    result = {}
    for n in FILES:
        path = BASE / n
        ro = bool(path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
        require(ro, path)
        result[n] = dict(sha256=sha(path), readOnly=ro)
    return result


def main():
    start = baseline()
    fingerprint = sha(TARGET)
    sessions = {}
    for number in range(9):
        tag = "M" + str(number)
        sessions[tag] = launch(tag)
        if number < 8:
            path = DATA / (tag + ".json")
            data = json.loads(path.read_text(encoding="utf8"))
            data["session"] = sessions[tag]
            data["baselines"] = start
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
        require(sha(TARGET) == fingerprint and baseline() == start, tag)
        if number < 8:
            evidence = json.loads((DATA / (tag + ".json")).read_text(encoding="utf8"))
            require(evidence["macro"] == fingerprint and evidence["group"] == tag, "group provenance")
    views = sessions["M8"].pop("views")
    record("M8", before=start, after=baseline(), sessions=sessions, **views)


def run(app, root, tag):
    globals()[tag.lower()](app, root)


def worker(folder, tag):
    app = build.isolated(None, folder)
    try:
        ap = host(app)
        require(app.Visible and not app.Documents.Count and not ap.Projects.Count, "session not empty")
        require(
            (app.SystemConfiguration.Release, app.SystemConfiguration.ServicePack) == (33, 4), "release"
        )
        app.DisplayFileAlerts = False
        app.RefreshDisplay = False
        try:
            if tag == "--fixtures":
                require(not any((BASE / n).exists() for n in FILES), "Existing baselines")
                make(app, folder)
                for n in FILES:
                    shutil.copyfile(folder / n, BASE / n)
                    (BASE / n).chmod(stat.S_IREAD)
            else:
                run(app, folder, tag)
        finally:
            for doc in list(app.Documents)[::-1]:
                doc.Close()
            for project in list(ap.Projects):
                project.Close(False)
            counts = [app.Documents.Count, ap.Projects.Count]
            print("Cleanup", counts, flush=True)
            require(counts == [0, 0], counts)
    finally:
        pid = build.quit_session(app, folder)
    (folder / "session.json").write_text(json.dumps(dict(pid=pid, counts=counts, exited=True)))


def launch(tag):
    folder = Path(tempfile.mkdtemp(prefix="F33_" + tag + "_"))
    try:
        subprocess.run(
            [sys.executable, "-B", "-u", __file__, "--worker", str(folder), tag], timeout=150, check=True
        )
        session = json.loads((folder / "session.json").read_text())
        if tag == "M8":
            session["views"] = json.loads((folder / "views.json").read_text(encoding="utf8"))
    finally:
        shutil.rmtree(folder)
    require(not folder.exists(), folder)
    return dict(**session, folder=str(folder), deleted=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(Path(sys.argv[2]), sys.argv[3])
    elif len(sys.argv) == 2:
        launch(sys.argv[1])
    else:
        main()
