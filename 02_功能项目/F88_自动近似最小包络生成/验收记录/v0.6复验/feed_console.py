"""Relay stdin to the private engine console only, without sending desktop keystrokes."""
import sys
import time
from pathlib import Path
import psutil
import win32console as con
import win32file

pid = int(sys.argv[1])
exe = Path(sys.argv[2])
payload = sys.stdin.read()
assert payload == "y\n\n" and Path(psutil.Process(pid).exe()) == exe
try:
    con.FreeConsole()
except con.error:
    pass
con.AttachConsole(pid)
try:
    allowed = {pid, psutil.Process().pid}
    assert set(con.GetConsoleProcessList()) == allowed, (con.GetConsoleProcessList(), allowed)
    def buffer(device):
        handle = win32file.CreateFile(device, 0xc0000000, 3, None, 3, 0, None)
        return con.PyConsoleScreenBufferType(handle.Detach())
    stdin, stdout = buffer("CONIN$"), buffer("CONOUT$")
    def wait_for(needle):
        deadline = time.monotonic()+30
        while time.monotonic() < deadline:
            state = stdout.GetConsoleScreenBufferInfo()
            size = state["Size"]
            text = stdout.ReadConsoleOutputCharacter(min(size.X*size.Y,8192),con.PyCOORDType(0,0))
            if needle in text:
                return " ".join(text.split())
            time.sleep(.05)
        raise TimeoutError(needle, text[:500])
    def send(value):
        events = []
        for char in value.replace("\n","\r"):
            for down in (True, False):
                evt = con.PyINPUT_RECORDType(con.KEY_EVENT)
                evt.KeyDown = down
                evt.Char = char
                evt.VirtualKeyCode = ord(char.upper())
                evt.RepeatCount = 1
                events.append(evt)
        assert stdin.WriteConsoleInput(events) == len(events)
    assert "Skew_Block_120x60x35" in wait_for("[y/N]")
    send(payload[:-1])
    text = wait_for("Enter")
    print(text, flush=True)
    send(payload[-1])
finally:
    con.FreeConsole()
