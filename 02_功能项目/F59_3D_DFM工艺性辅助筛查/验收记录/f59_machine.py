"""F59 B33 SP4 helper. Only uses a new, empty, visible CATIA process."""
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
from PIL import Image

def start(original, folder):
    """CATSTART + per-run ROT handoff, following the F79 fixture isolation pattern."""
    env = Path(original.SystemService.Environ("CATEnvName"))
    exe = Path(original.SystemService.Environ("CATInstallPath")) / "code/bin/CATSTART.exe"
    assert env.is_file() and exe.is_file()
    key = folder / "F59.key"
    key.write_text("F59", encoding="ascii")
    bridge = folder / "F59_start.CATScript"
    bridge.write_text('Language="VBSCRIPT"\nSub CATMain()\nOn Error Resume Next\n'
                      'Dim box\nSet box = GetObject(CATIA.SystemService.Environ("F59_SESSION"))\n'
                      'box.Add "F59", CATIA\nEnd Sub\n', encoding="ascii", newline="\r\n")
    rot = pythoncom.GetRunningObjectTable()
    box = win32.Dispatch("Scripting.Dictionary")
    token = rot.Register(1, box._oleobj_, pythoncom.CreateFileMoniker(str(key)))
    try:
        proc = subprocess.Popen([str(exe), "-run", f'CNEXT.exe -macro "{bridge}"', "-env",
                                 env.stem, "-direnv", str(env.parent), "-nowindow"],
                                env=dict(os.environ, F59_SESSION=str(key)), cwd=exe.parent,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        until = monotonic() + 75
        while not box.Exists("F59"):
            pythoncom.PumpWaitingMessages()
            sleep(.12)
            if monotonic() > until:
                raise TimeoutError(("CATSTART", proc.poll()))
        a = box.Item("F59")
        return a
    finally:
        rot.Revoke(token)
        box.RemoveAll()

import csv, json, math, re, datetime
REC = Path(__file__).resolve().parent
PROJECT = REC.parent
BASE = PROJECT/'测试样件'
DEST = Path(os.environ.get('F59_REPORT_DIR',REC))
OUT, SHOTS = DEST/'机验产物', DEST/'机验截图'
MACRO = PROJECT/'源码/F59_DFMChecker.CATScript'
FILES = dict(zip('2345', ['F59_'+s+'.CATPart' for s in [
    'PlasticHousing_Defects','HealthyMoldPart','DieCastDeadSolid','EdgeCases_MultiBody']]))
IM = (1.5, .5, 1.2, 4., 1.5)
DC = (2., 1., 1.8, 6., 1.5)
AXIS = 'AXIS:F59_CustomPullAxis'
CODES = ['DRAFT_UNDERCUT','THICK_THIN','FILLET_SMALL','DRAFT_LOW','THICK_MUTATION','THICK_THICK']
RGB = [(220,0,0),(0,110,255),(205,0,205),(255,128,0),(235,195,0),(138,43,226)]
KEYS = ['draftUndercut','thickThin','filletSmall','draftLow','thickMutation','thickThick']
HEADER = 'WarningID,Category,SubType,Severity,MeasuredValue,Unit,Threshold,X_mm,Y_mm,Z_mm,SourceInfo,Suggestion'
results = {}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

def bases():
    data = {name: sha(BASE/name) for name in FILES.values()}
    assert all((BASE/name).stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY for name in data)
    return data

def report(key, data):
    print(key, data, flush=True)
    results[key] = data

def objects(coll):
    return [coll.Item(i+1) for i in range(coll.Count)]

def vec(o,method,n=3):
    obj=o._oleobj_
    return obj.InvokeTypes(obj.GetIDsOfNames(method),0,1,(24,0),((24588,3),),tuple([0.]*n))

def faces(d,b):
    s=d.Selection
    s.Clear()
    s.Add(b)
    s.Search('Topology.CGMFace,sel')
    spa=d.GetWorkbench('SPAWorkbench')
    fs=[]
    for i in range(1,s.Count2+1):
        el=s.Item2(i)
        m=spa.GetMeasurable(el.Reference)
        fs.append((el.Value,vec(m,'GetCOG'),m))
    s.Clear()
    return fs

def select(d,obj):
    s=d.Selection
    s.Clear()
    s.Add(obj)
    return s.VisProperties

def color(d,obj):
    v=select(d,obj)
    c=tuple(v.GetRealColor())
    flag=tuple(v.GetRealInheritance(2))
    d.Selection.Clear()
    assert c[0]==0
    return c[1:]+flag

def face_map(d,b):
    return {tuple(round(q,4) for q in (*c,m.Area*1e6)):color(d,f) for f,c,m in faces(d,b)}

def state(d):
    p=d.Part
    return (p.Bodies.Count,p.HybridBodies.Count,p.Parameters.RootParameterSet.ParameterSets.Count,
            p.Parameters.Count,p.AxisSystems.Count,p.InWorkObject.Name)

@contextmanager
def copy_part(a,folder,n):
    path=folder/FILES[n]
    shutil.copyfile(BASE/path.name,path)
    assert sha(path)==sha(BASE/path.name) and not path.stat().st_file_attributes & 1
    assert not a.Documents.Count
    d=a.Documents.Open(str(path))
    try:
        assert d.Saved and Path(a.ActiveDocument.FullName)==path
        yield d
    finally:
        d.Close()
        assert a.Documents.Count==0

def invoke(a,d,label,body='',pull='+Z',mode='BIDIR',cfg=IM,apply=0,path='',macro=MACRO,err=None):
    assert a.ActiveDocument.FullName==d.FullName
    start_at=monotonic()
    response=a.SystemService.ExecuteScript(str(macro.parent),1,macro.name,'RunDFMScreeningNoUI',
                                           (body,pull,mode,*cfg,apply,str(path)))
    assert a.ActiveDocument.FullName==d.FullName
    # CATIA's clipboard may temporarily own ccp_dummy* format containers.
    assert all(doc.Name==d.Name or doc.Name.startswith('ccp_dummy') for doc in a.Documents)
    report(label,[round(monotonic()-start_at,3),response])
    assert '\n' not in response and '\r' not in response
    if err:
        assert response.startswith('ERR|code='+err+'|msg=') and response.isascii()
        return response
    assert response.startswith('OK|version=v0.1|')
    r=dict(kv.split('=',1) for kv in response.split('|')[1:])
    assert int(r['totalWarnings'])==sum(int(r[key]) for key in KEYS)
    if not apply:
        assert r['markersCreated']==r['facesColored']=='0' and not r['geoSet'] and not r['paramSet'] and not r['csv']
    return r

def m6(a,folder):
    with copy_part(a,folder,'5') as d:
        dest=folder/'fail.csv'
        before=state(d)
        colors=face_map(d,d.Part.MainBody)
        tests=[('EMPTY_BODY',dict(body='Body_Empty')),('BODY_NOT_FOUND',dict(body='NoBody')),
               ('INVALID_PULL',dict(pull='0,0,0')),('INVALID_PULL',dict(pull='abc')),
               ('INVALID_PULL',dict(pull='AXIS:Missing')),('INVALID_MODE',dict(mode='both'))]
        for t in [(-1,.5,1.2,4.,1.5),(85,.5,1.2,4.,1.5),(1.5,0,1.2,4.,1.5),
                  (1.5,.5,-1,4.,1.5),(1.5,.5,4.,4.,1.5),(1.5,.5,5.,4.,1.5),
                  (1.5,.5,1.,4.,1.),(1.5,.5,1.,4.,.8),('abc',.5,1.,4.,1.5)]:
            tests.append(('INVALID_THRESHOLD',dict(cfg=t)))
        for i,(code,opts) in enumerate(tests):
            invoke(a,d,'M6-'+str(i+1),err=code,apply=1,path=dest,**opts)
            assert state(d)==before and not dest.exists()
        assert face_map(d,d.Part.MainBody)==colors
        report('negative baseline',before)
    prod=a.Documents.Add('Product')
    try:
        n=prod.Product.Products.Count
        invoke(a,prod,'M6-product',err='INVALID_DOC',apply=True,path=dest)
        assert prod.Product.Products.Count==n and not dest.exists()
    finally:
        prod.Close()
    with copy_part(a,folder,'2') as d:
        p=d.Part
        pre=state(d)
        colors=face_map(d,p.MainBody)
        faulty=folder/'F59_inject.CATScript'
        inject=b"' INJECT_AFTER_COLOR"
        raw=MACRO.read_bytes()
        assert raw.count(inject)==1
        faulty.write_bytes(raw.replace(inject,b'Err.Raise 799, , "F59 injected after color readback"'))
        result=invoke(a,d,'M6-injected',apply=1,path=dest,macro=faulty,err='WRITE_FAILED')
        after=state(d)
        end=face_map(d,p.MainBody)
        report('rollback',[pre,after,len(colors),sum(end.get(k)==v for k,v in colors.items()),dest.exists()])
        match=re.search(r'painted=(\d+) restored=(\d+)/(\d+) unprocessed=(\d+)',result)
        assert match and len(set(match.groups()[:3]))==1 and int(match[1])>0 and match[4]=='0'
        assert 'injected' in result and 'checkFace' not in result and pre==after and colors==end and not dest.exists()

def m0(a,folder):
    with copy_part(a,folder,'2') as d:
        p=d.Part
        s=d.Selection
        s.Clear()
        s.Add(p.MainBody)
        try:
            s.Search("Topology.Face,sel")
            report('Topology.Face',s.Count2)
        except Exception as e:
            report('Topology.Face',str(e))
        fs=faces(d,p.MainBody)
        assert len(fs)==47
        report('CGMFace counts',{str(kind):sum(m.GeometryName==kind for _,_,m in fs) for kind in [3,4,5,6,7]})
        cone=next(m for f,c,m in fs if m.GeometryName==6)
        report('cone',[cone.Angle,vec(cone,'GetAxis'),vec(cone,'GetPointsOnAxis',9)])
        report('cylinders',sorted(round(m.Radius,5) for f,c,m in fs if m.GeometryName==4))
        f,c,m=next(row for row in fs if row[1][2]>34.99)
        report('plane',[c,vec(m,'GetPlane',9),m.Area])
        assert abs(m.Area*1e6-8378.339)<.01
        s=d.Selection
        s.Clear()
        s.Add(f)
        vp=s.VisProperties
        before=vp.GetRealColor()[1:]+vp.GetRealInheritance(2)
        vp.SetRealColor(220,0,0,1)
        s.Clear()
        p.Update()
        s.Add(f)
        after=vp.GetRealColor()[1:]+vp.GetRealInheritance(2)
        s.Clear()
        g=p.HybridBodies.Add()
        pt=p.HybridShapeFactory.AddNewPointCoord(0.,0.,35.)
        g.AppendHybridShape(pt)
        p.Update()
        dist=m.GetMinimumDistance(p.CreateReferenceFromObject(pt))
        report('distance and RGB',[dist,before,after])
        assert dist<1e-5 and after[:3]==RGB[0]
    with copy_part(a,folder,'5') as d:
        p=d.Part
        sh=next(o for o in objects(p.MainBody.Shapes) if o._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]=='Shell')
        params=objects(p.Parameters.SubList(sh,True))
        report('Shell',[sh.InternalThickness.Value,sh.ExternalThickness.Value,[(o.Name,o.ValueAsString()) for o in params]])
        assert [o.Value for o in params[:4]]==[2.5,0.,1.,0.]
        report('body faces',[len(faces(d,b)) if b.Shapes.Count else 0 for b in objects(p.Bodies)])

def m1(a):
    raw=MACRO.read_bytes()
    assert raw.isascii() and not re.search(rb'(?<!\r)\n|\r(?!\n)',raw)
    assert raw.splitlines()[:2]==[b'Language="VBSCRIPT"',b'Const SCRIPT_VERSION = "v0.1"']
    version=a.SystemService.ExecuteScript(str(MACRO.parent),1,MACRO.name,'ProbeVersion',())
    assert version=='v0.1'
    report('M1',[version,len(raw),raw.count(b'\r\n'),sha(MACRO)])


def shot(a,folder,name):
    a.RefreshDisplay=True
    v=a.ActiveWindow.ActiveViewer
    v.RenderingMode=1
    vp=v.Viewpoint3D
    vp.ProjectionMode=1
    vp.PutSightDirection((.68,.55,1.) if name.startswith('M5') else (-.36,.55,1.))
    vp.PutUpDirection((0.,.876216,-.481919))
    if name.startswith('M2'):
        # Look into the side window at an oblique angle so the vertical frame is visible.
        vp.PutSightDirection((-.48,.82,1.))
        vp.PutUpDirection((0.,.773267,-.63408))
    v.Reframe()
    vp.Zoom=vp.Zoom*1.14
    v.Update()
    sleep(.3)
    path=folder/(name+'.jpg')
    v.CaptureToFile(5,str(path))
    with Image.open(path) as im:
        report(name,[im.format,im.size,sha(path)])
        assert im.format=='JPEG' and im.width>500
        im.verify()
    a.RefreshDisplay=False

def csv_rows(path,r):
    assert path.read_bytes().startswith(b'\xef\xbb\xbf')
    with path.open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream)
        assert reader.fieldnames==HEADER.split(',')
        rows=list(reader)
    assert len(rows)==int(r['totalWarnings'])==int(r['markersCreated'])
    assert len({row['WarningID'] for row in rows})==len(rows)
    for row in rows:
        assert len(row)==12 and row['Suggestion'] and not row['Suggestion'].isascii()
        sub=row['SubType']
        assert sub in CODES and sub.split('_')[0]==row['Category']
        assert row['Severity']=='P'+str(1+CODES.index(sub))
        row['xyz']=tuple(float(row[k+'_mm']) for k in 'XYZ')
        row['val']=float(row['MeasuredValue'])
        row['face']=int(re.search(r'face=(\d+)',row['SourceInfo'])[1])
        assert all(math.isfinite(v) for v in (*row['xyz'],row['val'],float(row['Threshold'])))
    for key,code in zip(KEYS,CODES):
        assert int(r[key])==sum(row['SubType']==code for row in rows)
    for idx,key in [(1,'minThickMm'),(2,'minFilletMm'),(3,'minDraftDeg'),(4,'maxStepRatio'),(5,'maxThickMm')]:
        values=[row['val'] for row in rows if row['SubType']==CODES[idx]]
        if values:
            assert abs((max if idx>=4 else min)(values)-float(r[key]))<.002,(idx,values,r)
    return rows

def check_tree(d,r,rows,body,tag):
    p=d.Part
    g=p.HybridBodies.Item(r['geoSet'])
    sub=objects(g.HybridBodies)
    assert [s.Name for s in sub]==['01_Draft_Warnings','02_Fillet_Warnings','03_Thickness_Warnings']
    all_pts=[sh for s in sub for sh in objects(s.HybridShapes) if sh.Name.startswith('DFM_')]
    assert len(all_pts)==len(rows)
    coords=[(pt,pt.Name.upper(),(pt.X.Value,pt.Y.Value,pt.Z.Value)) for pt in all_pts]
    line=sub[0].HybridShapes.Item('PullDir_Ref')
    assert color(d,line)[:3]==(0,180,0)
    pars=p.Parameters.RootParameterSet.ParameterSets.Item(r['paramSet']).DirectParameters
    values={q.Name.split('\\')[-1]:q.Value for q in objects(pars)}
    assert len(values)==26 and values['ScriptVersion']=='v0.1' and values['TargetBody']==body.Name
    assert values['CSV']==r['csv'] and values['DraftMode']=='BIDIR'
    for key in KEYS:
        assert values[key]==int(r[key])
    for key,metric in zip(['NominalThickness_mm','MinDraft_deg','MinFillet_mm','MinThickness_mm','MaxThickness_mm','MaxStepRatio'],
                          ['nominalThick','minDraftDeg','minFilletMm','minThickMm','maxThickMm','maxStepRatio']):
        assert abs(values[key]-float(r[metric]))<.000002
    fs=faces(d,body)
    by_face={}
    max_delta=0
    max_gap=0
    for row in rows:
        cat=CODES.index(row['SubType'])
        k=next(k for k,(_,nm,x) in enumerate(coords)
               if nm.startswith('DFM_'+row['SubType']+'_') and math.dist(x,row['xyz'])<.000002)
        pt,_,xyz=coords.pop(k)
        max_delta=max(max_delta,math.dist(xyz,row['xyz']))
        assert color(d,pt)[:3]==RGB[cat]
        ref=p.CreateReferenceFromObject(pt)
        j=row['face']-1
        gap=fs[j][2].GetMinimumDistance(ref)
        # Zero is a proven global minimum. Only re-search reordered or trimmed faces.
        if gap>0:
            for index,(_,_,meas) in enumerate(fs):
                distance=meas.GetMinimumDistance(ref)
                if distance<gap:
                    gap,j=distance,index
                if gap==0:
                    break
        assert gap<.000011,(gap,row)
        max_gap=max(max_gap,gap)
        by_face[j]=min(cat,by_face.get(j,99))
    actual={}
    for i,(f,c,m) in enumerate(fs):
        rgb=color(d,f)[:3]
        if rgb in RGB:
            actual[i]=RGB.index(rgb)
    assert actual==by_face and len(actual)==int(r['facesColored']),(by_face,actual)
    report(tag,dict(points=len(rows),faces=len(actual),parameters=len(values),maxXYZmm=max_delta,
                    maxDistanceMm=max_gap,colors=[list(actual.values()).count(i) for i in range(6)],
                    samples=values['WallSamples'],triangles=values['TriangleCount'],
                    tree=values['TreeReference'],axis=values['PullDirection']))
    return values

def check_areas(n,rows):
    def hits(code):
        return [row for row in rows if row['SubType']==code]
    if n=='2':
        assert all(hits(code) for code in CODES)
        windows=hits('DRAFT_UNDERCUT')
        report('window undercuts',[(row['val'],row['xyz']) for row in windows])
        assert {11,21}.issubset({round(row['xyz'][2]) for row in windows})
        assert {round(row['xyz'][0]) for row in windows if abs(row['val'])<.01}=={-8,8}
        assert len(windows)==4
        assert all('Concave' in row['SourceInfo'] for row in hits('FILLET_SMALL'))
        assert sorted(row['val'] for row in hits('FILLET_SMALL'))==[.3,.35]
        assert any(abs(row['val']-.5)<.01 for row in hits('DRAFT_LOW'))
        assert any(-33.1<=row['xyz'][0]<=-30.9 and row['val']==0 for row in hits('DRAFT_LOW'))
        assert any('1.5/3.5mm' in row['SourceInfo'] and abs(row['val']-7/3)<.001 and
                   abs(row['xyz'][0]-25)<.1 and 8.99<row['xyz'][1]<24.01 for row in hits('THICK_MUTATION'))
        for row in rows:
            x,y,z=row['xyz']
            sub=row['SubType']
            window=abs(x)<=8.01 and -40<=y<=-36.4 and 10.99<=z<=21.01
            rib=-33.4<=x<=-30.9 and -27.1<=y<=-3.9 and 20.4<=z<=32.6
            boss=math.hypot(x-20,y+14)<=2.3 and 23.4<=z<=32.6
            zone=8.94<=y<=24.06 and 28.99<=z<=34.21
            thin=zone and -48.06<=x<=-29.94
            thick=zone and -18.06<=x<=.06
            step=zone and 9.94<=x<=40.06
            assert window or rib or boss or thin or thick or step,row
            if sub==CODES[0]: assert window
            if sub==CODES[1]: assert thin and abs(row['val']-.8)<.001
            if sub==CODES[2]: assert (rib and row['val']==.3) or (boss and row['val']==.35)
            if sub==CODES[5]: assert thick and abs(row['val']-6)<.001
        report('M2 spatial',dict(warnings=len(rows),outside=0,step=[r['xyz'] for r in hits(CODES[4]) if '1.5/3.5mm' in r['SourceInfo']]))
    if n=='4':
        assert all('Convex' in row['SourceInfo'] for row in hits('FILLET_SMALL'))
        assert len(hits('FILLET_SMALL'))==4 and all(abs(row['val']-.6)<.001 for row in hits('FILLET_SMALL'))
        assert sum(abs(row['val']-.8)<.001 for row in hits('DRAFT_LOW'))==8
        assert len(hits('THICK_THIN'))==len(hits('THICK_THICK'))==1
        for row in rows:
            x,y,z=row['xyz']
            u=y*math.cos(math.pi/12)+z*math.sin(math.pi/12)
            v=z*math.cos(math.pi/12)-y*math.sin(math.pi/12)
            sub=row['SubType']
            if sub==CODES[1]: assert abs(row['val']-1.2)<.002 and -30.01<x<-9.99 and abs(u)<9.01 and abs(v-23.8)<.002
            if sub==CODES[5]: assert abs(row['val']-7.5)<.002 and 9.99<x<30.01 and abs(u)<9.01 and abs(v-17.5)<.002
            if sub==CODES[2]: assert v>24 and (abs(x)>43 or abs(u)>28)
            if sub==CODES[3] and row['val']>.7: assert abs(x)>40 or abs(u)>25
        report('M4 spatial',dict(draftedSides=8,smallRadii=4,thin=1,thick=1))

def verify(a,folder,n):
    tag='M'+n
    dest=OUT/(tag+'.csv')
    assert not dest.exists()
    artifact=folder/(tag+'_Result.CATPart')
    options=dict(pull=AXIS,cfg=DC) if n=='4' else {}
    with copy_part(a,folder,n) as d:
        p=d.Part
        b=p.MainBody
        assert p.IsUpToDate(b)
        if n=='4':
            assert b.Shapes.Count==1
            assert p.IsInactive(b.Shapes.Item(1)) is False
            report('IsInactive Solid',p.IsInactive(b.Shapes.Item(1)))
            obj=b.Shapes.Item(1)
            axis=vec(p.AxisSystems.Item('F59_CustomPullAxis'),'GetZAxis')
            report('dead solid',[obj.Name,obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0],axis])
            assert math.dist(axis,(0,-math.sin(math.pi/12),math.cos(math.pi/12)))<1e-8
            uni=invoke(a,d,'M4-single',mode='unidir',apply=False,**options)
            assert d.Saved
        if n=='5':
            second=p.Bodies.Item('Body_Second')
            second_colors=face_map(d,second)
            before=face_map(d,b)
            second_r=invoke(a,d,'M5-second',body='Body_Second',pull='0,0,2',mode='bidir')
            assert abs(float(second_r['nominalThick'])-3.)<.01 and second_r['body']=='Body_Second'
            assert face_map(d,b)==before and face_map(d,second)==second_colors and d.Saved
            options={'body':'PartBody'}
        if n in ('2','3'):
            before=(p.HybridBodies.Count,p.Parameters.Count,b.Shapes.Count,face_map(d,b))
            assert d.Saved
            prev=invoke(a,d,tag+'-preview',apply=0,path=dest,**options)
            after=(p.HybridBodies.Count,p.Parameters.Count,b.Shapes.Count,face_map(d,b))
            report('readonly',[before[:3],after[:3],len(before[-1]),d.Saved,before==after,dest.exists()])
            assert before==after and d.Saved and not dest.exists()
            if n=='2': assert all(int(prev[k]) for k in KEYS)
            if n=='3':
                assert int(prev['totalWarnings'])==0 and abs(float(prev['nominalThick'])-2.5)<=.1
                return
        shot(a,folder,tag+'_before')
        r=invoke(a,d,tag+'-write',apply=1,path=dest,**options)
        assert r['csv']==str(dest) and r['geoSet'].endswith('_01') and r['paramSet'].endswith('_01')
        if n=='2':
            assert all(prev[k]==r[k] for k in KEYS+['nominalThick','minDraftDeg','minFilletMm','minThickMm','maxThickMm','maxStepRatio'])
        if n=='4':
            assert int(uni['draftUndercut'])>int(r['draftUndercut']) and abs(float(r['nominalThick'])-3.)<.01
        rows=csv_rows(dest,r)
        check_areas(n,rows)
        values=check_tree(d,r,rows,b,tag+'-check')
        if n=='5':
            assert face_map(d,second)==second_colors
            assert values['ShellThickness_mm']==2.5 and 'ShellSkin=1' in values['TreeReference']
            assert any(abs(row['val']-2.5)<.001 and 'ShellSkin' in row['SourceInfo'] and row['xyz'][0]>31 for row in rows)
        shot(a,folder,tag+'_after')
        d.SaveAs(str(artifact))
        assert d.Saved
    if n=='2':
        # Keep the full native save/reopen test within 120 seconds per COM worker.
        (folder/'checkpoint.json').write_text(json.dumps([r,values],ensure_ascii=False),encoding='utf-8')
        return
    reopen_check(a,folder,n,r,values)

def reopen_check(a,folder,n,r,values):
    tag='M'+n
    dest=OUT/(tag+'.csv')
    artifact=folder/(tag+'_Result.CATPart')
    rows=csv_rows(dest,r)
    d=a.Documents.Open(str(artifact))
    try:
        assert Path(d.FullName)==artifact
        assert check_tree(d,r,rows,d.Part.MainBody,tag+'-reopen')==values
        if n=='2':
            r2=invoke(a,d,'M2-repeat',apply=True,path=folder/'repeat.csv')
            assert r2['geoSet'].endswith('_02') and r2['paramSet'].endswith('_02')
            assert all(r2[k]==r[k] for k in KEYS)
            assert d.Part.HybridBodies.Item(r2['geoSet']).HybridBodies.Count==3
            assert d.Part.Parameters.RootParameterSet.ParameterSets.Item(r2['paramSet']).DirectParameters.Count==26
    finally:
        d.Close()
    report('artifact SHA256',{f.name:sha(f) for f in [dest,artifact]})

def cylinder_controls(a,folder):
    """Temporary analytic controls. No extra files under the baseline directory."""
    d=a.Documents.Add('Part')
    try:
        p=d.Part
        b=p.MainBody
        p.InWorkObject=b
        sk=b.Sketches.Add(p.OriginElements.PlaneXY)
        sk.SetAbsoluteAxisData((0.,0.,0.,1.,0.,0.,0.,1.,0.))
        fac=sk.OpenEdition()
        fac.CreateClosedCircle(0.,0.,12.)
        fac.CreateClosedCircle(0.,0.,.4)
        sk.CloseEdition()
        p.Update()
        p.InWorkObject=sk
        p.ShapeFactory.AddNewPad(sk,3.)
        p.Update()
        fs=faces(d,b)
        radii=sorted(m.Radius for _,_,m in fs if m.GeometryName==4)
        assert len(radii)==2 and abs(radii[0]-.4)<1e-6
        report('M0 through hole',radii)
        r=invoke(a,d,'M0 complete cylinders',pull='-Z')
        assert r['filletSmall']=='0'
        assert not r['geoSet'] and abs(float(r['nominalThick'])-3)<.01
    finally:
        d.Close()
    d=a.Documents.Add('Part')
    try:
        p=d.Part
        b=p.MainBody
        p.InWorkObject=b
        sk=b.Sketches.Add(p.OriginElements.PlaneXY)
        fac=sk.OpenEdition()
        fac.CreateClosedCircle(0.,0.,12.)
        sk.CloseEdition()
        p.Update()
        p.InWorkObject=sk
        p.ShapeFactory.AddNewPad(sk,20.)
        p.Update()
        fs=faces(d,b)
        bottom=next(f for f,c,m in fs if abs(c[2])<.00001)
        side=next(f for f,c,m in fs if m.GeometryName==4)
        p.ShapeFactory.AddNewDraft(side,bottom,0,p.CreateReferenceFromName(""),0.,0.,1.,0,3.,0)
        p.Update()
        fs=faces(d,b)
        m=next(m for f,c,m in fs if m.GeometryName==6)
        report('M0 cone control',[3.,m.Angle,vec(m,'GetAxis')])
        r=invoke(a,d,'M0 cone slope',pull='+Z')
        assert abs(float(r['minDraftDeg'])-3)<.01
    finally:
        d.Close()
    assert not a.Documents.Count
    invoke_empty=a.SystemService.ExecuteScript(str(MACRO.parent),1,MACRO.name,'RunDFMScreeningNoUI',('','+Z','BIDIR',*IM,0,''))
    assert invoke_empty.startswith('ERR|code=INVALID_DOC|')
    report('M0 no document',invoke_empty)


def variant(folder,name,old,new):
    """Instrument only an isolated copy. Preserve ASCII, CRLF and the two no-UI entry points."""
    body=MACRO.read_text('ascii')
    assert body.count(old)==1
    path=folder/('test_'+name+'.CATScript')
    path.write_text(body.replace(old,new),encoding='ascii',newline='\r\n')
    return path

def marked(a,d,folder,name,**kwargs):
    path=folder/('case_'+name+'.csv')
    r=invoke(a,d,name,apply=1,path=path,**kwargs)
    return r,csv_rows(path,r)

def m8a(a,folder):
    with copy_part(a,folder,'2') as d:
        b=d.Part.MainBody
        fs=faces(d,b)
        flags=[(s._oleobj_.GetTypeInfo().GetDocumentation(-1)[0],d.Part.IsInactive(s)) for s in objects(b.Shapes)]
        assert all(active is False for _,active in flags)
        report('M8-1 IsInactive',flags)
        opaque=invoke(a,d,'M8-1 opaque')
        def opacity(value):
            for f in [b]+[v[0] for v in fs]:
                select(d,f).SetRealOpacity(value,1)
            d.Selection.Clear()
            d.Part.Update()
            actual=[select(d,f).GetRealOpacity()[1] for f,_,_ in fs]
            d.Selection.Clear()
            assert actual==[value]*len(fs)
            out=folder/('opacity'+str(value))
            d.ExportData(str(out),'wrl')
            raw=out.with_suffix('.wrl').read_text('ascii',errors='replace')
            trans=re.findall(r'\btransparency\s+([\d.]+)',raw)
            report('M8-1 opacity '+str(value),[len(fs),sorted(set(actual)),len(trans),sorted(set(trans))])
            return trans
        assert opacity(128)
        prev=invoke(a,d,'M8-1 transparent')
        assert opaque==prev
        assert all(select(d,f).GetRealOpacity()[1]==128 for f,_,_ in fs)
        d.Selection.Clear()
        entry='    ParseMesh raw,gMesh,gN,blocks,gLo,gHi'
        extra=variant(folder,'materials',entry,
            r'    raw=Pattern("(diffuseColor[^\r\n}]+)").Replace(raw,"ambientIntensity 0.25 specularColor 0 0 0 $1 shininess 0.35 transparency 0.5 emissiveColor 0 0 0")'+'\n'+entry)
        assert invoke(a,d,'M8-1 rich material',macro=extra)==opaque
        assert not opacity(255)

def m8ar(a,folder):
    with copy_part(a,folder,'2') as d:
        entry='    ParseMesh raw,gMesh,gN,blocks,gLo,gHi'
        bad=variant(folder,'invalid',entry,'    raw=Replace(raw,"diffuseColor","diffuseColor 1 0 0 diffuseColor")\n'+entry)
        bad_result=invoke(a,d,'M8-1 ambiguous',macro=bad,err='MESH_EXPORT_FAILED')
        assert '731' in bad_result
        r,rows=marked(a,d,folder,'M8-3-window',mode='UNIDIR')
        floor=[(row['val'],row['xyz']) for row in rows if row['SubType']==CODES[0] and
               abs(row['xyz'][2]-11)<.001 and abs(row['xyz'][0])<=8.001 and row['xyz'][1]<-35]
        report('M8-3 window floor',floor)
        assert floor and all(v== -90 for v,_ in floor)

@contextmanager
def prism(a,folder,name,points,height,plane='ZX'):
    """Create a closed profile and a single pad entirely in the private session."""
    assert not a.Documents.Count
    d=a.Documents.Add('Part')
    try:
        p=d.Part
        b=p.MainBody
        p.InWorkObject=b
        support=getattr(p.OriginElements,'Plane'+plane)
        sketch=profile(p,b,support,points,plane)
        p.ShapeFactory.AddNewPad(sketch,float(height))
        p.Update()
        assert p.IsUpToDate(b)
        d.SaveAs(str(folder/('case_'+name+'.CATPart')))
        report('profile '+name,[plane,points,height])
        yield d,p,b
    finally:
        d.Close()
        assert not a.Documents.Count

def profile(p,b,support,points,plane,z=0.):
    sk=b.Sketches.Add(support)
    axes=(1.,0.,0.,0.,1.,0.) if plane=='XY' else (0.,0.,1.,1.,0.,0.)
    sk.SetAbsoluteAxisData((0.,0.,float(z),*axes))
    fac=sk.OpenEdition()
    for (x,y),(u,v) in zip(points,points[1:]+points[:1]):
        fac.CreateLine(float(x),float(y),float(u),float(v))
    sk.CloseEdition()
    p.Update()
    p.InWorkObject=sk
    return sk

def edge_round(d,p,b,xyz,radius):
    sel=d.Selection
    sel.Clear()
    sel.Add(b)
    sel.Search('Topology.CGMEdge,sel')
    spa=d.GetWorkbench('SPAWorkbench')
    try:
        for i in range(1,sel.Count2+1):
            el=sel.Item2(i)
            m=spa.GetMeasurable(el.Reference)
            mid=vec(m,'GetPointsOnCurve',9)[3:6]
            if math.dist(mid,xyz)<.01:
                edge=el.Value
                break
        else:
            raise AssertionError(('edge missing',xyz))
    finally:
        sel.Clear()
    fillet=p.ShapeFactory.AddNewSolidEdgeFilletWithConstantRadius(edge,0,float(radius))
    p.Update()
    assert p.IsUpToDate(fillet)
    return fillet

def m8b(a,folder):
    with prism(a,folder,'round',[(0,0),(40,0),(40,30),(0,30)],8,'XY') as (d,p,b):
        live=edge_round(d,p,b,(0,0,4),2.)
        cut=edge_round(d,p,b,(40,30,4),.35)
        before=invoke(a,d,'M8-2 before pocket')
        assert before['filletSmall']=='1' and abs(float(before['minFilletMm'])-.35)<1e-5
        pl=p.HybridShapeFactory.AddNewPlaneOffset(p.OriginElements.PlaneXY,8.,False)
        b.InsertHybridShape(pl)
        p.UpdateObject(pl)
        sk=profile(p,b,p.CreateReferenceFromObject(pl),[(35,-1),(42,-1),(42,31),(35,31)],'XY',8.)
        p.ShapeFactory.AddNewPocket(sk,12.)
        p.Update()
        off=edge_round(d,p,b,(0,30,4),.25)
        assert not p.IsInactive(off)
        p.Inactivate(off)
        p.Update()
        assert p.IsUpToDate(b)
        flags=[p.IsInactive(s) for s in (live,cut,off)]
        radii=sorted(m.Radius for f,c,m in faces(d,b) if m.GeometryName==4)
        report('M8-2 history and final BRep',[flags,radii])
        assert flags==[False,False,True] and len(radii)==1 and abs(radii[0]-2.)<1e-6
        r,rows=marked(a,d,folder,'M8-2 after pocket and inactivation')
        pars=p.Parameters.RootParameterSet.ParameterSets.Item(r['paramSet']).DirectParameters
        tree={q.Name.split('\\')[-1]:q.Value for q in objects(pars)}['TreeReference']
        report('M8-2 TreeReference',tree)
        assert '0.25' not in tree and r['filletSmall']=='0' and abs(float(r['minFilletMm'])-2.)<1e-6
        # Withhold the first paste, then force a type mismatch on the next fresh copy.
        # A valid third attempt must still read the real post-pocket topology.
        call='    If Err.Number = 0 Then sel.PasteSpecial "CATPrtResultWithOutLink"'
        simulate=variant(folder,'empty_copy',call,
            '    If gStage="isolation" Then\n'
            '        gStage="empty-injected"\n'
            '    Else\n'+call+'\n    End If')
        tag='    If Err.Number = 0 Then TagCopy driver,stage'
        text=simulate.read_text('ascii')
        assert text.count(tag)==1
        text=text.replace(tag,
            '    If Err.Number=0 And gStage="empty-injected" Then\n'
            '        gStage="type-injection"\n'
            '    ElseIf Err.Number=0 And gStage="type-injection" Then\n'
            '        gStage="third-attempt"\n'
            '        Err.Raise 13,,"temporary TagCopy mismatch"\n'
            '    End If\n'+tag)
        simulate.write_text(text,encoding='ascii',newline='\r\n')
        retry=invoke(a,d,'M8-2 re-isolation',macro=simulate)
        assert retry['minFilletMm']=='2' and retry['filletSmall']=='0'



def m8c(a,folder):
    slope=10*math.tan(math.radians(.02))
    with prism(a,folder,'negative',[(0,0),(0,30),(10,30),(10,-slope)],20) as (d,p,b):
        r,rows=marked(a,d,folder,'M8-3-negative',mode='UNIDIR')
        walls=[(v['SubType'],v['val'],v['xyz']) for v in rows if v['xyz'][0]<0 and v['Category']=='DRAFT']
        report('M8-3 micro wall',walls)
        assert len(walls)==1 and walls[0][0]==CODES[3] and abs(walls[0][1]+.02)<.001
    x=3-14*math.tan(math.radians(.5))
    with prism(a,folder,'overhang',[(0,0),(0,20),(3,20),(3,3),(17,x),(17,20),(20,20),(20,0)],20) as (d,p,b):
        r,rows=marked(a,d,folder,'M8-3-covered')
        walls=[(v['SubType'],v['val'],v['xyz']) for v in rows if x<v['xyz'][0]<3 and 3<v['xyz'][2]<17 and v['Category']=='DRAFT']
        report('M8-3 inclined wall',walls)
        assert len(walls)==1 and walls[0][0]==CODES[0] and abs(walls[0][1]+.5)<.001
    with copy_part(a,folder,'3') as d:
        p=d.Part
        b=p.MainBody
        hf=p.HybridShapeFactory
        g=p.HybridBodies.Add()
        axis=hf.AddNewLinePtPt(p.CreateReferenceFromObject(hf.AddNewPointCoord(0.,0.,0.)),
                               p.CreateReferenceFromObject(hf.AddNewPointCoord(0.,0.,10.)))
        g.AppendHybridShape(axis)
        p.Update()
        p.InWorkObject=b
        rot=p.ShapeFactory.AddNewRotate2(p.CreateReferenceFromObject(axis),45.)
        p.Update()
        assert p.IsUpToDate(rot)
        # Check that a plane of the shell really rotated, independent of the feature setting.
        vectors=[vec(m,'GetPlane',9) for f,c,m in faces(d,b) if m.GeometryName==7]
        normals=[(v[4]*v[8]-v[5]*v[7],v[5]*v[6]-v[3]*v[8],v[3]*v[7]-v[4]*v[6]) for v in vectors]
        report('M8-4 rotated planes',normals)
        assert any(abs(abs(x)-abs(y))<.0001 and abs(x)>.7 for x,y,z in normals)
        r=invoke(a,d,'M8-4 rotated shell')
        assert int(r['totalWarnings'])==0 and abs(float(r['nominalThick'])-2.5)<.01
    # Check worst inter-ray angle for a finite, rotated parallel wall at a known internal point.
    angle=math.pi/8
    xy=[(x*math.cos(angle)-y*math.sin(angle),x*math.sin(angle)+y*math.cos(angle))
        for x,y in [(-1.25,-40),(1.25,-40),(1.25,40),(-1.25,40)]]
    with prism(a,folder,'span',xy,30,'XY') as (d,p,b):
        entry='    Summary=s & "|geoSet="'
        test=variant(folder,'span',entry,'    s=s & "|span=" & Num(SideSpan(Array(0,0,15),Frame(Array(0,0,1))))\n'+entry)
        r=invoke(a,d,'M8-4 probe 22.5',macro=test)
        error=abs(float(r['span'])/2.5-1)*100
        report('M8-4 span [true, uncorrected, measured, percent error]',[2.5,2.5/math.cos(angle),float(r['span']),error])
        assert error<.1 and r['thickThick']=='0'

def m8d(a,folder):
    ribs=[(0,0),(0,40),(3,40),(3,24.5),(15,24.5),(15,21.5),(3,21.5),(3,16.5),(15,16.5),(15,15),(3,15),(3,0)]
    with prism(a,folder,'ribs',ribs,40) as (d,p,b):
        no_path=variant(folder,'no_path','If Not MaterialPath(a,b) Then r=1',"' control: skip solid continuity")
        baseline=invoke(a,d,'M8-5 no path check',macro=no_path)
        assert int(baseline['thickMutation'])>0 and abs(float(baseline['maxStepRatio'])-2.)<.001
        r,rows=marked(a,d,folder,'M8-5-ribs')
        report('M8-5 mutations',[(v['xyz'],v['SourceInfo']) for v in rows if v['SubType']==CODES[4]])
        assert r['thickMutation']=='0' and abs(float(r['maxStepRatio'])-1.)<.001

def m8dr(a,folder):
    step=[(0,0),(0,40),(3.5,40),(3.5,20),(1.5,20),(1.5,0)]
    with prism(a,folder,'step',step,40) as (d,p,b):
        entry='If Dot(a(1),b(1))>0.94 Then'
        for name,cond in [('coplanar','='),('offset','<>')]:
            only=variant(folder,name,entry,entry.replace(' Then',' And a(3)'+cond+'b(3) Then'))
            r=invoke(a,d,'M8-5 '+name,macro=only)
            assert int(r['thickMutation'])>0 and abs(float(r['maxStepRatio'])-7/3)<.001
        r,rows=marked(a,d,folder,'M8-5-step')
        step=[(v['val'],v['xyz'],v['SourceInfo']) for v in rows if v['SubType']==CODES[4]]
        report('M8-5 connected transitions',step)
        assert any(abs(v-7/3)<.001 and abs(xyz[0]-20)<1. for v,xyz,_ in step)

def m8f(a,folder):
    for n,side,expect in [('2','Concave',[.3,.35]),('4','Convex',[.6]*4)]:
        with copy_part(a,folder,n) as d:
            opts=dict(cfg=DC,pull=AXIS) if n=='4' else {}
            r,rows=marked(a,d,folder,'M8-6-'+n,**opts)
            radii=[(row['val'],row['SourceInfo']) for row in rows if row['SubType']==CODES[2]]
            report('M8-6 radii '+n,radii)
            assert sorted(v for v,info in radii)==expect and all(side in info for v,info in radii)
            if n=='2':
                assert any(abs(row['val']-7/3)<.001 and '1.5/3.5mm' in row['SourceInfo'] for row in rows if row['SubType']==CODES[4])

def m8(a,folder,mode):
    {'8a':m8a,'8b':m8b,'8c':m8c,'8d':m8d,'8e':m8e,'8f':m8f,'8ar':m8ar,'8dr':m8dr,'8er':m8er}[mode](a,folder)


def m8e(a,folder):
    """Extra P0 controls for a standalone thickness and a partially painted rollback."""
    with prism(a,folder,'offset',[(0,0),(40,0),(40,30),(0,30)],3,'XY') as (d,p,b):
        face=next(f for f,c,m in faces(d,b) if abs(c[2]-3)<.001)
        offset=p.ShapeFactory.AddNewThickness(face,.5)
        p.Update()
        assert p.IsUpToDate(offset) and not p.IsInactive(offset)
        report('M8-2 offset',[offset.Offset.Name,offset.Offset.Value])
        expected=state(d)
        anchor='    If Err.Number = 0 Then sel.PasteSpecial "CATPrtResultWithOutLink"'
        transient=variant(folder,'transient',anchor,
            '    If Err.Number=0 And gStage="isolation" Then\n'
            '        gStage="injected-once"\n'
            '        Err.Raise -2147467259,,"injected transient COM failure"\n'
            '    End If\n'+anchor)
        control=invoke(a,d,'M8 temporary PasteSpecial failure',macro=transient)
        assert state(d)==expected and float(control['nominalThick'])>0
        r,rows=marked(a,d,folder,'M8-2-offset')
        pars=p.Parameters.RootParameterSet.ParameterSets.Item(r['paramSet']).DirectParameters
        tree={q.Name.split('\\')[-1]:q.Value for q in objects(pars)}['TreeReference']
        report('M8-2 standalone tree',tree)
        assert 'Thickness=0.5 (offset only)' in tree and 'Shell=' not in tree
        assert r['thickMutation']=='0' and abs(float(r['nominalThick'])-3.5)<.001

def m8er(a,folder):
    with copy_part(a,folder,'3') as d:
        expected=state(d)
        anchor='    If Err.Number = 0 Then sel.PasteSpecial "CATPrtResultWithOutLink"'
        persistent=variant(folder,'persistent',anchor,
            '    If Err.Number=0 Then Err.Raise -2147467259,,"injected persistent COM failure"')
        failure=invoke(a,d,'M8 persistent PasteSpecial failure',macro=persistent,err='MESH_EXPORT_FAILED')
        assert 'PasteSpecial -2147467259' in failure and state(d)==expected
    with copy_part(a,folder,'2') as d:
        before=state(d)
        colors=face_map(d,d.Part.MainBody)
        anchor='        gPainted=gPainted+1'
        faulty=variant(folder,'partial',anchor,anchor+'\n        If gPainted=3 Then Err.Raise 799,,"Partial paint test"')
        dest=folder/'partial.csv'
        result=invoke(a,d,'M8 partial rollback',apply=1,path=dest,macro=faulty,err='WRITE_FAILED')
        assert 'painted=3 restored=3/3 unprocessed=27' in result
        end=face_map(d,d.Part.MainBody)
        report('M8 partial readback',[len(colors),sum(end.get(k)==v for k,v in colors.items()),dest.exists()])
        assert state(d)==before and colors==end and not dest.exists()


def worker(mode,folder):
    original=win32.GetActiveObject('CATIA.Application')
    a=start(original,folder)
    assert a.Visible and a.Documents.Count==a.Windows.Count==0
    assert (a.SystemConfiguration.Release,a.SystemConfiguration.ServicePack)==(33,4)
    assert a.SystemService.Environ("F59_SESSION")==str(folder/'F59.key')
    try:
        a.DisplayFileAlerts=False
        a.RefreshDisplay=False
        report('environment',[a.SystemConfiguration.Version,a.SystemConfiguration.Release,a.SystemConfiguration.ServicePack,a.Documents.Count,datetime.datetime.now().isoformat()])
        m1(a)
        if mode=='2r':
            r,values=json.loads((folder/'checkpoint.json').read_text(encoding='utf-8'))
            reopen_check(a,folder,'2',r,values)
        elif mode=='0':
            m0(a,folder)
            cylinder_controls(a,folder)
        elif mode=='6': m6(a,folder)
        elif mode.startswith('8'): m8(a,folder,mode)
        else: verify(a,folder,mode)
        assert a.Documents.Count==0
        report('end documents',a.Documents.Count)
        (folder/'result.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        if a.Windows.Count==0 and a.Documents.Count==0:
            a.Quit()

def parent(modes):
    OUT.mkdir(exist_ok=True,parents=True)
    SHOTS.mkdir(exist_ok=True,parents=True)
    baseline=bases()
    fingerprint=sha(MACRO)
    for mode in modes:
        with tempfile.TemporaryDirectory(prefix='F59qa_') as tmp:
            work=Path(tmp)
            folders=set(work.parent.glob('F59_*.tmp'))
            subprocess.run([sys.executable,'-u',__file__,'worker',mode,tmp],check=True,timeout=120)
            assert bases()==baseline and sha(MACRO)==fingerprint
            assert not (set(work.parent.glob('F59_*.tmp'))-folders)
            result=json.loads((work/'result.json').read_text(encoding='utf-8'))
            # Split high-COM-volume groups. Every worker has an independent
            # visible session, a fresh document count check and a 120 s limit.
            if mode in ('2','8a','8d','8e'):
                subprocess.run([sys.executable,'-u',__file__,'worker',mode+'r',tmp],check=True,timeout=120)
                reopen=json.loads((work/'result.json').read_text(encoding='utf-8'))
                assert reopen['M1']==result['M1'] and reopen['end documents']==0
                result['second worker environment']=reopen.pop('environment')
                result['second worker end documents']=reopen.pop('end documents')
                result.update(reopen)
                assert bases()==baseline and sha(MACRO)==fingerprint
                assert not (set(work.parent.glob('F59_*.tmp'))-folders)
            result['read-only samples']=baseline
            for src in work.glob('M*.*'):
                if src.suffix in ('.CATPart','.csv','.jpg'):
                    shutil.copyfile(src,(SHOTS if src.suffix=='.jpg' else OUT)/src.name)
            log=DEST/'机验数据'
            log.mkdir(exist_ok=True)
            (log/('M'+mode+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            print('PASS',mode,flush=True)

if __name__=='__main__':
    if sys.argv[1:2]==['worker']:
        worker(sys.argv[2],Path(sys.argv[3]))
    else:
        if 'F59_REPORT_DIR' not in os.environ:
            DEST=REC/'回归复验'/datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            os.environ['F59_REPORT_DIR']=str(DEST)
            OUT,SHOTS=DEST/'机验产物',DEST/'机验截图'
        parent(sys.argv[1:] or ['0','2','3','4','5','6','8a','8b','8c','8d','8e','8f'])
