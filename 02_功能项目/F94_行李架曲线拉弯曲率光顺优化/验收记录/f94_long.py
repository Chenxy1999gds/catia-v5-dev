"""F94 M6 fixture. Rebuild only on a disposable copy of the read-only J08 baseline."""
from pathlib import Path
import json
import shutil
import stat
import numpy as np

LONG = "F94_J08_FullRail.CATPart"
DIST = {"Front":400., "Rear":420.}


def full_inputs(doc, key):
    h = doc.Part.HybridBodies.Item("M6_Rail").HybridShapes
    return [h.Item(k) for k in ("Full_Rail",key+"_A",key+"_E")]


def make_full(m, app, folder):
    name = folder/"J08copy.CATPart"
    shutil.copyfile(m.BASE/m.REAL,name)
    doc = app.Documents.Open(str(name))
    try:
        p = doc.Part
        ref = p.CreateReferenceFromObject
        f = p.HybridShapeFactory
        m.hide(doc,p.HybridBodies.Item(1),hidden=False)
        front, rear = [m.inputs(doc,k)[0] for k in DIST]
        sel = m.select(doc)
        sel.Search("Topology.CGMEdge,all")
        spa=doc.GetWorkbench("SPAWorkbench")
        refs=[sel.Item2(i).Reference for i in range(1,sel.Count2+1)
              if abs(spa.GetMeasurable(sel.Item2(i).Reference).Length-986.08)<.02]
        sel.Clear()
        m.check(len(refs)==1,"J08 中段不唯一")
        source=p.HybridBodies.Add()
        source.Name="M6_Reference"
        p.InWorkObject=source
        mid=f.AddNewExtract(refs[0])
        mid.PropagationType=3
        source.AppendHybridShape(mid)
        p.UpdateObject(mid)
        joined=f.AddNewJoin(ref(front),ref(mid))
        joined.AddElement(ref(rear))
        joined.SetDeviation(.001)
        joined.SetConnex(True)
        joined.SetSimplify(False)
        source.AppendHybridShape(joined)
        p.UpdateObject(joined)
        group=p.HybridBodies.Add()
        group.Name="M6_Rail"
        curve=m.paste_wire(doc,joined,doc,group)
        m.draw(doc,None,curve,"Full_Rail",(210,45,50))
        m.check(abs(m.length(doc,curve)-sum(m.length(doc,o) for o in (front,mid,rear)))<.01,"全长不匹配")
        ends=m.samples(app,doc,curve,1)
        print("J08",m.length(doc,curve),ends,flush=True)
        m.check(abs(min(ends[:,0])-2831.72356)<.002 and abs(max(ends[:,0])-4577.89993)<.002,ends)
        for key,dist in DIST.items():
            rev=bool((ends[0,0]>ends[1,0])==(key=="Front"))
            for suffix,offset,rgb in [("_A",dist,(35,190,140)),("_E",0.,(255,180,0))]:
                pt=f.AddNewPointOnCurveFromDistance(ref(curve),offset,rev)
                m.draw(doc,group,pt,key+suffix,rgb)
                print(key+suffix,m.xyz(app,doc,pt),flush=True)
        m.hide(doc,p.HybridBodies.Item(1),p.HybridBodies.Item("F94_Inputs"),source)
        doc.Product.PartNumber=Path(LONG).stem
        p.InWorkObject=group
        p.Update()
        app.ActiveWindow.ActiveViewer.Reframe()
        doc.SaveAs(str(folder/LONG))
    finally:
        doc.Close()
    m.check(not (m.BASE/LONG).exists(),"禁止覆盖已有基准件")
    shutil.copyfile(folder/LONG,m.BASE/LONG)
    (m.BASE/LONG).chmod(stat.S_IREAD)


def graph_accel(a,b,c,d,direction):
    # Independent graph y(x), z(x) form, in the end -> A traversal direction.
    q = 1+a*a
    return direction*(d*q*q-(10*a*b*c+3*b**3)*q+18*a*a*b**3)/q**4.5


def diagnostics(engine, poles, ret):
    import math
    n = len(poles)-1
    t = np.linspace(0.,1.,4001)
    def derivative(i):
        m=n-i
        basis=np.column_stack([math.comb(m,j)*t**j*(1-t)**(m-j) for j in range(m+1)])
        return basis@np.diff(poles,n=i,axis=0)*(math.factorial(n)/math.factorial(m))
    u,v,h,l=[derivative(i) for i in range(1,5)]
    x,y,z,w=[arr[:,:1] for arr in (u,v,h,l)]
    a=u[:,1:]/x
    b=(v[:,1:]-a*y)/x**2
    c=(h[:,1:]-3*b*x*y-a*z)/x**3
    d=(l[:,1:]-6*c*x*x*y-b*(3*y*y+4*x*z)-a*w)/x**4
    dd=graph_accel(a,b,c,d,np.sign(x))
    dk=(c*(1+a*a)-3*a*b*b)/(1+a*a)**3
    peak=abs(dd).max(0)
    jump=abs(dd[-1]-ret)
    weights=np.diff(poles[:,0])/(poles[-1,0]-poles[0,0])
    ratio=weights[:-1]/weights[1:]
    def cross_count(v, threshold):
        signs=np.sign(v[abs(v)>threshold])
        return int(np.count_nonzero(np.diff(signs)))
    counts=np.array([cross_count(dd[:,i],max(1e-14,peak[i]*1e-5)) for i in range(2)])
    ext=np.array([cross_count(col,1e-14) for col in dk.T])
    # Independent slope check on the re-exported support. Evaluate from A towards the endpoint.
    slope=abs(dk[::-1,0])
    progress=np.r_[0.,np.cumsum(np.linalg.norm(np.diff((engine.matrix(n,len(t))@poles)[::-1],axis=0),axis=1))]
    near=slope[progress<=100.]
    min_index=int(np.argmin(near))
    drop=float(near[0]/max(near[min_index],1e-14))
    recovery=float(near[min_index:].max()/max(near[min_index],1e-14))
    slope_checks=dict(drop_100=drop,recovery_100=recovery,min_offset=float(progress[min_index]),
                      dk_A=float(dk[-1,0]),min_abs_100=float(near[min_index]),
                      max_rebound_step=float(np.max(np.diff(slope))),
                      dk_from_A=dk[::-1000,0].tolist())
    return dict(ext=ext.tolist(),terrace=np.maximum(0,counts-ext).tolist(),xy_slope=slope_checks,
                weights=weights.tolist(),min_weight=float(weights.min()),max_ratio=float(np.maximum(ratio,1/ratio).max()),
                max_dkds=abs(dk).max(0).tolist(),max_d2kds2=peak.tolist(),comb_inf=counts.tolist(),
                g4_jump=jump.tolist(),d2k_ret_A=ret.tolist(),d2k_new_A=dd[-1].tolist())


def compare(m, key, r, poles, jet, fourth, direction):
    import hashlib
    baseline=json.loads((m.HERE/"M6_v02.json").read_text(encoding="utf8"))
    m.check(baseline["fixture"]==m.sha(m.BASE/LONG),"M6 基准件变化")
    base=baseline[key]
    samples=np.array(r["samples"],dtype="<f8")
    m.check(hashlib.sha256(samples.tobytes()).hexdigest()==base["sample_sha256"],"跨版本待调段不一致")
    case="M6_"+key[0]+r["style"][0].upper()
    previous=json.loads((m.HERE/"M6_v03.json").read_text(encoding="utf8"))[case]
    for name,field in (("samples","sample_sha256"),("retained","retained_sha256")):
        digest=hashlib.sha256(np.array(r[name],dtype="<f8").tobytes()).hexdigest()
        m.check(digest==previous[field],(case,name,"v0.3 测点不一致"))
    ret=graph_accel(*jet,fourth,direction)
    v03=diagnostics(m.engine,np.array(previous["poles"]),ret)
    now=diagnostics(m.engine,poles,ret)
    old=diagnostics(m.engine,np.array(base["poles"]),ret)
    m.check(now["min_weight"]>=.10 and now["max_ratio"]<=1.55,now)
    # The governing peak over the two projections must fall, including both endpoint and interior.
    for field,limit in [("max_dkds",.9),("max_d2kds2",.65),("g4_jump",.60)]:
        m.check(max(now[field])<limit*max(old[field]),(key,field,now,old))
    m.check(sum(now["comb_inf"])<sum(old["comb_inf"]),(now,old))
    for j,plane in enumerate(m.engine.PLANES):
        a=r["after"][plane]
        m.check(a["comb_inf"]==now["comb_inf"][j],(plane,now))
        for field in ("max_d2kds2","g4_jump"):
            m.check(abs(a[field]-now[field][j])<1e-9,(key,field,a[field],now[field][j]))
    return dict(current=now,v03=v03,v03_max=previous["deviation"]["max_mm"],baseline=old,old_max=base["deviation"]["max_mm"],old_degree=base["degree"])


def run(m,app,folder,open_copy,done):
    doc=open_copy(LONG,"M6")
    def signature():
        return [(m.length(doc,c), m.xyz(app,doc,a).tolist(),m.xyz(app,doc,e).tolist())
                for c,a,e in (full_inputs(doc,key) for key in DIST)]
    original=signature()
    m.check(abs(original[0][0]-1774.1068)<.001,"J08 全长边")
    m.capture(app,doc,"Front",folder,"M6","Before")
    preview=m.invoke(app,folder,doc,full_inputs(doc,"Front"),"M6_tight","--style","tight","--target","0.5",write=False)
    m.check(preview["ok"] and preview["style"]=="tight" and not preview["exceeds_target_dev"]
            and "catia" not in preview and signature()==original,preview.get("error"))
    done("M6_tight",preview)
    outputs=[]
    for style in ("balanced","fair"):
        for key in DIST:
            case="M6_"+key[0]+style[0].upper()
            flags=[] if style=="balanced" else ["--style",style]
            r=m.invoke(app,folder,doc,full_inputs(doc,key),case,*flags)
            m.check(r["ok"] and r["style"]==style and r.get("catia",{}).get("index")==len(outputs)+1,
                    (case,r.get("error"),r.get("bottleneck")))
            m.check(abs(r["catia"]["kept"]+DIST[key]-original[0][0])<.001,case)
            r.update(span_mm=DIST[key],full_length=original[0][0])
            outputs.append((case,key,r))
    doc.Part.Update()
    m.capture(app,doc,"Front",folder,"M6","After")
    dst=folder/"M6_After.CATPart"
    doc.SaveAs(str(dst))
    doc.Close()
    doc=app.Documents.Open(str(dst))
    doc.Part.Update()
    m.check(signature()==original,"M6 源几何变化")
    for case,key,r in outputs:
        r["audit"]=m.audit(app,doc,folder,case,r,key,full_inputs(doc,key))
        r["source_unchanged"]=True
        done(case,r)
    doc.Close()

