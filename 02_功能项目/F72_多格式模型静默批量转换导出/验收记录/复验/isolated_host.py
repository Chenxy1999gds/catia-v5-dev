"""Optional isolated B33 test session. Run only from a new temporary folder."""
import os, time, sys, subprocess, shutil
from pathlib import Path
import pythoncom
import win32com.client as win32

SCRIPT_VERSION = "v0.1"
w = Path(sys.argv[1]).resolve()
bin_dir = Path(r"D:\Program Files\Dassault Systemes\B33\win_b64\code\bin")
envfile = Path(r"D:\ProgramData\DassaultSystemes\CATEnv\CATIA_P3.V5-6R2023.B33.txt")
key = w / "connect.key"
key.write_text("F72", encoding="ascii")
session = key
session.write_text("F72", encoding="ascii")
settings = w / "isolated_settings"
shutil.copytree(Path(os.environ["APPDATA"]) / "DassaultSystemes/CATSettings", settings)
env = envfile.read_text(encoding="mbcs").replace(r"CSIDL_APPDATA\DassaultSystemes\CATSettings", str(settings))
assert "CATUserSettingPath=" + str(settings) in env
(w / envfile.name).write_text(env, encoding="mbcs")
macro = w / "Connect.CATScript"
macro.write_text('Language="VBSCRIPT"\nSub CATMain()\nDim box\n'
                 'Set box = GetObject(CATIA.SystemService.Environ("F72_TEST_KEY"))\n'
                 'box.Add "App", CATIA\nEnd Sub\n', encoding="ascii")
rot = pythoncom.GetRunningObjectTable()
box = win32.Dispatch("Scripting.Dictionary")
token = rot.Register(1, box._oleobj_, pythoncom.CreateFileMoniker(str(key)))
try:
    proc = subprocess.Popen([str(bin_dir / 'CATSTART.exe'), '-run', f'CNEXT.exe -macro "{macro}"',
                             '-env', envfile.stem, '-direnv', str(w), '-nowindow'],
                            env=dict(os.environ, F72_TEST_KEY=str(key), __COMPAT_LAYER='RunAsInvoker'),
                            cwd=bin_dir, creationflags=subprocess.CREATE_NO_WINDOW)
    until = time.monotonic() + 110
    while not box.Exists('App'):
        pythoncom.PumpWaitingMessages()
        time.sleep(.12)
        if time.monotonic() > until:
            raise TimeoutError(('CATSTART', proc.poll()))
    app = box.Item('App')
    assert app.SystemService.Environ('F72_TEST_KEY') == str(key)
    print("isolated", app.FullName, app.SystemService.Environ('CATUserSettingPath'), flush=True)
    app.Visible = True

    (w/'ready').write_text(str(session))
    until = time.monotonic() + 7200
    try:
        while not (w/'stop').exists() and time.monotonic() < until:
            pythoncom.PumpWaitingMessages()
            time.sleep(.25)
        if app.SystemService.Environ('F72_TEST_KEY') == str(key) and app.Documents.Count == 0:
            app.Quit()
    finally:
        print("session released")
finally:
    rot.Revoke(token)
    box.RemoveAll()
