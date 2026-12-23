"""Non-interactive CATIA checks, recording independent witnesses and snapshots."""
from checks import *
import hashlib, traceback
out=rec/'机验产物'
pics=rec/'机验截图'
results=rec/'机验明细.json'
names=['SkewBlock','DegenerateAndWire','OptBenchmark','BentTube']
def record(key,data):
    entries=json.loads(results.read_text(encoding='utf8')) if results.exists() else {}
    entries[key]=data
    results.write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf8')
    print(key,str(data)[:105],flush=True)
def folders():
    return set(str(q) for q in Path(tempfile.gettempdir()).glob("F88_*") if q.is_dir())
def show(d,objs,visible):
    sel=d.Selection
    sel.Clear()
    for o in objs:sel.Add(o)
    sel.VisProperties.SetShow(0 if visible else 1)
    sel.Clear()
def paint(d,ns):
    for n in ns:
        group=d.Part.HybridBodies.Item(n)
        sel=d.Selection
        sel.Clear()
        for o in group.HybridShapes:sel.Add(o)
        sel.VisProperties.SetRealColor(255,137,22,0)
        sel.VisProperties.SetRealWidth(4,1)
        sel.Clear()
        for ax in d.Part.AxisSystems:
            if ax.Name==n:show(d,[ax],True)
def snap(d,i,which):
    w=a.ActiveWindow
    old_layout=w.Layout
    try:
        w.Layout=1
        helper('Scene',d,i)
        viewer=w.ActiveViewer
        viewer.ZoomIn()
        if i==3:viewer.ZoomIn()
        viewer.Update()
        time.sleep(.22)
        path=pics/f'{names[i]}_{which}.jpg'
        with tempfile.TemporaryDirectory(prefix="F88Shot_") as folder:
            jpg=Path(folder)/"frame.jpg"
            viewer.CaptureToFile(5,str(jpg))
            assert jpg.stat().st_size>3000
            shutil.copyfile(jpg,path)
    finally:w.Layout=old_layout
def check(d,t,py,key,objects=(),high=False,each=False,baseline=False,expect=None):
    old=status(d)
    dirs=folders()
    try:
        dt,r=run(d,t,py,high,each,baseline)
    except RuntimeError as e:
        if not expect:raise
        r=str(e)
        dt=None
    after=status(d)
    info=dict(seconds=dt,returned=r,before=old,after=after,residue=sorted(folders()-dirs))
    if expect:
        assert expect in str(r) and old==after,(expect,info)
    else:
        if str(r).startswith("Failed:"):raise ValueError(r)
        ng=len(t) if each else 1
        assert after[5]-old[5]==ng and after[7]-old[7]==ng,info
        rows=[]
        for j in range(ng):
            name=d.Part.HybridBodies.Item(old[5]+1+j).Name
            row=read(d,name,[t[j]] if each else objects)
            rows.append(row)
        info['boxes']=rows
        assert after[6]-old[6]==sum('axis_error' in x for x in rows),info
    record(key,info)
    assert not info['residue'] and old[:5]==after[:5],info
    return [x['name'] for x in info.get('boxes',())]
def save_copy(d,i,lang,ns):
    paint(d,ns)
    helper('Scene',d,i)
    a.ActiveWindow.ActiveViewer.Update()
    d.Save()
    path=out/f'F88_{names[i]}_{lang}.CATPart'
    shutil.copyfile(d.FullName,path)
    return path
def reopen(path,ns,key):
    with case(path) as d:
        rows=[read(d,n) for n in ns]
        record('reopen_'+key,rows)
def suite(test,py):
    lang='Python' if py else 'CATScript'
    suffix='_'+lang
    if test in ('pads','foil'):
        with case(None) as d:
            obj=fixture(d,test)
            assert obj.Shapes.Count==(3 if test=='pads' else 1)
            check(d,obj,py,test+suffix,[obj])
        return
    if test in ('base0','base3','base2','high','bench0','bench3'):
        i=3 if test=='high' else int(test[-1])
        with case(i) as d:
            obj=d.Part.MainBody
            check(d,obj,py,test+suffix,[obj] if not test.startswith('base') else [],
                  high=test=='high',baseline=test.startswith('base'))
        return
    if test=='each':
        with case(2) as d:
            items=(d.Part.MainBody,d.Part.Bodies.Item(2))
            check(d,items,py,test+suffix,each=True)
        return
    if test=='errors':
        with case(1) as d:
            p=d.Part
            for kind,code in [('Empty','513'),('emptybody','513'),('sketch','515'),('plane','517'),('line','517')]:
                t=p.MainBody if kind=='emptybody' else p.HybridBodies.Item(kind) if kind=='Empty' else fixture(d,kind)
                check(d,t,py,kind+suffix,expect=code)
            spl=fixture(d,'spline')
            first=p.HybridBodies.Item('One_point')
            try:dt,r=run(d,(first,p.HybridBodies.Item('Empty'),spl),py,each=True)
            except RuntimeError as e:r=str(e)
            assert '513' in r and 'spline' in r and 'One_point' in r,r
            record('stop'+suffix,r)
        return
    i=int(test)
    ns=[]
    with case(i) as d:
        p=d.Part
        primary=p.MainBody
        if i==2:
            others=[p.Bodies.Item(2),p.Bodies.Item(3),p.HybridBodies.Item('Multi_Surface_Set')]
            show(d,others,False)
        if i!=1:
            if not py:snap(d,i,"before")
            ns+=check(d,primary,py,names[i]+suffix,[primary])
            paint(d,ns)
            if not py:snap(d,i,"after")
        if i==2:
            show(d,[others[0]],True)
            show(d,[p.HybridBodies.Item(ns[0]),p.AxisSystems.Item(ns[0])],False)
            ns+=check(d,(primary,others[0],primary),py,'combined'+suffix,[primary,others[0]])
            paint(d,ns[1:])
            if not py:snap(d,i,'combined')
            show(d,[p.HybridBodies.Item(ns[0]),p.AxisSystems.Item(ns[0]),*others],True)
            for j,obj in enumerate(others):
                ns+=check(d,obj,py,obj.Name+suffix,list(obj.HybridShapes) if j==2 else [obj])
        if i==1:
            for name in ('Tilted_rectangle','Collinear','One_point','Circle_wire','spline'):
                obj=fixture(d,name) if name=='spline' else p.HybridBodies.Item(name)
                ns+=check(d,obj,py,name+suffix,list(obj.HybridShapes) if name=='spline' else [])
        path=save_copy(d,i,lang,ns)
    reopen(path,ns,names[i]+suffix)
if __name__=='__main__':
    print(a.SystemConfiguration.Release,a.SystemConfiguration.ServicePack,a.Windows.Count)
    for test in sys.argv[1:]:
        if test=='init':
            results.write_text('{}',encoding='utf8')
            continue
        name,_,mode=test.partition('/')
        for py in (False,True):
            if mode and int(mode)!=int(py):continue
            try:suite(name,py)
            except Exception:traceback.print_exc()
    print('finished',a.Windows.Count)
