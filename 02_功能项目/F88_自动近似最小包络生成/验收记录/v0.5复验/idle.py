"""Additional quiet-session run. Keep the preceding complete test set intact."""
from checks import *
import statistics
res={}
assert a.Windows.Count==0
for i,key in [(0,'SkewBlock'),(3,'BentTube')]:
    for py in (False,True):
        k=key+('_Python' if py else '_CATScript')
        times=[]
        for _ in range(3):
            with case(i) as d:
                t=d.Part.MainBody
                before=status(d)
                dt,r=run(d,t,py)
                after=status(d)
                assert before[:5]==after[:5] and not str(r).startswith('Failed:')
                info=read(d,latest(d),[t])
                assert info['min_margin']>-1e-7 and info['axis_error']<1e-7
                times.append(dict(seconds=dt,returned=r,box=info))
                print(k,dt,flush=True)
        res[k]=dict(median=statistics.median(x['seconds'] for x in times),rows=times)
with case(2) as d:
    sel=d.Selection
    sel.Clear()
    sel.Add(d.Part.MainBody)
    sel.Add(d.Part.Bodies.Item(2))
    items=call(src/main,'SelectedTargets',sel,0)
    res['preselected']=[x.Name for x in items]
    assert res['preselected']==['Skew_Tetrahedron_100','Skew_L_Bracket']
    print(res['preselected'])
(rec/'空闲会话复测.json').write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding='utf8')
