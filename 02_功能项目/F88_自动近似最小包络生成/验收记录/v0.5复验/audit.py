"""Audit recorded dimensions, frames, samples and artifacts without modifying CAD."""
from pathlib import Path
import json,hashlib,statistics,itertools
import numpy as np
rec=Path.cwd()/'验收记录'
def read(name):
    return json.loads((rec/name).read_text('utf8'))
data=read('机验明细.json')
static=read('静态复核.json')
cli=read('命令行实测.json')
assert all(row['code']==0 for k,row in cli.items() if k!='resolved')
for name,sha in static['v0.5'].items():
    assert hashlib.sha256((Path('源码')/name).read_bytes()).hexdigest().upper()==sha
max_axis=max_volume=bad_side=0
for key,r in data.items():
    if key.startswith('reopen_'):
        assert all('value' in row and not row.get('current',False) for row in r)
        continue
    if not isinstance(r,dict) or 'before' not in r:continue
    assert not r['residue'] and r['before'][:5]==r['after'][:5],(key,r)
    if 'boxes' not in r:
        assert r['before']==r['after'],(key,r)
        continue
    if key.startswith('base'):continue
    for row in r['boxes']:
        assert np.all(np.diff(row['mm'])<1e-7)
        assert ('axis_error' in row)==(row['mm'][1]>1e-7)
        if 'axis_error' in row:
            assert row['axis_types']==[0]*5 and not row['current']
        max_axis=max(max_axis,row.get('axis_error',0))
        max_volume=max(max_volume,abs(row['value']*1e9-row['mm3']))
        bad_side=max(bad_side,-row.get('min_margin',0),-row.get('support_margin',0))
assert max_axis<1e-7 and max_volume<1e-6 and bad_side<1e-7
expected={'SkewBlock':[120,60,35],'pads':[80,40,30],'foil':[1000,500,.01],
          'Skew_L_Bracket':[80,50,12],'Thin_Plate_0p05':[80,30,.05],
          'Multi_Surface_Set':[60,30,30],'Tilted_rectangle':[40,25,0],
          'Collinear':[20,0,0],'One_point':[0,0,0],'Circle_wire':[24,24,0]}
for lang in ('CATScript','Python'):
    for key,mm in expected.items():
        assert np.max(abs(np.array(data[key+'_'+lang]['boxes'][0]['mm'])-mm))<1e-4
    for key in ('SkewBlock','BentTube','OptBenchmark','DegenerateAndWire'):
        assert (rec/'机验产物'/f'F88_{key}_{lang}.CATPart').stat().st_size>10000
        saved=data['reopen_'+key+'_'+lang]
        originals={'DegenerateAndWire':['Tilted_rectangle','Collinear','One_point','Circle_wire','spline'],
                   'OptBenchmark':['OptBenchmark','combined','Skew_L_Bracket','Thin_Plate_0p05','Multi_Surface_Set']}.get(key,[key])
        for name,saved_row in zip(originals,saved,strict=True):
            row=data[name+'_'+lang]['boxes'][0]
            assert row['name']==saved_row['name'] and row['points']==saved_row['points'] and row['edges']==saved_row['edges']
            assert abs(row['value']-saved_row['value'])<1e-12 and saved_row.get('axis_error',0)<1e-7
            assert np.allclose(row['mm'],saved_row['mm'],atol=1e-7,rtol=0)
    assert abs(data['OptBenchmark_'+lang]['boxes'][0]['mm3']/(100/np.sqrt(2))**3-1)<.0001
    assert abs(data['BentTube_'+lang]['boxes'][0]['mm3']/1278603-1)<.001
    assert '_Plus1_' in data['combined_'+lang]['boxes'][0]['name'] and len(data['each_'+lang]['boxes'])==2
    for key,code in [('emptybody',513),('Empty',513),('sketch',515),('plane',517),('line',517)]:
        assert str(code) in data[key+'_'+lang]['returned']
    flag=str(lang=='Python')
    assert '555' in data['fault_'+flag]['result']
    for i,suffix in enumerate(('','_2','_3')):
        assert data[f'repeat_{i}_{flag}']['boxes'][0]['name']=='Block_Part_A_L120_W60_H35_mm'+suffix
    for key in ('SkewBlock','BentTube'):
        x=data[f'timing_{key}_{lang}']
        print(key,lang,'median',round(x['median'],6),'trials',[round(v['seconds'],6) for v in x['rows']])
for x in ('BentTube','OptBenchmark','SkewBlock'):
    for y in (['before','after','combined'] if x=='OptBenchmark' else ['before','after']):
        jpg=(rec/'机验截图'/f'{x}_{y}.jpg').read_bytes()
        assert jpg[:2]==b'\xff\xd8' and len(jpg)>3000
print('Max axis / volume / side discrepancy',max_axis,max_volume,bad_side)
