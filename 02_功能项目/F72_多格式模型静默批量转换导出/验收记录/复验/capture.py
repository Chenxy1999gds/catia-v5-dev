"""Capture all five CATIA views from the same verified data set."""
from common import *
SCRIPT_VERSION = "v0.1"
base=Path((w/"mixed.txt").read_text())
info=json.loads((base/'spa.json').read_text())
work=Path(info['work'])
shots=rec/"机验截图"
art=rec/"机验产物"
folder=base/'in'
assert app.Documents.Count==0
old=invoke("SnapshotSettings")
for ext,name in [('CATPart','Original'),('stp','STEP'),('igs','IGES')]:
    shutil.copyfile(work/(ext+'.CATPart'),art/('F72_Bracket_'+name+'.CATPart'))
for name in ('F72_Export_Manifest.csv','F72_Export_Summary.json'):
    shutil.copyfile(base/'out'/name,art/name)
for name in ('STEP/F72-BRK-001-B-20261225.stp','IGES/F72-BRK-001-B-20261225.igs'):
    shutil.copyfile(base/'out'/name,art/Path(name).name)
results={}
for name,path in [('01_Bracket',folder/'F72_Bracket.CATPart'),('02_Assembly',folder/'F72_MiniAssembly.CATProduct'),
                  ('03_Drawing',folder/'F72_Bracket_Drawing.CATDrawing'),('04_STEP',work/'stp.CATPart'),('05_IGES',work/'igs.CATPart')]:
    assert app.Documents.Count==0
    image=shots/(name+'.jpg')
    temp=base/(name+'_'+str(time.time_ns())+'.jpg')
    status=invoke('CaptureDocumentView',str(path),str(temp))
    print(name,status,flush=True)
    assert status.startswith('OK|') and temp.stat().st_size>16000
    assert temp.read_bytes()[:2]==b'\xff\xd8' and app.Documents.Count==0
    shutil.copyfile(temp,image)
    results[name]=dict(source=str(path),image=image.name,sha256=sha(image),bytes=image.stat().st_size)
assert old==invoke("SnapshotSettings")
save(base/'captures.json',results)
