"""Short CLI, format and cancellation regressions. Use the final package copy only."""
from session import a, t, data, src, source, f, save, read, close
from pathlib import Path
import os, subprocess, json, shutil

pkg = t / "Portable F89"
engine = pkg / "runtime/F89_Engine/F89_Engine.exe"
env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("PYTHON","F89_","CONDA","VIRTUAL_ENV"))}
env["PATH"] = os.environ["SystemRoot"] + r"\System32;" + os.environ["SystemRoot"]
res = {}
mesh = f.clean_mesh(f.read_meshes(source("1"))[0][1])[0]
for ext in ["stl","obj"]:
    mesh.export(t / ("mesh."+ext))
for key,path,options in [
    ("binary", t/"mesh.stl", "y"), ("obj",t/"mesh.obj","y"),
    ("wrl",next(data.glob("*.wrl")),"y surface-fit"),
    ("fold",source("2"),"y surface-fit"), ("facets",source("2"),"y facets"),
    ("component",source("1"),"y per-component")]:
    run=subprocess.run([engine,"--bridge-dir",pkg,"--from-catia","--file",path],cwd=pkg,env=env,
                       text=True,input=options+"\n\n",capture_output=True,encoding="utf-8",timeout=60)
    assert run.returncode==0,run.stderr
    info=json.JSONDecoder().raw_decode(run.stdout[run.stdout.index("[\n  {"):])[0][0]
    doc=a.Documents.Item(info["document"])
    try:
        info["spa"]=read(doc,False)
        res[key]=info
        print(key,info["ReconstructionMode"],info["OutputFaces"],info["spa"]["measure"],flush=True)
    finally: close(doc)
for key in ("env","cli"):
    override = t / key
    override.mkdir(exist_ok=True)
    shutil.copy2(src/f.BRIDGE,override)
    if key=="env": env["F89_BRIDGE_DIR"]=str(override)
    args=[engine,"--self-check"]+([] if key=="env" else ["--bridge-dir",override])
    result=json.loads(subprocess.check_output(args,cwd=pkg,env=env,timeout=35))
    assert Path(result['bridge_dir'])==override
    res[key]=result['bridge_dir']
before = a.Documents.Count
for key,text in (("return","\n"),("eof",""),("invalid","z\n")):
    cancel = subprocess.run([engine,"--file",source("9")],cwd=pkg,env=env,text=True,input=text,
                             capture_output=True,encoding="utf-8",timeout=30)
    assert cancel.returncode==0 and "已取消" in cancel.stdout and a.Documents.Count==before
    res['cancel_'+key]=cancel.stdout
save("formats",res)
print("end",a.Windows.Count,a.Documents.Count)

