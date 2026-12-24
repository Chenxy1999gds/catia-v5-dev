"""CATIA B33 regression. Use one dedicated, idle, visible session and only TEMP copies."""
import json
import sys
import time
import shutil
from pathlib import Path
import numpy as np
from portable import ROOT, DATA, REC, ENGINE, save, baseline, sha, run

assert Path.cwd() == ROOT and __debug__
sys.path.insert(0, str(REC/"v0.5复验"))
from common import a, case, call, limit
from checks import status, read, fixture, helper
from matrix import show, paint
from interactive import choose

HOME = Path(json.loads((DATA/"preflight.json").read_text(encoding="utf-8"))["home"])
PICS = REC/"机验截图"
PARTS = REC/"机验产物"
SAMPLES = {"SkewBlock":0, "BentTube":3, "High":3, "Tetra":2, "Combined":2, "Each":2,
           "DefaultCombined":2, "Cancel":0, "CancelMulti":2, "Accept":0, "ChooseEach":2,
           "Tilted_rectangle":1, "Collinear":1, "One_point":1, "Circle_wire":1,
           "Empty":1, "emptybody":1, "plane":1, "line":1, "sketch":1, "partial":1}
ERRORS = {"Empty":513, "emptybody":513, "plane":517, "line":517, "sketch":515, "partial":513}
RETAIN = {"SkewBlock","BentTube","High","Tetra","Combined","Each","Tilted_rectangle","Collinear","One_point","Circle_wire"}
SCENES = {"SkewBlock","BentTube","Tetra","Combined","Each"}
ANSWERS = {"Cancel":"\n\n", "CancelMulti":"\n\n", "Accept":"y\n\n", "ChooseEach":"e\n\n"}


def check_session():
    assert a.Visible and a.Windows.Count <= 1 and int(a.SystemConfiguration.Release)==33
    assert sha(HOME/ENGINE) == sha(ROOT/ENGINE)
    assert not list(HOME.rglob("*.py")) and not list(HOME.rglob(".venv"))
    if a.Windows.Count:
        assert a.ActiveDocument.Name in ("Product1","Product1.CATProduct"), a.ActiveDocument.Name
    return dict(release=a.SystemConfiguration.Release, service_pack=a.SystemConfiguration.ServicePack,
                windows=a.Windows.Count, refresh=bool(a.RefreshDisplay), alerts=bool(a.DisplayFileAlerts))


def scene(d, i, key, phase):
    w = a.ActiveWindow
    old = w.Layout
    try:
        w.Layout = 1
        helper("Scene", d, i)
        viewer = w.ActiveViewer
        viewer.ZoomIn()
        if i==3:
            viewer.ZoomIn()
        viewer.Update()
        time.sleep(.3)
        path = Path(d.FullName).with_suffix(".jpg")
        viewer.CaptureToFile(5, str(path))
        assert path.stat().st_size>3000 and path.read_bytes().startswith(b"\xff\xd8")
        shutil.copyfile(path, PICS/f"v06_{key}_{phase}.jpg")
        path.unlink()
    finally:
        w.Layout = old


def targets(d, key):
    p = d.Part
    i = SAMPLES[key]
    if i == 2:
        extra = [p.Bodies.Item(3), p.HybridBodies.Item("Multi_Surface_Set")]
        if key == "Tetra":
            extra.append(p.Bodies.Item(2))
        show(d, extra, False)
        if key != "Tetra":
            return [p.MainBody, p.Bodies.Item(2)]
    elif i == 1:
        if key in ("line", "plane", "sketch"):
            return [fixture(d,key)]
        if key == "partial":
            return [p.HybridBodies.Item(n) for n in ("One_point","Empty","Collinear")]
        if key != "emptybody":
            return [p.HybridBodies.Item(key)]
    return [p.MainBody]


def validate(row):
    assert "value" in row and abs(row["value"]*1e9-row["mm3"]) < 1e-6
    assert np.all(np.diff(row["mm"]) < 1e-7)
    if row["mm"][1] > 1e-7:
        assert row["axis_types"] == [0]*5 and not row["current"] and row["axis_error"] < 1e-7
    else:
        assert "axis_error" not in row
    assert row.get("min_margin",0) >= -1e-7 and row.get("support_margin",0) >= -1e-7, row


def inspect(d, name, originals):
    # Six() independently remeasures two tie choices on both sides of all three axes.
    row = read(d, name, originals)
    validate(row)
    return row


def evaluate(key, mode, keep):
    i = SAMPLES[key]
    with case(i) as d:
        items = targets(d, key)
        if keep and key in SCENES:
            scene(d, i, key, "before")
        choose(d, items)
        before = status(d)
        args = ["--from-catia"] if key in ANSWERS else ["--yes"]
        each = key in ("Each","ChooseEach","partial")
        if key in ("Each","Combined","partial"):
            args += ["--mode", "each" if each else "combined"]
        if key == "High":
            args += ["--precision","high"]
        result = run(HOME, args, ANSWERS.get(key,""), mode)
        after = status(d)
        result.update(before=before, after=after, objects=[obj.Name for obj in items])
        assert before[:5]==after[:5] and a.ActiveDocument.FullName==d.FullName, result
        if key in ERRORS:
            assert result["code"]==1 and str(ERRORS[key]) in result["stderr"], result
            if key=="partial":
                assert all(n in result["stderr"] for n in ("One_point","Empty","Collinear","未处理")), result
        else:
            assert result["code"]==0, result
        if key.startswith("Cancel"):
            assert "已取消" in result["stdout"], result
        n = (1 if key=="partial" else 0 if key in ERRORS or key.startswith("Cancel")
             else len(items) if each else 1)
        assert after[5]-before[5] == after[7]-before[7] == n, result
        rows = []
        for idx in range(n):
            name = d.Part.HybridBodies.Item(before[5]+idx+1).Name
            if i==1:
                objs = []
            else:
                objs = [items[idx]] if each else items
            row = inspect(d, name, objs)
            if i==1:
                # The point fixtures have no intrinsic 3D frame. Compare original SPA
                # coordinates with the output corners or the segment itself.
                group = items[idx]
                _, values = helper("Inspect",d,group).split("|")
                pts = np.fromstring(values,sep=" ").reshape(-1,3)
                out = d.Part.HybridBodies.Item(name)
                corners = np.fromstring(helper("Inspect",d,out).split("|")[1],sep=" ").reshape(-1,3)
                if row["points"]==1:
                    residual = abs(pts-corners[0]).max()
                elif row["points"]==2:
                    v = corners[1]-corners[0]
                    ratio = np.clip(((pts-corners[0])@v)/(v@v),0,1)
                    residual = abs(pts-corners[0]-ratio[:,None]*v).max()
                else:
                    axes = np.fromstring(helper("Axes",d.Part.AxisSystems.Item(name)),sep=" ").reshape(4,3)
                    q = (pts-axes[0])@axes[1:].T
                    residual = max(0., -q.min(), (q-row["mm"]).max())
                    if key=="Circle_wire":
                        circle = next(o for o in group.HybridShapes if "Circle" in o._oleobj_.GetTypeInfo().GetDocumentation(-1)[0])
                        row = inspect(d,name,[circle])
                row["point_residual"] = float(residual)
                assert residual < 1e-7
            rows.append(row)
        result["boxes"] = rows
        assert after[6]-before[6] == sum("axis_error" in x for x in rows)
        if keep and key in RETAIN:
            names = [x["name"] for x in rows]
            paint(d, names)
            if key in SCENES:
                scene(d, i, key, "after")
            else:
                helper("Scene",d,i)
            d.Save()
            target = PARTS/f"F88_v06_{key}.CATPart"
            shutil.copyfile(d.FullName, target)
            result["saved"] = target.name
    if "saved" in result:
        with case(target) as d:
            reopened = [inspect(d, row["name"], []) for row in rows]
            for row, check in zip(rows,reopened,strict=True):
                assert np.allclose(check["mm"],row["mm"],rtol=0,atol=1e-7)
                assert abs(check["value"]-row["value"])<1e-12
            result["reopen"] = reopened
    return result


def main(keys):
    start = check_session()
    original = baseline()
    results = DATA/"matrix.json"
    report = json.loads(results.read_text("utf-8")) if results.exists() else {}
    for key in keys or list(SAMPLES):
        records = {"source": [], "portable": []}
        for i in range(3 if key in ("SkewBlock","BentTube") else 1):
            for mode in (["source","portable"] if i%2==0 else ["portable","source"]):
                record = evaluate(key, mode, mode=="portable" and i==0)
                records[mode].append(record)
                print(key,mode,i,round(record["seconds"],4),[row["mm3"] for row in record["boxes"]],flush=True)
        first = records["source"][0]["boxes"]
        for trial in records["source"] + records["portable"]:
            for left,right in zip(first, trial["boxes"], strict=True):
                assert np.allclose(left["mm"],right["mm"],rtol=0,atol=1e-6)
                assert abs(left["mm3"]-right["mm3"])<.01 and left["name"] == right["name"], (left,right)
        report[key] = records
        save("matrix.json", report)
        assert check_session() == start
    assert baseline()==original
    print("RESTORED",start,flush=True)


if __name__ == "__main__":
    with limit(600):
        main(sys.argv[1:])
