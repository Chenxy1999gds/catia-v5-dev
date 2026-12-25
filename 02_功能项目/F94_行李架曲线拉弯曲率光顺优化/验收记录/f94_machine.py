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
    macro.write_bytes(('Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.1"\r\n'
                       'Sub CATMain()\r\nOn Error Resume Next\r\nDim bag\r\n'
                       'Set bag = GetObject(CATIA.SystemService.Environ("F94_SESSION_FILE"))\r\n'
                       'bag.Add "app", CATIA\r\nEnd Sub\r\n').encode("ascii"))
    broker = win32.Dispatch("Scripting.Dictionary")
    rot = pythoncom.GetRunningObjectTable()
    ticket = rot.Register(1, broker._oleobj_, pythoncom.CreateFileMoniker(str(token)))
    before = set(win32process.EnumProcesses())
    try:
        child = dict(os.environ, F94_SESSION_FILE=str(token), __COMPAT_LAYER="RunAsInvoker")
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
import numpy as np

RAW = Path(r"C:\Users\Chenxy\Desktop\新建文件夹\J08 K4.5 A SURFACE.CATPart")
REAL = "F94_J08_RoofRail_FrontRear.CATPart"
SYN = "F94_Synthetic_G3_Validation.CATPart"
MAIN = "F94_CurveFairing.CATScript"
EXE = "runtime/F94_Engine/F94_Engine.exe"
ZIP = ROOT/"打包构建/F94_v0.1_免安装.zip"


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
    files = {MAIN:ROOT/"源码"/MAIN, engine.BRIDGE:ROOT/"源码"/engine.BRIDGE,
             EXE:ROOT/EXE, "README.md":ROOT/"README.md"}
    for key, source in files.items():
        check(sha(source) == sha(lib/key), key)
        if key.endswith(".CATScript"):
            b = source.read_bytes()
            check(b.startswith(b'Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.1"\r\n')
                  and not re.search(rb"(?<!\r)\n|\r(?!\n)", b) and b.decode('gbk').encode('gbk')==b, key)
    proc = subprocess.run([str(lib/EXE),"--self-check"], cwd=lib, env=clean_env(), capture_output=True, timeout=30)
    check(proc.returncode==0, (proc.stdout,proc.stderr))
    info = json.loads(proc.stdout)
    check(info["ok"] and info["frozen"] and info["version"]=="v0.1" and Path(info["engine"])==lib/EXE
          and Path(info["bridge"]) == lib/engine.BRIDGE, info)
    return dict(self_check=info, path=clean_env()["PATH"], hashes={f:sha(p) for f,p in files.items()},
                zip_sha256=sha(ZIP), zip_bytes=ZIP.stat().st_size)


def native(app, folder):
    lib = folder/"portable"
    def run(script, func, *args):
        return app.SystemService.ExecuteScript(str(lib), 1, script, func, args)
    for f in [MAIN, engine.BRIDGE]:
        check(run(f, "Probe", "")=="v0.1",f)
    cmd = run(MAIN,"ResolveLaunchCommand",str(lib),False)
    check(cmd.startswith("OK|exe|") and str(lib/EXE) in cmd, cmd)
    return cmd


def inputs(doc, key):
    h = doc.Part.HybridBodies.Item("F94_Inputs").HybridShapes
    return [h.Item(key+s) for s in ("","_A","_E")]


def invoke(app, folder, doc, items, case, *flags):
    lib = folder/"portable"
    token = folder/(case+".txt")
    token.write_bytes(b'F94')
    result = folder/(case+".json")
    cmd = [str(lib/EXE),"--headless","--session",str(token),"--json",str(result),"--write", *flags]
    print(case, *flags, flush=True)
    proc = subprocess.Popen(cmd, cwd=lib, env=clean_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    status = app.SystemService.ExecuteScript(str(lib), 1, MAIN, "ConnectSession", (str(token), doc, *items))
    check(status=="OK",status)
    stdout, stderr = proc.communicate(timeout=85)
    check(result.is_file(),(stdout,stderr,proc.returncode))
    r = json.loads(result.read_text(encoding="utf-8"))
    print(case, r.get("catia"), r.get("deviation"), r.get("error"), flush=True)
    check(proc.returncode == (0 if r["ok"] else 2), proc.returncode)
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


def samples(app, doc, obj, n):
    text = ev(app, """Dim pt(2)
Set p=a0.Part
Set f=p.HybridShapeFactory
Set r=p.CreateReferenceFromObject(a1)
For i=0 To a2
    Set point=f.AddNewPointOnCurveFromPercent(r,i/a2,False)
    point.Compute
    point.GetCoordinates pt
    Test=Test & Join(pt,",") & ";"
Next""", doc, obj, n)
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


def tree_check(app, doc, index, extrapol=False):
    p = doc.Part
    group = p.HybridBodies.Item(f"F94_曲线光顺结果_{index}")
    h = group.HybridShapes
    check(h.Count==2+int(extrapol) and group.HybridBodies.Count==1,"输出数量")
    blue, joined = h.Item(f"F94_新光顺曲线_{index}"), h.Item(f"F94_接合整线_{index}")
    inner = group.HybridBodies.Item("F94_内部参考")
    kept = inner.HybridShapes.Item(1)
    vis = properties(app,doc,blue)
    check(vis==[0,0,112,255,2] and properties(app,doc,joined)[0]==0,vis)
    check(inner.HybridShapes.Count==1+int(extrapol) and properties(app,doc,inner)[0]==1,"Split 可见性")
    params = ev(app, """Test=TypeName(a0)&"|"&TypeName(a1)&"|"&TypeName(a2)&"|"&CInt(a1.GetConnex())&"|"&CInt(a1.GetTangencyContinuity())&"|"&a1.GetDeviation()""", blue,joined,kept)
    check("CurveExplicit" in params and "Assemble" in params and "Split" in params and params.endswith("|-1|-1|0.001"),params)
    metrics = dict(blue=length(doc,blue), join=length(doc,joined), kept=length(doc,kept), flags=params, blue_style=vis)
    metrics["join_error"] = abs(metrics["join"]-metrics["blue"]-metrics["kept"])
    check(metrics["join_error"] < .01 and all(p.IsUpToDate(o) for o in (blue,kept,joined)),metrics)
    if extrapol:
        ex = h.Item(f"F94_端部曲率延伸检查_{index}")
        metrics["extrapol"] = dict(continuity=ex.ContinuityType, length=length(doc, ex), style=properties(app,doc,ex))
        check(ex.ContinuityType==1 and p.IsUpToDate(ex) and metrics["extrapol"]["style"][:4]==[0,255,200,0], metrics)
    return blue, kept, metrics


def audit(app, doc, folder, case, r, key):
    """No bridge calls. Query actual geometry and re-export only the pasted datum."""
    n = r["degree"]
    idx = int(r["catia"]["index"])
    blue, kept, metrics = tree_check(app,doc,idx,r["extension"]>0)
    orig, a, ep = inputs(doc,key)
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
    native = samples(app,doc,orig,600)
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
    check(dev["max_mm"]<=r["target"] and abs(dev['max_mm']-r['deviation']['max_mm'])<(.002 if case in ('M1','M2') else .035),dev)
    return dict(tree=metrics, export=exported, pole_delta=pole_delta, geometry_delta=diff,
                continuity=c, projections=diag, deviation=dev, retained_fit=jet.tolist())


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
    result=invoke(app,folder,d,[edge,inputs(d,"Front")[1],v],"Edge")
    check(result["ok"] and result["catia"]["endpoint"]<.001,"边线与顶点")
    tree_check(app,d,1)
    d.Close()
    done("Edge",result)


def worker(folder, create=False):
    import win32process
    files=[RAW, BASE/REAL, BASE/SYN]
    if not create:
        check(all(not f.stat().st_mode & stat.S_IWRITE for f in files[1:]), "样件应为只读")
        record=dict(date=dt.datetime.now().isoformat(timespec='seconds'),version="v0.1",environment="V5-6R2023 B33 SP4",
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
    print("V0 M1 M2 M3 M4 Edge PASS",flush=True)


if __name__ == "__main__":
    if sys.argv[1:2]==["--worker"]:
        worker(Path(sys.argv[2]),"--create-fixtures" in sys.argv)
    else:
        folder=Path(tempfile.mkdtemp(prefix="F94_machine_"))
        print(folder,flush=True)
        subprocess.run([sys.executable,"-B","-u",__file__,"--worker",str(folder),*sys.argv[1:]],timeout=650,check=True)
        if "--create-fixtures" not in sys.argv:
            from f94_report import archive
            archive(folder)

