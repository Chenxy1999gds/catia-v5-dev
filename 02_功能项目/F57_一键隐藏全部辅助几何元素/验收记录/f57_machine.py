"""F57 B33 SP4 helper. Only uses a new, empty, visible CATIA process."""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from time import monotonic, sleep
from contextlib import contextmanager

import pythoncom
import win32com.client as win32
import win32process
from PIL import Image

REC = Path(__file__).resolve().parent
BASE = REC.parent / "测试样件"
MACRO = REC.parent / "源码" / "F57_HideAllAuxGeometry.CATScript"
OUT, PNG = REC / "机验产物", REC / "机验截图"
PART = "F57_AuxGeoPart.CATPart"
ASM = ["F57_AsmHousing.CATPart", "F57_AsmBracket.CATPart", "F57_PureSurfaceCover.CATPart",
       "F57_SubAsm.CATProduct", "F57_CleanViewAssembly.CATProduct"]
ALL = [PART] + ASM
OUTPUTS = ["F57_HideAll.CATPart", "F57_KeepAxis.CATPart"]
SHOTS = ["part_before", "part_after_hide_all", "part_after_keep_axis", "asm_before", "asm_after_hide_all"]


def log(*args):
    print(*args, flush=True)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def vb(a, commands, *params):
    script = "Function F57Test(" + ",".join(f"x{i}" for i in range(len(params))) + ")\n"
    script += "On Error Resume Next\n" + commands + "\nEnd Function"
    return a.SystemService.Evaluate(script.replace("\n", "\r\n"), 0, "F57Test", params)


def pid(a):
    obj = vb(a, 'Set F57Test = CreateObject("MSAPC.Apc.7.1")')
    return win32process.GetWindowThreadProcessId(obj.hWnd)[1]


def start(original, folder):
    """CATSTART + per-run ROT handoff, following the F79 fixture isolation pattern."""
    before = set(win32process.EnumProcesses())
    env = Path(original.SystemService.Environ("CATEnvName"))
    exe = Path(original.SystemService.Environ("CATInstallPath")) / "code/bin/CATSTART.exe"
    assert env.is_file() and exe.is_file()
    key = folder / "F57.key"
    key.write_text("F57", encoding="ascii")
    bridge = folder / "F57_start.CATScript"
    bridge.write_text('Language="VBSCRIPT"\nSub CATMain()\nOn Error Resume Next\n'
                      'Dim box\nSet box = GetObject(CATIA.SystemService.Environ("F57_SESSION"))\n'
                      'box.Add "F57", CATIA\nEnd Sub\n', encoding="ascii", newline="\r\n")
    rot = pythoncom.GetRunningObjectTable()
    box = win32.Dispatch("Scripting.Dictionary")
    token = rot.Register(1, box._oleobj_, pythoncom.CreateFileMoniker(str(key)))
    try:
        proc = subprocess.Popen([str(exe), "-run", f'CNEXT.exe -macro "{bridge}"', "-env",
                                 env.stem, "-direnv", str(env.parent), "-nowindow"],
                                env=dict(os.environ, F57_SESSION=str(key)), cwd=exe.parent,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        until = monotonic() + 75
        while not box.Exists("F57"):
            pythoncom.PumpWaitingMessages()
            sleep(.12)
            if monotonic() > until:
                raise TimeoutError(("CATSTART", proc.poll()))
        a = box.Item("F57")
        new = pid(a)
        assert new not in before and new != pid(original)
        log("original / isolated PID", pid(original), new)
        return a
    finally:
        rot.Revoke(token)
        box.RemoveAll()


def session(a):
    return (a.Documents.Count, a.Windows.Count, a.ActiveDocument.FullName if a.Windows.Count else "",
            a.ActiveDocument.Selection.Count2 if a.Windows.Count else 0,
            a.HSOSynchronized, a.RefreshDisplay, a.DisplayFileAlerts)


def close_all(a):
    while a.Windows.Count:
        n = a.Windows.Count
        a.ActiveDocument.Close()
        assert a.Windows.Count < n
    assert a.Documents.Count == 0, a.Documents.Count


def native(a, entry, *args, script=MACRO):
    return a.SystemService.ExecuteScript(str(script.parent), 1, script.name, entry, args)


def items(c):
    return [c.Item(i + 1) for i in range(c.Count)]


def select(d, *objs):
    s = d.Selection
    s.Clear()
    for ob in objs:
        s.Add(ob)
    return s


def vis(d, obj, state=None, rgb=None):
    s = select(d, obj)
    props = s.VisProperties
    if rgb:
        props.SetRealColor(*rgb, 1)
    if state is not None:
        props.SetShow(state)
    flag = props.GetShow()
    s.Clear()
    if isinstance(flag, tuple):
        assert flag[0] == 0, (obj.Name, flag)
        flag = flag[-1]
    assert flag in (0, 1), (obj.Name, flag)
    return flag


def walk(product):
    for child in items(product.Products):
        yield child
        yield from walk(child)


def links(d, folder):
    found = {}
    for obj in walk(d.Product):
        path = Path(obj.ReferenceProduct.Parent.FullName).resolve()
        assert path == (folder / (obj.PartNumber + path.suffix)).resolve(), (obj.Name, path)
        found[obj.Name] = path.name
    expect = {Path(name).stem + ".1": name for name in ASM[:-1]}
    expect["F57_AsmBracket.2"] = ASM[1]
    assert found == expect, found
    log("verified links", folder, found)


def open_set(a, folder, names):
    docs = []
    for name in names:
        path = folder / name
        doc = a.Documents.Open(str(path))
        assert Path(doc.FullName).resolve() == path.resolve()
        docs.append(doc)
    if ASM[-1] in names:
        links(docs[-1], folder)
    return docs


@contextmanager
def copies(a, temp, tag, names):
    with tempfile.TemporaryDirectory(prefix=tag + "_", dir=temp) as work:
        folder = Path(work)
        try:
            for name in names:
                dest = folder / name
                shutil.copyfile(BASE / name, dest)
                assert sha(dest) == sha(BASE / name) and not dest.stat().st_file_attributes & 1
            yield folder, open_set(a, folder, names)
        finally:
            close_all(a)




def check_volume(d,mixed):
    p = d.Part
    body = p.CreateReferenceFromObject(p.MainBody)
    value = d.GetWorkbench("SPAWorkbench").GetMeasurable(body).Volume * 1e9
    expected = 110*64*19 - 62*34*9 if mixed else 22*42*36 - 22*20*17
    log("SPA mm3",d.Name,round(value,3),"expected",expected)
    assert abs(value-expected) < .001


def profile(p, sketches, name, box, z=0, arc=False, support=None):
    sk = sketches.Add(p.OriginElements.PlaneXY if support is None else support)
    sk.Name = name
    sk.SetAbsoluteAxisData((0., 0., float(z), 1., 0., 0., 0., 1., 0.))
    f = sk.OpenEdition()
    try:
        x, y, w, h = box
        if name == "SK_FillOutline":
            f.CreateClosedCircle(60., 50., 20.)
        elif arc:
            f.CreateCircle(x, y, w, 0., 3.141592653589793)
        else:
            pts = [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
            for v, u in zip(pts, pts[1:] + pts[:1]):
                f.CreateLine(*v, *u)
    finally:
        sk.CloseEdition()
    p.Update()
    return sk


def build_part(a, name):
    d = a.Documents.Add("Part")
    d.Product.PartNumber = Path(name).stem
    p = d.Part
    h = p.HybridShapeFactory
    ref = p.CreateReferenceFromObject
    zero = p.OriginElements
    base = p.MainBody
    base.Name = "PartBody"
    mixed = name == PART
    cover = name == ASM[2]
    bracket = name == ASM[1]
    changes = []

    def remember(obj, state=0, color=None):
        changes.append((obj, state, color))
        return obj

    def solid(body, label, box, height, color, shown=False):
        p.InWorkObject = body
        sk = profile(p, body.Sketches, "SK_" + label, box)
        p.InWorkObject = sk
        pad = p.ShapeFactory.AddNewPad(sk, float(height))
        pad.Name = "Pad_" + label
        p.Update()
        remember(body, 0, color)
        remember(sk, int(not shown))
        return pad

    g = p.HybridBodies.Add()
    g.Name = "GS_MixedGeo" if mixed else "GS_Reference"
    remember(g)
    p.InWorkObject = g

    def insert(group, ob, label, color=None, flag=0):
        if group.Name.startswith("OGS"):
            group.InsertHybridShape(ob)
        else:
            group.AppendHybridShape(ob)
        ob.Name = label
        p.InWorkObject = ob
        p.UpdateObject(ob)
        return remember(ob, flag, color)

    def sheet(group, path, label, size, rgb):
        direct = h.AddNewDirectionByCoord(0., 0., 1.)
        return insert(group, h.AddNewExtrude(ref(path), float(size), 0., direct), label, rgb)

    if not cover:
        box = (-55,-32,110,64) if mixed else ((-11,-21,22,42) if bracket else (-86,-54,172,108))
        height = 19 if mixed else (36 if bracket else 12)
        pad = solid(base, "Base", box, height, (88,143,186) if not bracket else (222,144,59), True)
        if mixed or bracket:
            support = insert(g,h.AddNewPlaneOffset(zero.PlaneXY,float(height),False),
                             "Pl_1" if mixed else "Pl_Datum")
            p.InWorkObject = pad
            cut = (-31,-17,62,34) if mixed else (-12,-10,24,20)
            sk = profile(p, base.Sketches, "SK_Pocket", cut, height, support=ref(support))
            p.InWorkObject = sk
            pocket = p.ShapeFactory.AddNewPocket(sk, 9. if mixed else 17.)
            pocket.Name = "Pocket_Base"
            p.Update()
            remember(sk, 1)
            check_volume(d, mixed)
        if mixed:
            other = p.Bodies.Add()
            other.Name = "Body_AuxSolid"
            solid(other, "Second", (63,-32,24,64), 31, (59,173,116))

    p.InWorkObject = g
    if mixed:
        pts = [insert(g, h.AddNewPointCoord(*v), f"Pt_{i+1}") for i,v in
               enumerate([(-53,42,3), (-19,54,3), (26,40,3)])]
        for j in range(2):
            insert(g, h.AddNewLinePtPt(ref(pts[j]),ref(pts[j+1])), "Ln_" + str(j+1))
        spl = h.AddNewSpline()
        for point in pts:
            spl.AddPoint(ref(point))
        insert(g, spl, "Cv_Spline")
        arc = h.AddNewCircle3Points(*[ref(q) for q in pts])
        arc.SetLimitation(2)
        insert(g, arc, "Cv_Arc")
        for i, offset in enumerate((45., -13.), start=1):
            insert(g, h.AddNewPlaneOffset(zero.PlaneXY,offset,False),
                   ("Pl_1","Pl_2","Pl_PreHidden")[i], flag=int(i == 2))
        insert(g, h.AddNewPointCoord(-38.,6.,50.), "Pt_PreHidden", flag=1)
        sk = profile(p, g.HybridSketches, "SK_FillOutline", (36,38,50,25), 45,
                     support=ref(g.HybridShapes.Item("Pl_2")))
        remember(sk)
        ext = sheet(g, spl, "Surf_Extrude", 41, (243,135,49))
        fill = h.AddNewFill()
        fill.AddBound(ref(sk))
        fill.Continuity = 0
        insert(g, fill, "Surf_PlanarFill", (181,215,59))
        insert(g, h.AddNewOffset(ref(ext), 12., False, .01), "Surf_Offset", (42,195,208))
        og = p.OrderedGeometricalSets.Add()
        og.Name = "OGS_OrderedGeo"
        p.InWorkObject = og
        remember(og)
        pt = insert(og, h.AddNewPointCoord(-69.,-32.,0.), "Pt_OGS")
        direct = h.AddNewDirectionByCoord(0.,1.,0.)
        line = insert(og, h.AddNewLinePtDir(ref(pt),direct,0.,64.,False), "Ln_OGS")
        insert(og, h.AddNewPlaneOffset(zero.PlaneYZ,-69.,False), "Pl_OGS")
        sheet(og, line, "Surf_OGS", 36, (163,108,222))
        hidden = p.HybridBodies.Add()
        hidden.Name = "GS_PreHidden"
        p.InWorkObject = hidden
        insert(hidden, h.AddNewPointCoord(5.,5.,60.), "Pt_InHiddenGS")
        remember(hidden, 1)
    else:
        x, y, z, span = (-11,-27,36,22) if bracket else (-74,-42,12,148)
        if cover:
            x, y, z, span = -47, 0, 0, 94
        pt = insert(g, h.AddNewPointCoord(x,y,z), "Pt_Datum")
        direct = h.AddNewDirectionByCoord(1.,0.,0.)
        line = insert(g,h.AddNewLinePtDir(ref(pt),direct,0.,float(span),False), "Ln_Datum")
        if not bracket:
            insert(g,h.AddNewPlaneOffset(zero.PlaneXY,float(z+14),False), "Pl_Datum")
        if cover:
            sk = profile(p,g.HybridSketches,"SK_Cover",(0,0,47,0),0,True)
            remember(sk)
            sheet(g, sk, "Surf_Cover", 37, (47,190,185))
        elif not bracket:
            sheet(g, line, "Surf_Front", 21, (123,103,197))

    for plane in (zero.PlaneXY, zero.PlaneYZ, zero.PlaneZX):
        remember(plane)
    for i in range(2 if mixed else 1):
        axes = p.AxisSystems.Add()
        axes.Name = "AX_" + str(i+1)
        axes.Type = 0
        axes.OriginType = 1
        pos = ((-52.,-28.,26.), (79.,-32.,40.))[i] if mixed else (float(x),float(y),float(z))
        axes.PutOrigin(pos)
        p.Update()
        axes.IsCurrent = i == 0
        remember(axes)
    if not cover:
        p.InWorkObject = base.Shapes.Item(base.Shapes.Count)
    p.Update()
    for obj, flag, color in changes:
        assert vis(d, obj, flag, color) == flag, (name, obj.Name)
    log("created",name,[(o.Name, vis(d,o)) for o,_,_ in changes])
    return d


def build_assembly(a, folder, docs):
    for name, members in [(ASM[3], [(1,(-61,0,12)), (1,(61,0,12)), (2,(0,0,12))]),
                          (ASM[4], [(0,(0,0,0)), (3,(0,0,0))])]:
        d = a.Documents.Add("Product")
        d.Product.PartNumber = Path(name).stem
        counts = {}
        for i, delta in members:
            comp = d.Product.Products.AddExternalComponent(docs[i])
            counts[i] = counts.get(i,0) + 1
            comp.Name = Path(ASM[i]).stem + "." + str(counts[i])
            comp.Move.Apply((1.,0.,0.,0.,1.,0.,0.,0.,1., *map(float,delta)))
        d.Product.Update()
        select(d)
        d.SaveAs(str(folder / name))
        docs.append(d)
        log("created", name)
    links(d,folder)


def make(a, temp):
    for n in ALL[:4]:
        log("building",n)
        d = build_part(a,n)
        d.SaveAs(str(temp / n))
        d.Close()
    build_assembly(a, temp, open_set(a,temp,ASM[:3]))
    close_all(a)
    docs = open_set(a,temp,ALL)
    for d in docs[:4]:
        d.Activate()
        p = d.Part
        if d.Name in (PART,ASM[1]):
            check_volume(d,d.Name == PART)
        if d.Name == PART:
            assert [bool(ax.IsCurrent) for ax in items(p.AxisSystems)] == [True,False]
            part_state(a,d)
        log(d.Name, "axes",[(ob.Name, ob.IsCurrent) for ob in items(p.AxisSystems)])
        for group in items(p.HybridBodies)+items(p.OrderedGeometricalSets):
            log(group.Name,vis(d,group),[(ob.Name,vis(d,ob)) for ob in items(group.HybridShapes)])
        log("sketches",[(sk.Name,vis(d,sk)) for b in items(p.Bodies) for sk in items(b.Sketches)])
    close_all(a)
    for n in ALL:
        shutil.copyfile(temp / n, BASE / n)
    docs = open_set(a,BASE,ALL)
    close_all(a)
    for n in ALL:
        (BASE / n).chmod(stat.S_IREAD)
        log(n, sha(BASE / n))


def matrix(a,d,queries,*containers):
    log(vb(a, """
Set s = x0.Selection
For Each q In Split(x1,";")
    s.Clear
    """ + "\n    ".join(f"s.Add x{i+2}" for i in range(len(containers))) + """
    Err.Clear
    s.Search q
    r = r & q & " "
    If Err.Number <> 0 Then
        r = r & "ERR " & Err.Number
        Err.Clear
    Else
        r = r & s.Count2 & " "
        For i = 1 To s.Count2
            Set ob = s.Item2(i).Value
            If Left(q,11) <> "Visibility=" Or Left(ob.Name,3) = "Pt_" Or Left(ob.Name,3) = "Pl_" Or Left(ob.Name,3) = "GS_" Or Left(ob.Name,3) = "SK_" Then r = r & ob.Name & ":" & TypeName(ob) & " "
        Next
    End If
    r = r & vbLf
Next
s.Clear
F57Test = r
""",d,";".join(queries),*containers))


def probe(a,temp):
    with copies(a,temp,"part",[PART]) as (folder,docs):
        d = docs[0]
        p = d.Part
        g = p.HybridBodies.Item("GS_MixedGeo")
        og = p.OrderedGeometricalSets.Item("OGS_OrderedGeo")
        hidden = p.HybridBodies.Item("GS_PreHidden")
        matrix(a,d,[pre+"."+name+",all" for pre in
                    ["CATPrtSearch","CATGSD_Search","CATGmoSearch","CATSketchSearch"]
                    for name in ["Point","Line","Curve","Plane","Sketch","AxisSystem"]])
        matrix(a,d,["Visibility="+v+",all" for v in ("Shown","Visible","Hidden","Invisible")])
        matrix(a,d,[q+",all" for q in ("CATGmoSearch.GSMPoint","CATGmoSearch.GSMCurve",
                "CATGmoSearch.GSMPlane","CATGmoSearch.GSMLine","CATGmoSearch.GSMSpline",
                "CATGmoSearch.GSMCircle","CATPrtSearch.GeometricElement","CATPrtSearch.Surface",
                "CATPrtSearch.Circle","CATPrtSearch.Spline","CATPrtSearch.Wireframe",
                "CATGSDSearch.Point","CATGSDSearch.Curve","CATGSDSearch.Plane",
                "CATPrtSearch.Point & Visibility=Shown","CATPrtSearch.Point & Visibility=Visible")])
        log(vb(a, """
Set p = x0.Part
Set s = x0.Selection
For Each ob In Array(x1.HybridShapes.Item("Pt_PreHidden"),x1.HybridShapes.Item("Pl_PreHidden"),x2,x2.HybridShapes.Item(1),x1.HybridShapes.Item(1),x1.HybridShapes.Item("Surf_PlanarFill"),p.OriginElements.PlaneXY,x3.HybridShapes.Item(1),p.MainBody.Sketches.Item(1),p.AxisSystems.Item(1))
    s.Clear
    s.Add ob
    code = CLng(-1)
    status = s.VisProperties.GetShow(code)
    r = r & ob.Name & " " & TypeName(ob) & " status=" & status & "/" & code & " err=" & Err.Number
    Err.Clear
    Set v = ob
    For j = 1 To 7
        Set v = v.Parent
        r = r & " > " & TypeName(v) & ":" & v.Name
        If TypeName(v) = "PartDocument" Then Exit For
    Next
    r = r & vbLf
Next
s.Clear
F57Test = r
""",d,g,hidden,og))
        matrix(a,d,["CATPrtSearch."+q+" & Visibility="+v+",all" for q in ("Point","Plane") for v in ("Shown","Visible","Hidden","Invisible")])
        log(vb(a, """
Set s = x0.Selection
Set p = x0.Part
For Each q In Array("Point","Curve","Plane","Sketch","AxisSystem","Surface")
    s.Clear
    s.Search "CATPrtSearch." & q & ",all"
    For i = 1 To s.Count2
        Set o = s.Item2(i).Value
        t = -1
        Err.Clear
        t = p.HybridShapeFactory.GetGeometricalFeatureType(p.CreateReferenceFromObject(o))
        r = r & o.Name & "/" & TypeName(o) & "=" & t & "," & Err.Number & " "
    Next
    r = r & vbLf
Next
s.Clear
F57Test = r
""",d))
        for targets in [(g,), (p.MainBody,), (g,og), (g,p.MainBody)]:
            log("SEL",[o.Name for o in targets])
            matrix(a,d,["CATPrtSearch."+q+",sel" for q in ("Point","Curve","Plane","Sketch","AxisSystem")],*targets)
        old = a.HSOSynchronized,a.RefreshDisplay
        a.HSOSynchronized = True
        a.RefreshDisplay = True
        log("both enabled",a.HSOSynchronized,a.RefreshDisplay)
        a.HSOSynchronized = False
        a.RefreshDisplay = False
        log("switches",old,(a.HSOSynchronized,a.RefreshDisplay))
        a.HSOSynchronized,a.RefreshDisplay = old
        log("restored",a.HSOSynchronized,a.RefreshDisplay)
        assert (a.HSOSynchronized,a.RefreshDisplay) == old
        for fmt,suffix in [(4,"bmp"),(5,"jpg")]:
            path = folder / ("native."+suffix)
            viewer = a.ActiveWindow.ActiveViewer
            viewer.Reframe()
            viewer.Update()
            viewer.CaptureToFile(fmt,str(path))
            with Image.open(path) as im:
                log(fmt,im.format,im.size,path.stat().st_size)
    with copies(a,temp,"assembly",ASM) as (folder,docs):
        d = docs[-1]
        house,sub = items(d.Product.Products)
        b1,b2,cover = items(sub.Products)
        for targets in [(),(sub,),(b1,),(house,sub)]:
            suffix = ",sel" if targets else ",all"
            log("SEL",[o.Name for o in targets])
            matrix(a,d,["CATPrtSearch."+q+suffix for q in ("Point","Curve","Plane","Sketch","AxisSystem")],*targets)
        log(vb(a, """
Set s = x0.Selection
s.Clear
s.Search "CATPrtSearch.Point,all"
Set dict = CreateObject("Scripting.Dictionary")
Set first = s.Item2(2).Value
Set obTwo = s.Item2(3).Value
r = "same=" & CStr(first Is obTwo)
Err.Clear
dict.Add first, 1
r = r & " dict=" & CStr(dict.Exists(obTwo)) & "/" & Err.Number
Set dp = first.Parent.Parent.Parent.Parent
r = r & " parent=" & TypeName(dp) & "/" & dp.Name & " owner=" & dp.Parent.FullName & vbLf
For i = 1 To s.Count2
    Set el = s.Item2(i)
    r = r & el.LeafProduct.Name & ":" & el.Value.Name & ":" & el.Value.Parent.Parent.Name & " "
Next
s.Clear
s.Add x1
s.Search "CATPrtSearch.Point,sel"
r = r & " First count=" & s.Count2
If s.Count2 = 1 Then s.VisProperties.SetShow 1
For Each node In Array(x1,x2,x3)
    s.Clear
    s.Add node
    s.Search "CATPrtSearch.Point,sel"
    code = CLng(-1)
    status = s.VisProperties.GetShow(code)
    r = r & " " & node.Name & "=" & status & "/" & code
Next
s.Clear
F57Test = r
""",d,b1,b2,house))
        vis(d,sub,1)
        matrix(a,d,["CATPrtSearch.Point & Visibility="+word+",all" for word in
                     ("Shown","Visible","Hidden","Invisible")])


# Independent inventory: no Selection.Search and no code from the macro.
READ_TREE = """
Set d = x0
Set p = x1.Part
Set nodes = CreateObject("Scripting.Dictionary")
Set s = d.Selection
For idxbody = 1 To p.Bodies.Count
    Set body = p.Bodies.Item(idxbody)
    nodes.Add body.Name, body
    For idxshape = 1 To body.Shapes.Count
        Set shape = body.Shapes.Item(idxshape)
        nodes.Add shape.Name, shape
    Next
    For idxsk = 1 To body.Sketches.Count
        Set sk = body.Sketches.Item(idxsk)
        nodes.Add sk.Name, sk
    Next
Next
For idxg = 1 To p.HybridBodies.Count
    Set g = p.HybridBodies.Item(idxg)
    If Left(g.Name, 3) = "GS_" Then nodes.Add g.Name, g
    For idxfeat = 1 To g.HybridShapes.Count
        Set feat = g.HybridShapes.Item(idxfeat)
        nodes.Add feat.Name,feat
    Next
    For idxsk = 1 To g.HybridSketches.Count
        Set sk = g.HybridSketches.Item(idxsk)
        nodes.Add sk.Name, sk
    Next
Next
For idxg = 1 To p.OrderedGeometricalSets.Count
    Set g = p.OrderedGeometricalSets.Item(idxg)
    nodes.Add g.Name,g
    For idxfeat = 1 To g.HybridShapes.Count
        Set feat = g.HybridShapes.Item(idxfeat)
        nodes.Add feat.Name,feat
    Next
Next
For idxax = 1 To p.AxisSystems.Count
    Set ax = p.AxisSystems.Item(idxax)
    nodes.Add ax.Name,ax
Next
nodes.Add "Pl_XY",p.OriginElements.PlaneXY
nodes.Add "Pl_YZ",p.OriginElements.PlaneYZ
nodes.Add "Pl_ZX",p.OriginElements.PlaneZX
If Err.Number <> 0 Then r = "inventory_error=" & Err.Number & ";"
For Each key In nodes.Keys
    Err.Clear
    s.Clear
    s.Add nodes.Item(key)
    code = CLng(-1)
    status = s.VisProperties.GetShow(code)
    If status <> 0 Or Err.Number <> 0 Then code = -2
    r = r & key & "=" & code & ";"
Next
s.Clear
F57Test = r
"""


def snapshot(a,d,ref=None):
    raw = vb(a,READ_TREE,d,ref if ref is not None else d)
    result = dict(t.split("=") for t in raw.strip(";").split(";"))
    assert all(v in ("0","1") for v in result.values()), raw
    return {k:int(v) for k,v in result.items()}


def check_state(actual, expected):
    mismatch = {k:(expected.get(k),actual.get(k)) for k in set(actual)|set(expected)
                if actual.get(k)!=expected.get(k)}
    assert not mismatch, mismatch


def state(names, hidden=()):
    return {k:int(k in hidden) for k in names}


GROUPS = [("Pt_1","Pt_2","Pt_3","Pt_OGS"), ("Ln_1","Ln_2","Ln_OGS","Cv_Spline","Cv_Arc"),
          ("Pl_XY","Pl_YZ","Pl_ZX","Pl_1","Pl_2","Pl_OGS"), ("SK_Base","SK_FillOutline"),
          ("AX_1","AX_2")]
PRE = ("Pt_PreHidden","Pl_PreHidden","SK_Pocket","SK_Second")
CONTROL = ("GS_MixedGeo","OGS_OrderedGeo","PartBody","Body_AuxSolid","Pad_Base","Pocket_Base",
           "Pad_Second","Surf_Extrude","Surf_PlanarFill","Surf_Offset","Surf_OGS","Pt_InHiddenGS")
AUX = sum(GROUPS, ())
MIX = ("Pt_1","Pt_2","Pt_3","Ln_1","Ln_2","Cv_Spline","Cv_Arc","Pl_1","Pl_2","SK_FillOutline")
ORIG = state(AUX + CONTROL + PRE + ("GS_PreHidden",),PRE + ("GS_PreHidden",))


def part_state(a,d,hide=(),pre=PRE):
    expect = state(ORIG,tuple(hide)+tuple(pre)+("GS_PreHidden",))
    check_state(snapshot(a,d),expect)

def assembly_state(a,docs,hidden):
    root = docs[-1]
    for i, ref in enumerate(docs[:3]):
        aux = ("Pt_Datum","Ln_Datum","Pl_XY","Pl_YZ","Pl_ZX","Pl_Datum","AX_1",
               "SK_Cover" if i == 2 else "SK_Base")
        extra = [("Pad_Base","Surf_Front"), ("Pad_Base","Pocket_Base","SK_Pocket"), ("Surf_Cover",)][i]
        expected = state(aux + extra + ("GS_Reference","PartBody"),
                         (aux if i in hidden else ()) + ("SK_Pocket",))
        check_state(snapshot(a,root,ref),expected)
    # Read both paths independently in the root selection, including the consumed pocket sketch.
    for leaf in walk(root.Product):
        if leaf.PartNumber == "F57_SubAsm":
            continue
        i = [Path(n).stem for n in ASM[:3]].index(leaf.PartNumber)
        result = vb(a,"""
Set s = x0.Selection
For Each t In Array("Point","Curve","Plane","Sketch","AxisSystem")
    s.Clear
    s.Add x1
    s.Search "CATPrtSearch." & t & " & Visibility=Shown,sel"
    r = r & s.Count2 & ","
Next
s.Clear
F57Test = r
""",root,leaf)
        assert result == ("0,0,0,0,0," if i in hidden else "1,1,4,1,1,"), (leaf.Name,result)


def capture(a,folder,name):
    raw = folder / (name+".bmp")
    path = PNG / (name+".png")
    result = vb(a,"""
Set v = CATIA.ActiveWindow.ActiveViewer
Set vp = v.Viewpoint3D
v.RenderingMode = 1
vp.ProjectionMode = 1
vp.PutSightDirection Array(-1.0,1.0,-1.0)
vp.PutUpDirection Array(-1.0,1.0,2.0)
v.Reframe
vp.Zoom = vp.Zoom * 1.28
v.Update
F57Test = Err.Number
""")
    assert result == 0, result
    sleep(.25)
    a.ActiveWindow.ActiveViewer.CaptureToFile(4,str(raw))
    with Image.open(raw) as im:
        assert im.format == "BMP" and im.width > 500
        im.save(path)
        with Image.open(path) as check:
            assert check.tobytes() == im.tobytes() and check.format == "PNG"
        log(name,im.size,sha(path))


def invoke(a,d,action="HIDE",spec="ALL",scope="ALL",counts=None,skip=None,error=None,script=MACRO):
    settings = a.HSOSynchronized,a.RefreshDisplay
    start = monotonic()
    response = native(a,"RunAuxVisibilitySilent",d,action,spec,scope,script=script)
    elapsed = monotonic()-start
    log("call",action,spec,scope,f"{elapsed:.3f}s",response)
    assert settings == (a.HSOSynchronized,a.RefreshDisplay)
    assert MACRO.is_file()
    fields = dict(pair.split("=",1) for pair in response.split("|")[1:])
    if error:
        assert response.startswith(f"ERR|code={error}|msg=") and fields["msg"]
    else:
        assert response.startswith("OK|")
        assert (fields["action"],fields["scope"]) == (action.upper(),scope.upper())
        assert tuple(int(fields[k]) for k in ["pt","ln","pl","sk","ax"]) == counts
        assert int(fields["total"]) == sum(counts)
        assert int(fields["skipped"]) == skip
        assert int(fields["verified"]) == (0 if action.upper().startswith("PREVIEW") else sum(counts))
    return fields


def m1(a,data):
    rest = data.replace(b"\r\n",b"")
    assert data.isascii() and not data.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in rest and b"\n" not in rest
    assert data.splitlines()[:2] == [b'Language="VBSCRIPT"',b'Const SCRIPT_VERSION = "v0.1"']
    assert b"CATGSD_Search.*" not in data
    version = native(a,"ProbeVersion")
    assert version == "v0.1"
    log("M1",len(data),data.count(b"\r\n"),hex(max(data)),sha(MACRO),version)


def save_part(d,folder,dest):
    assert not d.Saved and Path(d.FullName).parent == folder
    d.Save()
    assert d.Saved
    shutil.copyfile(folder / PART, OUT / dest)


ZERO = (0,0,0,0,0)
FULL = (4,5,6,2,2)
KEEP = (4,5,6,2,0)


def m2(a,temp):
    with copies(a,temp,"M2",[PART]) as (folder,(d,)):
        assert d.Saved
        part_state(a,d)
        check_volume(d,True)
        capture(a,folder,SHOTS[0])
        invoke(a,d,"PREVIEW_HIDE",counts=FULL,skip=4)
        assert d.Saved
        part_state(a,d)
        invoke(a,d,counts=FULL,skip=4)
        assert d.Selection.Count2 == 0
        part_state(a,d,AUX)
        check_volume(d,True)
        capture(a,folder,SHOTS[1])
        save_part(d,folder,OUTPUTS[0])
        invoke(a,d,counts=ZERO,skip=23)
        assert d.Saved
        part_state(a,d,AUX)


def m3(a,temp):
    for num,spec in enumerate(["ALL,-AX","1,2,3,4"]):
        with copies(a,temp,"M3_"+str(num),[PART]) as (folder,(d,)):
            invoke(a,d,"HIDE",spec,counts=KEEP,skip=4)
            part_state(a,d,AUX[:-2])
            if not num:
                capture(a,folder,SHOTS[2])
                save_part(d,folder,OUTPUTS[1])
            invoke(a,d,"PREVIEW_SHOW","PL,SK",counts=(0,0,7,4,0),skip=0)
            part_state(a,d,AUX[:-2])
            if not num:
                assert d.Saved
            invoke(a,d,"SHOW","PL,SK",counts=(0,0,7,4,0),skip=0)
            part_state(a,d,AUX[:9],("Pt_PreHidden",))
            invoke(a,d,"SHOW",counts=(5,5,0,0,0),skip=13)
            part_state(a,d,(),())
            invoke(a,d,"SHOW",counts=ZERO,skip=23)


def m4_part(a,temp):
    with copies(a,temp,"M4_part",[PART]) as (folder,(d,)):
        p = d.Part
        g = p.HybridBodies.Item("GS_MixedGeo")
        og = p.OrderedGeometricalSets.Item("OGS_OrderedGeo")
        select(d,g,og,p.MainBody)
        invoke(a,d,"PREVIEW_HIDE","ALL","SEL",(4,5,3,2,0),3)
        assert d.Selection.Count2 == 3 and d.Saved
        select(d,g)
        invoke(a,d,"HIDE","ALL","SEL",(3,4,2,1,0),2)
        assert d.Selection.Count2 == 1 and d.Selection.Item2(1).Value.Name == g.Name
        part_state(a,d,MIX)
        select(d,og,p.MainBody)
        invoke(a,d,"HIDE","ALL","SEL",(1,1,1,1,0),1)
        assert d.Selection.Count2 == 2
        part_state(a,d,MIX+("Pt_OGS","Ln_OGS","Pl_OGS","SK_Base"))

def m4_asm(a,temp):
    with copies(a,temp,"M4_asm",ASM) as (folder,docs):
        root = docs[-1]
        house,sub = items(root.Product.Products)
        select(root,root.Product)
        invoke(a,root,scope="SEL",error="SCOPE")
        select(root,sub)
        invoke(a,root,"HIDE","ALL","SEL",(2,2,8,2,2),1)
        assert root.Selection.Count2 == 1 and root.Selection.Item2(1).Value.Name == sub.Name
        assembly_state(a,docs,{1,2})
    with copies(a,temp,"M4_hidden",ASM) as (folder,docs):
        root = docs[-1]
        sub = root.Product.Products.Item(2)
        assert vis(root,sub,1) == 1
        invoke(a,root,counts=(1,1,4,1,1),skip=1)
        assert vis(root,sub)==1
        assert vis(root,sub,0)==0
        assembly_state(a,docs,{0})


def m5(a,temp):
    with copies(a,temp,"M5",ASM) as (folder,docs):
        root = docs[-1]
        assembly_state(a,docs,set())
        select(root)
        capture(a,folder,SHOTS[3])
        invoke(a,root,counts=(3,3,12,3,3),skip=1)
        assert root.Selection.Count2 == 0
        assembly_state(a,docs,{0,1,2})
        capture(a,folder,SHOTS[4])
        invoke(a,root,counts=ZERO,skip=25)
        assembly_state(a,docs,{0,1,2})
        for doc in docs:
            assert Path(doc.FullName).parent == folder
            if not doc.Saved:
                doc.Save()
            assert doc.Saved
        for n in ASM:
            shutil.copyfile(folder / n, OUT / n)


def m6(a,temp):
    assert a.Documents.Count == 0
    invoke(a,None,error="DOCUMENT")
    drw = a.Documents.Add("Drawing")
    try:
        before = drw.Saved,drw.Sheets.Count,drw.Selection.Count2
        invoke(a,drw,error="DOCUMENT")
        assert before == (drw.Saved,drw.Sheets.Count,drw.Selection.Count2)
    finally:
        drw.Close()
    with copies(a,temp,"M6",[PART]) as (folder,(d,)):
        select(d)
        for action,spec,scope,err in [
            ("BAD","ALL","ALL","ACTION"),("HIDE","XYZ","ALL","CATEGORY"),
            ("HIDE","","ALL","CATEGORY"),("HIDE","ALL,-1,-2,-3,-4,-5","ALL","CATEGORY"),
            ("HIDE","ALL","BAD","SCOPE"),("HIDE","ALL","SEL","SCOPE")]:
            invoke(a,d,action,spec,scope,error=err)
            assert d.Saved and d.Selection.Count2 == 0
        pad = d.Part.MainBody.Shapes.Item(1)
        select(d,pad)
        invoke(a,d,scope="SEL",error="SCOPE")
        assert d.Selection.Count2 == 1 and d.Selection.Item2(1).Value.Name == pad.Name
        invoke(a,d,"preview_hide","pt，cv; PL sk AX","all",FULL,4)
        assert d.Selection.Count2 == 1 and d.Selection.Item2(1).Value.Name == pad.Name
        invoke(a,d,"PREVIEW_HIDE","ALL,-3,-5",counts=(4,5,0,2,0),skip=3)
        assert d.Saved
        part_state(a,d)
        # Exercise the same pure parser as the input box, never the dialog.
        for answer in ["SHOW","SHOW:3,5","SHOW:PL,AX","SHOW:ALL,-1","SHOW 3,5","ALL,-5",
                       "ALL,-AX","1，2;3 4","cv","ALL,-1,-2,-3,-4,-5","XYZ"]:
            expected = answer not in ["ALL,-1,-2,-3,-4,-5","XYZ"]
            assert bool(native(a,"DecodeInput",answer,"","")) == expected,answer


def m7(a,temp):
    with copies(a,temp,"M7",[PART]) as (folder,(d,)):
        data = MACRO.read_bytes()
        needle = b"    sel.VisProperties.SetShow target"
        assert data.count(needle) == 1
        fault = folder / "F57_Injected.CATScript"
        fault.write_bytes(data.replace(needle,b'    If k = 3 Then Err.Raise 5757, "M7", "Injected"\r\n'+needle))
        a.RefreshDisplay = True
        fields = invoke(a,d,error="WRITE",script=fault)
        assert [fields[k] for k in ("changed","rolled_back","failed","unprocessed",
                                     "verify_remaining","group")] == ["9","9","6","4","0","3"]
        assert "Injected" in fields["msg"] and "Pt_1" in fields["details"]
        assert data == MACRO.read_bytes()
        a.RefreshDisplay = False
        part_state(a,d)


def m8(a,temp):
    for i,n in enumerate(OUTPUTS):
        d = open_set(a,OUT,[n])[0]
        part_state(a,d,AUX if i == 0 else AUX[:-2])
        d.Close()
    docs = open_set(a,OUT,ASM)
    assembly_state(a,docs,{0,1,2})
    close_all(a)
    root = a.Documents.Open(str(OUT/ASM[-1]))
    links(root,OUT)
    close_all(a)
    for n in OUTPUTS+ASM:
        log("artifact",n,sha(OUT/n))
    for name in SHOTS:
        with Image.open(PNG/(name+".png")) as im:
            assert im.format == "PNG" and im.width > 500
            im.verify()
    assert len({sha(PNG/(n+".png")) for n in SHOTS}) == 5


def verify(a,temp,phase):
    data = MACRO.read_bytes()
    cases = {"A":[("M1",lambda app,work:m1(app,data)),("M2",m2),("M3",m3),("M4_part",m4_part)],
             "B":[("M4_asm",m4_asm),("M5",m5)],"C":[("M6",m6),("M7",m7),("M8",m8)]}
    for label,fn in cases[phase]:
        t = monotonic()
        log("begin",label)
        fn(a,temp)
        assert a.Documents.Count == 0 and data == MACRO.read_bytes()
        log("PASS",label,f"{monotonic()-t:.3f}s")


def worker(mode, temp):
    original = win32.GetActiveObject("CATIA.Application")
    prior = session(original)
    a = start(original, temp)
    try:
        assert a.Visible and not a.Documents.Count and not a.Windows.Count
        assert (a.SystemConfiguration.Release, a.SystemConfiguration.ServicePack) == (33, 4)
        a.DisplayFileAlerts = False
        if mode == "make":
            make(a, temp)
        elif mode == "probe":
            probe(a, temp)
        elif mode.startswith("verify"):
            verify(a, temp, mode[-1])
        else:
            raise ValueError(mode)
    finally:
        try:
            close_all(a)
            log("dedicated documents", a.Documents.Count)
        finally:
            a.Quit()
            log("original before/after", prior, session(original))
            if prior != session(original):
                log("External activity in original session; no changes made there by this driver")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if sys.argv[1] == "_worker":
        worker(sys.argv[2], Path(sys.argv[3]))
    else:
        mode = sys.argv[1]
        assert mode in ("probe", "verify", "make")
        if mode == "make":
            assert not any(BASE.iterdir()), "Refuse to replace existing baselines"
        else:
            assert all((BASE / n).stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY for n in ALL)
            initial = [sha(BASE / n) for n in ALL]
        start_time = monotonic()
        phases = ["verifyA","verifyB","verifyC"] if mode == "verify" else [mode]
        digest = sha(MACRO) if mode == "verify" else None
        for phase in phases:
            t0 = monotonic()
            with tempfile.TemporaryDirectory(prefix="F57_" + phase + "_") as folder:
                subprocess.run([sys.executable, "-B", "-u", __file__, "_worker", phase, folder],
                               check=True, timeout=120)
            if mode != "make":
                assert initial == [sha(BASE / n) for n in ALL]
            if digest:
                assert digest == sha(MACRO)
            assert not Path(folder).exists()
            log(phase, "seconds", round(monotonic()-t0,3), "temporary directory removed",folder)
        log(mode, "total seconds", round(monotonic() - start_time, 3))
