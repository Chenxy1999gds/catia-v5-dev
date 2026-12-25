"""Final Case 5 subtest. Call after the dedicated session exits. Never close other processes."""
from pathlib import Path
import datetime, hashlib, json, subprocess
import tempfile
project=Path(__file__).resolve().parents[2]
exe=project/"runtime/F62_Engine/F62_Engine.exe"
case=project/"验收记录/机验数据/Case5.json"
data=json.loads(case.read_text(encoding="utf-8"))
assert data["engine_sha256"]==hashlib.sha256(exe.read_bytes()).hexdigest().upper()
check=subprocess.run(["tasklist.exe","/FI","IMAGENAME eq CNEXT.exe","/FO","CSV","/NH"],capture_output=True,timeout=20,check=True)
assert b"cnext.exe" not in check.stdout.lower(),"Another CATIA session is still running"
with tempfile.TemporaryDirectory(prefix="F62_offline_") as td:
    p=subprocess.run([exe,"--doc","no_active.CATPart","--yes","--output","no.xlsx"],capture_output=True,cwd=td,timeout=45)
    message=(p.stdout+p.stderr).decode("utf-8").strip()
    assert p.returncode==4 and "未连接 CATIA" in message and not list(Path(td).iterdir()),(p.returncode,message)
    data["offline"]=dict(timestamp=datetime.datetime.now().astimezone().isoformat(),cnext_processes=0,code=p.returncode,message=message,no_file=True)
    case.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    print(message)
