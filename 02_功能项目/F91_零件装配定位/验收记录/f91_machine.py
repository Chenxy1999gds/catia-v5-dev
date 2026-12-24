"""Build fixtures and run each F91 machine case in a timed child process."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

import numpy as np
import win32com.client as win32

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "测试样件"
FIXTURE = HERE / "F91_fixture.CATScript"
MACRO = HERE.parent / "源码" / "F91_AssemblyPartPositioning.CATScript"
FILES = (
    "F91_SeedBracket.CATPart", "F91_MultiBodySource.CATPart",
    "F91_SourceSubAsm.CATProduct", "F91_TargetSubAsm.CATProduct",
    "F91_AssemblyPositioning.CATProduct",
)
SOURCE, TARGET = "F91_SourceSubAsm.1", "F91_TargetSubAsm.1"
LEAF = SOURCE + "/F91_MultiBodySource.1"
SEED, ROOT_SEED = TARGET + "/F91_SeedBracket.1", "F91_SeedBracket_Root.1"
TASKS = ("probe", "M1", "M2", "M3a", "M3b", "M4", "M5", "M6")


def native(app, macro, entry, *args):
    return app.SystemService.ExecuteScript(str(macro.parent), 1, macro.name, entry, args)


def rigid(x, y, z, translation):
    x, y, z = map(math.radians, (x, y, z))
    a, b, c = map(math.cos, (x, y, z))
    d, e, f = map(math.sin, (x, y, z))
    r = np.array([[c, -f, 0], [f, c, 0], [0, 0, 1]]) @ np.array(
        [[b, 0, e], [0, 1, 0], [-e, 0, b]]) @ np.array([[1, 0, 0], [0, a, -d], [0, d, a]])
    mat = np.eye(4)
    mat[:3, :3], mat[:3, 3] = r, translation
    return mat


PART_POSES = [
    rigid(21, -28, 34, (28, -21, 36)),
    rigid(33, 27, 19, (-125, -65, -20)),
    rigid(125, -49, 83, (62, -120, 40)),
    rigid(180, 12, -55, (23, 145, 22)),
    rigid(-71, 87, 141, (-110, 66, 66)),
]
PROFILE = np.array([(0,0), (104,0), (85,17), (45,18), (24,38), (-7,26)])
VERTICES = np.array([(x,y,z) for z in (0,9) for x,y in PROFILE], dtype=float)


def sketch_pose(mat):
    return ",".join(map(str, [*mat[:3, 3], *mat[:3, 0], *mat[:3, 1]]))


def put(app, doc, name, mat):
    return native(app, FIXTURE, "SetPose", doc, name, tuple(mat[:3].flatten(order="F")))


def create_assembly(app, folder, index, children):
    doc = app.Documents.Add("Product")
    doc.Product.PartNumber = Path(FILES[index]).stem
    for child, name, pose in children:
        instance = doc.Product.Products.AddExternalComponent(child)
        instance.Name = name
        put(app, doc, name, pose)
    doc.Product.Update()
    doc.SaveAs(str(folder / FILES[index]))
    return doc


def make(app, folder):
    # The parent stages a complete set before replacing a previous generated baseline.
    for file, poses, source in ((FILES[0], PART_POSES[:1], False), (FILES[1], PART_POSES[1:], True)):
        result = native(app, FIXTURE, "MakePart", str(folder), Path(file).stem,
                        tuple(map(sketch_pose, poses)), source)
        assert (folder / file).is_file(), result
    seed, source = [app.Documents.Item(n) for n in FILES[:2]]
    source_sub = create_assembly(app, folder, 2, [
        (source, LEAF.split("/")[-1], rigid(7, 14, 35, (32, -17, 45)))])
    target_sub = create_assembly(app, folder, 3, [
        (seed, SEED.split("/")[-1], rigid(10, 40, 32, (240, -180, 100)))])
    create_assembly(app, folder, 4, [
        (source_sub, SOURCE, rigid(-35, -21, 17, (80, 53, -20))),
        (target_sub, TARGET, rigid(22, 30, -16, (-80, 75, 53))),
        (seed, ROOT_SEED, rigid(5, -23, 30, (-180, 145, 200))),
    ])


def open_fixture(app, folder, artifact=False):
    if artifact:
        top = app.Documents.Open(str(folder / FILES[-1]))
        docs = [app.Documents.Item(name) for name in FILES]
    else:
        docs = [app.Documents.Open(str(folder / name)) for name in FILES]
        top = docs[-1]
    top.Activate()
    paths = {}
    def visit(product, prefix):
        for i in range(1, product.Products.Count + 1):
            child = product.Products.Item(i)
            name = prefix + child.Name
            path = Path(child.ReferenceProduct.Parent.FullName)
            assert path.resolve().parent == folder.resolve() and path.name in FILES, (name, path)
            paths[name] = path.name
            visit(child, name + "/")
    visit(top.Product, "")
    assert len(paths) == (8 if artifact else 5), paths
    return docs, paths


def body_data(app, doc, part, name, active=3, query="Topology.CGMVertex,sel"):
    result = native(app, FIXTURE, "InspectBody", doc, part, name, active, query)
    if result.startswith(("SEARCH|","ADD|","INERTIA|")):
        raise ValueError(result)
    g, a, m, inertia, counts, volume, saved, selection, err, pts = result.split("|")
    vec = lambda s: np.fromstring(s, sep=",")
    return dict(g=vec(g), a=vec(a).reshape(3,3), m=vec(m), inertia=vec(inertia).reshape(3,3),
                counts=counts, volume=volume, saved=saved, selection=selection, err=err,
                pts=np.array([vec(p) for p in pts.split(";") if p]))


def child(app, mode, folder):
    app = win32.GetActiveObject("CATIA.Application")
    alerts = app.DisplayFileAlerts
    prior = [app.Documents.Item(i) for i in range(1, app.Documents.Count + 1)]
    original = app.ActiveDocument if prior else None
    prior_names = {d.Name for d in prior}
    assert not (prior_names & set(FILES)), "Close open F91 models before running"
    app.DisplayFileAlerts = False
    try:
        print("CATIA", app.SystemConfiguration.Release, app.SystemConfiguration.ServicePack,
              "visible", app.Visible, "initial documents", [d.Name for d in prior], flush=True)
        if mode == "make":
            make(app, folder)
        else:
            docs, paths = open_fixture(app, folder, artifact=(mode == "artifact"))
            print("verified copy references", json.dumps(paths), flush=True)
            execute_case(app, mode, docs, folder)
    finally:
        try:
            for i in range(app.Documents.Count, 0, -1):
                doc = app.Documents.Item(i)
                owned_copy = doc.Name in FILES and Path(doc.FullName).resolve().parent == folder.resolve()
                owned_unsaved = mode == "make" and doc.Name not in prior_names and doc.Path == ""
                if owned_copy or owned_unsaved:
                    doc.Close()
            assert not any(app.Documents.Item(i).Name in FILES for i in range(1, app.Documents.Count + 1))
            if original is not None:
                original.Activate()
            print("F91 documents closed", flush=True)
        finally:
            app.DisplayFileAlerts = alerts


def execute_case(app, mode, docs, folder):
    seed, source, _, target, doc = docs
    if mode == "artifact":
        assert doc.Product.Products.Item(TARGET).Products.Count == target.Product.Products.Count == 4
        print("M2 result reopened by opening only the top product; target contains four components.")
        return
    if mode == "probe":
        for part, name in ((source, "Body_Pos2"), (seed, seed.Part.MainBody.Name)):
            for active in (0, 1, 2, 3):
                for query in ("Topology.Vertex,sel", "Topology.CGMVertex,sel"):
                    doc.Activate()
                    print(part.Name, name, "active selection", active, query, flush=True)
                    try:
                        data = body_data(app, doc, part, name, active, query)
                        if data["err"]:
                            print(data["err"])
                            continue
                        local = PART_POSES[2 if part.Name == FILES[1] else 0]
                        next_points = np.roll(PROFILE, -1, axis=0)
                        weights = np.cross(np.column_stack((PROFILE, np.zeros(len(PROFILE)))),
                                           np.column_stack((next_points, np.zeros(len(PROFILE)))))[:,2]
                        centroid = np.sum(weights[:,None]*(PROFILE+next_points), axis=0)/(3*weights.sum())
                        expected_cog = transform(local, np.array([*centroid, 4.5]))
                        cog_error = np.linalg.norm(data["g"]*1000 - expected_cog)
                        vertex_error = distance(data["pts"], transform(local, VERTICES))
                        axes = data["a"]
                        tensor, moments = data["inertia"], data["m"]
                        column_error = np.linalg.norm(tensor @ axes - axes * moments)
                        row_error = np.linalg.norm(tensor @ axes.T - axes.T * moments)
                        print(f"COG_m={data['g']} COG_mm_expected={expected_cog} error_mm={cog_error:.9g} "
                              f"vertices={len(data['pts'])} vertex_error_mm={vertex_error:.9g} "
                              f"I_A_minus_A_D={column_error:.9g} I_At_minus_At_D={row_error:.9g} "
                              f"inertia_before_after={data['counts']} saved_before_after={data['saved']}")
                        assert cog_error < 1e-6 and vertex_error < 1e-6
                        assert column_error < 1e-12 and row_error > 1e-8
                        assert data["counts"] == "0,0" and data["saved"] == "True,True"
                    except ValueError as exc:
                        print(str(exc))
        return
    identities = [tree_signature(d) for d in docs[:2]]
    def check_trees():
        assert [tree_signature(d) for d in docs[:2]] == identities
        print("Part tree, inertia count and Saved flags unchanged", identities)

    def invoke(entry, spec, path=SEED, extra=(), model=doc):
        result = native(app, MACRO, entry, model, spec, path, *extra)
        print(entry, result, flush=True)
        return result

    def specs(indices):
        return ",".join(f"{LEAF}::Body_Pos{i}" for i in indices)

    def pose(path):
        return to_mat(native(app, FIXTURE, "Pose", doc, path))

    def assembly_snapshot():
        entries = []
        def visit(node, path):
            for i in range(1, node.Products.Count + 1):
                item = node.Products.Item(i)
                name = path + item.Name
                entries.append((name, item.ReferenceProduct.Parent.FullName, pose(name).tolist()))
                visit(item, name + "/")
        visit(doc.Product, "")
        return entries

    if mode == "M1":
        blob = MACRO.read_bytes()
        assert blob.isascii() and blob.startswith(b'Language="VBSCRIPT"\r\nConst SCRIPT_VERSION = "v0.1"\r\n')
        assert b"\r" not in blob.replace(b"\r\n", b"") and b"\n" not in blob.replace(b"\r\n", b"")
        assert native(app, MACRO, "ProbeVersion") == "v0.1"
        print("M1 SHA-256", hashlib.sha256(blob).hexdigest(), "bytes", len(blob), "CRLF", blob.count(b"\r\n"))
    elif mode in ("M2", "M3a", "M3b"):
        indices, seed_path = {"M2": ([1,2,3,4], SEED), "M3a": ([4,2], ROOT_SEED),
                              "M3b": ([3], ROOT_SEED)}[mode]
        parent_node = doc.Product.Products.Item(TARGET) if mode == "M2" else doc.Product
        parent_pose = pose(TARGET) if mode == "M2" else np.eye(4)
        source_pose = pose(SOURCE) @ pose(LEAF)
        before_count = parent_node.Products.Count
        if mode == "M2":
            screenshots = HERE / "机验截图"
            screenshots.mkdir(exist_ok=True)
            native(app, FIXTURE, "Capture", doc, str(screenshots / "M2_before.jpg"), True)
        result = invoke("RunBatchPositionSilent", specs(indices), seed_path)
        assert result == f"OK|{len(indices)}|ADDED={len(indices)-1}", result
        assert parent_node.Products.Count == before_count + len(indices)-1
        seed_data = body_data(app, doc, seed, seed.Part.MainBody.Name)
        for j, index in enumerate(indices):
            if j == 0:
                path = seed_path
            else:
                item = parent_node.Products.Item(before_count+j)
                assert Path(item.ReferenceProduct.Parent.FullName).resolve() == (folder / FILES[0]).resolve()
                path = (TARGET + "/" if mode == "M2" else "") + item.Name
            actual = parent_pose @ pose(path)
            desired = source_pose @ PART_POSES[index] @ np.linalg.inv(PART_POSES[0])
            target_data = body_data(app, doc, source, f"Body_Pos{index}")
            actual_vertices = transform(actual, seed_data["pts"])
            expected_vertices = transform(source_pose, target_data["pts"])
            cog = np.linalg.norm(transform(actual, seed_data["g"]*1000) -
                                 transform(source_pose, target_data["g"]*1000))
            axes = actual[:3,:3] @ seed_data["a"]
            target_axes = source_pose[:3,:3] @ target_data["a"]
            # Eigensolver signs are arbitrary. The known fixture rotation checks signed alignment.
            axis_error = max(angle(abs(np.sum(axes * target_axes, axis=0))))
            signed_error = max(angle(np.sum(actual[:3,:3]*desired[:3,:3], axis=0)))
            determinant = abs(np.linalg.det(actual[:3,:3])-1)
            vertex = distance(actual_vertices, expected_vertices)
            assert distance(expected_vertices, transform(source_pose @ PART_POSES[index], VERTICES)) < 0.00001
            print(f"{mode} {index} {path} COG_mm={cog:.9g} axis_deg={axis_error:.9g} signed_deg={signed_error:.9g} det={determinant:.9g} vertex_mm={vertex:.9g}")
            assert cog < 0.01 and axis_error < 0.01 and signed_error < 0.01 and determinant < 1e-6 and vertex < 0.05
        print(f"{mode} count {before_count} -> {parent_node.Products.Count}")
        if mode == "M2":
            native(app, FIXTURE, "Capture", doc, str(screenshots / "M2_after.jpg"), False)
            docs[3].Save()
            doc.Save()
        check_trees()
    elif mode == "M4":
        before = assembly_snapshot(), doc.Saved
        result = invoke("PreviewBatchPositionSilent", specs([1,2,3,4]))
        assert result.startswith("OK|4|ADD=3|PARENT=") and len(result.split("|POSES=")[1].split(";")) == 4
        assert before == (assembly_snapshot(), doc.Saved)
        check_trees()
    elif mode == "M5":
        for code, spec, path, model in (
            ("DOCUMENT", specs([1]), SEED, source), ("COUNT", "", SEED, doc),
            ("EMPTY_BODY", LEAF+"::Body_Empty", SEED, doc),
            ("SEED_NOT_PART", specs([1]), TARGET, doc), ("SEED_NOT_PART", specs([1]), "", doc),
            ("DUPLICATE", specs([1,1]), SEED, doc),
        ):
            before = assembly_snapshot(), doc.Saved
            result = invoke("RunBatchPositionSilent", spec, path, model=model)
            assert result.startswith(f"ERROR|{code}|"), result
            assert before == (assembly_snapshot(), doc.Saved)
            check_trees()
    elif mode == "M6":
        before = assembly_snapshot()
        result = invoke("RunBatchPositionFaultTest", specs([1,2,3,4]), extra=(2,))
        assert result.startswith("ERROR|WRITE|") and "|WRITTEN=2/4|ROLLBACK=True|ORIGINAL=" in result
        assert before == assembly_snapshot()
        check_trees()
    else:
        raise ValueError(mode)


def tree_signature(doc):
    part = doc.Part
    bodies = part.Bodies
    return (tuple((bodies.Item(i).Name, bodies.Item(i).Shapes.Count, bodies.Item(i).Sketches.Count,
                   bodies.Item(i).HybridBodies.Count, count_items(bodies.Item(i).HybridShapes))
                  for i in range(1, bodies.Count+1)),
            part.HybridBodies.Count, part.AxisSystems.Count, part.Parameters.Count,
            doc.GetWorkbench("SPAWorkbench").Inertias.Count, doc.Saved)


def count_items(collection):
    return 0 if collection is None else collection.Count


def to_mat(serialized):
    mat = np.eye(4)
    mat[:3] = np.fromstring(serialized, sep=",").reshape(3,4,order="F")
    return mat


def angle(cosine):
    return np.degrees(np.arccos(np.clip(cosine, -1, 1)))


def transform(mat, points):
    return points @ mat[:3,:3].T + mat[:3,3]


def distance(a, b):
    pairwise = np.linalg.norm(a[:,None,:]-b[None,:,:], axis=2)
    return max(pairwise.min(axis=0).max(), pairwise.min(axis=1).max())


def parent(modes):
    for mode in modes:
        with tempfile.TemporaryDirectory(prefix="F91_" + mode + "_") as tmp:
            folder = Path(tmp)
            if mode != "make":
                for name in FILES:
                    origin = HERE / "机验产物" if mode == "artifact" else BASE
                    shutil.copyfile(origin / name, folder / name)
            subprocess.run([sys.executable, "-u", str(__file__), "--child", mode, tmp],
                           check=True, timeout=120)
            if mode == "make":
                for name in FILES:
                    destination = BASE / name
                    if destination.exists():
                        destination.chmod(stat.S_IWRITE)
                    shutil.copyfile(folder / name, destination)
                    destination.chmod(stat.S_IREAD)
            if mode == "M2":
                output = HERE / "机验产物"
                output.mkdir(exist_ok=True)
                for name in FILES:
                    shutil.copyfile(folder / name, output / name)
        print(mode, "temporary directory removed", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        child(None, sys.argv[2], Path(sys.argv[3]))
    else:
        parent(sys.argv[1:] or TASKS)

