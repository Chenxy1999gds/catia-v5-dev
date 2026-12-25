"""Exercise actual Open failure and output errors on a second fresh subset."""
from common import *
SCRIPT_VERSION = "v0.1"
assert app.Documents.Count==0
exe=pr/'runtime/F72_Engine/F72_Engine.exe'
base=Path(tempfile.mkdtemp(prefix='errors',dir=w))
d=base/'in'
d.mkdir()
out=base/'out'
out.mkdir()
(out/'VRML').write_text("control",encoding="ascii")
(d/'000_corrupt.CATPart').write_bytes(b'F72: invalid control file\r\n'*80)
shutil.copyfile(samples/'F72_Bracket.CATPart',d/'F72_Bracket.CATPart')
snap=invoke("SnapshotSettings")
r=subprocess.run([exe,'--session-key',key,'--source',d,'--output',out,'--formats','wrl,stp','--step-ap','214',
                  '--date','20261225','--yes'],timeout=145)
data=json.loads((out/'F72_Export_Summary.json').read_text(encoding='utf8'))
assert r.returncode==1 and data['counts']==dict(OK=1,SKIP=0,ERR=3)
assert data['details'][-1]['Status']=='OK' and (out/'VRML').read_text(encoding='ascii')=='control'
assert data['restored'] and not data['errors'] and app.Documents.Count==0 and snap==invoke('SnapshotSettings')
save(w/'errors.json',data)
