import win32gui as gui,win32process as proc,sys,os,time,json
from pathlib import Path
SCRIPT_VERSION = "v0.1"
root=Path(os.environ['TEST_F72_ROOT'])
pid=int(sys.argv[1])
possible={}
start=time.time()
count=0
def watch(h,l):
    if gui.IsWindowVisible(h) and proc.GetWindowThreadProcessId(h)[1]==pid:
        name=gui.GetClassName(h)
        if name=="#32770" or "Dialog" in name or "MfcDlg" in name:
            k=str(h)+" "+name+" "+gui.GetWindowText(h)
            possible.setdefault(k,[round(time.time()-start,2),0])[1]+=1
while not (root/"stop").exists() and time.time()-start<5400:
    gui.EnumWindows(watch,0)
    count+=1
    if count%20==0:
        (root/"monitor.json").write_text(json.dumps(dict(pid=pid,events=possible,samples=count),ensure_ascii=False),encoding="utf8")
    time.sleep(.1)
print(count,possible)
