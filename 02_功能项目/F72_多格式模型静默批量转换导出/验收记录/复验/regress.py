"""Isolated regressions. Precondition: run isolated_host.py in a fresh TEMP folder."""
from common import *
SCRIPT_VERSION = "v0.1"
exe = pr/"runtime/F72_Engine/F72_Engine.exe"
base = Path(tempfile.mkdtemp(prefix="reg",dir=w))
(w/'reg.txt').write_text(str(base))
saved={}
def save_case(name,row):
    saved[name]=row
    save(base/'regression.json',saved)
    print(name,'PASS',flush=True)
def fixture(label,names):
    d=base/label/'in'
    d.mkdir(parents=True)
    for name in names:
        target=d/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(samples/name,target)
    return d
def run(name,folder,fmt,*args,output=None,code=0):
    out=output or base/(name+'-out')
    pre=invoke('SnapshotSettings')
    docs=invoke('GetSessionInfo')
    r=subprocess.run([exe,'--session-key',key,'--source',folder,'--output',out,'--formats',fmt,
                      '--date','20261225','--yes',*args],capture_output=True,timeout=250)
    print(r.stdout.decode('utf8'),r.stderr.decode('utf8'),flush=True)
    assert r.returncode==code
    data=json.loads((out/'F72_Export_Summary.json').read_text(encoding='utf8'))
    assert data['restored'] and data['settings']==data['after_settings'] and not data['errors']
    assert pre==invoke('SnapshotSettings') and docs==invoke('GetSessionInfo')
    return out,data
brk='F72_Bracket.CATPart'
shaft='SubFolder/F72_Shaft_Special.CATPart'
dup='SubFolder_Dup/F72_Bracket_DupPN.CATPart'
assert app.Documents.Count==0
for ap,num,schema in [('203',0,'CONFIG_CONTROL_DESIGN'),('214',4,'AUTOMOTIVE_DESIGN'),('242',5,'AP242_MANAGED')]:
    d=fixture(ap,[brk])
    out,data=run('AP'+ap,d,'step','--step-ap',ap,'--layout','flat')
    stp=out/'F72-BRK-001-B-20261225.stp'
    header=re.search(rb'FILE_SCHEMA\s*\((.*?)\)\s*;',stp.read_bytes(),re.S)[1].decode()
    row=data['details'][0]
    assert schema in header and f'AttAP={num}' in row['SettingNote'] and data['counts']['OK']==1
    save_case('AP'+ap,dict(schema=header,note=row['SettingNote'],before=data['settings'],after=data['after_settings']))
d=fixture('collision',[brk,dup])
target=base/'conflict'
target.mkdir()
existing=target/'F72-BRK-001-B-20261225.stp'
existing.write_bytes(b'known control')
out,data=run('skip',d,'stp','--layout','flat','--conflict','skip',output=target)
assert data['counts']['SKIP']==2 and existing.read_bytes()==b'known control'
save_case('skip',data['details'])
out,data=run('overwrite',d,'stp','--layout','flat','--conflict','overwrite',output=target)
assert data['counts']['OK']==2 and existing.read_bytes().startswith(b'ISO-10303-21;') and existing.stat().st_size==data['details'][-1]['SizeBytes']
save_case('overwrite',data['details'])
d=fixture('mirror',[brk,shaft,dup])
out,data=run('mirror',d,'vrml','--layout','mirror','--empty-rev-token','NA','--manifest-json',base/'copy.json')
assert (out/'SubFolder/F72_SFT_002_-NA-20261225.wrl').is_file()
assert (out/'SubFolder_Dup/F72-BRK-001-B-20261225.wrl').is_file()
assert (base/'copy.json').read_bytes()==(out/'F72_Export_Summary.json').read_bytes()
save_case('mirror',data['details'])
out,data=run('top',d,'iges','--no-recursive')
assert len(data['opened'])==1 and data['opened'][0]['source']==brk
save_case('no_recursive',data['details'])
d=clone('draw')
links=check_links(d)
out,data=run('twoD',d,'pdf,dwg','--pdf-multisheet','single')
assert len(data['opened'])==2 and all(row['source'].endswith('.CATDrawing') for row in data['opened'])
assert data['counts']['OK']==4 and len(list(out.rglob('*.pdf')))==3
save_case('twoD',dict(links=links,opened=data['opened'],details=data['details']))
d=fixture('mixed_bad',[brk,shaft])
(d/'000_bad.CATPart').write_bytes(b'not a valid CATIA document')
out,data=run('corrupt',d,'stp','--step-ap','214',code=1)
assert data['counts']==dict(OK=2,ERR=1,SKIP=0) and data['details'][0]['Status']=='ERR'
save_case('corrupt',data['details'])
d=fixture('user',[brk,shaft])
path=d/brk
original=sha(path)
doc=app.Documents.Open(str(path))
try:
    doc.Product.Revision="UNSAVED"
    assert not doc.Saved
    out,data=run('protected',d,'stp,stl','--step-ap','242')
    assert app.Documents.Count==1 and Path(doc.FullName)==path and doc.Product.Revision=='UNSAVED'
    assert not doc.Saved and sha(path)==original and data['counts']['OK']==4
    assert not data['opened'][0]['new'] and data['opened'][1]['new']
    assert (out/'STEP/F72-BRK-001-UNSAVED-20261225.stp').is_file()
    save_case('protected',dict(before=data['catia'],after=data['after_session'],opened=data['opened'],
            saved=bool(doc.Saved),revision=doc.Product.Revision,disk_before=original,disk_after=sha(path)))
finally:
    old=app.DisplayFileAlerts
    try:
        app.DisplayFileAlerts=False
        doc.Close()
    finally:app.DisplayFileAlerts=old
d=fixture('empty',[])
out,data=run('empty',d,'all')
assert not data['details'] and not data['opened']
save_case('empty',data['counts'])
print('FINAL',invoke('GetSessionInfo'),invoke('SnapshotSettings'))
