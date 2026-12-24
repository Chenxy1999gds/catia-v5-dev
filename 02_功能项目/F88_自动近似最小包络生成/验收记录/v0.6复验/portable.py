"""Offline checks and reusable child-process driver. Run from the F88 project root."""
from pathlib import Path
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
REC = ROOT / "验收记录"
DATA = REC / "v0.6机验数据"
SRC = ROOT / "源码"
KERNEL = "F88_AutoBoundingBox.CATScript"
LAUNCHER = "F88_StartPython.CATScript"
SCRIPT = "F88_AutoBoundingBox.py"
ENGINE = Path("runtime/F88_Engine/F88_Engine.exe")
ZIP = ROOT / "打包构建/F88_v0.6_免安装.zip"
HASH = "B57A4CE184524F7C1229304B4AFDC3B554633C7D59FB6151FF9FA9E8A05EAE85"
PINS = dict(line.split("==") for line in (SRC/"requirements.txt").read_text().splitlines())
for key in list(os.environ):
    if key.upper().startswith("F88_"):
        del os.environ[key]


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def save(name, data):
    DATA.mkdir(exist_ok=True)
    (DATA/name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(home, args, answer="", mode="portable", extra=None):
    env = os.environ.copy()
    if mode == "source":
        cmd = [sys.executable, "-B", "-X", "utf8", str(SRC/SCRIPT)]
    else:
        cmd = [str((ROOT if mode == "project" else home)/ENGINE)]
        for name in list(env):
            if name.upper().startswith(("PYTHON", "CONDA", "_PYI", "VIRTUAL_ENV")):
                del env[name]
        env["PATH"] = os.pathsep.join([str(Path(env["SYSTEMROOT"])/"System32"), env["SYSTEMROOT"]])
    assert not any(k.startswith("F88_") for k in env)
    env.update(extra or {})
    start = time.perf_counter()
    result = subprocess.run(cmd + args, cwd=home, env=env, input=answer, text=True,
                            encoding="utf-8", capture_output=True, timeout=75,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return dict(seconds=time.perf_counter()-start, code=result.returncode, args=args,
                stdout=result.stdout, stderr=result.stderr)


def extract(home):
    home.mkdir()
    assert " " in home.name and not home.name.isascii()
    with zipfile.ZipFile(ZIP) as z:
        names = z.namelist()
        assert len(names) == len(set(names))
        assert {k for k in names if not k.startswith("runtime/F88_Engine/")} == {KERNEL, LAUNCHER}
        assert all(".." not in Path(k).parts and not Path(k).anchor for k in names)
        z.extractall(home)
    assert sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file()) == sorted(names)
    assert not any(p.suffix.lower()==".py" or p.name.lower()==".venv" for p in home.rglob("*"))
    for k in names:
        assert sha(home/k) == sha((SRC if k in (KERNEL, LAUNCHER) else ROOT)/k), k
    return len(names)


def baseline():
    ref = json.loads((REC/"静态复核.json").read_text("utf-8"))["samples"]
    actual = {}
    for name in ref:
        path = ROOT/"测试样件"/name if name.startswith("F88") else ROOT.parent/"F01_指定坐标系精准包围盒生成/测试样件"/name
        actual[name] = sha(path)
    assert ref == actual and sha(SRC/KERNEL) == HASH
    archive = REC/"历史版本归档/v0.5"
    for line in (archive/"SHA256.txt").read_text("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        assert sha(archive/name) == digest and not os.access(archive/name, os.W_OK)
    return actual


def verify(home):
    samples = baseline()
    count = extract(home)
    checks, timing = {}, {"source": [], "portable": []}
    for mode in ["source", "project", "portable"]:
        row = run(home, ["--self-check"], mode=mode)
        assert row["code"] == 0, row
        chk = json.loads(row["stdout"])
        assert chk["version"] == "v0.6" and chk["frozen"] == (mode != "source")
        assert chk["bridge_exists"] and chk["bridge_sha256"] == HASH
        assert Path(chk["bridge_dir"]) == (home if mode == "portable" else SRC)
        assert chk["libraries"] == PINS and chk["forbidden_loaded"] == []
        assert chk["capabilities"] == dict.fromkeys(["ConvexHull", "win32com", "pythoncom"], True)
        checks[mode] = chk
        if mode in timing:
            timing[mode].append(row["seconds"])
    for i in range(6):
        for mode in (["portable", "source"] if i%2==0 else ["source", "portable"]):
            row = run(home, ["--self-check"], mode=mode)
            assert row["code"]==0 and json.loads(row["stdout"]) == checks[mode], row
            timing[mode].append(row["seconds"])
    # Both overrides precede the default location. Missing bridge returns JSON, never COM.
    with tempfile.TemporaryDirectory(prefix="F88_override_") as temp:
        other = Path(temp)
        (other/KERNEL).write_bytes((home/KERNEL).read_bytes())
        for mode in timing:
            for args, expected in [([], other), (["--bridge-dir", str(home)], home)]:
                r = run(home, ["--self-check", *args], mode=mode, extra={"F88_BRIDGE_DIR": str(other)})
                assert r["code"] == 0 and Path(json.loads(r["stdout"])["bridge_dir"]) == expected
    hidden = home/(KERNEL+".tmp")
    (home/KERNEL).rename(hidden)
    try:
        r = run(home, ["--self-check", "--bridge-dir", str(home/"absent")])
        missing = json.loads(r["stdout"])
        assert r["code"] != 0 and not missing["bridge_exists"] and not missing["bridge_dir"]
        for path in (home/"absent", (home/ENGINE).parent, home/"runtime", home, home/"源码", (home/ENGINE).parent/"_internal"):
            assert str(path/KERNEL) in missing["error"]
    finally:
        hidden.rename(home/KERNEL)
    report = dict(samples=samples, hashes={p.name:sha(p) for p in (ROOT/ENGINE, ZIP, SRC/KERNEL, SRC/SCRIPT, SRC/LAUNCHER, SRC/"requirements.txt")},
                  home=str(home), count=count, self_check=checks, seconds=timing,
                  median={k:statistics.median(v) for k,v in timing.items()}, missing=missing,
                  overrides="CLI > F88_BRIDGE_DIR > default (both modes)", portable_path="System32;Windows")
    save("preflight.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
