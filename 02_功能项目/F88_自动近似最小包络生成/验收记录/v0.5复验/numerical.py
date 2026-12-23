"""Compare the silhouette shortcut with full projection on random 3D hulls."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path.cwd()/'源码'))
import F88_AutoBoundingBox as b
import numpy as np
rng=np.random.default_rng(8805)
dif=[]
for scale in ([1,1,1],[1000,500,.01],[50,7,.05]):
    for i in range(12):
        R=np.linalg.qr(rng.normal(size=(3,3)))[0]
        pts=(rng.normal(size=(300,3))*scale)@R
        pts-=pts.mean(0)
        hull=b.ConvexHull(pts,qhull_options='QbB')
        shell=b._Silhouette(hull,pts)
        h=pts[hull.vertices]
        for n in [*R,*rng.normal(size=(5,3))]:
            frame=b._rectangle(h,n,shell)
            uv=h@frame[:2].T
            area=np.ptp(uv,axis=0).prod()
            # Independent check of the area at every projected hull edge.
            poly=uv[b.ConvexHull(uv,qhull_options='QbB').vertices]
            edges=poly-np.roll(poly,1,axis=0)
            u=edges/np.linalg.norm(edges,axis=1)[:,None]
            v=u[:,::-1]*[1,-1]
            exact=np.min(np.ptp(uv@u.T,axis=0)*np.ptp(uv@v.T,axis=0))
            dif.append(float(abs(area/exact-1)))
assert max(dif)<1e-6,max(dif)
from itertools import product
hits=[]
for dims in ((120,60,35),(1000,500,.01),(1,1,1)):
    for i in range(12):
        r=np.linalg.qr(rng.normal(size=(3,3)))[0]
        p=(np.array(list(product([0.,1.],repeat=3)))*dims)@r
        f,rank=b.find_basis(p)
        assert rank==3
        hits.append(float(max(abs(np.sort(np.ptp(p@f.T,axis=0))-np.sort(dims)))))
assert max(hits)<1e-6,max(hits)
data=dict(projections=len(dif),max_area_relative_error=max(dif),boxes=len(hits),max_dimension_error_mm=max(hits))
print(data)
(Path.cwd()/'验收记录/数值复核.json').write_text(json.dumps(data,indent=2),encoding='utf8')
