"""Run the archived baselines in the same quiet session, plus the tetrahedron."""
from checks import *
import statistics
path=rec/'空闲会话复测.json'
res=json.loads(path.read_text('utf8'))
assert a.Windows.Count==0
for i,key in [(0,'SkewBlock'),(3,'BentTube'),(2,'Tetrahedron')]:
    for py in (False,True):
        for old_version in ([True] if i!=2 else [True,False]):
            k=('base_' if old_version else '')+key+('_Python' if py else '_CATScript')
            times=[]
            for _ in range(1 if i==2 else 3):
                with case(i) as d:
                    t=d.Part.MainBody
                    before=status(d)
                    dt,r=run(d,t,py,baseline=old_version)
                    after=status(d)
                    assert before[:5]==after[:5] and not str(r).startswith('Failed:'),r
                    info=read(d,latest(d),[] if old_version else [t])
                    times.append(dict(seconds=dt,returned=r,box=info))
                    print(k,dt,flush=True)
            res[k]=dict(median=statistics.median(x['seconds'] for x in times),rows=times)
            path.write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding='utf8')
