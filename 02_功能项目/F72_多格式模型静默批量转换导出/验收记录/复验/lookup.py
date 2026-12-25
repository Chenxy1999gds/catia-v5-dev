"""Exercise launch discovery only inside our temporary CATIA process."""
from common import *
from zipfile import ZipFile
SCRIPT_VERSION = "v0.1"
t = Path(tempfile.mkdtemp(prefix="lookup",dir=w))
exe=pr/"runtime/F72_Engine/F72_Engine.exe"
with ZipFile(pr/'打包构建/F72_v0.1_免安装.zip') as z:z.extractall(t/"portable")
def env(name,value=None):
    vb='Set e = CreateObject("WScript.Shell").Environment("PROCESS")\n'
    if value is not None:vb+='e.Item(a0)=a1\n'
    return ev(vb+'ReadBack = "V" & e.Item(a0)',name,str(value))[1:]
def fixture(name,py=False):
    d=t/name/'parent'/'macros'
    d.mkdir(parents=True)
    shutil.copy2(src/"F72_CatiaBridge.CATScript",d)
    if py:shutil.copy2(src/"F72_BatchExport.py",d)
    return d
def mock(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(exe if path.name.startswith("F72") else Path(sys.executable),path)
    return path
def expect(name,d,needle,location=src):
    answer=invoke("ResolveLaunchCommand",str(d),False,folder=location,launcher=True)
    print(name,answer,flush=True)
    assert str(needle).lower() in answer.lower() and answer.startswith("ERROR|" if needle=="ERROR|" else "OK|")
    checks[name]=answer

checks={}
for launch in [True,False]:
    assert invoke("Probe",launcher=launch)==SCRIPT_VERSION
old={n:env(n) for n in ["F72_HOME","F72_PROJECT_DIR","F72_ENGINE_EXE","LOCALAPPDATA","PATH"]}
try:
    for n in list(old)[:3]:env(n,"")
    env("LOCALAPPDATA",t)
    expect("source",src,exe)
    expect("root",pr,exe)
    p=t/"portable"
    expect("package",p,p/"runtime/F72_Engine/F72_Engine.exe",p)
    d=fixture("empty")
    expect("missing",d,"ERROR|")
    expect("missing_bridge",t/"absent","ERROR|")
    env("F72_PROJECT_DIR",pr)
    expect("project_dir","",exe)
    env("F72_HOME",p)
    expect("home","",p/"runtime/F72_Engine/F72_Engine.exe")
    env("F72_ENGINE_EXE",exe)
    expect("override","",exe)
    for n in list(old)[:3]:env(n,"")
    memory=t/"CATIA_F72/runtime_path.txt"
    memory.parent.mkdir()
    memory.write_text(str(exe),encoding="utf-16")
    expect("memory",d,exe)
    expect("memory_reverse","",exe)
    expect("package_before_memory",p,p/"runtime/F72_Engine/F72_Engine.exe")
    memory.rename(t/"disabled.txt")
    d=fixture("side")
    expect("sidecar",d,mock(d/"F72_Engine.exe"))
    d=fixture("localpython",True)
    expect("localpython",d,mock(d/"python/python.exe"))
    for count in (1,2):
        d=fixture("shared"+str(count))
        expect("shared"+str(count),d,mock(d.parents[count-1]/"_runtime/F72_Engine/F72_Engine.exe"))
    d=fixture("venv",True)
    expect("venv",d,mock(d.parent/".venv/Scripts/python.exe"))
    d=fixture("search",True)
    placeholder=mock(t/"WindowsApps/python.exe")
    env("PATH",str(placeholder.parent)+";"+str(Path(sys.executable).parent))
    expect("path",d,sys.executable)
    env("PATH",placeholder.parent)
    expect("windowsapps_skipped",d,"ERROR|")
finally:
    for k,v in old.items():env(k,v)
    save(w/'lookup.json',checks)
print("PASS",len(checks))
