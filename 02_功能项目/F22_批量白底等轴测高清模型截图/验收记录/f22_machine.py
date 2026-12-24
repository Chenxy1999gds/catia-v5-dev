"""B33 F22 reproducible fixtures and unattended acceptance. Run with Python -B."""
import csv
import hashlib
import math
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic, sleep

import pythoncom
import win32com.client as win32
import win32process
from PIL import Image, ImageChops

REC = Path(__file__).resolve().parent
BASE = REC.parent / "测试样件"
MACRO = REC.parent / "源码/F22_BatchIsoWhitePng.CATScript"
OUT, SHOTS = REC / "机验产物", REC / "机验截图"
HSG, PIN, ASM, BRK, DUP = NAMES = [
    "F22_Housing.CATPart", "F22_Pin.CATPart", "F22_MiniAsm.CATProduct",
    "SubFolder/F22_SubBracket.CATPart", "SubFolder_Dup/F22_DupPN.CATPart"]
META = {HSG: ("F22-HSG-001", "A"), PIN: ("F22/PIN|002*", "B"), ASM: ("F22-ASM-001", "A"),
        BRK: ("F22-BRK-003", ""), DUP: ("F22-HSG-001", "A")}
CSV = "F22_Screenshot_Manifest.csv"
CTRL = "CATVizVisualizationSettingCtrl"


def log(*args):
    print(*args, flush=True)


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest().upper()


def evaluate(a, code, *args):
    script = "Function Inspect(" + ",".join("x"+str(i) for i in range(len(args))) + ")\n"
    script += code + "\nEnd Function"
    return a.SystemService.Evaluate(script.replace("\n", "\r\n"), 0, "Inspect", args)


def pid(a):
    obj = evaluate(a, 'Set Inspect = CreateObject("MSAPC.Apc.7.1")')
    return win32process.GetWindowThreadProcessId(obj.hWnd)[1]


def launch(temp):
    # A per-run ROT key identifies our own visible session even with other CATIAs running.
    before = set(win32process.EnumProcesses())
    env = Path(r"D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt")
    exe = Path(r"D:\Program Files\Dassault Systemes\B33\win_b64\code\bin\CATSTART.exe")
    # Give the dedicated process a private CATSettings directory, including on exit.
    settings = temp / "CATSettings"
    shutil.copytree(Path(os.environ["APPDATA"])/"DassaultSystemes/CATSettings", settings,
                    copy_function=shutil.copyfile)
    source = env.read_bytes()
    setting_line = next(line for line in source.splitlines() if line.startswith(b"CATUserSettingPath="))
    env = temp/env.name
    env.write_bytes(source.replace(setting_line, b"CATUserSettingPath="+str(settings).encode("mbcs")))
    key = temp / "F22.key"
    key.write_text("F22", encoding="ascii")
    bridge = temp / "start.CATScript"
    bridge.write_text('Language="VBSCRIPT"\nSub CATMain()\nDim box\n'
                      'Set box = GetObject(CATIA.SystemService.Environ("F22_KEY"))\n'
                      'box.Add "app", CATIA\nEnd Sub\n', encoding="ascii", newline="\r\n")
    rot = pythoncom.GetRunningObjectTable()
    box = win32.Dispatch("Scripting.Dictionary")
    token = rot.Register(1, box._oleobj_, pythoncom.CreateFileMoniker(str(key)))
    try:
        proc = subprocess.Popen([str(exe), "-run", f'CNEXT.exe -macro "{bridge}"', "-env",
                                 env.stem, "-direnv", str(env.parent), "-nowindow"],
                                env=dict(os.environ, F22_KEY=str(key)), cwd=exe.parent,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        until = monotonic() + 75
        while not box.Exists("app"):
            pythoncom.PumpWaitingMessages()
            sleep(.12)
            if monotonic() > until:
                raise TimeoutError(("CATSTART", proc.poll()))
        a = box.Item("app")
        owned = pid(a)
        assert owned not in before
        (temp / "pid").write_text(str(owned))
        a.Visible = True
        log("dedicated CNEXT", owned, "B33", a.SystemConfiguration.Release,
            "SP", a.SystemConfiguration.ServicePack, a.Windows.Count, a.Documents.Count)
        return a
    finally:
        rot.Revoke(token)
        box.RemoveAll()


def close_all(a):
    while a.Windows.Count:
        n = a.Windows.Count
        a.ActiveDocument.Close()
        assert a.Windows.Count < n
    assert a.Documents.Count == 0, a.Documents.Count


def native(a, entry, *args):
    return a.SystemService.ExecuteScript(str(MACRO.parent), 1, MACRO.name, entry, args)


def items(c):
    return [c.Item(i+1) for i in range(c.Count)]


def select(d, *objs):
    s = d.Selection
    s.Clear()
    for obj in objs:
        s.Add(obj)
    return s


def vis(d, obj, state=None, rgb=None):
    s = select(d, obj)
    vp = s.VisProperties
    if rgb:
        vp.SetRealColor(*rgb, 1)
    if state is not None:
        vp.SetShow(state)
    flag = vp.GetShow()
    if isinstance(flag, tuple):
        assert flag[0] == 0
        flag = flag[-1]
    s.Clear()
    assert flag in (0, 1)
    return flag


def worker(mode, temp):
    a = launch(temp)
    try:
        assert a.Visible and not a.Documents.Count and not a.Windows.Count
        assert a.SystemConfiguration.Release == 33
        assert Path(a.SystemService.Environ("CATUserSettingPath")).resolve() == (temp/"CATSettings").resolve()
        a.DisplayFileAlerts = False
        globals()[mode](a, temp)
    finally:
        try:
            a.DisplayFileAlerts = False
            close_all(a)
            log("dedicated documents at exit", a.Documents.Count)
        finally:
            owned = int((temp/"pid").read_text())
            a.Quit()
            deadline = monotonic()+12
            while owned in win32process.EnumProcesses() and monotonic() < deadline:
                sleep(.2)
            assert owned not in win32process.EnumProcesses(), "dedicated CNEXT did not exit"


def run(mode):
    with tempfile.TemporaryDirectory(prefix="F22_"+mode+"_") as work:
        log("working copy", work)
        subprocess.run([sys.executable, "-B", "-u", __file__, "_worker", mode, work],
                       check=True, timeout=180)
    assert not Path(work).exists()
    log("removed", work)


def polygon(f, pts):
    for v, u in zip(pts, pts[1:]+pts[:1]):
        f.CreateLine(*v, *u)


def bevel(x, y, c):
    return [(-x+c, -y), (x-c, -y), (x, -y+c), (x, y-c), (x-c, y),
            (-x+c, y), (-x, y-c), (-x, -y+c)]


def part(a, name):
    log("building", name)
    d = a.Documents.Add("Part")
    if name == PIN:
        try:
            d.Product.PartNumber = "F22/PIN:002*"
        except pythoncom.com_error as exc:
            log("B33 PN colon rejected", exc.excepinfo)
    d.Product.PartNumber = META[name][0]
    d.Product.Revision = META[name][1]
    p, body = d.Part, d.Part.MainBody
    org = p.OriginElements
    refs = p.HybridBodies.Add()
    refs.Name = "Datums"
    aux, planes = [], {0: org.PlaneXY}

    def plane(z):
        if z not in planes:
            obj = p.HybridShapeFactory.AddNewPlaneOffset(org.PlaneXY, float(z), False)
            refs.AppendHybridShape(obj)
            obj.Name = f"Level_{z}"
            p.UpdateObject(obj)
            planes[z] = p.CreateReferenceFromObject(obj)
            aux.append((obj, 1))
        return planes[z]

    def draw(tag, z=0, loops=(), holes=(), xz=False, shaft=False, guide=False):
        support = org.PlaneZX if xz else plane(z)
        p.InWorkObject = body
        sk = (refs.HybridSketches if guide else body.Sketches).Add(support)
        sk.Name = "SK_" + tag
        sk.SetAbsoluteAxisData((0., 0., float(z), 1., 0., 0., 0., 0. if xz else 1., 1. if xz else 0.))
        f = sk.OpenEdition()
        try:
            if shaft:
                axis = f.CreateLine(0., -8., 0., 70.)
                axis.Construction = True
                sk.CenterLine = axis
            for loop in loops:
                polygon(f, loop)
            for x, y, r in holes:
                f.CreateClosedCircle(x, y, r)
        finally:
            sk.CloseEdition()
        p.Update()
        aux.append((sk, 0 if guide else 1))
        return sk

    def solid(tag, height, **kwargs):
        log("feature", tag)
        sk = draw(tag, **kwargs)
        p.InWorkObject = sk
        if kwargs.get("shaft"):
            feature = p.ShapeFactory.AddNewShaft(sk)
        else:
            feature = p.ShapeFactory.AddNewPad(sk, float(height))
        feature.Name = tag
        p.Update()
        return feature

    if name == HSG:
        rgb = (92, 143, 185)
        bolts = [(x, y, 5.5) for x in (-54, 54) for y in (-34, 34)]
        solid("Mounting_flange", 9, loops=[bevel(66, 46, 9)], holes=bolts+[(-14, 0, 10.2)])
        solid("Recessed_case", 19, z=9, loops=[bevel(48, 33, 10), bevel(41, 26, 8)])
        solid("Guide_boss", 25, z=9, holes=[(-14, 0, 17), (-14, 0, 10.2)])
        last = solid("Oil_port", 10, z=9, holes=[(23, 0, 10), (23, 0, 5)])
        guide = draw("Inspection", 47, loops=[bevel(60, 39, 8)], holes=bolts+[(-14, 0, 17)], guide=True)
        ax = p.AxisSystems.Add()
        ax.Name = "Inspection_frame"
        ax.Type = 0
        ax.OriginType = 1
        ax.PutOrigin((44., 25., 39.))
        p.Update()
        aux.append((ax, 0))
        pts = []
        for i, x in enumerate((-59., 59.)):
            pt = p.HybridShapeFactory.AddNewPointCoord(x, 0., 47.)
            refs.AppendHybridShape(pt)
            pt.Name = f"Check_{i+1}"
            p.UpdateObject(pt)
            aux.append((pt, 0))
            pts.append(p.CreateReferenceFromObject(pt))
        line = p.HybridShapeFactory.AddNewLinePtPt(*pts)
        refs.AppendHybridShape(line)
        p.UpdateObject(line)
        aux.append((line, 0))
    elif name == PIN:
        rgb = (241, 157, 44)
        profile = [(0, 0), (8, 0), (10, 2), (10, 27), (9, 27), (9, 30), (10, 30),
                   (10, 34), (15, 34), (16, 35), (16, 41), (15, 42), (11, 42),
                   (11, 52), (9, 54), (4, 54), (3, 53), (3, 46), (0, 46)]
        last = solid("Turned_shoulder_pin", 0, xz=True, shaft=True, loops=[profile])
    elif name == BRK:
        rgb = (53, 162, 112)
        foot = [(-42, 0), (42, 0), (42, 56), (35, 63), (-35, 63), (-42, 56)]
        solid("Slotted_foot", 10, loops=[foot], holes=[(-26, 44, 7), (26, 44, 7), (0, 29, 9)])
        wall = [(-42, 10), (42, 10), (42, 54), (32, 64), (-32, 64), (-42, 54)]
        last = solid("Upright", -11, xz=True, loops=[wall], holes=[(-23, 41, 9), (23, 41, 9)])
    else:
        rgb = (184, 68, 135)
        wedge = [(-48, 0), (48, 0), (48, 12), (-29, 52), (-43, 52), (-48, 47)]
        last = solid("Drilled_wedge", -58, xz=True, loops=[wedge], holes=[(-23, 22, 12), (14, 12, 5)])
    p.InWorkObject = last
    p.Update()
    vis(d, body, 0, rgb)
    for obj, state in aux:
        assert vis(d, obj, state, (49, 116, 194) if obj.Name == "SK_Inspection" else None) == state
    for obj in (org.PlaneXY, org.PlaneYZ, org.PlaneZX):
        assert vis(d, obj, 0) == 0
    a.ActiveWindow.ActiveViewer.Reframe()
    return d


def check_links(d, folder):
    found = [Path(i.ReferenceProduct.Parent.FullName).resolve() for i in items(d.Product.Products)]
    assert found == [(folder/n).resolve() for n in (HSG, PIN)], found
    log("checked links", *found)


def inspect_set(a, folder):
    for n in (BRK, DUP, HSG, PIN, ASM):
        d = a.Documents.Open(str(folder/n))
        assert Path(d.FullName).resolve() == (folder/n).resolve()
        assert (d.Product.PartNumber, d.Product.Revision) == META[n], (n, d.Product.PartNumber, d.Product.Revision)
        if n == ASM:
            check_links(d, folder)
        else:
            p = d.Part
            vol = d.GetWorkbench("SPAWorkbench").GetMeasurable(p.CreateReferenceFromObject(p.MainBody)).Volume*1e9
            log("reopen", n, *META[n], "mm3", round(vol, 3))
            assert vol > 10000
        if n in (BRK, DUP):
            d.Close()
    close_all(a)
    d = a.Documents.Open(str(folder/ASM))
    check_links(d, folder)
    close_all(a)


def make(a, temp):
    assert not any(BASE.iterdir())
    for n in (HSG, PIN, BRK, DUP):
        (temp/n).parent.mkdir(exist_ok=True)
        d = part(a, n)
        d.SaveAs(str(temp/n))
        d.Close()
    parts = [a.Documents.Open(str(temp/n)) for n in (HSG, PIN)]
    d = a.Documents.Add("Product")
    d.Product.PartNumber, d.Product.Revision = META[ASM]
    for n, comp in zip((HSG, PIN), parts):
        obj = d.Product.Products.AddExternalComponent(comp)
        obj.Name = Path(n).stem+".1"
        if n == PIN:
            obj.Move.Apply((1.,0.,0.,0.,1.,0.,0.,0.,1.,-14.,0.,0.))
    d.Product.Update()
    a.ActiveWindow.ActiveViewer.Reframe()
    d.SaveAs(str(temp/ASM))
    check_links(d, temp)
    close_all(a)
    inspect_set(a, temp)
    for n in NAMES:
        (BASE/n).parent.mkdir(exist_ok=True)
        shutil.copyfile(temp/n, BASE/n)
        (BASE/n).chmod(stat.S_IREAD)
        log("baseline", n, digest(BASE/n))

EXPECTED = {HSG: "F22-HSG-001_A.png", DUP: "F22-HSG-001_A_2.png", PIN: "F22_PIN_002__B.png",
            BRK: "F22-BRK-003.png", ASM: "F22-ASM-001_A.png"}
COLUMNS = "Index,RelativePath,DocType,PartNumber,Revision,OutputPNG,Width,Height,SizeKB,Status,Note".split(",")
WHITE = (255, 255, 255)


def hashes(folder):
    return {n: digest(folder/n) for n in NAMES}


def prepare(a, t):
    folder = t/"受测副本"
    for n in NAMES:
        assert (BASE/n).stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
        (folder/n).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(BASE/n, folder/n)
    assert hashes(folder) == hashes(BASE)
    root = a.Documents.Open(str(folder/ASM))
    check_links(root, folder)
    root.Close()
    assert a.Documents.Count == a.Windows.Count == 0
    return folder


def finish(a, src):
    assert hashes(src) == hashes(BASE)
    assert a.Documents.Count == a.Windows.Count == 0
    log("all five SHA-256 unchanged, documents/windows 0/0")


def mask(im):
    r, g, b = ImageChops.invert(im).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def changed(im1, im2):
    r, g, b = ImageChops.difference(im1, im2).split()
    return im1.width*im1.height - ImageChops.lighter(ImageChops.lighter(r, g), b).histogram()[0]


def pixels(rgb):
    return rgb.width*rgb.height - mask(rgb).histogram()[0]


def readpic(path):
    assert path.read_bytes()[:8] == bytes.fromhex("89504e470d0a1a0a")
    with Image.open(path) as img:
        assert img.format == "PNG"
        img.load()
        return img.convert("RGB")


def check_pixels(im):
    w, h = im.size
    assert w >= 1000 and h >= 600
    m = mask(im)
    box = m.getbbox()
    assert box and box[0] >= 4 and box[1] >= 4 and box[2] <= w-4 and box[3] <= h-4, box
    corners = [(x, y, x+264, y+244) for x in (0, w-264) for y in (0, h-244)]
    assert all(m.crop(rect).getbbox() is None for rect in corners), box
    center = im.crop((w//4, h//4, w*3//4, h*3//4))
    count = pixels(center)
    assert count > w*h*.02, count
    assert abs((box[0]+box[2])/2-w/2) < w*.15 and abs((box[1]+box[3])/2-h/2) < h*.15
    return dict(w=w, h=h, box=box, central=count, total=pixels(im), corner="255/255/255", rim=4)


def env(a):
    return (a.Documents.Count, a.Windows.Count, a.DisplayFileAlerts, a.RefreshDisplay,
            a.SettingControllers.Item(CTRL).ColorBackgroundMode,
            a.ActiveDocument.FullName if a.Windows.Count else "")


def invoke(a, src, out, opts, names, *, corrupt=False, quality=True):
    prior = env(a)
    t0 = monotonic()
    result = native(a, "RunBatchIsoPngSilent", str(src), str(out), *opts)
    log("batch", opts, result, "%.2fs" % (monotonic()-t0))
    assert prior == env(a), (prior, env(a))
    total = len(names)+int(corrupt)
    assert (out/CSV).read_bytes().startswith(b"\xef\xbb\xbf")
    with (out/CSV).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == COLUMNS
        data = list(reader)
    for row in data:
        log(row["RelativePath"], row["OutputPNG"], row["Status"], row["Note"])
    assert result == (f"OK|total={total}|ok={len(names)}|skip=0|err={int(corrupt)}"
                      f"|out={out}|manifest={out/CSV}"), result
    assert len(data) == total
    assert [int(r["Index"]) for r in data] == list(range(1, total+1))
    rows = {r["RelativePath"].replace("\\", "/"): r for r in data}
    assert set(rows) == set(names) | ({"Corrupt_Bad.CATPart"} if corrupt else set())
    if corrupt:
        bad = rows["Corrupt_Bad.CATPart"]
        assert bad["Status"] == "ERR" and bad["Note"] and not bad["OutputPNG"]
        assert int(bad["Index"]) < total
    info = {}
    filenames = set()
    for n in names:
        row = rows[n]
        assert row["Status"] == "OK"
        assert (row["PartNumber"], row["Revision"]) == META[n]
        assert row["DocType"] == Path(n).suffix[1:]
        filename = EXPECTED[n] if opts[-1].upper() == "PN" else Path(n).stem+".png"
        assert row["OutputPNG"] == filename
        if n == DUP and opts[-1].upper() == "PN":
            assert "conflict" in row["Note"] and filename in row["Note"]
        path = out/filename
        filenames.add(filename)
        im = readpic(path)
        assert im.size == (int(row["Width"]), int(row["Height"]))
        size = path.stat().st_size
        assert abs(float(row["SizeKB"]) - size/1024) < .006
        info[n] = check_pixels(im) if quality else {}
        info[n].update(file=filename, bytes=size, sha=digest(path))
        log("PNG", n, info[n])
    assert {x.name for x in out.iterdir()} == filenames | {CSV}
    assert hashes(src) == hashes(BASE)
    return info


def m1(a, t):
    data = MACRO.read_bytes()
    lines = data.decode("ascii").splitlines()
    assert lines[:2] == ['Language="VBSCRIPT"', 'Const SCRIPT_VERSION = "v0.1"']
    rest = data.replace(b"\r\n", b"")
    assert b"\r" not in rest and b"\n" not in rest and data.endswith(b"\r\n")
    assert not data.startswith(b"\xef\xbb\xbf") and max(data) <= 127
    assert native(a, "ProbeVersion") == "v0.1"
    for raw, expected in [('F22/PIN:002*_B', 'F22_PIN_002__B'), ('CON', '_CON'),
                          ('/\\:*?"<>|', '_'*9), (' abc. ', '_abc__'), ('', 'F22')]:
        assert native(a, "SafeStem", raw) == expected
    log("M1", len(data), max(data), len(lines), digest(MACRO), "ProbeVersion v0.1")
    src = prepare(a, t)
    inspect_set(a, src)
    d = a.Documents.Read(str(src/HSG))
    log("Read", a.Documents.Count, a.Windows.Count)
    assert a.Windows.Count == 0
    d.Close()
    d = a.Documents.Open(str(src/HSG))
    w = a.ActiveWindow
    v = w.ActiveViewer
    orig_layout, orig_render = w.Layout, v.RenderingMode
    try:
        w.Layout = 1
        v.RenderingMode = 1
        vp = v.Viewpoint3D
        vp.ProjectionMode = 1
        vp.PutSightDirection((-1., -1., -1.))
        vp.PutUpDirection((0., 0., 1.))
        v.Reframe()
        v.Update()
        sight = vector(a, vp, "GetSightDirection")
        up = vector(a, vp, "GetUpDirection")
        log("ISO", w.Layout, v.RenderingMode, vp.ProjectionMode, sight, up)
        assert (w.Layout, v.RenderingMode, vp.ProjectionMode) == (1,1,1)
        assert all(abs(x+1/math.sqrt(3)) < .0001 for x in sight)
        assert abs(sum(x*y for x,y in zip(sight, up))) < .0001 and up[2] > .8
    finally:
        w.Layout, v.RenderingMode = orig_layout, orig_render
        d.Close()
    finish(a, src)


def m2(a, t):
    src = prepare(a, t)
    result = t/"白底输出"
    a.DisplayFileAlerts = True
    a.RefreshDisplay = False
    info = invoke(a, src, result, (True, True, True, "PN"), NAMES)
    diff = changed(readpic(result/EXPECTED[HSG]), readpic(result/EXPECTED[DUP]))
    assert diff > 50000
    log("same-PN differing pixels", diff)
    finish(a, src)
    OUT.mkdir(exist_ok=True)
    SHOTS.mkdir(exist_ok=True)
    for n in NAMES:
        (OUT/n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src/n, OUT/n)
        shutil.copyfile(result/EXPECTED[n], OUT/EXPECTED[n])
    shutil.copyfile(result/CSV, OUT/CSV)
    for n, tag in [(ASM, "miniasm"), (PIN, "pin"), (BRK, "bracket")]:
        shutil.copyfile(result/EXPECTED[n], SHOTS/f"after_{tag}_iso.png")


def m3(a, t):
    src = prepare(a, t)
    invoke(a, src, t/"flat", (False, 1, "TRUE", "pn"), NAMES[:3])
    invoke(a, src, t/"file", ("Y", True, 1, "file"), NAMES)
    # A second run into the same directory must keep all prior images.
    out = t/"flat"
    old = {p.name: digest(p) for p in out.glob("*.png")}
    result = native(a, "RunBatchIsoPngSilent", str(src), str(out), "FALSE", True, "N", "PN")
    assert result.startswith("OK|total=3|ok=3|skip=0|err=0|")
    with (out/CSV).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 and all("conflict" in r["Note"] for r in rows)
    assert len(list(out.glob("*.png"))) == 6 and not list(out.glob("*.bmp"))
    assert all(digest(out/key) == value for key,value in old.items())
    log("rerun, original three hashes retained", [r["OutputPNG"] for r in rows])
    finish(a, src)



def capture(a, tmp, tag):
    target = tmp/(tag+".bmp")
    v = a.ActiveWindow.ActiveViewer
    v.Update()
    v.CaptureToFile(4, str(target))
    with Image.open(target) as im:
        return im.convert("RGB")


def vector(a, obj, method):
    txt = evaluate(a, "Dim b(2)\nx0."+method+' b\nInspect = Join(b,";")', obj)
    return [round(float(x), 6) for x in txt.split(";")]


def state(a, d):
    w = a.ActiveWindow
    v, p = w.ActiveViewer, d.Part
    vp = v.Viewpoint3D
    s = d.Selection
    held = [s.Item2(i+1).Value for i in range(s.Count2)]
    o = p.OriginElements
    datums = p.HybridBodies.Item("Datums")
    objs = [o.PlaneXY, o.PlaneYZ, o.PlaneZX, p.AxisSystems.Item(1),
            datums.HybridSketches.Item("SK_Inspection"), datums.HybridShapes.Item("Check_1"),
            datums.HybridShapes.Item("Level_9"), p.MainBody, p.MainBody.Shapes.Item(1)]
    flags = [vis(d, obj) for obj in objs]
    select(d, *held)
    return dict(session=env(a), caption=w.Caption, view=(w.Layout, v.FullScreen, v.RenderingMode),
                bg=vector(a, v, "GetBackgroundColor"), saved=d.Saved,
                proj=vp.ProjectionMode, zoom=round(vp.Zoom, 6), focus=round(vp.FocusDistance, 5),
                camera=[vector(a, vp, cmd) for cmd in ("GetOrigin", "GetSightDirection", "GetUpDirection")],
                selection=[obj.Name for obj in held], visibility=flags)


def m4(a, t):
    src = prepare(a, t)
    SHOTS.mkdir(exist_ok=True)
    d = a.Documents.Open(str(src/HSG))
    a.ActiveWindow.Layout = 2
    a.ActiveWindow.ActiveViewer.Reframe()
    a.ActiveWindow.ActiveViewer.Update()
    sleep(.35)
    before = capture(a, t, "original")
    before.save(SHOTS/"before_housing_default.png")
    log("default layout / gradient", a.ActiveWindow.Layout, a.SettingControllers.Item(CTRL).ColorBackgroundMode)
    log("default", before.size, before.getpixel((0, 0)), before.getpixel((0, before.height-1)))
    w = a.ActiveWindow
    v = w.ActiveViewer
    w.Layout = 2
    v.PutBackgroundColor((.24, .36, .51))
    v.RenderingMode = 0
    select(d, d.Part.MainBody.Shapes.Item(2))
    ctrl = a.SettingControllers.Item(CTRL)
    old = ctrl.ColorBackgroundMode
    a.DisplayFileAlerts = True
    a.RefreshDisplay = True
    # Confirm the installed Simplified Chinese captions before issuing a localized command.
    assert any(q.Name.endswith("\\零件编号") for q in items(d.Product.Parameters))
    toggled = False
    try:
        results = []
        for ix, (mode, hide) in enumerate([(True, True), (False, False)]):
            ctrl.ColorBackgroundMode = mode
            prior = state(a, d)
            log("before", prior)
            assert prior["visibility"] == [0,0,0,0,0,0,1,0,0]
            assert prior["selection"] == ["Recessed_case"] and prior["saved"]
            assert prior["view"] == (2, False, 0) and prior["bg"] != [1,1,1]
            right = lambda im: im.crop((im.width-264, 0, im.width, 244))
            pre = right(capture(a, t, f"compass_pre{ix}"))
            out = t/("hideaux" if hide else "keepaux")
            invoke(a, src, out, ("N", hide, "Y", "FILE"), NAMES[:3])
            after = state(a, d)
            log("after", after)
            assert prior == after
            post = right(capture(a, t, f"compass_post{ix}"))
            assert changed(pre, post) == 0, changed(pre, post)
            colors = len(pre.getcolors(100000))
            log("compass native region colors / pixels changed", colors, changed(pre, post))
            results.append((colors, readpic(out/"F22_Housing.png")))
            shutil.copyfile(out/"F22_Housing.png", SHOTS/("after_housing_"+out.name+".png"))
            if ix == 0:
                a.StartCommand("指南针")
                toggled = True
                select(d, d.Part.MainBody.Shapes.Item(2))
        assert min(x[0] for x in results) == 1 and max(x[0] for x in results) > 4
        clean, aux = results[0][1], results[1][1]
        diff = changed(clean, aux)
        log("aux difference", diff, "nonwhite", pixels(clean), pixels(aux))
        def evidence(im):
            frame = im.crop(tuple(round(k*v) for k, v in zip((920/1920,660/1128,982/1920,692/1128),
                                                            (im.width,im.height,im.width,im.height))))
            ink = sum(num for num, rgb in im.getcolors(1 << 24) if rgb == (49,116,194))
            return (ink, frame.width*frame.height-pixels(frame))
        off, on = evidence(clean), evidence(aux)
        log("inspection sketch blue / white datum edges", off, on)
        assert diff > 1500 and off == (0, 0) and on[0] > 1000 and on[1] > 50
        assert digest(SHOTS/"after_housing_hideaux.png") == digest(OUT/EXPECTED[HSG])
        # Unsaved changes must remain in memory; use the live second-window path.
        d.Part.MainBody.Name = "Unsaved_F22"
        select(d, d.Part.MainBody.Shapes.Item(2))
        dirty = state(a, d)
        assert not dirty["saved"]
        invoke(a, src, t/"unsaved", (0, "Y", True, "file"), NAMES[:3])
        assert dirty == state(a, d) and d.Part.MainBody.Name == "Unsaved_F22"
        log("unsaved live window, selection and show states restored")
    finally:
        if toggled:
            a.StartCommand("指南针")
        ctrl.ColorBackgroundMode = old
        a.DisplayFileAlerts = False
    d.Close()
    finish(a, src)


def m5(a, t):
    src = prepare(a, t)
    bad = src/"Corrupt_Bad.CATPart"
    bad.write_text("Not a CATPart. "+os.urandom(64).hex(), encoding="ascii")
    before = digest(bad)
    a.DisplayFileAlerts = True
    invoke(a, src, t/"out", (1, "TRUE", True, "PN"), NAMES, corrupt=True)
    assert before == digest(bad)
    finish(a, src)


def m6(a, t):
    src = prepare(a, t)
    vacant = t/"empty"
    vacant.mkdir()
    blocked = t/"not_a_folder"
    blocked.write_text("keep", encoding="ascii")
    dst = t/"must_not_exist"
    for root, path, flag, mode, code in [
            (t/"missing", dst, 1, "PN", "SOURCE_DIR"), ("", dst, 1, "PN", "SOURCE_DIR"),
            (vacant, dst, 1, "PN", "NO_FILES"), (src, blocked, 1, "PN", "OUTPUT_DIR"),
            (src, "", 1, "PN", "OUTPUT_DIR"), (src, t/"bad?path", 1, "PN", "OUTPUT_DIR"),
            (src, dst, 1, "bad", "OPTION"), (src, dst, "maybe", "PN", "OPTION")]:
        before = env(a), set(t.rglob("*"))
        result = native(a, "RunBatchIsoPngSilent", str(root), str(path), flag, 0, "FALSE", mode)
        log("negative", code, result)
        assert result.startswith("ERR|code="+code+"|msg=")
        assert (env(a), set(t.rglob("*"))) == before and not dst.exists()
    assert blocked.read_text(encoding="ascii") == "keep"
    finish(a, src)


def m7(a, t):
    src = prepare(a, t)
    assert hashes(OUT) == hashes(BASE)
    assert (OUT/CSV).read_bytes().startswith(b"\xef\xbb\xbf")
    with (OUT/CSV).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 5 and all(r["Status"] == "OK" for r in rows)
    assert {r["OutputPNG"] for r in rows} == set(EXPECTED.values())
    assert {p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file()} == (
        set(NAMES) | set(EXPECTED.values()) | {CSV})
    for n in NAMES:
        shutil.copyfile(OUT/n, src/n)
        check_pixels(readpic(OUT/EXPECTED[n]))
    inspect_set(a, src)
    expected = {"after_housing_hideaux": HSG, "after_miniasm_iso": ASM,
                "after_pin_iso": PIN, "after_bracket_iso": BRK}
    for label, name in expected.items():
        assert digest(SHOTS/(label+".png")) == digest(OUT/EXPECTED[name])
    for label in [*expected, "before_housing_default", "after_housing_keepaux"]:
        pic = SHOTS/(label+".png")
        log("verified screenshot", label, readpic(pic).size, digest(pic))
    finish(a, src)



if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if sys.argv[1:2] == ["_worker"]:
        worker(sys.argv[2], Path(sys.argv[3]))
    elif sys.argv[1:2] == ["make"]:
        run("make")
    else:
        initial = hashes(BASE)
        code = digest(MACRO)
        modes = sys.argv[1:] or ["m1", "m2", "m3", "m4", "m5", "m6", "m7"]
        for mode in modes:
            assert mode in {f"m{i}" for i in range(1, 8)}
            t0 = monotonic()
            run(mode)
            assert hashes(BASE) == initial and code == digest(MACRO)
            log("PASS", mode, round(monotonic()-t0, 2), "s", code)
