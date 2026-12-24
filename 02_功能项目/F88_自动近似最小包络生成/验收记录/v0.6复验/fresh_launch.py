"""Run once in a newly started CATIA session. No EXE preload in the new ZIP tree."""
import tempfile
import sys
from pathlib import Path
from portable import extract, LAUNCHER, save
import launcher as launch
from matrix06 import limit, check_session, call

with limit(110), tempfile.TemporaryDirectory(prefix="F88_new_") as t:
    original = check_session()
    launch.HOME = Path(t)/"新会话 便携首启"
    count = extract(launch.HOME)
    assert call(launch.HOME/LAUNCHER, "Probe", "")=="v0.6"
    value = launch.asynchronous(timed="timed" in sys.argv)
    assert original == check_session()
    assert not list(launch.HOME.rglob("*.py"))
    assert count==sum(p.is_file() for p in launch.HOME.rglob("*"))
    assert value < .2, value
