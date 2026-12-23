"""Repeated timings use fresh files. Do not restart CATIA between versions."""
from matrix import *
import statistics
def trials(i,count):
    for py in (False,True):
        key='timing_'+names[i]+('_Python' if py else '_CATScript')
        rows=[]
        for j in range(count):
            with case(i) as d:
                obj=d.Part.MainBody
                before=status(d)
                dt,r=run(d,obj,py)
                assert status(d)[:5]==before[:5] and not str(r).startswith("Failed:"),r
                row=read(d,latest(d))
                assert abs(row['mm3']/([252000,0,0,1278603][i])-1)<.001
                rows.append(dict(seconds=dt,returned=r,box=row))
                print(key,j,dt,r.get('solve_s') if py else r.splitlines()[-1],flush=True)
        record(key,dict(median=statistics.median(x['seconds'] for x in rows),rows=rows))
if __name__=='__main__':
    for i in [0,3]:trials(i,int(sys.argv[1]))
