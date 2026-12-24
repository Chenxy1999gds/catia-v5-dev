"""WSH test double for level 6 only. Does not start CATIA or display a dialog."""
from pathlib import Path
import json
import tempfile
import os
import subprocess
import shutil
from portable import DATA, LAUNCHER, ENGINE, KERNEL, save

home = Path(json.loads((DATA/"preflight.json").read_text("utf-8"))["home"])
macro = (home/LAUNCHER).read_text("ascii").split("\n",1)[1]
mock = '''
Class TestApplication
    Public Hits
    Public Choice
    Public Function FileSelectionBox(title, pattern, mode)
        If title <> "F88 - locate F88_Engine.exe or python.exe" Or pattern <> "*.exe" Or mode <> 0 Then WScript.Quit 9
        Hits = Hits + 1
        FileSelectionBox = Choice
    End Function
End Class
Dim CATIA, folder
Set CATIA = New TestApplication
CATIA.Hits = 0
CATIA.Choice = Replace(WScript.Arguments(0), "EMPTY", "")
folder = Replace(WScript.Arguments(1), "EMPTY", "")
Dim log : Set log = CreateObject("Scripting.FileSystemObject").CreateTextFile("result.txt",True,True)
log.WriteLine ResolveLaunchCommand(folder, True)
log.WriteLine CATIA.Hits
log.Close
'''
with tempfile.TemporaryDirectory(prefix="F88_stub_") as t:
    base = Path(t)
    fake = base/"mock.vbs"
    fake.write_text(macro+mock,"ascii")
    isolated = base/"macro"
    isolated.mkdir()
    shutil.copyfile(home/KERNEL,isolated/KERNEL)
    config = base/"local"/"CATIA_F88/runtime_path.txt"
    config.parent.parent.mkdir()
    env = {**os.environ, "LOCALAPPDATA":str(config.parent.parent)}
    def execute(path, directory, count):
        (base/"result.txt").unlink(missing_ok=True)
        cp = subprocess.run(["cscript.exe","//nologo","//U",str(fake),str(path) or "EMPTY",str(directory) or "EMPTY"],
                            text=False,capture_output=True,env=env,cwd=base,timeout=10)
        assert cp.returncode==0 and (base/"result.txt").exists(), (cp.stderr,cp.stdout,cp.args)
        cmd, hits = (base/"result.txt").read_text("utf-16").strip().splitlines()
        assert int(hits)==count
        return {"reply":cmd,"mock_calls":int(hits)}
    cancel = execute("",isolated,1)
    assert cancel["reply"]=="ERROR|Cancelled" and not config.exists()
    selected = execute(home/ENGINE,isolated,1)
    assert selected["reply"].startswith("OK|exe|") and config.read_text("utf-16").strip()==str(home/ENGINE)
    reuse = execute("",isolated,0)
    assert reuse["reply"]==selected["reply"]
    config.unlink()
    reverse = execute(home/ENGINE,"",1)
    assert reverse["reply"].endswith(f'--bridge-dir "{home}"')
    rows = dict(environment="WSH mock only", cancel=cancel, selected=selected, reuse=reuse, reverse=reverse)
    print(rows)
    save("mock_prompt.json",rows)
