from matrix import *
def injected(py):
    with case(0) as d, tempfile.TemporaryDirectory(prefix="F88Fault_") as tmp:
        obj=d.Part.MainBody
        before=status(d)
        dirs=folders()
        path=Path(tmp)/main
        original=(src/main).read_bytes()
        where=b'    WriteSizes params,low,high'
        assert original.count(where)==1
        path.write_bytes(original.replace(where,where+b'\r\n    Err.Raise 555,,"After volume"'))
        if py:
            prev=b.KERNEL_SOURCE
            try:
                b.KERNEL_SOURCE=path
                try:run(d,obj,py)
                except RuntimeError as exc:r=str(exc)
            finally:b.KERNEL_SOURCE=prev
        else:r=call(path,'BuildAutoBox',d,obj)
        after=status(d)
        record('fault_'+str(py),dict(result=r,before=before,after=after,residue=sorted(folders()-dirs)))
        assert '555' in r and before==after and not (folders()-dirs)
def repeats(py):
    with case(0) as d:
        p=d.Part
        obj=p.MainBody
        obj.Name='Block:Part?A'
        ns=[]
        for i in range(3):
            ns+=check(d,obj,py,'repeat_%d_%s'%(i,py),[obj])
            if i==0:
                assert ns[0]=='Block_Part_A_L120_W60_H35_mm',ns
                p.AxisSystems.Item(ns[0]).IsCurrent=True
        assert ns[1:]==[ns[0]+'_2',ns[0]+'_3'],ns
def collision():
    with case(0) as d:
        p=d.Part
        obj=p.MainBody
        name=obj.Name+'_L120_W60_H35_mm'
        ax=p.AxisSystems.Add()
        ax.Name=name
        p.UpdateObject(ax)
        ax.IsCurrent=True
        names=check(d,obj,False,'axisOnly',[obj])
        assert names==[name+'_2']
def contamination():
    with case(0) as d:
        p=d.Part
        obj=p.MainBody
        grp=p.HybridBodies.Add()
        grp.Name='Visible_control'
        pt=p.HybridShapeFactory.AddNewPointCoord(7777,8888,9999)
        grp.AppendHybridShape(pt)
        p.UpdateObject(pt)
        show(d,[grp],True)
        show(d,[pt],True)
        check(d,obj,False,'visibleOther',[obj])
def flags():
    initial=a.RefreshDisplay,a.DisplayFileAlerts
    try:
        with case(3) as d:
            p=d.Part
            p.AxisSystems.Item(1).IsCurrent=True
            a.RefreshDisplay=True
            a.DisplayFileAlerts=False
            check(d,p.MainBody,True,'active',[p.MainBody])
    finally:a.RefreshDisplay,a.DisplayFileAlerts=initial
if __name__=='__main__':
    for fn in (lambda:injected(False),lambda:injected(True),flags,collision,contamination,lambda:repeats(False),lambda:repeats(True)):
        try:fn()
        except Exception:traceback.print_exc()
