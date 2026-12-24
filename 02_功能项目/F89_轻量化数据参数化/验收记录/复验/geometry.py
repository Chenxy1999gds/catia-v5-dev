"""Deterministic stress tests and common sampling for the archived A/B surfaces."""

import numpy as np
from pathlib import Path
import sys, importlib.util, json, hashlib, trimesh

project = Path(__file__).resolve().parents[2]
root = Path(sys.argv[1])
data = root / "inputs"
sys.path.insert(0, str(project / "源码"))
import F89_LightweightToBRep as f

spec = importlib.util.spec_from_file_location(
    "baseline", project / "验收记录/v0.2归档/F89_LightweightToBRep.py"
)
base = importlib.util.module_from_spec(spec)
sys.modules["baseline"] = base
spec.loader.exec_module(base)
res = {}


def record(key, value):
    res[key] = value
    print(key, str(value)[:450], flush=True)
    (root / "readbacks/geometry.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def strip(radius, start, end, height=6, slope=0):
    u = np.deg2rad(start + (end - start) * np.linspace(0, 1, 15) ** 1.55)
    pts = np.array(
        [
            [(radius + slope * z) * np.cos(x), (radius + slope * z) * np.sin(x), z]
            for x in u
            for z in (0, height)
        ]
    )
    faces = [tri for i in range(0, len(pts) - 2, 2) for tri in ([i, i + 2, i + 3], [i, i + 3, i + 1])]
    return trimesh.Trimesh(pts.astype("f4"), faces, process=False)


for arc in (15, 22, 45):
    shape, info = f.reconstruct(strip(12, 350, 350 + arc))
    record("arc" + str(arc), [info["OutputFaces"], info["cylinders"], info["fallbacks"]])
for slope in (0.10, 0.28):
    shape, info = f.reconstruct(strip(7, -20, 40, slope=slope))
    record("cone" + str(slope), [info["OutputFaces"], info["cones"], info["fallbacks"]])
u, v = np.meshgrid(np.linspace(0, 80, 45), np.linspace(0, 50, 32))
xyz = np.c_[u.ravel(), v.ravel(), (380 + 0.006 * u - 0.4 * v).ravel()].astype("f4")
xyz[720, 2] += 0.03
faces = []
for i, j in np.ndindex(31, 44):
    k = i * 45 + j
    faces.extend([[k, k + 1, k + 46], [k, k + 46, k + 45]])
flat = trimesh.Trimesh(xyz, faces, process=False)
planes = f.planar_regions(flat)[0]
record(
    "noise_plane", dict(total=len(faces), largest=max(len(ids) for ids, _, _ in planes), regions=len(planes))
)
for key in ["Die", "Rubber"]:
    path = next(data.glob("F89_" + key + "*.stl"))
    raw = f.read_meshes(path)[0][1]
    mesh = f.clean_mesh(raw)[0]
    shape, old = base.reconstruct(raw)
    measured = {}
    forward = f.deviation(shape, mesh, 0.2, measured)
    record(
        "v02_" + key,
        dict(
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            faces=old["OutputFaces"],
            mode=old["ReconstructionMode"],
            forward=forward,
            **measured,
        ),
    )
    if key == "Die":
        original = f.local_sew
        trials = []

        def displaced_cap(mapping, solid, safety):
            if not trials:
                from OCP.gp import gp_Vec

                tr = f.gp_Trsf()
                tr.SetTranslation(gp_Vec(0, 0, 0.3))
                mapping = [
                    (
                        (
                            face.Moved(f.TopLoc_Location(tr))
                            if f.BRep_Tool.Surface_s(f.TopoDS.Face_s(face)).DynamicType().Name()
                            == "Geom_BSplineSurface"
                            else face
                        ),
                        idx,
                    )
                    for face, idx in mapping
                ]
            shape, suspects, reason = original(mapping, solid, safety)
            trials.append([sorted(suspects), reason])
            return shape, suspects, reason

        f.local_sew = displaced_cap
        try:
            repaired, info = f.reconstruct(raw)
        finally:
            f.local_sew = original
        record(
            "injected_0.3mm_gap",
            dict(
                trials=trials,
                faces=info["OutputFaces"],
                tori=info["DetectedTori"],
                spheres=info["DetectedSpheres"],
                fallbacks=info["fallbacks"],
                mode=info["ReconstructionMode"],
            ),
        )
