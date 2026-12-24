"""Offline audit of v0.6 evidence. No CATIA instance required."""
import json
from pathlib import Path
from statistics import median
from math import prod, sqrt
from zipfile import ZipFile
import hashlib
import re
from portable import ROOT, REC, DATA, ENGINE, SRC, ZIP, KERNEL, LAUNCHER, HASH, SCRIPT, baseline, sha, save


def load(name):
    return json.loads((DATA/name).read_text("utf-8"))


def check():
    assert __debug__
    pre = load("preflight.json")
    assert baseline()==pre["samples"]
    for path in (ROOT/ENGINE, ZIP, SRC/KERNEL, SRC/SCRIPT, SRC/LAUNCHER, SRC/"requirements.txt"):
        assert pre["hashes"][path.name]==sha(path)
    kernel = (SRC/KERNEL).read_bytes()
    assert kernel.isascii() and sha(SRC/KERNEL)==HASH
    code = (SRC/LAUNCHER).read_bytes()
    assert code.isascii() and code.startswith(b'Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.6"\r\n')
    assert not re.search(rb"(?<!\r)\n|\r(?!\n)|[a-z]:\\|\bAs Selection\b",code,re.I)
    with ZipFile(ZIP) as z:
        files = {p.relative_to(ROOT).as_posix():p for p in (ROOT/"runtime").rglob("*") if p.is_file()}
        files.update({name:SRC/name for name in (KERNEL,LAUNCHER)})
        assert len(files)==pre["count"] and sorted(files)==sorted(z.namelist())
        for name,path in files.items():
            assert path.suffix.lower() not in (".py",".chm") and ".venv" not in path.parts
            with z.open(name) as stream:
                assert hashlib.file_digest(stream,"sha256").hexdigest().upper()==sha(path)
    old = REC/"历史版本归档/v0.5"/SCRIPT
    def functions(file):
        src = file.read_text("utf-8")
        return src[src.index("def _scene"):src.index("def create_box")]
    assert functions(old)==functions(SRC/SCRIPT)
    rows = load("matrix.json")
    assert len(rows)==21
    dims = {"SkewBlock":[120,60,35], "Tilted_rectangle":[40,25,0], "Circle_wire":[24,24,0],
            "Collinear":[20,0,0], "One_point":[0,0,0]}
    total = boxes = 0
    measurements, retained = [], []
    delta = volume_delta = 0.
    summary = {}
    for key, series in rows.items():
        summary[key] = {}
        for mode, records in series.items():
            assert len(records)==(3 if key in ["SkewBlock","BentTube"] else 1)
            total += len(records)
            for r in records:
                expected = {"Empty":513,"emptybody":513,"sketch":515,"plane":517,"line":517,"partial":513}.get(key)
                assert r["code"]==int(bool(expected))
                if expected:
                    assert str(expected) in r["stderr"]
                if key=="partial":
                    assert all(s in r["stderr"] for s in ("One_point","Empty","Collinear","已完成","未处理"))
                if key.startswith("Cancel"):
                    assert "已取消" in r["stdout"]
                n = 1 if key=="partial" else 0 if expected or key.startswith("Cancel") else 2 if key in ("Each","ChooseEach") else 1
                assert len(r["boxes"])==n
                assert r["before"][:5]==r["after"][:5]
                assert r["after"][5]-r["before"][5]==r["after"][7]-r["before"][7]==n
                for row, ref in zip(r["boxes"],series["source"][0]["boxes"],strict=True):
                    boxes+=1
                    measurements.append(row)
                    assert row["name"]==ref["name"]
                    assert abs(row["mm3"]-prod(row["mm"])) < 1e-7
                    delta=max(delta,*[abs(m-k) for m,k in zip(row["mm"],ref["mm"])])
                    volume_delta=max(volume_delta,abs(row["mm3"]-ref["mm3"]))
                    if key in dims:
                        assert max(abs(m-k) for m,k in zip(row["mm"],dims[key]))<1e-5
                    if key in ("BentTube","High"):
                        assert abs(row["mm3"]/1278603-1)<.001
                    if key=="Tetra":
                        assert abs(row["mm3"]/(100/sqrt(2))**3-1)<.0001
                    if key in ("Combined","DefaultCombined"):
                        assert "_Plus1_" in row["name"]
                    if row["mm"][1]>1e-7:
                        assert not row["current"] and row["axis_types"]==[0]*5 and row["axis_error"]<1e-7
                    if row["mm"][2]>1e-7 or key=="Circle_wire":
                        assert len(row["margins"])==6 and min(row["margins"])>=-1e-7
                    assert row.get("point_residual",0)<1e-7
                if "saved" in r:
                    assert mode=="portable" and (REC/"机验产物"/r["saved"]).stat().st_size>50000
                    for row, saved in zip(r["boxes"],r["reopen"],strict=True):
                        assert all(row[k]==saved[k] for k in ("name","points","edges"))
                        assert max(abs(m-k) for m,k in zip(row["mm"],saved["mm"]))<1e-7
                        assert abs(row["value"]-saved["value"]) < 1e-12
                    retained.append(r["saved"])
            internal = [sum(map(float,re.findall(r"总耗时 ([0-9.]+) 秒",r["stdout"]))) for r in records]
            summary[key][mode] = dict(wall_s=median(r["seconds"] for r in records),internal_s=median(internal))
        print(key, summary[key], [b["mm3"] for b in series["portable"][0]["boxes"]])
    assert delta < 1e-6 and volume_delta < .01
    assert len(set(retained))==10
    for key in ("SkewBlock","BentTube","Tetra","Combined","Each"):
        jpgs=[REC/"机验截图"/f"v06_{key}_{phase}.jpg" for phase in ["before","after"]]
        assert all(p.stat().st_size>3000 and p.read_bytes()[:2]==b"\xff\xd8" for p in jpgs)
        assert sha(jpgs[0])!=sha(jpgs[1])
    discovery = load("discovery.json")
    assert discovery["probe"]=="v0.6" and discovery["config_unchanged"] and discovery["process_env_restored"]
    assert load("mock_prompt.json")["cancel"]["reply"]=="ERROR|Cancelled"
    trials = load("async_trials.json")
    assert len(trials)==5 and max(r["return_s"] for r in trials)<.2
    assert all(abs(r["box"]["mm3"]-252000)<1e-5 for r in trials)
    stats=dict(scenarios=len(rows),cli_runs=total,box_count=boxes,retained=retained,max_mode_mm=delta,
               max_mode_mm3=volume_delta, max_axis_error=max(r.get("axis_error",0) for r in measurements),
               max_volume_difference=max(abs(r["value"]*1e9-r["mm3"]) for r in measurements),
               min_margin=min(r.get("min_margin",0) for r in measurements),
               max_point_residual=max(r.get("point_residual",0) for r in measurements),
               min_tube_support=min(r["support_margin"] for r in measurements if "support_margin" in r),
               async_median=median(r["return_s"] for r in trials))
    assert stats["min_tube_support"]>=-1e-7 and stats["max_volume_difference"]<1e-6
    # Retain first-launch misses alongside the steady-state sequence.
    extra = [load(f"async_{name}.json") for name in
             ("initial", "repeat", "fresh", "newfolder", "timed", "timed_fresh", "final")]
    observed = trials + extra
    for t in observed:
        assert t["cmd"][1:3] == ["--from-catia", "--bridge-dir"]
        assert Path(t["cmd"][0]) == Path(t["cmd"][3])/ENGINE
        assert abs(t["box"]["mm3"] - 252000) < 1e-5 and t["box"]["min_margin"] >= -1e-7
    stats["async_calls"] = len(observed)
    stats["async_over_limit"] = sum(t["return_s"]>=.2 for t in observed)
    stats["async_max_s"] = max(t["return_s"] for t in observed)
    stats["timing_status"] = "review" if stats["async_over_limit"] else "pass"
    print(stats)
    save("audit.json",dict(stats=stats, timing=summary))


if __name__=="__main__":
    check()
