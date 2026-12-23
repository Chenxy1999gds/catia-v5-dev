from common import *
def helper(func,*args):
    return call(qa/'Inspect.CATScript',func,*args)
def read(d,name,objects=()):
    p=d.Part
    g=p.HybridBodies.Item(name)
    params=p.Parameters.RootParameterSet.ParameterSets.Item(name).DirectParameters
    dims=np.array([params.Item(k).Value for k in ("Length_X","Width_Y","Height_Z")])
    rank=int(np.sum(dims>1e-7))
    edges,s=helper("Inspect",d,g).split("|")
    corners=np.fromstring(s,sep=" ").reshape(-1,3)
    info=dict(name=name,mm=dims.tolist(),mm3=float(np.prod(dims)),points=len(corners),edges=int(edges))
    assert (len(corners),int(edges))==[(1,0),(2,1),(4,4),(8,12)][rank],info
    if params.Count==3:return info
    vol=params.Item("Volume")
    info.update(value=vol.Value,display=vol.ValueAsString())
    assert abs(vol.Value*1e9-np.prod(dims))<1e-6+np.prod(dims)*1e-12,info
    if rank<2:
        assert not any(ax.Name==name for ax in p.AxisSystems)
        return info
    ax=p.AxisSystems.Item(name)
    data=np.fromstring(helper("Axes",ax),sep=" ").reshape(4,3)
    frame=data[1:]
    err=max(np.linalg.norm(data[0]-corners[0]),np.max(abs(frame@frame.T-np.eye(3))),abs(np.linalg.det(frame)-1),
            np.max(abs(corners[[1<<j for j in range(rank)]]-corners[0]-frame[:rank]*dims[:rank,None])))
    info.update(axis_error=float(err),axis_types=[ax.Type,ax.OriginType,ax.XAxisType,ax.YAxisType,ax.ZAxisType],current=bool(ax.IsCurrent))
    if objects:
        enc=" ".join(format(k,'.17g') for k in frame.flat)
        xyz=np.fromstring(" ".join(helper("Six",d,t,enc) for t in objects),sep=" ").reshape(-1,3,2,3)
        obs=np.einsum('nijk,ik->nij',xyz,frame)
        proj=(corners-data[0])@frame.T
        meas=obs-np.sum(frame*data[0],axis=1)[None,:,None]
        margin=np.array([meas[:,:,0].min(0)-proj.min(0),proj.max(0)-meas[:,:,1].max(0)])
        info.update(margins=margin.ravel().tolist(),min_margin=float(margin.min()))
        if objects[0].Name.startswith('Bent_Tube'):
            pts=np.loadtxt(rec/'弯管下界复核/support.txt')[:,3:].reshape(-1,3)
            q=(pts-data[0])@frame.T
            info['support_margin']=float(min(q.min(),(dims-q).min()))
    return info
def latest(d):
    g=d.Part.HybridBodies
    return g.Item(g.Count).Name
def status(d):
    p=d.Part
    return [bool(a.RefreshDisplay),bool(a.DisplayFileAlerts),p.InWorkObject.Name,[x.Name for x in p.AxisSystems if x.IsCurrent],
        a.Windows.Count,p.HybridBodies.Count,p.AxisSystems.Count,p.Parameters.RootParameterSet.ParameterSets.Count]
def fixture(d,kind):
    name=helper("Fixture",d,kind)
    return d.Part.MainBody if kind in ('pads','foil') else d.Part.HybridBodies.Item(name)
if __name__=='__main__':
    for key in sys.argv[1:]:
        for py in [False,True]:
            i=int(key) if key.isdigit() else 2 if key in ('multi','each') else None
            with case(i) as d:
                p=d.Part
                t=p.MainBody if i!=None else fixture(d,key)
                if key in ('multi','each'):t=(t,p.Bodies.Item(2))
                elif i==1:t=p.HybridBodies.Item(1)
                before=status(d)
                print(key,py,before,flush=True)
                dt,r=run(d,t,py,each=key=='each')
                print(round(dt,4),r,flush=True)
                print(status(d))
                if str(r).startswith("Failed:"):continue
                objs=list(t) if isinstance(t,tuple) else [t] if i!=1 and key!='spline' else list(t.HybridShapes) if key=='spline' else []
                print(read(d,latest(d),objs if key!='each' else []),flush=True)
