"""F55 v0.1. python -B f55_machine.py [probe|make|verify]. Never invokes CATMain."""

from pathlib import Path
import csv, hashlib, math, os, re, shutil, stat, subprocess, sys, tempfile, time, zipfile
import win32com.client as win32
import psutil
from PIL import Image
from openpyxl import load_workbook

REC = Path(__file__).resolve().parent
BASE = REC.parent / "测试样件"
MACRO = REC.parent / "源码" / "F55_AssemblyDiffColor.CATScript"
ART = REC / "机验产物"
SHOTS = REC / "机验截图"
I = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
Z = (0.0, 1.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
GRAY, GREEN, RED, YELLOW, BLUE = (
    (190, 195, 200),
    (46, 204, 113),
    (231, 76, 60),
    (241, 196, 15),
    (100, 149, 237),
)
GROUPS = [
    "01_Added_Green",
    "02_Deleted_Red",
    "03_Changed_Yellow",
    "04_Unchanged_Gray",
    "05_Changed_OldGhost",
]


def log(*a):
    print(*a, flush=True)


def native(macro, entry, *args):
    return app.SystemService.ExecuteScript(str(macro.parent), 1, macro.name, entry, args)


def block(path, pn, dims, rgb, rev="A"):
    d = docs.Add("Part")
    d.Product.PartNumber = pn
    d.Product.Revision = rev
    d.Product.Nomenclature = pn[4:]
    d.Product.Definition = "F55 / " + pn[4:]
    if dims:
        x, y, z = dims
        p = d.Part
        sk = p.MainBody.Sketches.Add(p.OriginElements.PlaneXY)
        f = sk.OpenEdition()
        pts = [(0, 0), (x, 0), (x, y), (0, y)]
        for u, v in zip(pts, pts[1:] + pts[:1]):
            f.CreateLine(*u, *v)
        sk.CloseEdition()
        p.InWorkObject = sk
        p.ShapeFactory.AddNewPad(sk, z)
        p.Update()
        paint(d, p.MainBody, rgb)
        sel = d.Selection
        for plane in (p.OriginElements.PlaneXY, p.OriginElements.PlaneYZ, p.OriginElements.PlaneZX):
            sel.Add(plane)
        sel.VisProperties.SetShow(1)
        sel.Clear()
    d.SaveAs(str(path))
    return d


def paint(doc, obj, rgb, opacity=255, show=0):
    sel = doc.Selection
    sel.Clear()
    sel.Add(obj)
    vis = sel.VisProperties
    vis.SetRealColor(*rgb, 1)
    vis.SetRealOpacity(opacity, 1)
    vis.SetShow(show)
    sel.Clear()


def assembly(pn, rev="A"):
    d = docs.Add("Product")
    d.Product.PartNumber = pn
    d.Product.Revision = rev
    return d


def attach(parent, doc, xyz, name=None, rot=I):
    c = parent.Products.AddExternalComponent(doc)
    c.Position.SetComponents((*rot, *map(float, xyz)))
    if name and c.Name != name:
        c.Name = name
    return c


def save(d, path):
    d.Product.Update()
    app.ActiveWindow.ActiveViewer.Reframe()
    d.SaveAs(str(path))
    log("save", path.name)
    return d


HELPER = r"""Language="VBSCRIPT"
Function Facts(p)
    On Error Resume Next
    Dim c(2), t(11), a
    Set a=p.Analyze
    a.GetGravityCenter c
    p.Position.GetComponents t
    Facts=a.Mass & "|" & a.Volume & "|" & a.WetArea & "|" & Join(c,",") & "|" & Join(t,",") & "|" & Err.Number
End Function
Function Props(d,p)
    On Error Resume Next
    Dim sel,r,g,b,op,sh,s,cr,cg,cb
    Set sel=d.Selection
    sel.Clear
    sel.Add p
    Set s=sel.VisProperties
    s.GetRealColor r,g,b
    s.GetRealOpacity op
    s.GetShow sh
    s.GetVisibleColor cr,cg,cb
    Props=Join(Array(r,g,b,op,sh,cr,cg,cb,Err.Number),",")
    sel.Clear
End Function
Function Camera(d)
    Dim a(2),b(2),c(2),v
    d.Activate
    Set v=CATIA.ActiveWindow.ActiveViewer.Viewpoint3D
    v.GetSightDirection a
    v.GetUpDirection b
    v.GetOrigin c
    Camera=Join(a,",") & "|" & Join(b,",") & "|" & Join(c,",") & "|" & v.Zoom & "|" & CATIA.ActiveWindow.Layout
End Function
"""


def facts(p):
    return native(helper, "Facts", p)


def props(d, p):
    return tuple(int(v or -1) for v in native(helper, "Props", d, p).split(","))


def probe(folder):
    box = block(folder / "F55_Cube.CATPart", "F55_Cube", (100, 100, 100), (80, 115, 148))
    sub = assembly("F55_Sub")
    attach(sub.Product, box, (0, 0, 0))
    save(sub, folder / "F55_Sub.CATProduct")
    main = assembly("F55_Probe")
    s = attach(main.Product, sub, (200, 100, 50), rot=Z)
    save(main, folder / "F55_Probe.CATProduct")
    t = main.Product._oleobj_.GetTypeInfo().GetContainingTypeLib()[0]
    k = next(
        t.GetTypeInfo(i)
        for i in range(t.GetTypeInfoCount())
        if t.GetDocumentation(i)[0] == "CatWorkModeType"
    )
    modes = {
        k.GetNames(k.GetVarDesc(i).memid)[0]: k.GetVarDesc(i).value for i in range(k.GetTypeAttr().cVars)
    }
    log("M0", modes)
    main.Product.ApplyWorkMode(modes["DESIGN_MODE"])
    leaf = s.Products.Item(1)
    for tag, p in [
        ("part", box.Product),
        ("ref", leaf.ReferenceProduct),
        ("leaf", leaf),
        ("sub", s),
        ("root", main.Product),
    ]:
        log(tag, facts(p))
    assert modes["DESIGN_MODE"] == 2
    raw = facts(leaf).split("|")
    vector(raw[:3], (1, 1000000, 60000))
    vector(raw[3].split(","), (150, 150, 100))
    sub.Product.Products.Item(1).Position.SetComponents((*I, 10.0, 20.0, 30.0))
    main.Product.Update()
    log("offset leaf", facts(leaf))
    vector(facts(leaf).split("|")[3].split(","), (130, 160, 130))
    log("visual", props(main, leaf), props(box, box.Part.MainBody))
    tmp = assembly("F55_Outside")
    before = docs.Count
    g = tmp.Product.Products.AddNewComponent("Product", "F55_Out")
    log("newComponent", docs.Count - before, g.ReferenceProduct.Parent.Name)
    assert docs.Count == before + 1
    tmp.Close()
    scene = assembly("F55_Compare_M0")
    before = docs.Count
    gs = [scene.Product.Products.AddNewProduct(n) for n in GROUPS]
    log("newProduct", docs.Count - before, gs[0].ReferenceProduct.Parent.Name)
    assert docs.Count == before
    a = attach(gs[0].ReferenceProduct, box, (10, 0, 0), "F55_Cube.1")
    b = attach(gs[3].ReferenceProduct, box, (140, 0, 0), "F55_Cube.2")
    a, b = gs[0].Products.Item(1), gs[3].Products.Item(1)
    paint(scene, a, GREEN)
    paint(scene, b, GRAY, 90, 1)
    log("hidden", props(scene, b))
    assert props(scene, b)[:5] == (*GRAY, 90, 1)
    paint(scene, b, GRAY, 90)
    log("paint", props(scene, a), props(scene, b), props(main, leaf), props(box, box.Part.MainBody))
    for tag, xyz in [("iso", (-1, 1, -1)), ("alt", (1, -1, -1))]:
        w = app.ActiveWindow
        layout = w.Layout
        try:
            w.Layout = 1
            view = w.ActiveViewer
            vp = view.Viewpoint3D
            vp.PutSightDirection(tuple(map(float, xyz)))
            vp.PutUpDirection((0.0, 0.0, 1.0))
            view.Viewpoint3D = vp
            view.Reframe()
            view.Update()
            shot = folder / (tag + ".jpg")
            view.CaptureToFile(5, str(shot))
            with Image.open(shot) as im:
                log(tag, im.format, im.size, im.getextrema())
        finally:
            w.Layout = layout
            log("layout", layout, w.Layout)
    path = folder / "F55_Compare_M0.CATProduct"
    save(scene, path)
    scene.Close()
    scene = docs.Open(str(path))
    for idx in [1, 4]:
        child = scene.Product.Products.Item(idx).Products.Item(1)
        log("reopen", child.Name, props(scene, child), facts(child))
        assert props(scene, child)[:5] == ((*GREEN, 255, 0) if idx == 1 else (*GRAY, 90, 0))
        vector(facts(child).split("|")[4].split(","), (*I, 10 if idx == 1 else 140, 0, 0))
    cp = docs.NewFrom(box.FullName)
    cp.SaveAs(str(folder / "OLD_1_F55_Cube.CATPart"))
    log("newFrom", box.FullName, cp.FullName, cp.Product.PartNumber, cp.Product.Revision)
    log("cp", cp.ReadOnly, cp.Saved, app.ActiveDocument.Name, cp.Name, docs.Count)
    cp.Close()
    cp = docs.Open(str(folder / "OLD_1_F55_Cube.CATPart"))
    log("cp reopen", cp.ReadOnly, cp.Saved, app.ActiveDocument.Name, cp.Name, docs.Count)
    scene.Activate()
    try:
        clone = attach(scene.Product.Products.Item(5).ReferenceProduct, cp, (320, 0, 0))
        log("same PN allowed")
    except Exception:
        log("same PN forbidden")
        cp.Activate()
        cp.Product.PartNumber = "OLD_F55_Cube"
        cp.Save()
        clone = attach(scene.Product.Products.Item(5).ReferenceProduct, cp, (320, 0, 0))
    assert Path(clone.ReferenceProduct.Parent.FullName) == folder / "OLD_1_F55_Cube.CATPart"
    assert Path(child.ReferenceProduct.Parent.FullName) == folder / "F55_Cube.CATPart"
    assert props(scene, child)[:5] == (*GRAY, 90, 0)
    log("independent references", clone.ReferenceProduct.Parent.Name, child.ReferenceProduct.Parent.Name)
    cp.Close()


def excel_pids():
    return {
        p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "excel.exe"
    }


def wait_excel(before):
    # Office may keep its background process alive briefly after the last window closes.
    # Never kill or quit any process from this harness.
    start = time.monotonic()
    while excel_pids() - before:
        if time.monotonic() - start > 75:
            raise RuntimeError(f"Excel did not exit: {excel_pids()-before}")
        time.sleep(0.5)
    log("Excel check", before, excel_pids(), round(time.monotonic() - start, 1), "s")


def windows():
    return [app.Windows.Item(i) for i in range(1, app.Windows.Count + 1)]


def worker(mode, folder):
    global app, docs, helper
    app = win32.GetActiveObject("CATIA.Application")
    docs = app.Documents
    start = docs.Count
    initial = app.ActiveDocument if start else None
    alerts = app.DisplayFileAlerts
    saved_windows = [w._oleobj_ for w in windows()]
    log(
        "CATIA",
        app.SystemConfiguration.Release,
        app.SystemConfiguration.ServicePack,
        "docs",
        start,
        "alerts",
        alerts,
    )
    helper = folder / "read.CATScript"
    helper.write_bytes(HELPER.replace("\n", "\r\n").encode("ascii"))
    try:
        app.DisplayFileAlerts = False
        if mode == "probe":
            probe(folder)
        elif mode == "make":
            assert not any(BASE.iterdir()), "Refuse to overwrite baseline"
            source = folder / "model"
            source.mkdir()
            make(source)
            assert len(list(source.iterdir())) == 13
            for f in source.iterdir():
                dest = BASE / f.name
                shutil.copyfile(f, dest)
                dest.chmod(stat.S_IREAD)
        else:
            verify(mode, folder)
    finally:
        app.DisplayFileAlerts = False
        try:
            for w in reversed(windows()):
                if w._oleobj_ not in saved_windows:
                    w.Activate()
                    current = app.ActiveDocument
                    if Path(current.FullName).is_relative_to(folder) or current.Name.startswith("F55_"):
                        w.Close()
            if initial is not None:
                initial.Activate()
        finally:
            app.DisplayFileAlerts = alerts
            log("restored", start, docs.Count, app.DisplayFileAlerts)
            assert docs.Count == start


def launch(mode):
    pids = excel_pids()
    with tempfile.TemporaryDirectory(prefix="F55_") as tmp:
        log("temp", tmp)
        subprocess.run(
            [sys.executable, "-B", "-u", __file__, "worker", mode, tmp], timeout=180, check=True
        )
    wait_excel(pids)
    log("Excel", pids, excel_pids(), "temp deleted", not Path(tmp).exists())
    assert not Path(tmp).exists()


# Part number, shape and original body color. The drive has its own origin (20,15,20).
PARTS = {
    "BaseFrame": ((200, 120, 20), (82, 106, 133)),
    "Housing": ((80, 60, 50), (79, 135, 173)),
    "SensorBracket": ((40, 30, 30), (100, 156, 168)),
    "TopCover": ((90, 70, 12), (160, 182, 203)),
    "OldClip": ((30, 30, 40), (87, 96, 115)),
    "NewModule": ((45, 40, 45), (93, 118, 150)),
    "Bolt_M6": ((12, 12, 25), (58, 69, 88)),
}


def placements(rev):
    return [
        ("BaseFrame", 1, (0, 0, 0)),
        ("Housing", 1, (20, 30, 20)),
        ("SensorBracket", 1, (130, 15 if rev == "A" else 60, 20)),
        ("TopCover", 1, (15, 25, 105)),
        ("OldClip", 1, (-45, 45, 20)) if rev == "A" else ("NewModule", 1, (215, 40, 20)),
        ("Bolt_M6", 1, (15, 15, 20)),
        ("Bolt_M6", 2, (185, 15, 20)),
    ] + ([("Bolt_M6", 3, (185, 105, 20))] if rev == "B" else [])


def dimensions(name, rev):
    return (80, 60, 70) if (name, rev) == ("Housing", "B") else PARTS[name][0]


def make(folder, revs="AB", same=False):
    assert not any(folder.iterdir())
    pieces = {}
    for rev in revs:
        suffix = "" if same else "_Rev" + rev
        for name, _, _ in placements(rev):
            pn = "F55_" + name
            diff = name in ("Housing", "TopCover")
            key = pn + (suffix if diff else "")
            if key not in pieces:
                pieces[key] = block(
                    folder / (key + ".CATPart"),
                    pn,
                    dimensions(name, rev),
                    PARTS[name][1],
                    rev if diff else "A",
                )
            pieces[name] = pieces[key]
        sub = assembly("F55_SubAsm_Drive", rev)
        origin = (20, 15, 20)
        for name, i, xyz in placements(rev)[1:3]:
            attach(
                sub.Product,
                pieces[name],
                tuple(x - y for x, y in zip(xyz, origin)),
                "F55_" + name + ".1",
            )
        save(sub, folder / ("F55_SubAsm_Drive" + suffix + ".CATProduct"))
        main = assembly("F55_Asm_Rev" + rev, rev)
        for name, i, xyz in placements(rev):
            if name == "Housing":
                attach(main.Product, sub, origin, "SubAsm_Drive.1")
            elif name != "SensorBracket":
                attach(main.Product, pieces[name], xyz, "F55_" + name + "." + str(i))
        save(main, folder / ("F55_Asm" + suffix + ".CATProduct"))
        check_links(main, folder)


def walk(p):
    for i in range(1, p.Products.Count + 1):
        c = p.Products.Item(i)
        yield c
        yield from walk(c)


def check_links(d, folder):
    links = [Path(c.ReferenceProduct.Parent.FullName) for c in walk(d.Product)]
    assert links and all(f.is_file() and f.parent.resolve() == folder.resolve() for f in links), links
    log("links", d.Name, len(links), "OK", folder)


def samples(folder):
    model = folder / "model"
    model.mkdir()
    files = list(BASE.glob("*.CAT*"))
    assert len(files) == 13
    for f in files:
        assert f.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
        shutil.copyfile(f, model / f.name)
    return model


def opened(folder):
    pair = []
    for rev in "AB":
        d = docs.Open(str(folder / ("F55_Asm_Rev" + rev + ".CATProduct")))
        d.Product.ApplyWorkMode(2)
        check_links(d, folder)
        pair.append(d)
    return pair


def verify(mode, folder):
    data = MACRO.read_bytes()
    assert data.isascii() and not re.search(rb"(?<!\r)\n|\r(?!\n)", data)
    assert data.splitlines()[:2] == [b'Language="VBSCRIPT"', b'Const SCRIPT_VERSION = "v0.1"']
    log("M1", len(data), data.count(b"\r\n"), hashlib.sha256(data).hexdigest().upper())
    assert native(MACRO, "ProbeVersion") == "v0.1"
    log("native v0.1 OK")
    model = samples(folder)
    tests(mode, folder, model)


def near(x, y, eps=1e-6):
    assert math.isclose(float(x), float(y), rel_tol=1e-9, abs_tol=eps), (x, y)


def vector(x, y, eps=1e-6):
    assert len(x) == len(y), (x, y)
    for u, v in zip(x, y):
        near(u, v, eps)


def expected(rev):
    result = {}
    for name, i, xyz in placements(rev):
        dims = dimensions(name, rev)
        l, w, h = dims
        vol = l * w * h / 1000
        cog = tuple(o + t / 2 for o, t in zip(xyz, dims))
        result[f"F55_{name}.{i}"] = (vol / 1000, vol, 2 * (l * w + l * h + w * h) / 100, cog, xyz)
    return result


def overall(e):
    mass = sum(r[0] for r in e.values())
    return mass, tuple(sum(r[0] * r[3][i] for r in e.values()) / mass for i in range(3))


def csv_rows(f):
    assert f.read_bytes().startswith(b"\xef\xbb\xbf")
    with f.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))


def images(folder):
    files = sorted((folder / "images").glob("*.jpg"))
    assert len(files) == 4 and len({hashlib.sha256(f.read_bytes()).digest() for f in files}) == 4
    for f in files:
        with Image.open(f) as im:
            assert im.format == "JPEG" and im.width >= 600 and im.height >= 320
            assert len(im.convert("RGB").getcolors(101) or range(101)) > 100
            log("capture", f.name, im.size, f.stat().st_size)
    return files


def inspect_report(result, model=None, cm=1, dt=0.1, method="PATH"):
    report = Path(result["report"])
    root = report.parent
    assert report.suffix == ".xlsx" and report.is_file(), report
    files = images(root)
    with zipfile.ZipFile(report) as pkg:
        media = [k for k in pkg.namelist() if k.startswith("xl/media/")]
        assert len(media) == 4
        assert all(
            b'TargetMode="External"' not in pkg.read(k) for k in pkg.namelist() if k.endswith(".rels")
        )
        assert not any("externalLinks" in k for k in pkg.namelist())
    wb = load_workbook(report)
    assert wb.sheetnames == ["评审汇总", "BOM差异明细", "件号BOM汇总"]
    summary, detail, roll = wb.worksheets
    assert (
        len(summary._images) == 4 and detail.freeze_panes == "A2" and detail.auto_filter.ref == "A1:AM10"
    ), (detail.freeze_panes, detail.auto_filter.ref)
    assert summary["B4"].value.endswith(str(cm))
    for addr, rev in [("B2", "A"), ("B3", "B")]:
        src = summary[addr].value
        assert src and (".CATProduct" in src) and "F55_Asm_Rev" + rev in src, (addr, src)
        if model:
            assert str(model / ("F55_Asm_Rev" + rev + ".CATProduct")) in src
    raw = csv_rows(Path(result["csv"]))
    bom = csv_rows(root / "bom_rollup_raw.csv")
    assert len(raw) == 10 and len(bom) == 8
    for ws, table in [(detail, raw), (roll, bom)]:
        assert (ws.max_row, ws.max_column) == (len(table), len(table[0]))
        for line, row in zip(ws.values, table):
            for v, s in zip(line, row):
                if isinstance(v, (int, float)):
                    near(v, s)
                else:
                    assert (v or "") == s, (ws.title, v, s)
    states = (
        ["删除"] + ["新增"] * 2 + ["变更"] * (3 if dt < 45 else 2) + ["未变更"] * (3 if dt < 45 else 4)
    )
    assert [r[1] for r in raw[1:]] == states
    assert len({detail.cell(i, 2).fill.fgColor.rgb for i in range(2, 11)}) == 4
    bolt = next(r for r in bom if r[1] == "F55_Bolt_M6")
    assert bolt[2] == "数量变更" and bolt[5:8] == ["2", "3", "1"]
    vector(bolt[11:], [0.0072, 0.0108, 0.0036])
    a, b = expected("A"), expected("B")
    for r in raw[1:]:
        old, new = (v.split("/")[-1] for v in r[5:7])
        x, y = a.get(old), b.get(new)
        if x and y:
            assert r[3] == method
            vector(r[31:34], (math.dist(x[3], y[3]), math.dist(x[4], y[4]), 0))
        for k, offset in enumerate([13, 17, 21]):
            u = x[k] if x else 0
            v = y[k] if y else 0
            vector(r[offset : offset + 3], [u, v, v - u])
            if u:
                near(r[offset + 3], 100 * (v - u) / u)
            else:
                assert r[offset + 3] == "N/A"
        for side, record in enumerate([x, y]):
            if record:
                vector(r[25 + 3 * side : 28 + 3 * side], record[3])
                vector(r[37 + side].split(), (*I, *record[4]))
                if model:
                    assert Path(r[35 + side]).parent == model
        if r[4] == "F55_Housing":
            assert r[7:9] == ["A", "B"] and r[2] == (
                "版本变更、几何/质量变更、质心偏移" if dt < 10 else "版本变更、几何/质量变更"
            )
        if r[4] == "F55_TopCover":
            assert r[7:9] == ["A", "B"] and r[2] == "版本变更"
        if r[4] == "F55_SensorBracket":
            assert r[2] == ("质心偏移、位姿偏移" if dt < 45 else "")
    ma, ca = overall(a)
    mb, cb = overall(b)
    vector(
        [result[k] for k in ("oldMass", "newMass", "dMass", "dCog")],
        [ma, mb, mb - ma, math.dist(ca, cb)],
    )
    for i, (x, y) in enumerate([(7, 8), (6, 6), (ma, mb), (1000 * ma, 1000 * mb), *zip(ca, cb)], 7):
        vector([summary.cell(i, j).value for j in range(2, 5)], [x, y, y - x])
    near(summary["D14"].value, math.dist(ca, cb))
    vector(
        [summary.cell(16, j).value for j in range(2, 6)],
        [states.count(s) for s in ["新增", "删除", "变更", "未变更"]],
    )
    log("M2 independent totals", ma, ca, mb, cb, math.dist(ca, cb), "Excel/CSV OK")
    wb.close()
    return files


def read_scene(scene, cm=1, dt=0.1, allowed=None):
    assert scene.Product.Products.Count == 5
    counts = []
    bolts = set()
    e = [expected("A"), expected("B")]
    for g, name in enumerate(GROUPS):
        group = scene.Product.Products.Item(g + 1)
        assert group.Name == name and group.ReferenceProduct.Parent.Name == scene.Name
        if g == 4:
            assert props(scene, group)[4] == int(cm != 2)
        counts.append(group.Products.Count)
        for j in range(1, group.Products.Count + 1):
            p = group.Products.Item(j)
            vals = props(scene, p)
            path = Path(p.ReferenceProduct.Parent.FullName)
            if allowed:
                assert path.parent.resolve() in allowed and path.is_file(), path
            if p.Name.startswith("F55_Bolt_M6."):
                bolts.add(path)
            rgb = [GREEN, RED, YELLOW, GRAY, BLUE][g]
            op = [255, 255, 255, 90, 65][g]
            if g == 3 and cm == 3:
                rgb, op = ((33, 88, 121) if p.Name == "F55_Bolt_M6.1" else (255, 255, 255)), 255
                bodydoc = p.ReferenceProduct.Parent
                assert props(bodydoc, bodydoc.Part.MainBody)[:3] == PARTS[p.Name.split(".")[0][4:]][1]
            assert vals[:5] == (*rgb, op, int(g == 4 and cm != 2)), (p.Name, vals, g, cm)
            values = facts(p).split("|")
            m, v, w, cog, xyz = e[int(g not in (1, 4))][p.Name]
            vector(values[4].split(","), [*I, *xyz], 0.00001)
            vector(values[3].split(","), cog)
            vector(values[:3], [m, v * 1000, w * 100])
            log("scene", name, p.Name, path.name, vals[:5], xyz, v)
    assert counts == ([2, 1, 3, 3, 3] if dt < 45 else [2, 1, 2, 4, 2]) and len(bolts) == 1, counts
    log("M3 groups", counts, "unique bolt files", len(bolts))


def state(pair):
    snap = {}
    for d in pair:
        d.Activate()
        snap[d.Name] = (d.Saved, native(helper, "Camera", d))
        for p in walk(d.Product):
            f = p.ReferenceProduct.Parent
            snap[(d.Name, p.Name)] = (props(d, p), p.Revision, f.Saved, f.FullName)
            if f.Name.endswith(".CATPart"):
                snap[f.Name] = props(f, f.Part.MainBody)
    return snap


def call(folder, a, b, mode="SMART", dt=0.1, cm=1, macro=MACRO, counts=(2, 1, 3, 3)):
    before = excel_pids()
    app.DisplayFileAlerts = True
    out = native(macro, "RunAssemblyDiff", a, b, mode, 0.0001, 0.01, dt, cm, str(folder))
    log(out)
    assert app.DisplayFileAlerts
    app.DisplayFileAlerts = False
    assert out.startswith("OK|"), out
    result = dict(k.split("=", 1) for k in out.split("|")[1:])
    assert tuple(int(result[k]) for k in ("added", "deleted", "changed", "unchanged")) == counts
    assert app.ActiveDocument.Name == result["scene"] and not app.ActiveDocument.Saved
    wait_excel(before)
    return result, app.ActiveDocument


def preserve(scene, model, result, files, folder):
    # Store the old references beside the product, so all links survive a folder move.
    scene.SaveAs(str(model / (scene.Product.PartNumber + ".CATProduct")))
    src = Path(result["report"]).parent
    for f in (src / "scene_cache").glob("*.CATPart"):
        shutil.copyfile(f, model / f.name)
    scene.Close()
    for f in model.glob("*.CAT*"):
        shutil.copyfile(f, ART / f.name)
    for f in files:
        shutil.copyfile(f, SHOTS / f.name)
    shutil.copyfile(Path(result["report"]), ART / "M2.xlsx")
    for f in src.glob("*.csv"):
        shutil.copyfile(f, ART / f.name)


def tests(mode, folder, model):
    ART.mkdir(exist_ok=True)
    SHOTS.mkdir(exist_ok=True)
    if mode in ("M2", "M4a", "M4b", "M4c", "M7"):
        pair = opened(model)
        a, b = ["DOC:" + d.Name for d in pair]
        if mode == "M2":
            initial = state(pair)
            log("initial cameras", initial[pair[0].Name], initial[pair[1].Name])
            result, scene = call(folder, a, b)
            files = inspect_report(result, model)
            read_scene(scene, allowed={model, Path(result["report"]).parent / "scene_cache"})
            final = state(pair)
            for src in pair:
                v = initial.pop(src.Name)
                z = final.pop(src.Name)
                log("restored camera", src.Name, z)
                assert v[0] == z[0] and v[1].split("|")[-1] == z[1].split("|")[-1]
                vector(re.split("[,|]", v[1]), re.split("[,|]", z[1]), 0.0002)
            diffs = [(k, v, final.get(k)) for k, v in initial.items() if v != final.get(k)]
            log("original state differences", diffs)
            assert not diffs
            scene.Activate()
            preserve(scene, model, result, files, folder)
        else:
            other(mode, folder, model, a, b)
    else:
        disk_cases(mode, folder, model)


def other(mode, folder, model, a, b):
    if mode == "M7":
        fake = folder / "NoExcel.CATScript"
        src = MACRO.read_bytes()
        assert src.count(b'"Excel.Application"') == 1
        fake.write_bytes(src.replace(b'"Excel.Application"', b'"F55.ExcelUnavailable"'))
        result, scene = call(folder, a, b, macro=fake)
        report = Path(result["report"])
        assert report.suffix == ".html"
        html = report.read_text(encoding="utf-8-sig")
        assert all(k in html for k in ["评审汇总", "BOM差异明细", "件号BOM汇总", "质心偏移", "96", "45"])
        assert html.count("<table>") == 3
        links = re.findall(r"<img src='([^']+)'", html)
        assert len(links) == 4 and set(images(report.parent)) == {report.parent / link for link in links}
        assert (
            len(csv_rows(Path(result["csv"]))) == 10
            and len(csv_rows(report.parent / "bom_rollup_raw.csv")) == 8
        )
        log("M7", links, report.stat().st_size)
        scene.Close()
        return
    cm, match, dt = {"M4a": (2, "PATH", 0.1), "M4b": (3, "PARTNUMBER", 0.1), "M4c": (1, "SMART", 50.0)}[
        mode
    ]
    if cm == 3:
        # Give one instance a distinct assembly override on the temporary input only.
        target = docs.Item(b[4:])
        original = next(p for p in walk(target.Product) if p.Name == "F55_Bolt_M6.1")
        paint(target, original, (33, 88, 121))
        assert props(target, original)[:3] == (33, 88, 121)
    result, scene = call(folder, a, b, match, dt, cm, counts=(2, 1, 2, 4) if dt > 45 else (2, 1, 3, 3))
    inspect_report(result, model, cm, dt, "PARTNUMBER" if match == "PARTNUMBER" else "PATH")
    read_scene(scene, cm, dt, {model, Path(result["report"]).parent / "scene_cache"})
    if cm == 3:
        assert props(target, original)[:3] == (33, 88, 121)
    if cm == 2:
        shutil.copyfile(
            Path(result["report"]).parent / "images" / "compare_colored_iso.jpg",
            SHOTS / "compare_ghost_iso.jpg",
        )
    scene.Close()


def close_folder(folder):
    for w in reversed(windows()):
        w.Activate()
        if Path(app.ActiveDocument.FullName).parent == folder:
            w.Close()


def disk_cases(mode, folder, model):
    if mode == "M5":
        paths = []
        for rev, name in zip("AB", ["DirOld", "DirNew"]):
            sub = folder / name
            sub.mkdir()
            make(sub, rev, True)
            paths.append(str(sub / "F55_Asm.CATProduct"))
            close_folder(sub)
        for f in paths:
            root = docs.Open(f)
            check_links(root, Path(f).parent)
            root.Close()
        count = docs.Count
        assert all(not docs.Item(i).Name.startswith("F55_") for i in range(1, count + 1))
        result, scene = call(folder, *paths)
        cache = Path(result["report"]).parent / "scene_cache"
        inspect_report(result)
        read_scene(scene, allowed={folder / "DirOld", folder / "DirNew", cache})
        h = [scene.Product.Products.Item(g).Products.Item(1) for g in (3, 5)]
        refs = [Path(p.ReferenceProduct.Parent.FullName) for p in h]
        assert (
            refs[0] == folder / "DirNew" / "F55_Housing.CATPart"
            and refs[1].parent == cache
            and refs[1].name.startswith("OLD_")
        )
        assert h[0].PartNumber != h[1].PartNumber
        assert len(list(cache.glob("OLD_*.CATPart"))) >= 2
        for row in csv_rows(Path(result["csv"]))[1:]:
            for j, path in enumerate(row[35:37]):
                if path:
                    assert Path(path).parent == Path(paths[j]).parent, (row[4], path)
        log("M5", refs, "copies", len(list(cache.glob("OLD_*"))))
        scene.Close()
        assert docs.Count == count
    elif mode == "M8":
        # Open the retained tree after all source temp directories have gone.
        saved = folder / "relocated"
        saved.mkdir()
        for f in ART.glob("*.CAT*"):
            shutil.copyfile(f, saved / f.name)
        path = next(saved.glob("F55_Compare_*.CATProduct"))
        scene = docs.Open(str(path))
        scene.Product.ApplyWorkMode(2)
        read_scene(scene, allowed={saved})
        scene.Close()
        for d in opened(saved):
            d.Close()
        assert len(list(SHOTS.glob("*.jpg"))) == 5
        log("M8 relocated single-file open OK", path.name)
    else:
        boundaries(mode, folder, model)


def boundaries(mode, folder, model):
    a = model / "F55_Asm_RevA.CATProduct"
    b = model / "F55_Asm_RevB.CATProduct"
    if mode == "M6zero":
        cp = model / "F55_Asm_Copy.CATProduct"
        shutil.copyfile(a, cp)
        for f in (a, cp):
            d = docs.Open(str(f))
            check_links(d, model)
            d.Close()
        result, scene = call(folder, str(a), str(cp), counts=(0, 0, 0, 7))
        assert len(csv_rows(Path(result["csv"]))) == 8
        vector([result["dMass"], result["dCog"]], [0, 0])
        assert scene.Product.Products.Item(4).Products.Count == 7
        scene.Close()
    elif mode == "M6empty":
        empty = block(model / "F55_Empty.CATPart", "F55_Empty", None, None)
        pair = []
        for rev in "AB":
            d = assembly("F55_Empty" + rev)
            attach(d.Product, empty, (0, 0, 0))
            save(d, model / ("Empty" + rev + ".CATProduct"))
            check_links(d, model)
            pair.append("DOC:" + d.Name)
        result, scene = call(folder, *pair, counts=(0, 0, 0, 1))
        row = csv_rows(Path(result["csv"]))[1]
        log("empty row", row)
        assert row[13:15] == ["0", "0"] and row[25:32] == ["N/A"] * 7 and result["dCog"] == "N/A"
        scene.Close()
    elif mode == "M6err":
        opts = [str(a), str(b), "SMART", 0.0001, 0.01, 0.1, 1, str(folder)]
        bad = [
            (0, str(model / "missing.CATProduct"), "OLD_SOURCE"),
            (1, str(model / "x.CATProduct"), "NEW_SOURCE"),
            (1, str(model / "F55_Bolt_M6.CATPart"), "NEW_SOURCE"),
            (0, "DOC:missing.CATProduct", "OLD_SOURCE"),
            (1, str(a), "SAME_SOURCE"),
            (3, -1, "TOLERANCE"),
            (4, -1, "TOLERANCE"),
            (5, -1, "TOLERANCE"),
            (2, "UNKNOWN", "MATCH_MODE"),
            (6, 4, "COLOR_MODE"),
            (7, str(model / "missing"), "OUTPUT_PATH"),
            (7, str(b), "OUTPUT_PATH"),
        ]
        blank = assembly("F55_NoLeaves")
        bad.append((0, "DOC:" + blank.Name, "EMPTY_ASM"))
        start = docs.Count
        contents = set(folder.rglob("*"))
        for i, value, code in bad:
            args = opts.copy()
            args[i] = value
            out = native(MACRO, "RunAssemblyDiff", *args)
            log("M6", i, value, out)
            assert out.startswith("ERR|code=" + code + "|msg=") and out.isascii()
            assert docs.Count == start and set(folder.rglob("*")) == contents
            assert not app.DisplayFileAlerts
        blank.Close()
    elif mode == "extra":
        # Reparent, rename, and rotate 90 degrees. Equal PartNumbers must fall through SMART.
        part = block(model / "ProbeRotation.CATPart", "F55_ProbeRotation", (10, 20, 30), (90, 130, 160))
        x = assembly("F55_PoseOld")
        attach(x.Product, part, (0, 0, 0), "Original.1")
        save(x, model / "F55_PoseOld.CATProduct")
        y = assembly("F55_PoseNew")
        q = y.Product.Products.AddNewProduct("Mount")
        attach(q.ReferenceProduct, part, (0, 0, 0), "Renamed.1", Z)
        save(y, model / "F55_PoseNew.CATProduct")
        for d in [x, y]:
            check_links(d, model)
        result, scene = call(folder, "DOC:" + x.Name, "DOC:" + y.Name, counts=(0, 0, 1, 0))
        row = csv_rows(Path(result["csv"]))[1]
        log("rotation", row)
        assert row[3] == "PARTNUMBER" and "层级变更" in row[2] and "位姿偏移" in row[2]
        near(row[33], 90)
        vector(
            facts(scene.Product.Products.Item(3).Products.Item(1)).split("|")[4].split(","),
            [*Z, 0, 0, 0],
        )
        scene.Close()
    else:
        raise ValueError(mode)


if __name__ == "__main__":
    if len(sys.argv) == 1 or sys.argv[1] == "verify":
        for case in [
            "probe",
            "M2",
            "M4a",
            "M4b",
            "M4c",
            "M5",
            "M6zero",
            "M6empty",
            "M6err",
            "extra",
            "M7",
            "M8",
        ]:
            log("====", case)
            launch(case)
    elif sys.argv[1] == "worker":
        worker(sys.argv[2], Path(sys.argv[3]))
    else:
        launch(sys.argv[1])
