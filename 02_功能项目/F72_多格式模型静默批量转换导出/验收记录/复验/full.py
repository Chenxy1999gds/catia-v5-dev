"""Full mixed export and optional external, system-PATH-only execution."""
from common import *
from zipfile import ZipFile
SCRIPT_VERSION = "v0.1"
portable='portable' in sys.argv
tag='portable' if portable else 'mixed'
folder=clone(tag)
base=folder.parent
(w/(tag+'.txt')).write_text(str(base))
exe=pr/'runtime/F72_Engine/F72_Engine.exe'
env=os.environ.copy()
cwd=pr
if portable:
    cwd=base/'unpacked'
    archive=pr/'打包构建/F72_v0.1_免安装.zip'
    with ZipFile(archive) as z:
        z.extractall(cwd)
        for name in z.namelist():
            source=(src if name.endswith('CATScript') else pr)/name
            assert sha(source)==sha(cwd/name)
        members=len(z.namelist())
    exe=cwd/'runtime/F72_Engine/F72_Engine.exe'
    env={k:v for k,v in env.items() if not k.upper().startswith(('PYTHON','CONDA','F72_','VIRTUAL_ENV','_CE_', 'TEST_F72','_PYI'))}
    env['PATH']=os.path.expandvars(r'%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem')
    assert shutil.which('python.exe',path=env['PATH']) is None
    check=subprocess.run([exe,'--self-check'],capture_output=True,cwd=cwd,env=env,timeout=30,check=True)
    details=json.loads(check.stdout)
    assert details['frozen'] and details['version']==SCRIPT_VERSION and details['bridge_exists']
    assert Path(details['executable'])==exe and Path(details['bridge_path'])==cwd/'F72_CatiaBridge.CATScript'
    assert details['bridge_sha256']==sha(cwd/'F72_CatiaBridge.CATScript')
    save(base/'clean.json',dict(check=details,path=env['PATH'],members=members,zip_sha=sha(archive),
        executable_sha=sha(exe),launcher_sha=sha(cwd/'F72_StartBatchExport.CATScript'),
        python_in_path=False,python_conda_f72_env=[],cwd=str(cwd)))
    print('CLEAN',details)
    assert invoke('Probe',folder=cwd,launcher=True)==invoke('Probe',folder=cwd)==SCRIPT_VERSION
    assert str(exe) in invoke('ResolveLaunchCommand',str(cwd),False,folder=cwd,launcher=True)
assert app.Documents.Count==0
assert invoke("Probe")==invoke("Probe",launcher=True)==SCRIPT_VERSION
check_links(folder)
initial=invoke("SnapshotSettings")
result=subprocess.run([exe,'--session-key',key,'--source',folder,'--output',base/'out','--formats','all',
                       '--layout','by-format','--conflict','suffix','--date','20261225','--yes'],
                      env=env,cwd=cwd,timeout=420)
print(result.returncode,invoke("GetSessionInfo"),base)
assert not result.returncode and initial==invoke('SnapshotSettings')
assert app.Documents.Count==0
for f in samples.rglob('*'):
    if f.is_file():assert sha(f)==sha(folder/f.relative_to(samples))
