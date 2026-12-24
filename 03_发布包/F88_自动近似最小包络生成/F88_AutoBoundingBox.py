"""F88 v0.6 · choose a frame from mesh samples, measure the original CATPart."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

_import_error = ""
try:
    import numpy as np
    import pythoncom
    import win32com.client
    from pywintypes import com_error
    from scipy.spatial import ConvexHull, QhullError
except Exception as exc:
    if __name__ != "__main__" or "--self-check" not in sys.argv:
        raise
    _import_error = f"{type(exc).__name__}: {exc}"

VERSION = "v0.6"
SPAN_TOLERANCE_MM = 1e-7
KERNEL_NAME = "F88_AutoBoundingBox.CATScript"
BRIDGE_NAME = "F88_PythonBridge.CATScript"
_SCALE = re.compile(rb"\bTransform\s*\{\s*scale\s+0\.001\s+0\.001\s+0\.001\s+children\s*\[")
_FACES = re.compile(rb"IndexedFaceSet\s*\{[^{}]*\bcoord\s+Coordinate\s*\{\s*point\s*\[([^\]]+)\]\s*\}")
# Strings and line comments have no structural meaning. Mask DEF/USE names
# before matching field names, including identifiers that are VRML keywords.
_LEX = re.compile(rb'"(?:\\.|[^"\\])*"|#[^\r\n]*')
_NAMES = re.compile(rb"\b(?:DEF|USE)\s+[^\s,{}\[\]]+")
_FIELDS = re.compile(rb"(?<![^\s,{}\[\]])(?:Transform|translation|rotation|scale)(?=[\s,{}\[\]])")


def resolve_kernel_dir(bridge_dir=None) -> Path:
    candidates = [bridge_dir, os.environ.get("F88_BRIDGE_DIR")]
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        root = exe_dir.parent.parent
        candidates.extend([exe_dir, exe_dir.parent, root, root / "源码",
                           Path(getattr(sys, "_MEIPASS", exe_dir))])
    else:
        here = Path(__file__).resolve().parent
        candidates.extend([here, here / "源码"])
    tried = []
    for candidate in candidates:
        if candidate:
            path = Path(candidate).resolve() / KERNEL_NAME
            if path.is_file():
                return path.parent
            tried.append(str(path))
    raise FileNotFoundError(f"找不到 {KERNEL_NAME}，已检查以下路径\n" + "\n".join(tried))


def self_check(bridge_dir=None) -> dict:
    """Check the engine and external kernel without requesting a CATIA session."""
    from importlib.metadata import version, PackageNotFoundError

    errors = [_import_error] if _import_error else []
    libraries = {}
    for name in ("numpy", "scipy", "pywin32"):
        try:
            libraries[name] = version(name)
        except (PackageNotFoundError, OSError) as exc:
            libraries[name] = ""
            errors.append(str(exc))
    folder = digest = ""
    try:
        directory = resolve_kernel_dir(bridge_dir)
        digest = hashlib.sha256((directory / KERNEL_NAME).read_bytes()).hexdigest().upper()
        folder = str(directory)
    except OSError as exc:
        errors.append(str(exc))
    result = dict(version=VERSION, frozen=bool(getattr(sys, "frozen", False)),
                  executable=sys.executable, bridge_dir=folder, bridge_exists=bool(folder),
                  bridge_sha256=digest, libraries=libraries,
                  capabilities={"ConvexHull": callable(globals().get("ConvexHull")),
                                "win32com": bool(sys.modules.get("win32com.client")),
                                "pythoncom": bool(sys.modules.get("pythoncom"))},
                  forbidden_loaded=[k for k in ("trimesh", "pycatia", "scipy.optimize")
                                    if k in sys.modules])
    if errors:
        result["error"] = "\n".join(errors)
    return result


def _scene(data):
    if not data.startswith(b"#VRML V2.0 utf8"):
        raise ValueError("WRL 文件头无效。")
    # Remove bulky numeric arrays only from the structural validation stream.
    # A token other than a VRML number/separator prevents this substitution.
    # CATIA arrays are large. Skip verified numeric lists using byte operations.
    # Mask literals/comments first so a quoted field cannot create a false node.
    parts = []
    start = 0
    q, c = data.find(b'"'), data.find(b'#')
    while q >= 0 or c >= 0:
        i = q if c < 0 or 0 <= q < c else c
        token = _LEX.match(data, i)
        if token is None:
            raise ValueError("WRL 字符串未结束。")
        parts.append(data[start:i])
        start = token.end()
        if 0 <= c < start:
            c = data.find(b'#', start)
        if 0 <= q < start:
            q = data.find(b'"', start)
    data = b" ".join([*parts, data[start:]])
    syntax = _NAMES.sub(b" ", re.sub(rb"\[[0-9.eE+\-, \t\r\n]+\]", b"[]", data))
    head = _SCALE.search(syntax)
    if (not head or b'"' in syntax or _FIELDS.findall(syntax) != [b"Transform", b"scale"]
            or syntax[:head.start()].count(b"{") != syntax[:head.start()].count(b"}")
            or syntax.find(b"IndexedFaceSet") < head.end()
            or syntax.rsplit(b"]", 1)[-1].strip() != b"}"):
        raise ValueError("WRL 根节点、单位或变换不符合 CATIA VRML97。")
    return data, len(re.findall(rb"\bIndexedFaceSet\s*\{", syntax))


def _numbers(data: bytes) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        try:
            xyz = np.fromstring(data.replace(b",", b" "), sep=" ")
        except DeprecationWarning as e:
            raise ValueError("无效的坐标序列。") from e
    if not xyz.size or xyz.size % 3 or not np.isfinite(xyz).all():
        raise ValueError("坐标数量或数值无效。")
    return xyz.reshape(-1, 3)


def read_cloud(paths):
    chunks, planes = [], []
    for path in paths:
        data = Path(path).read_bytes()
        if str(path).lower().endswith(".xyz"):
            chunks.append(_numbers(data))
            continue
        data, count = _scene(data)
        blocks = _FACES.findall(data)
        if not blocks or len(blocks) != count:
            raise ValueError("无法完整读取 WRL 面网格。")
        for block in blocks:
            pts = _numbers(block)
            if len(pts) < 3:
                raise ValueError("WRL 面顶点不足。")
            chunks.append(pts)
            if len(planes) < 64:
                delta = pts - pts[0]
                a = delta[np.argmax(np.einsum("ij,ij->i", delta, delta))]
                b = delta[np.argmax(np.einsum("ij,ij->i", delta, delta)
                                    - (delta @ a) ** 2 / max(a @ a, 1e-30))]
                n = np.cross(a, b)
                if n @ n > 1e-18:
                    n /= np.linalg.norm(n)
                    if np.max(np.abs(delta @ n)) < .002:
                        planes.append(n)
    return np.vstack(chunks), planes


def _frame(n):
    n = n / np.linalg.norm(n)
    x = np.cross(np.eye(3)[np.argmin(np.abs(n))], n)
    x /= np.linalg.norm(x)
    return np.array([x, np.cross(n, x), n])


def _rectangle(h, n, shell=None):
    """Sweep all edge angles of a CCW polygon. Locate caliper contacts in parallel."""
    frame = _frame(n)
    subset = shell.outline(n, h) if shell is not None else h
    uv = subset @ frame[:2].T
    try:
        poly = uv[ConvexHull(uv, qhull_options="QbB").vertices]
    except QhullError:
        if subset is not h:
            return _rectangle(h, n)
        # Rank-deficient projection, including truly collinear outlines.
        _, eig = np.linalg.eigh(uv.T @ uv)
        x = eig[:, -1] @ frame[:2]
        return np.array([x, np.cross(frame[2], x), frame[2]])
    edges = np.roll(poly, -1, axis=0) - poly
    angles = np.arctan2(edges[:, 1], edges[:, 0])
    start = int(angles.argmin())
    # Outward normals are the edge angles minus pi/2. The contact vertex
    # is at the start of the first edge past the requested support angle.
    ordered = np.roll(angles, -start)
    query = angles[:, None] + np.array([.5, 1.5, 1., 2.]) * np.pi
    idx = (np.searchsorted(ordered, (query + np.pi) % (2*np.pi) - np.pi) + start) % len(poly)
    dx = poly[idx[:, 0]] - poly[idx[:, 1]]
    dy = poly[idx[:, 2]] - poly[idx[:, 3]]
    e = edges / np.linalg.norm(edges, axis=1)[:, None]
    widths = np.einsum("ij,ij->i", dx, e)
    heights = dy[:, 1]*e[:, 0] - dy[:, 0]*e[:, 1]
    x = e[np.argmin(widths*heights)] @ frame[:2]
    return np.array([x, np.cross(frame[2], x), frame[2]])


def _directions(vectors, limit, threshold=.99955):
    """Process in priority order, merging antipodal and nearby unit vectors."""
    out = np.empty((limit, 3))
    k = 0
    for v in vectors:
        norm = math.sqrt(v @ v)
        if norm < 1e-11:
            continue
        v = v / norm
        if k and np.any(np.abs(out[:k] @ v) >= threshold):
            continue
        out[k] = -v if v[2] < 0 else v
        k += 1
        if k == limit:
            break
    return out[:k]


class _Silhouette:
    """Precompute adjacency in unscaled model space, once for the entire search."""

    def __init__(self, hull, points):
        triangles = hull.simplices
        a, b, c = points[triangles].transpose(1, 0, 2)
        normals = np.cross(b-a, c-a)
        # Interior mean is at zero. QbB's equations refer to rescaled axes.
        normals[np.einsum("ij,ij->i", normals, a) < 0] *= -1
        self.area = np.linalg.norm(normals, axis=1)
        self.normals = normals / self.area[:, None]
        self.first, opposite = np.nonzero(hull.neighbors > np.arange(len(a))[:, None])
        self.second = hull.neighbors[self.first, opposite]
        self.ends = np.column_stack([triangles[self.first, (opposite+i) % 3] for i in (1, 2)])
        self.points = points
        self.first = self.first.astype(np.intp, copy=False)

    def outline(self, n, h):
        front = np.einsum("ij,j->i", self.normals, n) > 0
        edges = self.ends[front[self.first] ^ front[self.second]]
        if len(edges) < 3:
            return h
        return self.points[np.unique(edges.ravel())]


def _normals(shell, frames, planes):
    dense = len(shell.area) > 3000
    order = np.argsort(-shell.area)
    facets = _directions(shell.normals[order], 8 if dense else 22)
    pairs = shell.points[shell.ends[:, 0]]-shell.points[shell.ends[:, 1]]
    cosines = np.einsum("ij,ij->i", shell.normals[shell.first], shell.normals[shell.second])
    pairs = pairs[cosines < 1-1e-12]
    edges = _directions(pairs[np.argsort(-np.einsum("ij,ij->i", pairs, pairs))], 7 if dense else 12, .999)
    i, j = np.triu_indices(len(edges), 1)
    crosses = np.cross(edges[i], edges[j])
    t = np.arange(8 if dense else 20)
    z = (t+.5)/len(t)
    phi = np.pi*(3-np.sqrt(5))*t
    r = np.sqrt(1-z*z)
    sphere = np.column_stack((r*np.cos(phi), r*np.sin(phi), z))
    all_axes = np.vstack([*frames, np.asarray(planes).reshape(-1, 3), facets, crosses, sphere])
    return _directions(all_axes, len(all_axes))


def _rotate(frame, angles):
    x, y, z = angles
    a, b, c = math.cos(x), math.cos(y), math.cos(z)
    s, t, u = math.sin(x), math.sin(y), math.sin(z)
    return np.array([[b*c, b*u, -t],
                     [s*t*c-a*u, s*t*u+a*c, s*b],
                     [a*t*c+s*u, a*t*u-s*c, a*b]]) @ frame


def _volume(h, frame):
    # Contiguous rows for min/max on long hulls.
    return np.ptp(frame @ h.T, axis=1).prod()


def _simplex(h, frame):
    """Local SO(3) search with a bounded Nelder-Mead simplex, in radians."""
    def value(x):
        return _volume(h, _rotate(frame, x))
    x = np.vstack((np.zeros(3), .045*np.eye(3)))
    f = np.array([value(v) for v in x])
    for _ in range(240):
        order = f.argsort()
        x, f = x[order], f[order]
        if np.max(np.abs(x[1:]-x[0])) < 4e-6:
            break
        mid = (x[0]+x[1]+x[2])/3
        r = 2*mid-x[3]
        fr = value(r)
        if fr < f[0]:
            e = 2*r-mid
            fe = value(e)
            x[3], f[3] = (e, fe) if fe < fr else (r, fr)
        elif fr < f[2]:
            x[3], f[3] = r, fr
        else:
            c = (mid+(r if fr < f[3] else x[3]))/2
            fc = value(c)
            if fc <= min(fr, f[3]):
                x[3], f[3] = c, fc
            else:
                for i in range(1, 4):
                    x[i] = (x[0]+x[i])/2
                    f[i] = value(x[i])
    return _rotate(frame, x[f.argmin()])


def find_basis(points: np.ndarray, engineering=(), planes=()) -> tuple[np.ndarray, int]:
    """Return orthonormal row vectors and the dimension of the sample."""
    points = np.asarray(points, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3 or not len(points) or not np.isfinite(points).all():
        raise ValueError("没有有效的三维坐标。")
    centered = points - points.mean(axis=0)
    _, v = np.linalg.eigh(centered.T @ centered)
    pca = v[:, ::-1].T.copy()
    pca[2] = np.cross(pca[0], pca[1])
    rank = int(np.sum(np.ptp(centered @ pca.T, axis=0) > SPAN_TOLERANCE_MM))
    if rank == 0:
        return np.eye(3), rank
    if rank == 1:
        return pca, rank
    if rank == 2:
        return _rectangle(centered, pca[2]), rank
    # If the cloud attains every corner, its convex hull equals this box.
    # There cannot be a smaller enclosing volume, even at a non-face angle.
    refs = [np.eye(3), *engineering]
    if 8 <= len(centered) <= 512:
        for frame in [*refs, pca]:
            proj = centered @ frame.T
            at_max = np.abs(proj - proj.max(0)) <= 1e-9
            corners = (at_max | (np.abs(proj - proj.min(0)) <= 1e-9)).all(1)
            if len(np.unique(at_max[corners] @ np.array([1, 2, 4]))) == 8:
                return frame, rank
    hull = ConvexHull(centered, qhull_options="QbB")
    shell = _Silhouette(hull, centered)
    h = centered[hull.vertices]
    frames = [*refs, pca]
    trials = [*frames, *(_rectangle(h, n, shell) for n in _normals(shell, frames, planes))]
    trials.sort(key=lambda f: _volume(h, f))
    starts = [trials[0]]
    for frame in [np.eye(3), pca, *trials[1:]]:
        if all(np.abs(frame @ s.T).max(axis=1).min() < .9997 for s in starts):
            starts.append(frame)
            if len(starts) == (3 if len(h) > 1500 else 6):
                break
    best = min([trials[0], *(_simplex(h, s) for s in starts)], key=lambda f: _volume(h, f))
    for n in best.copy():
        locked = _rectangle(h, n, shell)
        if _volume(h, locked) < _volume(h, best):
            best = locked
    ref = min(refs, key=lambda f: _volume(h, f))
    if _volume(h, ref) <= 1.0001*_volume(h, best):
        best = ref
    return best, rank


def _raw(obj):
    return getattr(obj, "com_object", obj)


def _invoke(app, folder, function, *args):
    reply = _raw(app).SystemService.ExecuteScript(str(folder), 1, BRIDGE_NAME, function, args)
    if not isinstance(reply, str) or reply.startswith("Failed:"):
        raise RuntimeError(reply or f"CATIA 调用失败 {function}")
    return reply


def _objects(target):
    items = []
    for obj in target if isinstance(target, (tuple, list)) else [target]:
        raw = _raw(obj)
        if not any(raw._oleobj_ == prev._oleobj_ for prev in items):
            items.append(raw)
    if not items:
        raise ValueError("请选择一个或多个实体或几何图形集。")
    return items


def create_box(app, document, target, *, combined=True, high_precision=False, bridge_dir=None, work_parent=None):
    """Accept raw COM or pycatia objects. In each mode stop on the first error."""
    items = _objects(target)
    kernel = resolve_kernel_dir(bridge_dir) / KERNEL_NAME
    if combined:
        return _create(app, _raw(document), items, high_precision, kernel, work_parent)
    results = []
    for i, obj in enumerate(items):
        try:
            results.append(_create(app, _raw(document), [obj], high_precision, kernel, work_parent))
        except (RuntimeError, OSError, ValueError, com_error, QhullError) as exc:
            done = "、".join(r["name"] for r in results) or "无"
            left = "、".join(o.Name for o in items[i+1:]) or "无"
            raise RuntimeError(f"已完成 {done}\n失败 {obj.Name}，{exc}\n未处理 {left}") from exc
    return results


def _create(app, document, items, high_precision, kernel, work_parent):
    started = perf_counter()
    target = items[0] if len(items) == 1 else tuple(items)
    with TemporaryDirectory(prefix="F88_Python_", dir=work_parent) as temporary:
        folder = Path(temporary)
        bridge = BRIDGE.strip().replace("\n", "\r\n").encode("ascii")
        (folder / BRIDGE_NAME).write_bytes(kernel.read_bytes() + b"\r\n" + bridge + b"\r\n")
        reply = _invoke(app, folder, "ExportPythonCloud", document, target, temporary)
        sampled = perf_counter()
        sampling, axes, *paths = reply.split("|")
        points, planes = read_cloud(paths)
        engineering = np.fromstring(axes, sep=" ").reshape(-1, 3, 3) if axes else ()
        parsed = perf_counter()
        basis, rank = find_basis(points, engineering, planes)
        solved = perf_counter()
        encoded = " ".join(format(float(x), ".17g") for x in basis.flat) + f" {len(points)}"
        output = _invoke(app, folder, "WritePythonBox", document, target, encoded, bool(high_precision))
        written = perf_counter()
    name, *raw_extents = output.split("|")
    dims = tuple(map(float, raw_extents))
    return dict(name=name, extents_mm=dims, volume_mm3=math.prod(dims), sample_rank=rank,
                sample_count=len(points), sampling=sampling, sample_s=sampled-started,
                parse_s=parsed-sampled, solve_s=solved-parsed, write_s=written-solved,
                total_s=perf_counter()-started)


def _preselection(document):
    selection = document.Selection
    items = []
    for i in range(1, selection.Count2 + 1):
        value = selection.Item2(i).Value
        if value._oleobj_.GetTypeInfo().GetDocumentation(-1)[0] in ("Body", "HybridBody"):
            items.append(value)
    return _objects(items)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=f"F88 方案二 {VERSION} · 自动近似最小包络")
    parser.add_argument("--self-check", action="store_true", help="仅检查依赖和桥接宏，不连接 CATIA")
    parser.add_argument("--bridge-dir", type=Path, help="配套 CATScript 所在目录")
    parser.add_argument("--yes", action="store_true", help="直接写入预选对象，多选默认联合")
    parser.add_argument("--from-catia", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--mode", choices=("combined", "each"), help="联合总包络或逐项生成")
    parser.add_argument("--precision", choices=("standard", "high"), default="standard")
    args = parser.parse_args()
    if args.self_check:
        check = self_check(args.bridge_dir)
        print(json.dumps(check))
        return int(bool(check.get("error") or check["forbidden_loaded"])
                   or not all(check["capabilities"].values()) or not check["bridge_exists"])
    try:
        app = win32com.client.GetActiveObject("CATIA.Application")
        document = app.ActiveDocument
        if not document.Name.lower().endswith(".catpart"):
            raise ValueError("请先激活 CATPart。")
        targets = _preselection(document)
        names = "、".join(x.Name for x in targets)
        combined = args.mode != "each"
        if args.yes:
            accept = True
        elif len(targets) > 1 and not args.mode:
            answer = input(f"已选 {len(targets)} 项 {names}\n[c] 联合总包络 / [e] 逐个分别生成 / [N] 取消 ").strip().lower()
            combined = answer == "c"
            accept = answer in ("c", "e")
        else:
            action = "自动求包络" if len(targets) == 1 else ("生成联合总包络" if combined else "逐个分别生成包络")
            accept = input(f"对 {names} {action}并写入当前零件？[y/N] ").strip().casefold() in {"y", "yes", "是"}
        if not accept:
            print("已取消。")
            return 0
        result = create_box(app, document, targets, combined=combined,
                            high_precision=args.precision == "high", bridge_dir=args.bridge_dir)
        for r in [result] if combined else result:
            x, y, z = r["extents_mm"]
            print(f'{r["name"]} · {x:.7f} × {y:.7f} × {z:.7f} mm · {r["volume_mm3"]:.6f} mm³')
            print(f'采样 {r["sample_s"]:.3f} 秒，Python 解析 {r["parse_s"]:.3f} 秒，'
                  f'寻优 {r["solve_s"]:.3f} 秒，CATIA 写入 {r["write_s"]:.3f} 秒，'
                  f'总耗时 {r["total_s"]:.3f} 秒。')
        return 0
    except EOFError:
        print("已取消。")
        return 0
    except (com_error, RuntimeError, ValueError, OSError, QhullError) as error:
        print(f"F88 运行失败 {error}", file=sys.stderr)
        return 1
    finally:
        if args.from_catia and not args.yes:
            try:
                input("按 Enter 关闭窗口。")
            except (EOFError, KeyboardInterrupt):
                pass


BRIDGE = r'''
Function ExportPythonCloud(doc, target, folder)
    Dim items
    items = UniqueTargets(target)
    ExportPythonCloud = RunBox(doc, items, "export", folder, "", False)
End Function

Function WritePythonBox(doc, target, encoded, highPrecision)
    Dim items
    items = UniqueTargets(target)
    WritePythonBox = RunBox(doc, items, "write", "", encoded, highPrecision)
End Function
'''


if __name__ == "__main__":
    raise SystemExit(main())
