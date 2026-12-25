"""Run a dedicated no-window CATIA -batch process for SPA verification."""
from pathlib import Path
import tempfile,sys,os,subprocess,shutil,json
SCRIPT_VERSION = "v0.1"
root=Path(sys.argv[1]).resolve()
work=Path(tempfile.mkdtemp(prefix="spa_",dir=root))
exe=Path(r"D:\Program Files\Dassault Systemes\B33\win_b64\code\bin\CATSTART.exe")
config=Path(r"D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt")
settings=work/'settings'
shutil.copytree(Path(os.environ["APPDATA"])/"DassaultSystemes/CATSettings",settings)
env=config.read_text(encoding="mbcs").replace(r"CSIDL_APPDATA\DassaultSystemes\CATSettings", str(settings))
assert "CATUserSettingPath="+str(settings) in env
(work/config.name).write_text(env,encoding="mbcs")
macro=work/'measure.CATScript'
macro.write_text(r'''Language="VBSCRIPT"
Const SCRIPT_VERSION = "v0.1"
Sub CATMain()
    Dim fs, folder, lib, dest, out, item, bridge, status, prev
    Set fs = CreateObject("Scripting.FileSystemObject")
    folder = CATIA.SystemService.Environ("F72_MEASURE")
    lib = CATIA.SystemService.Environ("F72_MACROS")
    dest = CATIA.SystemService.Environ("F72_RESULT")
    bridge = "F72_CatiaBridge.CATScript"
    Set out = fs.CreateTextFile(dest & "\measure.txt", True, True)
    On Error Resume Next
    prev = CATIA.SystemService.ExecuteScript(lib, 1, bridge, "SnapshotSettings", Array(""))
    out.WriteLine prev
    For Each item In Array("in\F72_Bracket.CATPart", "out\STEP\F72-BRK-001-B-20261225.stp", "out\IGES\F72-BRK-001-B-20261225.igs")
        Err.Clear
        status = CATIA.SystemService.ExecuteScript(lib, 1, bridge, "ImportAndMeasure3D", Array(folder & "\" & item, dest & "\" & fs.GetExtensionName(item) & ".CATPart"))
        out.WriteLine item & "|" & status & "|" & Err.Number & "|" & Err.Description & "|" & CATIA.Documents.Count
    Next
    out.WriteLine CATIA.SystemService.ExecuteScript(lib, 1, bridge, "SnapshotSettings", Array(""))
    out.Close
End Sub
''',encoding="ascii")
print(work,flush=True)
result=subprocess.run([exe,"-run",f'CNEXT.exe -batch -macro "{macro}"',"-env",config.stem,
                       "-direnv",work,"-nowindow"],cwd=exe.parent,timeout=180,
                      env=dict(os.environ,F72_MEASURE=str(root),F72_RESULT=str(work),
                               F72_MACROS=str(Path.cwd()/'源码'),__COMPAT_LAYER='RunAsInvoker'),
                      creationflags=subprocess.CREATE_NO_WINDOW)
print("batch",result.returncode)
data=(work/'measure.txt').read_text(encoding='utf-16').splitlines()
print(*data,sep='\n')
assert result.returncode==0 and data[0]==data[-1] and len(data)==5
values={}
for line in data[1:-1]:
    name,status,v,a,code,desc,count=line.split('|')
    assert status=="OK" and count=="0" and code=="0" and not desc
    values[name]=[float(v),float(a)]
truth=[110*68*10+68*10*38-4*3.141592653589793*5**2*10,
       2*(110*68+110*10+68*10)+2*(68+10)*38+4*2*3.141592653589793*5*(10-5)]
for vals in values.values():
    assert all(abs(x/y-1)<0.0001 for x,y in zip(vals,truth))
(root/'spa.json').write_text(json.dumps(dict(work=str(work),data=data,truth=truth,values=values),indent=2),encoding='utf-8')
