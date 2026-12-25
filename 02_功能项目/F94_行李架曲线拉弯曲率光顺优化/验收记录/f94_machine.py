"""F94 • B33 SP4 fixture creation and isolated native CATScript regression suite."""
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

import win32com.client as win32

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / "测试样件"
def check(ok, detail):
    if not ok:
        raise AssertionError(detail)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ev(app, body, *args):
    code = "Function Test(" + ",".join("a%d" % i for i in range(len(args))) + ")\n" + body + "\nEnd Function"
    return app.SystemService.Evaluate(code.replace("\n", "\r\n"), 0, "Test", args)


def isolated(folder):
    """Use a fresh interactive B33 process. Exchange only its COM reference via a private temporary moniker."""
    import pythoncom
    import win32process
    env = Path(os.getenv("CATEnvName", r"D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt"))
    exe = Path(os.getenv("CATInstallPath", r"D:\Program Files\Dassault Systemes\B33\win_b64")) / "code/bin/CATSTART.exe"
    check(env.is_file() and exe.is_file(), (env, exe))
    token = folder / "F94_session.txt"
    token.write_text("F94", encoding="ascii")
    macro = folder / "F94_Handshake.CATScript"
    macro.write_bytes(('Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.5"\r\n'
                       'Sub CATMain()\r\nOn Error Resume Next\r\nDim bag\r\n'
                       'Set bag = GetObject(CATIA.SystemService.Environ("F94_SESSION_FILE"))\r\n'
                       'bag.Add "app", CATIA\r\nEnd Sub\r\n').encode("ascii"))
    broker = win32.Dispatch("Scripting.Dictionary")
    rot = pythoncom.GetRunningObjectTable()
    ticket = rot.Register(1, broker._oleobj_, pythoncom.CreateFileMoniker(str(token)))
    before = set(win32process.EnumProcesses())
    try:
        child = dict(clean_env(), F94_SESSION_FILE=str(token), F94_HOME=str(folder/"portable"),
                     __COMPAT_LAYER="RunAsInvoker")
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
        pid = win32process.GetWindowThreadProcessId(ev(app, 'Set Test=CreateObject("MSAPC.Apc.7.1")').hWnd)[1]
        check(pid not in before, "Refusing to use pre-existing session")
        print("Isolated CATIA", pid, folder, flush=True)
        return app, pid
    finally:
        rot.Revoke(ticket)
        broker.RemoveAll()




import re
import zipfile
import math
sys.path.insert(0, str(ROOT/"源码"))
import F94_FairingEngine as engine
import f94_long as rail
import numpy as np

RAW = Path(r"C:\Users\Chenxy\Desktop\新建文件夹\J08 K4.5 A SURFACE.CATPart")
REAL = "F94_J08_RoofRail_FrontRear.CATPart"
SYN = "F94_Synthetic_G3_Validation.CATPart"
MAIN = "F94_CurveFairing.CATScript"
MINDEV = "F94_CurveFairing_MinDeviation.CATScript"
ENTRIES = {"default":MAIN,"min-deviation":MINDEV}
TITLES = {"default":"F94  ·  行李架曲线拉弯光顺   v0.5",
          "min-deviation":"F94  ·  Curve Fairing (MinDeviation / v0.3)   v0.5"}
EXE = "runtime/F94_Engine/F94_Engine.exe"
ZIP = ROOT/"打包构建/F94_v0.5_免安装.zip"


def select(doc, *objects):
    sel = doc.Selection
    sel.Clear()
    for o in objects:
        sel.Add(o)
    return sel


def hide(doc, *objs, hidden=True):
    s = select(doc, *objs)
    s.VisProperties.SetShow(int(hidden))
    s.Clear()


def paste_wire(source, obj, target, group):
    source.Activate()
    s = select(source, obj)
    s.Copy()
    s.Clear()
    target.Activate()
    s = select(target, group)
    s.PasteSpecial("CATPrtResultWithOutLink")
    s.Clear()
    target.Part.Update()
    return group.HybridShapes.Item(group.HybridShapes.Count)


def draw(doc, group, obj, name, color):
    if group is not None:
        group.AppendHybridShape(obj)
    obj.Name = name
    doc.Part.UpdateObject(obj)
    s = select(doc, obj)
    s.VisProperties.SetRealColor(*color, 1)
    s.VisProperties.SetShow(0)
    s.Clear()
    return obj


def mark(doc, group, wire, name, length, reverse):
    p = doc.Part
    r = p.CreateReferenceFromObject(wire)
    draw(doc, None, wire, name, (230, 45, 55))
    for suffix, dist, rgb in (("_E", 0., (255, 192, 0)), ("_A", length, (30, 200, 140))):
        point = p.HybridShapeFactory.AddNewPointOnCurveFromDistance(r, float(dist), reverse)
        draw(doc, group, point, name+suffix, rgb)


def synthetic(kind):
    # Exact degree-elevated cubic y,z. Perturb only the first 18 mm span.
    parts = []
    for start, stop in [(0., 18.), (18., 420.)]:
        t = np.linspace(0., 1., 7)
        x = start+(stop-start)*t
        y = .00025*x**2+1.1e-7*x**3
        z = -.0002*x**2-8e-8*x**3
        if kind == "Rear":
            x, y = 420-x, y+100
        if kind == "Lip":
            y += 200
        if kind == "Fold":
            y += 300
        pts = np.linalg.solve(engine.basis(6, t), np.column_stack([x, y, z]))
        if not parts:
            pts[1, 1] += 14 if kind == "Lip" else .34
            pts[1, 2] -= .22
            if kind == "Fold":
                pts[1:4, 0] = [-18, -9, 3]
                pts[1:4, 1] += [4, 10, 5]
        parts.extend(pts[1:] if parts else pts)
    return np.array(parts)


def fixtures(app, folder):
    check(not any((BASE/f).exists() for f in (REAL, SYN)), "不覆盖只读基准件")
    initial = sha(RAW)
    shutil.copyfile(RAW, folder/"raw.CATPart")
    for name in (REAL, SYN):
        doc = (app.Documents.Open(str(folder/"raw.CATPart")) if name == REAL else app.Documents.Add("Part"))
        doc.Product.PartNumber = Path(name).stem
        p = doc.Part
        group = p.HybridBodies.Add()
        group.Name = "F94_Inputs"
        if name == REAL:
            sel = select(doc)
            sel.Search("Topology.CGMEdge,all")
            edges = []
            # Identify actual J08 edges by measurable length and endpoints, independent of tree order.
            spa = doc.GetWorkbench("SPAWorkbench")
            for i in range(1, sel.Count2+1):
                ref = sel.Item2(i).Reference
                length = spa.GetMeasurable(ref).Length
                for expected, label, dist, rev in [(396.19, "Front", 320, False), (391.83, "Rear", 300, True)]:
                    if abs(length-expected) < .02:
                        edges.append((ref, label, dist, rev))
            sel.Clear()
            check(sorted(a[1] for a in edges)==["Front", "Rear"], edges)
            for r, label, dist, rev in edges:
                obj = p.HybridShapeFactory.AddNewExtract(r)
                obj.PropagationType = 3
                group.AppendHybridShape(obj)
                p.UpdateObject(obj)
                c = paste_wire(doc, obj, doc, group)
                select(doc, obj).Delete()
                mark(doc, group, c, label, dist, rev)
            hide(doc, p.HybridBodies.Item(1))
        else:
            for label in ("Front", "Rear", "Lip", "Fold"):
                path = folder/(label+".stp")
                engine.step(path, synthetic(label), 6)
                app.Documents.Open(str(path))
                tmp = app.ActiveDocument
                check(tmp.Name != doc.Name, "STEP activation")
                c = paste_wire(tmp, tmp.Part.HybridBodies.Item(1).HybridShapes.Item(1), doc, group)
                tmp.Close()
                mark(doc, group, c, label, 310, False)
            draw(doc, group, p.HybridShapeFactory.AddNewPointCoord(123, -52, 30), "OffCurve", (240, 165, 10))
        hide(doc, p.OriginElements.PlaneXY, p.OriginElements.PlaneYZ, p.OriginElements.PlaneZX)
        p.InWorkObject = group
        p.Update()
        app.ActiveWindow.ActiveViewer.Reframe()
        doc.SaveAs(str(folder/name))
        doc.Close()
        print("基准件", name, sha(folder/name), flush=True)
    check(initial == sha(RAW), "原件哈希变化")
    for name in (REAL, SYN):
        shutil.copyfile(folder/name, BASE/name)
        (BASE/name).chmod(stat.S_IREAD)


def clean_env():
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("CONDA","PYTHON","VIRTUAL_ENV","F94_","TCL","TK_"))}
    env['PATH'] = os.pathsep.join([os.environ["SystemRoot"]+"\\System32", os.environ["SystemRoot"]])
    return env


def portable(folder):
    lib = folder/"portable"
    check(not lib.is_relative_to(ROOT.parents[1]), lib)
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(lib)
        archive = z.namelist()
    files = {MAIN:ROOT/"源码"/MAIN, MINDEV:ROOT/"源码"/MINDEV, engine.BRIDGE:ROOT/"源码"/engine.BRIDGE,
             EXE:ROOT/EXE, "README.md":ROOT/"README.md"}
    manifest = {p.relative_to(ROOT).as_posix():p for p in (ROOT/"runtime/F94_Engine").rglob("*") if p.is_file()}
    manifest.update(files)
    check(len(archive)==len(manifest) and set(archive)==set(manifest),"ZIP 目录不完整或含多余项")
    check([name for name in archive if name.lower().endswith(".exe")]==[EXE],"应只含单个引擎")
    fingerprints={name:sha(lib/name) for name in sorted(manifest)}
    check(all(fingerprints[name]==sha(path) for name,path in manifest.items()),"解压文件哈希不一致")
    for key, source in files.items():
        check(sha(source) == sha(lib/key), key)
        if key.endswith(".CATScript"):
            b = source.read_bytes()
            check(b.startswith(b'Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.5"\r\n')
                  and not re.search(rb"(?<!\r)\n|\r(?!\n)", b) and b.decode('gbk').encode('gbk')==b, key)
    proc = subprocess.run([str(lib/EXE),"--self-check"], cwd=lib, env=clean_env(), capture_output=True, timeout=30)
    check(proc.returncode==0, (proc.stdout,proc.stderr))
    info = json.loads(proc.stdout)
    check(info["ok"] and info["frozen"] and info["version"]=="v0.5" and Path(info["engine"])==lib/EXE
          and Path(info["bridge"]) == lib/engine.BRIDGE, info)
    check(info["profiles"]==list(ENTRIES),info)
    return dict(self_check=info, file_count=len(archive), manifest=fingerprints, path=clean_env()["PATH"], hashes={f:sha(p) for f,p in files.items()},
                zip_sha256=sha(ZIP), zip_bytes=ZIP.stat().st_size)


def native(app, folder):
    lib = folder/"portable"
    def run(script, func, *args):
        return app.SystemService.ExecuteScript(str(lib), 1, script, func, args)
    for f in [MAIN, MINDEV, engine.BRIDGE]:
        check(run(f, "Probe", "")=="v0.5",f)
    commands={}
    for profile,entry in ENTRIES.items():
        cmd = run(entry,"ResolveLaunchCommand",str(lib),False)
        check(cmd.startswith("OK|exe|") and str(lib/EXE) in cmd and f" --profile {profile} " in cmd,cmd)
        commands[profile]=cmd
    return commands


def inputs(doc, key):
    h = doc.Part.HybridBodies.Item("F94_Inputs").HybridShapes
    return [h.Item(key+s) for s in ("","_A","_E")]


def invoke(app, folder, doc, items, case, *flags, write=True, profile="default"):
    lib = folder/"portable"
    token = folder/(case+".txt")
    token.write_bytes(b'F94')
    result = folder/(case+".json")
    cmd = [str(lib/EXE),"--headless","--session",str(token),"--json",str(result),*(["--write"] if write else []), *flags]
    # Existing default invocations exercise the implicit profile. M7 requests both explicitly.
    if profile!="default" or case.startswith("M7_"):
        cmd.extend(["--profile",profile])
    print(case,profile,*flags,flush=True)
    proc = subprocess.Popen(cmd, cwd=lib, env=clean_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    status = app.SystemService.ExecuteScript(str(lib), 1, ENTRIES[profile], "ConnectSession", (str(token), doc, *items))
    check(status=="OK",status)
    stdout, stderr = proc.communicate(timeout=85)
    check(result.is_file(),(stdout,stderr,proc.returncode))
    r = json.loads(result.read_text(encoding="utf-8"))
    print(case, r.get("catia"), r.get("deviation"), r.get("error"), flush=True)
    check(proc.returncode == (0 if r["ok"] else 2), proc.returncode)
    if r["ok"]:
        check(r["profile"]==profile and r["version"]=="v0.5" and
              r["kernel"]==("v0.4" if profile=="default" else "v0.3"),case)
    return r


def properties(app, doc, obj):
    line = ev(app, """Set s=a0.Selection
s.Clear
s.Add a1
Set vis=s.VisProperties
k=vis.GetShow(v)
l=vis.GetRealColor(x,y,z)
b=vis.GetRealWidth(w)
s.Clear
Test=Join(Array(v,x,y,z,w),",")""", doc, obj)
    return list(map(int, line.split(",")))


def length(doc, obj):
    return doc.GetWorkbench("SPAWorkbench").GetMeasurable(doc.Part.CreateReferenceFromObject(obj)).Length


def xyz(app, doc, obj):
    value = ev(app, """Dim pt(2)
a0.GetWorkbench("SPAWorkbench").GetMeasurable(a0.Part.CreateReferenceFromObject(a1)).GetPoint pt
Test=Join(pt,",")""", doc, obj)
    return np.fromstring(value, sep=",")


def samples(app, doc, obj, n, start=0., stop=1.):
    text = ev(app, """Dim pt(2)
Set p=a0.Part
Set f=p.HybridShapeFactory
Set r=p.CreateReferenceFromObject(a1)
For i=0 To a2
    Set point=f.AddNewPointOnCurveFromPercent(r,a3+(a4-a3)*(i/a2),False)
    point.Compute
    point.GetCoordinates pt
    Test=Test & Join(pt,",") & ";"
Next""", doc, obj, n, float(start),float(stop))
    return np.fromstring(text.strip(";").replace(";",","), sep=",").reshape(n+1,3)


def inspect_step(app, doc, obj, path, n):
    part = app.Documents.Add("Part")
    try:
        c = paste_wire(doc, obj, part, part.Part.HybridBodies.Add())
        check(abs(length(part,c)-length(doc,obj)) < .001, "wire length")
        part.ExportData(str(path), "stp")
    finally:
        part.Close()
        doc.Activate()
    raw = re.sub(r"\s+", "", path.read_text(encoding="latin1"))
    curves = re.findall(r"=B_SPLINE_CURVE_WITH_KNOTS\('[^']*',(\d+),\(([^)]+)\),[^,]+,[^,]+,[^,]+,\(([^)]+)\),\(([^)]+)\)",raw)
    check(len(curves)==1,curves)
    degree, ids, mult, knots = curves[0]
    check(int(degree)==n and len(ids.split(','))==n+1 and mult==f"{n+1},{n+1}" and len(knots.split(','))==2, curves)
    points = dict(re.findall(r"(#\d+)=CARTESIAN_POINT\('[^']*',\(([^)]+)\)\)", raw))
    poles = np.array([[float(x) for x in points[idx].split(",")] for idx in ids.split(",")])
    return poles, dict(degree=n, count=n+1, multiplicities=mult, knots=knots, sha256=sha(path))


def tree_check(app, doc, index, extrapol=False, profile="default"):
    p = doc.Part
    prefix = "F94" if profile=="default" else "F94_MinDeviation"
    label = "F94_曲线光顺结果" if profile=="default" else "F94_MinDeviation_结果"
    group = p.HybridBodies.Item(f"{label}_{index}")
    h = group.HybridShapes
    check(h.Count==2+int(extrapol) and group.HybridBodies.Count==1,"输出数量")
    blue, joined = h.Item(f"{prefix}_新光顺曲线_{index}"), h.Item(f"{prefix}_接合整线_{index}")
    inner = group.HybridBodies.Item("F94_内部参考")
    kept = inner.HybridShapes.Item(1)
    vis = properties(app,doc,blue)
    check(vis==[0,0,112,255,2] and properties(app,doc,joined)[0]==0,vis)
    check(inner.HybridShapes.Count==1+int(extrapol) and properties(app,doc,inner)[0]==1,"Split 可见性")
    params = ev(app, """Test=TypeName(a0)&"|"&TypeName(a1)&"|"&TypeName(a2)&"|"&CInt(a1.GetConnex())&"|"&CInt(a1.GetTangencyContinuity())&"|"&a1.GetDeviation()""", blue,joined,kept)
    check("CurveExplicit" in params and "Assemble" in params and "Split" in params and params.endswith("|-1|-1|0.001"),params)
    metrics = dict(group=group.Name,blue_name=blue.Name,join_name=joined.Name,inner_name=inner.Name,
                   blue=length(doc,blue), join=length(doc,joined), kept=length(doc,kept), flags=params, blue_style=vis)
    metrics["join_error"] = abs(metrics["join"]-metrics["blue"]-metrics["kept"])
    check(metrics["join_error"] < .01 and all(p.IsUpToDate(o) for o in (blue,kept,joined)),metrics)
    if extrapol:
        ex = h.Item(f"{prefix}_端部曲率延伸检查_{index}")
        metrics["extrapol"] = dict(continuity=ex.ContinuityType, length=length(doc, ex), style=properties(app,doc,ex))
        check(ex.ContinuityType==1 and p.IsUpToDate(ex) and metrics["extrapol"]["style"][:4]==[0,255,200,0], metrics)
    return blue, kept, metrics


def audit(app, doc, folder, case, r, key, geometry=None):
    """No bridge calls. Query actual geometry and re-export only the pasted datum."""
    n = r["degree"]
    idx = int(r["catia"]["index"])
    blue, kept, metrics = tree_check(app,doc,idx,r["extension"]>0,r["profile"])
    orig, a, ep = geometry or inputs(doc,key)
    x0, a0 = xyz(app,doc,ep), xyz(app,doc,a)
    check((a0[0]-x0[0])*(1 if key=="Front" else -1)>0, "方向")
    poles, exported = inspect_step(app,doc,blue,folder/(case+"_blue.stp"),n)
    if np.linalg.norm(poles[0]-x0)>np.linalg.norm(poles[-1]-x0):
        poles = poles[::-1]
    pole_delta = float(np.linalg.norm(poles-r["poles"],axis=1).max())
    check(pole_delta<.0001,pole_delta)
    measured = samples(app,doc,blue,160)
    if np.linalg.norm(measured[0]-x0)>np.linalg.norm(measured[-1]-x0):
        measured = measured[::-1]
    long_rail = case.startswith(("M6_","M7_"))
    if long_rail:
        ends = samples(app,doc,kept,1)
        reverse = np.linalg.norm(ends[0]-a0)>np.linalg.norm(ends[1]-a0)
        window = 36./metrics["kept"]
        keep = samples(app,doc,kept,90,1.,1.-window) if reverse else samples(app,doc,kept,90,0.,window)
    else:
        keep = samples(app,doc,kept,90)
    if np.linalg.norm(keep[0]-a0)>np.linalg.norm(keep[-1]-a0):
        keep = keep[::-1]
    # Independent one-sided fit on the actual retained split, not on the solver samples.
    # The remote boundary vertex of a trimmed surface can be off its support by CATIA tolerance.
    keep = keep[:-1]
    x = keep[:,0]-keep[0,0]
    coeff = np.polynomial.polynomial.polyfit(x/x[-1],keep[:,1:]-keep[0,1:],7)
    jet = coeff[1:4]*(np.array([1.,2.,6.])/x[-1]**np.arange(1,4))[:,None]
    c = engine.continuity(poles,np.array([x0,a0]),jet)
    c["endpoint"] = float(np.linalg.norm(measured[0]-x0))
    c["G0"] = float(max(np.linalg.norm(measured[-1]-a0),np.linalg.norm(measured[-1]-keep[0])))
    check(c["endpoint"]<.001 and c["G0"]<.001 and c["G1_deg"]<.05 and max(c["G2_relative"])<.02,c)
    check(max(c["G3_abs"]) < 1e-7, c)
    dense = engine.matrix(n,3201)@poles
    diff = float(np.linalg.norm(engine.nearest(measured,dense),axis=1).max())
    check(diff<.001,diff)
    opt = dict(radius=np.array(r["radius"]),rate=r["max_dkds"] or np.inf,extrema=r["extrema"],sign=np.array(r["sign"]))
    k,dk = engine.comb(poles,4001)
    check(engine.valid(k,dk,opt).all(),engine.describe(k,dk)["XY"]["extrema"])
    diag = engine.describe(k,dk)
    for plane in ("XY","ZX"):
        diag[plane].pop("comb")
    extra = {}
    if case.startswith("M6_"):
        fourth = coeff[4]*24/x[-1]**4
        extra["transition"] = rail.compare(sys.modules[__name__],key,r,poles,jet,fourth,np.sign(x[-1]))
        compare = extra["transition"]
        now, old = compare["current"],compare["v03"]
        check(r["version"]=="v0.5" and r["zero_terrace"] and r["deviation"]["max_mm"]<1.,case)
        for j,plane in enumerate(engine.PLANES):
            a = r["after"][plane]
            check(now["comb_inf"][j]<=now["ext"][j]<=1 and a["ext"]==now["ext"][j]
                  and a["e_terrace"]==0 and not a["slope_collapse"],(case,plane,now))
        if case in ("M6_RB","M6_RF"):
            check(now["ext"][0]==now["comb_inf"][0]==0,(case,now))
            slope = now["xy_slope"]
            check(slope["drop_100"]<10 and slope["recovery_100"]<10
                  and slope["max_rebound_step"]<=1e-14,(case,slope))
            check(r["after"]["XY"]["g4_jump"]<1e-17 and now["g4_jump"][0]<1e-12,now)
        if case=="M6_RB":
            check(n==5 and r["deviation"]["max_mm"]<=.825 and old["xy_slope"]["drop_100"]>=10,case)
            check(now["max_dkds"][0]*3.8<=old["max_dkds"][0]
                  and now["max_d2kds2"][0]*10<=old["max_d2kds2"][0],(now,old))
        if case=="M6_FB":
            check(n==6 and now["ext"][0]==now["comb_inf"][0]==1,case)
    if long_rail:
        check(max(c["G3_abs"]) < 3e-8 and engine.valid(*engine.critical_grid(poles),opt).all(),case)
    native = samples(app,doc,orig,1800 if long_rail else 600)
    if np.linalg.norm(native[-1]-x0)<np.linalg.norm(native[0]-x0):
        native = native[::-1]
    seg = np.argmin(np.linalg.norm(native-a0,axis=1))
    if np.dot(native[seg]-a0,native[seg+1]-native[seg-1])>0:
        seg -= 1
    q = np.vstack([native[:seg+1],a0])
    # Refine the original polyline, retaining the nonuniform final arc interval.
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(q,axis=0),axis=1))]
    u = np.linspace(0.,arc[-1],3201)
    original = np.stack([np.interp(u,arc,col) for col in q.T],axis=1)
    dev = engine.deviation(original,dense)
    if case in ("M6_FB","M6_RB"):
        check(abs(dev["max_mm"]-{"M6_FB":.969601,"M6_RB":.811424}[case])<.001,case)
    if long_rail:
        check(dev["max_mm"]<1. and (case!="M6_RB" or dev["max_mm"]<=.825),dev)
    check(dev["max_mm"]<=r["target"] and abs(dev['max_mm']-r['deviation']['max_mm'])<(.002 if case in ('M1','M2') else .035),dev)
    return dict(tree=metrics, export=exported, pole_delta=pole_delta, geometry_delta=diff,
                continuity=c, projections=diag, deviation=dev, retained_fit=jet.tolist(),**extra)


def capture(app, doc, key, folder, case, phase):
    from PIL import Image, ImageStat
    doc.Activate()
    app.RefreshDisplay = True
    select(doc)
    other = inputs(doc, "Rear" if key=="Front" else "Front")
    shell = doc.Part.HybridBodies.Item(1)
    # View changes are made on a disposable copy and restored before saving.
    try:
        for detail in (False, True):
            hide(doc, shell, hidden=detail)
            hide(doc, *other, hidden=detail)
            ev(app, """CATIA.ActiveWindow.Layout=1
Set v=CATIA.ActiveWindow.ActiveViewer
Set vp=v.Viewpoint3D
vp.ProjectionMode=1
vp.PutSightDirection Array(-0.16,0.84,-0.52)
vp.PutUpDirection Array(-0.10,0.506,0.84815)
v.Viewpoint3D=vp
v.RenderingMode=1
v.Reframe
Set vp=v.Viewpoint3D
vp.Zoom=vp.Zoom*1.62
v.Viewpoint3D=vp
v.Update
Test=vp.Zoom""")
            v = app.ActiveWindow.ActiveViewer
            time.sleep(.22)
            path = folder/(case+"_"+phase+("_detail" if detail else "_overall")+".jpg")
            v.CaptureToFile(5, str(path))
            with Image.open(path) as img:
                check(img.width>500 and img.height>350 and max(ImageStat.Stat(img).stddev)>2, img.size)
    finally:
        hide(doc,shell)
        hide(doc,*other,hidden=False)
        app.ActiveWindow.ActiveViewer.Reframe()


def signature(app, doc, key):
    c, a, ep = inputs(doc,key)
    return (c.Name, length(doc,c),properties(app, doc,c),xyz(app,doc,a).tolist(),xyz(app,doc,ep).tolist())


def surface_inputs(app,d):
    sel = select(d)
    sel.Search("Topology.CGMEdge,all")
    spa = d.GetWorkbench("SPAWorkbench")
    edges = [sel.Item2(i).Value for i in range(1,sel.Count2+1)
             if abs(spa.GetMeasurable(sel.Item2(i).Reference).Length-396.19)<.01]
    edge = next(o for o in edges if ev(app,"Test=TypeName(a0)",o)=="TriDimFeatEdge")
    sel.Clear()
    sel.Search("Topology.CGMVertex,all")
    v = ev(app, """Dim pt(2)
Set s=a0.Selection
For i=1 To s.Count2
    a0.GetWorkbench("SPAWorkbench").GetMeasurable(s.Item2(i).Reference).GetPoint pt
    If Abs(pt(0)-2831.72356)<0.001 And InStr(TypeName(s.Item2(i).Value),"TriDim")>0 Then
        Set Test=s.Item2(i).Value
        Exit For
    End If
Next""",d)
    sel.Clear()
    return edge,v


def window_owner(hwnd):
    import win32process
    return win32process.GetWindowThreadProcessId(hwnd)[1]


def windows(pid):
    import win32gui
    result = []
    def visit(h, _):
        if window_owner(h)==pid and win32gui.IsWindowVisible(h):
            result.append(h)
    win32gui.EnumWindows(visit,None)
    return result


def status_text(frame):
    """Read only the private B33 status bar, including text owned by another process."""
    import ctypes
    import win32gui as gui
    bars = []
    def visit(h, _):
        if gui.GetClassName(h)=="msctls_statusbar32" and gui.IsWindowVisible(h):
            bars.append(h)
    gui.EnumChildWindows(frame,visit,None)
    result=[]
    for h in bars:
        text=ctypes.create_unicode_buffer(1024)
        ctypes.windll.user32.SendMessageTimeoutW(ctypes.c_void_p(h),13,len(text),text,2,150,None)
        result.append(text.value)
    return " ".join(result)


def guarded_pick(frame, pid, prompt, action):
    """Observe the modal loop independently. Never synthesize global keyboard input."""
    import threading
    import win32con as wc
    import win32gui as gui
    check(window_owner(frame)==pid,"CATIA PID changed")
    state={"prompt":None,"escape":False,"errors":[],"frame":frame}
    stop=threading.Event()
    def watch():
        started=time.monotonic()
        try:
            while not stop.is_set():
                check(window_owner(frame)==pid,"会话窗口变化")
                for h in windows(pid):
                    title=gui.GetWindowText(h)
                    if "CATScriptErrorMessages" in title or "ScriptingERR" in title:
                        state["errors"].append(title)
                        if window_owner(h)==pid:
                            gui.PostMessage(h,wc.WM_CLOSE,0,0)
                        return
                text=status_text(frame)
                if prompt in text or time.monotonic()-started>8:
                    state["prompt"]=text
                    check(window_owner(frame)==pid,"拒绝向非测试窗口发送 Esc")
                    gui.PostMessage(frame,wc.WM_KEYDOWN,wc.VK_ESCAPE,0x00010001)
                    gui.PostMessage(frame,wc.WM_KEYUP,wc.VK_ESCAPE,0xc0010001)
                    state["escape"]=True
                    if stop.wait(.8):
                        return
                stop.wait(.05)
        except Exception as exc:
            state["errors"].append(str(exc))
    thread=threading.Thread(target=watch,daemon=True)
    thread.start()
    try:
        ret=action()
    finally:
        stop.set()
        thread.join(2)
    check(not thread.is_alive() and not state["errors"],state)
    return ret,state


def panel_test(app,doc,folder,pid,items,profile):
    """Verify exact child image, visible top-level window, foreground, topmost release and clean close."""
    import psutil
    import win32gui as gui
    import win32con as wc
    lib=folder/"portable"
    expected=lib/EXE
    parent=psutil.Process(pid)
    previous={p.pid for p in parent.children()}
    check(select(doc,*items).Count2==3,"未能预选三个对象")
    app.SystemService.ExecuteScript(str(lib),1,ENTRIES[profile],"CATMain",())
    deadline=time.monotonic()+50
    proc=None
    handle=None
    meta={}
    try:
        while time.monotonic()<deadline:
            if proc is None:
                for child in parent.children():
                    if child.pid not in previous and Path(child.exe())==expected:
                        proc=child
                        break
            if proc is not None:
                check(proc.is_running(),"面板出现前引擎已退出")
                for h in windows(proc.pid):
                    title=gui.GetWindowText(h)
                    if gui.GetClassName(h)=="TkTopLevel" and "F94" in title and engine.VERSION in title:
                        handle=h
                        break
                if handle:
                    break
            time.sleep(.04)
        check(handle is not None,"未显示 v0.5 面板")
        path=proc.environ()["PATH"]
        check(not re.search("python|anaconda|[.]venv",path,re.I),path)
        foreground=False
        topmost=False
        for _ in range(25):
            check(window_owner(handle)==proc.pid and gui.IsWindowVisible(handle), "面板不可见")
            foreground |= gui.GetForegroundWindow()==handle
            topmost |= bool(gui.GetWindowLong(handle,wc.GWL_EXSTYLE)&wc.WS_EX_TOPMOST)
            time.sleep(.05)
        x,y,x1,y1=gui.GetWindowRect(handle)
        released=not bool(gui.GetWindowLong(handle,wc.GWL_EXSTYLE)&wc.WS_EX_TOPMOST)
        meta=dict(pid=proc.pid,parent=pid,exe=proc.exe(),path=path,hwnd=handle,
                  title=gui.GetWindowText(handle),width=x1-x,height=y1-y,visible=bool(gui.IsWindowVisible(handle)),
                  foreground=foreground,topmost=topmost,released=released)
        check(meta["title"]==TITLES[profile],meta)
        command=proc.cmdline()
        check(command[command.index("--profile")+1]==profile,command)
        meta["profile"]=profile
        check(meta["visible"] and x1-x>400 and y1-y>250 and topmost and released and foreground,meta)
    finally:
        if handle and gui.IsWindow(handle) and window_owner(handle)==proc.pid:
            gui.PostMessage(handle,wc.WM_CLOSE,0,0)
            meta["exit_code"]=proc.wait(15)
            check(not proc.is_running() and not gui.IsWindow(handle) and meta["exit_code"]==0,meta)
    check(doc.Saved and doc.Selection.Count2==0,"关闭面板后输入状态发生改变")
    return meta


def make_join(app,doc):
    p=doc.Part
    base,anchor,ep=inputs(doc,"Front")
    group=p.HybridBodies.Add()
    group.Name="F94_M5_Inputs"
    p.InWorkObject=group
    f=p.HybridShapeFactory
    ref=p.CreateReferenceFromObject
    def add(obj,name):
        group.AppendHybridShape(obj)
        obj.Name=name
        p.UpdateObject(obj)
        return obj
    ext_pt=add(f.AddNewPointCoord(2815.6,574.36,1576.95),"M5_End")
    lead=add(f.AddNewLinePtPt(ref(ext_pt),ref(ep)),"M5_Lead")
    curve=f.AddNewJoin(ref(lead),ref(base))
    curve.SetConnex(True)
    curve.SetSimplify(False)
    curve.SetDeviation(.001)
    add(curve,"M5_Join")
    ext=add(f.AddNewExtremum(ref(curve),f.AddNewDirectionByCoord(1.,0.,0.),0),"M5_Extremum")
    p.Update()
    hide(doc,lead,ext_pt,ext)
    return curve,ep,ext


def wire_vertices(app,doc,curve):
    sel=select(doc,curve)
    sel.Search("Topology.CGMVertex,sel")
    values=[sel.Item2(i).Value for i in range(1,sel.Count2+1)]
    info=ev(app,"""Dim pt(2)
Set s=a0.Selection
For i=1 To s.Count2
    a0.GetWorkbench("SPAWorkbench").GetMeasurable(s.Item2(i).Reference).GetPoint pt
    Test=Test & TypeName(s.Item2(i).Value) & "|" & Join(pt,",") & ";"
Next""",doc)
    sel.Clear()
    data=[(name,[float(x) for x in pt.split(",")]) for name,pt in
          (row.split("|") for row in info.rstrip(";").split(";"))]
    check(len(data)==3 and sum(t.startswith("NotWireBoundary") for t,_ in data)==1,data)
    idx=min(range(len(data)),key=lambda i:data[i][1][0])
    check(data[idx][0].startswith("ZeroDimFeatVertex") and abs(data[idx][1][0]-2815.6)<.001,data)
    return values[idx],data


def interaction(app,folder,pid,doc,done,profile):
    suffix = "" if profile=="default" else "_MinDev"
    lib=folder/"portable"
    frame=ev(app,'Set Test=CreateObject("MSAPC.Apc.7.1")').hWnd
    check(window_owner(frame)==pid,"未匹配隔离进程")
    def run(name):
        return app.SystemService.ExecuteScript(str(lib),1,ENTRIES[profile],name,())
    cf,pf=run("CurveFilters"),run("PointFilters")
    check(tuple(cf)==("MonoDim","Edge") and tuple(pf)==("Point","ZeroDim","Vertex"),(cf,pf))
    hide(doc,doc.Part.HybridBodies.Item(1),hidden=False)
    make_join(app,doc)
    doc.Save()
    doc.Activate()
    group=doc.Part.HybridBodies.Item("F94_M5_Inputs")
    curve=group.HybridShapes.Item("M5_Join")
    extremum=group.HybridShapes.Item("M5_Extremum")
    vertex,vertices=wire_vertices(app,doc,curve)
    c,a,ep=inputs(doc,"Front")
    edge,surface_vertex=surface_inputs(app,doc)
    surface=doc.Part.HybridBodies.Item(1).HybridShapes.Item("OPEN_SHELL #41")
    def snapshot():
        return (doc.Saved,doc.Part.HybridBodies.Count,doc.Part.Parameters.Count,group.HybridShapes.Count,
                length(doc,curve),signature(app,doc,"Front"),sha(Path(doc.FullName)))
    original=snapshot()
    check(original[0],"测试副本未保存")
    tests={}
    def pick(name,obj,filters,expected):
        check(select(doc,obj).Count2==1,name)
        prompt="F94-I1-"+name
        def action():
            # B33 Evaluate cannot marshal a nested Python SAFEARRAY. Split the exact macro values in VB.
            return ev(app,"""Dim sel
Set sel=CATIA.ActiveDocument.Selection
filters=Split(a0,"|")
status=sel.SelectElement2(filters,a1,True)
Test=status
If status="Normal" Then Test=Test & "|" & TypeName(sel.Item2(1).Value) & "|" & sel.Item2(1).Type""",
                      "|".join(filters),prompt)
        reply,guard=guarded_pick(frame,pid,prompt,action)
        pieces=reply.split("|")
        item=None
        if expected:
            check(pieces[0]=="Normal" and pieces[1]==expected and not guard["escape"],(name,reply,guard))
            item=doc.Selection.Item2(1).Value
        else:
            check(reply=="Cancel" and guard["escape"] and prompt in guard["prompt"],(reply,guard))
        doc.Selection.Clear()
        tests[name]=dict(result=pieces[0],object_type=pieces[1] if expected else "HybridShapeSurfaceExplicit",
                         matched=pieces[2] if expected else None,guard=guard)
        return item

    pick("Front",c,cf,"HybridShapeCurveExplicit")
    whole=pick("Join",curve,cf,"HybridShapeAssemble")
    selected_edge=pick("SurfaceEdge",edge,cf,"TriDimFeatEdge")
    anchor=pick("Front_A",a,pf,"HybridShapePointOnCurve")
    pick("Extremum",extremum,pf,"HybridShapeExtremum")
    endpoint=pick("JoinVertex",vertex,pf,"ZeroDimFeatVertexOrWireBoundaryMonoDimFeatVertex")
    selected_vertex=pick("SurfaceVertex",surface_vertex,pf,"TriDimFeatVertexOrBiDimFeatVertex")
    pick("SurfaceRejected",surface,cf,None)
    check(snapshot()==original,"I1 改动文档")
    check(tests["Join"]["matched"]=="MonoDim" and tests["Extremum"]["matched"]=="ZeroDim",tests)
    check(all(tests[k]["matched"]=="Vertex" for k in ("JoinVertex","SurfaceVertex")),tests)
    done("I1"+suffix,dict(entry=ENTRIES[profile],curve=cf,point=pf,tests=tests,unchanged=True))

    select(doc)
    check(doc.Selection.Count2==0 and "1/3" not in status_text(frame),"I2 初始状态")
    _,esc=guarded_pick(frame,pid,"1/3",lambda: run("CATMain"))
    check(esc["escape"] and "1/3" in esc["prompt"] and doc.Selection.Count2==0 and snapshot()==original,esc)
    done("I2"+suffix,dict(entry=ENTRIES[profile],**esc,unchanged=True))

    panels={}
    for label,items in [("Front",[c,a,ep]),("SurfaceEdge",[selected_edge,anchor,selected_vertex])]:
        panels[label]=panel_test(app,doc,folder,pid,items,profile)
        check(snapshot()==original,"I3 关闭后文档改变")
        print("I3",label,panels[label],flush=True)
    done("I3"+suffix,dict(entry=ENTRIES[profile],panels=panels,unchanged=True))

    if profile!="default":
        doc.Close()
        return
    capture(app,doc,"Front",folder,"M5","Before")
    # Reuse the actual SelectElement2 values, long after Clear and the two interactive launches.
    r=invoke(app,folder,doc,[whole,anchor,endpoint],"M5")
    check(r["ok"] and r.get("catia",{}).get("index")==1,r.get("error"))
    check(original[4]==length(doc,curve) and original[5]==signature(app,doc,"Front"),"M5 输入变化")
    r["vertices"]=vertices
    r["input_length"]=original[4]
    r["source_unchanged"]=True
    hide(doc,doc.Part.HybridBodies.Item(1))
    doc.Part.Update()
    capture(app,doc,"Front",folder,"M5","After")
    result=folder/"M5_After.CATPart"
    doc.SaveAs(str(result))
    doc.Close()
    doc=app.Documents.Open(str(result))
    doc.Part.Update()
    curve=doc.Part.HybridBodies.Item("F94_M5_Inputs").HybridShapes.Item("M5_Join")
    _,points=wire_vertices(app,doc,curve)
    check(points==vertices and abs(length(doc,curve)-original[4])<1e-6,"M5 重开后顶点或长度变化")
    anchor=inputs(doc,"Front")[1]
    ep=doc.Part.HybridBodies.Item("F94_M5_Inputs").HybridShapes.Item("M5_End")
    r["audit"]=audit(app,doc,folder,"M5",r,"Front",(curve,anchor,ep))
    doc.Close()
    done("M5",r)


def test_cases(app,folder,record):
    def open_copy(name, prefix):
        path = folder/(prefix+"_"+name)
        shutil.copyfile(BASE/name,path)
        check(sha(path)==sha(BASE/name),name)
        return app.Documents.Open(str(path))
    def done(case, result):
        record[case]=result
        (folder/"progress.json").write_text(json.dumps(record, ensure_ascii=False,indent=2), encoding="utf-8")
        print(case,"PASS",flush=True)
    for profile in ENTRIES:
        interaction(app,folder,record["pid"],open_copy(REAL,"Interactive_"+profile),done,profile)
    for case,key in [("M1","Front"),("M2","Rear")]:
        d = open_copy(REAL,case)
        before = signature(app,d,key)
        capture(app,d,key,folder,case,"Before")
        r = invoke(app,folder,d,inputs(d,key),case)
        check(r["ok"] and "catia" in r and r["catia"]["index"]==1,r.get("error"))
        check(before==signature(app,d,key),"源几何变化")
        check(d.Part.HybridBodies.Count==3, "多余结果集")
        d.Part.Update()
        capture(app,d,key,folder,case,"After")
        out = folder/(case+"_After.CATPart")
        d.SaveAs(str(out))
        d.Close()
        d = app.Documents.Open(str(out))
        d.Part.Update()
        r['audit']=audit(app,d,folder,case,r,key)
        r['source_unchanged']=before==signature(app,d,key)
        check(r['source_unchanged'],key)
        d.Close()
        done(case,r)
    d = open_copy(SYN,"M3")
    runs = [("M3_5","Front",["--degree","5","--extrema","0","--max-dkds","2e-5",
                              "--radius","300","400","--output-extrapol"]),
            ("M3_6","Rear",["--degree","6","--extrema","0"]),
            ("M3_auto","Front",[])]
    sig = [signature(app,d,k) for k in ("Front","Rear")]
    outputs = []
    for idx,(case,key,flags) in enumerate(runs,1):
        r = invoke(app,folder,d,inputs(d,key),case,*flags)
        check(r["ok"] and "catia" in r and r["catia"]["index"]==idx,r.get("error"))
        if idx<3:
            check(r["degree"]==idx+4 and r["extrema"]==0,case)
        else:
            check(len(r["best_by_degree"])==2,case)
        if idx==1:
            check(r["radius"]==[300,400] and r["max_dkds"]==2e-5 and r["extension"]==100,case)
        check(r['before']['XY']['min_radius']<250 and r['before']['XY']['reversals']>0,"急弯样件")
        tree_check(app,d,idx,idx==1)
        outputs.append(r)
    d.Part.Update()
    out = folder/"M3_After.CATPart"
    d.SaveAs(str(out))
    d.Close()
    d = app.Documents.Open(str(out))
    d.Part.Update()
    check(d.Part.HybridBodies.Count==5 and sig==[signature(app,d,k) for k in ("Front","Rear")],"M3 源几何或编号")
    for idx,((case,key,_),r) in enumerate(zip(runs,outputs),1):
        r['audit']=audit(app,d,folder,case,r,key)
        r['source_unchanged']=True
        done(case,r)
    d.Close()
    d = open_copy(SYN,"M4")
    def fingerprint():
        return [d.Saved, d.Part.HybridBodies.Count, d.Part.Parameters.Count,
                d.Part.HybridBodies.Item("F94_Inputs").HybridShapes.Count,signature(app,d,"Front")]
    original = fingerprint()
    check(original[0],"初始文档非 Saved")
    r = invoke(app,folder,d,inputs(d,"Lip"),"M4_Lip")
    check(r["ok"] and r["exceeds_target_dev"] and "catia" not in r and r["deviation"]["max_mm"]>1 and
          r["bottleneck"] and all(a["reversals"]==0 and a["min_radius"]>=250 and a["extrema"]<=1 for a in r["after"].values()),"唇边保护")
    check(original==fingerprint(),"超差写入")
    done("M4_Lip",r)
    bad = {}
    c,a,ep = inputs(d,"Front")
    off = d.Part.HybridBodies.Item("F94_Inputs").HybridShapes.Item("OffCurve")
    for case, items, expect, flags in [
        ("NonCurve",[a,a,ep],"开放线框",[]),("OffCurve",[c,off,ep],"不在",[]),
        ("NotEndpoint",[c,a,a],"起点",[]),("Coincident",[c,ep,ep],"重合",[]),
        ("Fold",inputs(d,"Fold"),"折返",[]),("Rate",[c,a,ep],"硬约束",["--max-dkds","1e-10"]),
        ("RadiusXY",[c,a,ep],"硬约束",["--radius","1000000","250"]),
        ("RadiusZX",[c,a,ep],"硬约束",["--radius","250","1000000"])]:
        res = invoke(app,folder,d,items,case,*flags)
        check(not res["ok"] and expect in res["error"] and original==fingerprint(),res.get("error"))
        bad[case]=dict(error=res["error"],saved=d.Saved,unchanged=True,flags=flags)
    product = app.Documents.Add("Product")
    prev = (product.Saved,product.Product.Products.Count)
    res = invoke(app,folder,product,[c,a,ep],"Product")
    check(not res["ok"] and "不是 CATPart" in res["error"] and prev==(product.Saved,product.Product.Products.Count),res)
    bad["Product"]=dict(error=res["error"],unchanged=True)
    product.Close()
    check(original==fingerprint(),"负向用例改模")
    d.Close()
    done("M4_errors",bad)

    # Native topology, not the explicit inputs. Use the existing A on the corresponding edge.
    d = open_copy(REAL,"Edge")
    hide(d, d.Part.HybridBodies.Item(1), hidden=False)
    edge,v=surface_inputs(app,d)
    result=invoke(app,folder,d,[edge,inputs(d,"Front")[1],v],"Edge")
    check(result["ok"] and result["catia"]["endpoint"]<.001,"边线与顶点")
    tree_check(app,d,1)
    d.Close()
    done("Edge",result)
    rail.run(sys.modules[__name__],app,folder,open_copy,done)
    dual_compare(app,folder,open_copy,done,record)


def dual_compare(app,folder,open_copy,done,record):
    """Run both explicit profiles on identical inputs, then audit four independent trees after reopen."""
    baseline=json.loads((HERE/"M6_v03.json").read_text(encoding="utf8"))
    doc=open_copy(rail.LONG,"M7")
    def signature_full():
        return [(length(doc,curve),xyz(app,doc,a).tolist(),xyz(app,doc,e).tolist())
                for curve,a,e in (rail.full_inputs(doc,k) for k in rail.DIST)]
    original=signature_full()
    initial=doc.Part.HybridBodies.Count
    capture(app,doc,"Front",folder,"M7_DualCompare","Before")
    outputs=[]
    for idx,key in enumerate(rail.DIST,1):
        ref="M6_"+key[0]+"B"
        inputs_full=rail.full_inputs(doc,key)
        for profile in ENTRIES:
            classic=profile=="min-deviation"
            case="M7_"+key[0]+"B_"+("MinDev" if classic else "Default")
            r=invoke(app,folder,doc,inputs_full,case,profile=profile)
            check(r["ok"] and r.get("catia",{}).get("index")==idx,(case,r.get("error"),r.get("bottleneck")))
            expected=baseline[ref] if classic else record[ref]
            check(r["poles"]==expected["poles"] and r["degree"]==expected["degree"],case+" 内核漂移")
            check(r["samples"]==record[ref]["samples"] and r["retained"]==record[ref]["retained"],case+" 输入差异")
            check(r["style"]=="balanced" and r["spans"]==1 and not r["exceeds_target_dev"],case)
            check(abs(r["catia"]["kept"]+rail.DIST[key]-original[0][0])<.001,case)
            tree_check(app,doc,idx,False,profile)
            r.update(span_mm=rail.DIST[key],full_length=original[0][0],reference=ref,identical_poles=True)
            outputs.append((case,key,r))
    doc.Part.Update()
    check(doc.Part.HybridBodies.Count==initial+4 and original==signature_full(),"M7 数量或输入变化")
    capture(app,doc,"Front",folder,"M7_DualCompare","After")
    dst=folder/"M7_DualCompare_After.CATPart"
    doc.SaveAs(str(dst))
    doc.Close()
    doc=app.Documents.Open(str(dst))
    doc.Part.Update()
    check(doc.Part.HybridBodies.Count==initial+4 and original==signature_full(),"M7 重开异常")
    groups=[]
    for case,key,r in outputs:
        a=audit(app,doc,folder,case,r,key,rail.full_inputs(doc,key))
        groups.append(a["tree"]["group"])
        ref=r["reference"]
        if r["profile"]=="min-deviation":
            expected=baseline[ref]["deviation"]["max_mm"]
            check(r["degree"]==6 and a["export"]["multiplicities"]=="7,7",case)
            check(all(row["reversals"]==0 and row["min_radius"]>=250
                      for row in a["projections"].values()),case)
        else:
            expected=record[ref]["audit"]["deviation"]["max_mm"]
        delta=abs(expected-a["deviation"]["max_mm"])
        check(delta<.001,(case,expected,a["deviation"]["max_mm"]))
        r.update(audit=a,reference_max=expected,reference_delta=delta,source_unchanged=True)
        done(case,r)
    check(len(set(groups))==4,groups)
    doc.Close()

    # Check optional naming and hidden support on a separate disposable part.
    doc=open_copy(SYN,"M7_extension")
    ext=invoke(app,folder,doc,inputs(doc,"Front"),"M7_ext","--output-extrapol",profile="min-deviation")
    check(ext.get("catia",{}).get("index")==1 and ext["extension"]==100,ext.get("error"))
    _,_,tree=tree_check(app,doc,1,True,"min-deviation")
    doc.Close()
    done("M7_MinDev",dict(groups=groups,reopened=True,extension=tree,part=dst.name))


def worker(folder, create=False):
    import win32process
    files=[BASE/REAL, BASE/SYN, BASE/rail.LONG]
    if not create:
        check(all(not f.stat().st_mode & stat.S_IWRITE for f in files), "样件应为只读")
        record=dict(date=dt.datetime.now().isoformat(timespec='seconds'),version="v0.5",environment="V5-6R2023 B33 SP4",
                    folder=str(folder),inputs={f.name:sha(f) for f in files},V0=portable(folder))
    app,pid=isolated(folder)
    check(app.Visible and not app.Documents.Count,"非空会话")
    try:
        check((app.SystemConfiguration.Release,app.SystemConfiguration.ServicePack)==(33,4),"B33 SP4")
        app.DisplayFileAlerts=False
        app.RefreshDisplay=True
        app.HSOSynchronized=True
        if create:
            fixtures(app,folder)
            return
        record["pid"]=pid
        record["V0"]["launch"]=native(app,folder)
        print("V0 PASS",flush=True)
        test_cases(app,folder,record)
        check(record["inputs"]=={f.name:sha(f) for f in files}, "输入发生变化")
    finally:
        for doc in reversed(list(app.Documents)):
            if Path(doc.FullName).is_relative_to(folder):
                doc.Close()
        if not app.Documents.Count:
            app.Quit()
    for _ in range(100):
        if pid not in win32process.EnumProcesses():
            break
        time.sleep(.15)
    check(pid not in win32process.EnumProcesses(),"隔离会话未退出")
    (folder/"verified.json").write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
    print("V0 I1 I2 I3 M1 M2 M3 M4 M5 M6 Edge M7_MinDev PASS",flush=True)


if __name__ == "__main__":
    if sys.argv[1:2]==["--worker"]:
        worker(Path(sys.argv[2]),"--create-fixtures" in sys.argv)
    else:
        folder=Path(tempfile.mkdtemp(prefix="F94_machine_"))
        print(folder,flush=True)
        subprocess.run([sys.executable,"-B","-u",__file__,"--worker",str(folder),*sys.argv[1:]],timeout=1700,check=True)
        if "--create-fixtures" not in sys.argv:
            from f94_report import archive
            archive(folder)

