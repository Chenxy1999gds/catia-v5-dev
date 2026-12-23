"""Offline lexical and dimensional regression. No CATIA document is opened."""
from pathlib import Path
import tempfile,subprocess,sys,hashlib,json,os,time
root=Path.cwd()
rec=root/'验收记录'
src=root/'源码'
arc=rec/'历史版本归档/v0.4'
sys.path.insert(0,str(src))
import F88_AutoBoundingBox as b
main='F88_AutoBoundingBox.CATScript'
files=[main,'F88_AutoBoundingBox.py','F88_StartPython.CATScript','requirements.txt']
report={}
for path in (src,arc):
    version='v0.5' if path==src else 'v0.4'
    hashes={}
    for name in files:
        f=path/name
        x=f.read_bytes()
        hashes[name]=hashlib.sha256(x).hexdigest().upper()
        if path==arc:assert f.stat().st_file_attributes & 1
        if name.endswith('.CATScript'):
            assert x.decode('ascii').startswith('Language="VBSCRIPT"\r\n') and b'\n' not in x.replace(b'\r\n',b'')
            assert f'Const SCRIPT_VERSION = "{version}"'.encode() in x and b' As Selection' not in x
    report[version]=hashes
t0='#VRML V2.0 utf8\n# translation rotation scale Transform {\nWorldInfo { title "translation scale" }\nDEF Translation_Rotation_Scaling Transform { scale 0.001 0.001 0.001 children [\n'
shape='DEF Rotation.1 Shape { geometry IndexedFaceSet { coord Coordinate { point [0 0 0,1 0 0,0 2 0] } } }'
tail='\n] }'
cases=[t0+shape+tail,t0.replace('Translation_Rotation_Scaling','translation')+shape+tail,
       t0+shape.replace('Rotation.1','Transform')+tail,t0.replace('0.001','0.01')+shape+tail,
       t0+shape+' Transform { }'+tail,t0+shape+'] translation 1 2 3 }',
       t0.replace('scale','rotation 1 2 3 4 scale')+shape+tail,t0.replace('V2.0','V1.0')+shape+tail]
with tempfile.TemporaryDirectory(prefix='F88Lex_') as td:
    p=Path(td)
    code=(src/main).read_text('ascii').split('\n',1)[1]
    code+='''
Dim fso,source,i
Set fso=CreateObject("Scripting.FileSystemObject")
decimalSep="."
For i = 0 To WScript.Arguments.Count-1
    np=0 : nm=0 : ReDim px(255) : ReDim py(255) : ReDim pz(255) : ReDim meshNormals(63)
    source=fso.OpenTextFile(WScript.Arguments(i),1).ReadAll
    WScript.Echo CInt(ParseMesh(source))
Next
'''
    (p/'parser.vbs').write_text(code,'ascii')
    paths=[]
    ok=[]
    for j,case in enumerate(cases):
        target=p/f'{j}.wrl'
        paths.append(str(target))
        target.write_text(case,'ascii')
        try:b.read_cloud([target]);ok.append(True)
        except ValueError:ok.append(False)
    cmd=['cscript.exe','//nologo',str(p/'parser.vbs'),*paths]
    vb=[int(s)!=0 for s in subprocess.check_output(cmd,timeout=20).splitlines()]
    assert ok==vb==[True]*3+[False]*5,(ok,vb)
    report['lexical']=ok
points=b.np.array([[0.,0,0],[1,2,0],[2,4,0]])
assert b.np.isfinite(b._rectangle(points,b.np.array([0.,0,1]))).all()
report['collinear_projection']=True
assert not any(m in sys.modules for m in ('pycatia','trimesh','scipy.optimize'))
cmd=[sys.executable,'-B','-X','utf8','-c',"import sys;sys.path.insert(0,'源码');import F88_AutoBoundingBox;assert not {'trimesh','pycatia','scipy.optimize'}.intersection(sys.modules)"]
dur=[]
for _ in range(5):
    start=time.perf_counter()
    subprocess.run(cmd,check=True,timeout=10)
    dur.append(time.perf_counter()-start)
report['cold_seconds']=dur
report['samples']={f.name:hashlib.sha256(f.read_bytes()).hexdigest().upper() for f in
    [*sorted((root/'测试样件').glob('F88_*.CATPart')),next(root.parent.glob('F01_*/测试样件/*Tube.CATPart'))]}
(rec/'静态复核.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print('PASS',dur)
