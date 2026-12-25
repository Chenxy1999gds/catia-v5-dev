"""Independent on-disk checks for either of the full export runs."""
import csv, json, io, hashlib, struct, re, sys, zipfile
from pathlib import Path
from collections import Counter
SCRIPT_VERSION = "v0.1"
base=Path(sys.argv[1])
out=base/'out'
manifest=out/'F72_Export_Manifest.csv'
summary=out/'F72_Export_Summary.json'
report=json.loads(summary.read_text(encoding='utf-8'))
assert report['restored'] and not report['errors'] and report['settings']==report['after_settings']
assert report['catia']==report['after_session'] and not report['catia']['documents']
assert report['counts']=={'OK':35,'SKIP':1,'ERR':0} and len(report['opened'])==8
assert report['version']==SCRIPT_VERSION
assert manifest.read_bytes().startswith(b'\xef\xbb\xbf')
with manifest.open(encoding='utf-8-sig',newline='') as fp:
    rows=list(csv.DictReader(fp))
assert rows==[{k:str(v) for k,v in row.items()} for row in report['details']]
assert len(rows)==36
assert ','.join(rows[0])=='Index,RelativePath,SourceDocType,PartNumber,Revision,TargetFormat,Status,OutputFile,SizeBytes,ElapsedSec,SettingNote,Note'
dirs=dict(zip("stp igs stl 3dxml wrl pdf dwg dxf".split(),"STEP IGES STL 3DXML VRML PDF DWG DXF".split()))
parts={"F72_AsmBase":"F72-BASE-101-A","F72_AsmPin":"F72-PIN-102-A","F72_Bracket":"F72-BRK-001-B",
       "F72_MiniAssembly":"F72-ASM-100-A","F72_Bracket_Drawing":"F72-BRK-001-B",
       "F72_Shaft_Special":"F72_SFT_002_","F72_Standalone_2D":"F72_Standalone_2D",
       "F72_Bracket_DupPN":"F72-BRK-001-B"}
counts=Counter()
files={}
for index,r in enumerate(rows,1):
    assert int(r['Index'])==index
    name=Path(r['RelativePath']).stem
    ext=r['TargetFormat']
    assert (base/'in'/r['RelativePath']).is_file()
    if r['Status']=='SKIP':
        assert name=='F72_MiniAssembly' and ext=='stl' and r['Note']=='UNSUPPORTED_CATPRODUCT_STL: CATIA V5 ProductDocument 不支持原生 ExportData 直接输出 STL'
        assert not r['OutputFile'] and r['SizeBytes']=='0'
        continue
    assert r['Status']=='OK'
    prefix=dirs[ext]+'/'+parts[name]+'-20261225'
    if name.endswith('_DupPN'):
        prefix+='_2'
        assert 'CONFLICT' in r['Note']
    if name=='F72_Bracket_Drawing':
        assert r['PartNumber']=='F72-BRK-001' and r['Revision']=='B'
        expected=[prefix+f'_Sheet_{i}.'+ext for i in (1,2)]
    else:
        expected=[prefix+'.'+ext]
    assert r['OutputFile'].split('|')==expected,r
    size=0
    for path in expected:
        assert path not in files
        buf=(out/path).read_bytes()
        if ext=='stp':assert buf.startswith(b'ISO-10303-21;') and b'END-ISO-10303-21;' in buf and b'FILE_SCHEMA' in buf
        if ext=='igs':assert buf.splitlines()[-1][72:73]==b'T'
        if ext=='stl':
            if buf.startswith(b'solid'): assert b'facet normal' in buf and b'endsolid' in buf
            else: assert len(buf)==84+50*struct.unpack_from('<I',buf,80)[0] and len(buf)>84
        if ext=='3dxml':
            assert buf.startswith(b'PK')
            with zipfile.ZipFile(io.BytesIO(buf)) as z:assert z.testzip() is None and 'Manifest.xml' in z.namelist()
        if ext=='wrl':assert buf.startswith(b'#VRML') and b'IndexedFaceSet' in buf
        if ext=='pdf':assert buf.startswith(b'%PDF-') and b'%%EOF' in buf[-1024:]
        if ext=='dwg':assert buf.startswith(b'AC10')
        if ext=='dxf':assert b'SECTION' in buf and b'EOF' in buf[-1024:]
        size+=len(buf)
        counts[ext]+=1
        files[path]=dict(size=len(buf),sha256=hashlib.sha256(buf).hexdigest())
    assert int(r['SizeBytes'])==size
assert set(files)=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p not in [manifest,summary]}
assert counts==dict(stp=6,igs=6,stl=5,wrl=6,pdf=3,dwg=3,dxf=3,**{'3dxml':6})
result=dict(root=str(base),counts=counts,total=len(files),total_bytes=sum(f['size'] for f in files.values()),files=files)
(base/'audit.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
print('PASS',counts,len(files),result['total_bytes'])
