"""F88 v0.4 · choose a frame from mesh samples, measure the original CATPart."""
from __future__ import annotations

import argparse
import math
import re
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import win32com.client
from pywintypes import com_error
from scipy.spatial import ConvexHull, QhullError

VERSION = "v0.4"
SPAN_TOLERANCE_MM = 1e-7
KERNEL_SOURCE = Path(__file__).with_suffix(".CATScript")
BRIDGE_NAME = "F88_PythonBridge.CATScript"
_SCALE = re.compile(rb"\bTransform\s*\{\s*scale\s+0\.001\s+0\.001\s+0\.001\s+children\s*\[")
_FACES = re.compile(rb"\bIndexedFaceSet\s*\{[^{}]*\bcoord\s+(?:DEF\s+\w+\s+)?Coordinate\s*\{\s*point\s*\[([^\]]+)\]\s*\}")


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
        if path.lower().endswith(".xyz"):
            chunks.append(_numbers(data))
            continue
        match = _SCALE.search(data)
        if (not data.startswith(b"#VRML V2.0 utf8") or not match
                or data.count(b"Transform") != 1 or data.count(b"scale") != 1
                or b"translation" in data or b"rotation" in data
                or data.find(b"IndexedFaceSet") < match.end()):
            raise ValueError("WRL 单位或变换与 CATIA VRML97 不符。")
        blocks = [_FACES.match(b"IndexedFaceSet"+block)
                  for block in data.split(b"IndexedFaceSet")[1:]]
        if not blocks or not all(blocks):
            raise ValueError("无法完整读取 WRL 面网格。")
        for block in blocks:
            pts = _numbers(block[1])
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


def _rectangle(h, n):
    """Sweep all edge angles of a CCW polygon. Locate caliper contacts in parallel."""
    frame = _frame(n)
    uv = h @ frame[:2].T
    poly = uv[ConvexHull(uv).vertices]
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


def _normals(hull, frames, planes):
    a, b, c = hull.points[hull.simplices].transpose(1, 0, 2)
    normals = np.cross(b-a, c-a)
    area = np.einsum("ij,ij->i", normals, normals)
    # Keep high-area faces first. Exclude coplanar triangulation diagonals.
    facets = _directions(normals[np.argsort(-area)], 128)
    pairs = np.vstack((b-c, c-a, a-b))
    neighbors = hull.neighbors.T.ravel()
    cosines = np.einsum("ij,ij->i", np.tile(hull.equations[:, :3], (3, 1)),
                        hull.equations[neighbors, :3])
    pairs = pairs[cosines < 1-1e-12]
    edges = _directions(pairs[np.argsort(-np.einsum("ij,ij->i", pairs, pairs))], 26, .999)
    i, j = np.triu_indices(len(edges), 1)
    crosses = np.cross(edges[i], edges[j])
    t = np.arange(40)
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
        if np.max(np.abs(x[1:]-x[0])) < 2e-7:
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
    hull = ConvexHull(centered)
    h = centered[hull.vertices]
    refs = [np.eye(3), *engineering]
    frames = [*refs, pca]
    trials = [*frames, *(_rectangle(h, n) for n in _normals(hull, frames, planes))]
    trials.sort(key=lambda f: _volume(h, f))
    starts = [trials[0]]
    for frame in [np.eye(3), pca, *trials[1:]]:
        if all(np.abs(frame @ s.T).max(axis=1).min() < .9997 for s in starts):
            starts.append(frame)
            if len(starts) == 12:
                break
    best = min([trials[0], *(_simplex(h, s) for s in starts)], key=lambda f: _volume(h, f))
    for n in best.copy():
        locked = _rectangle(h, n)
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


def create_box(app, document, target, *, work_parent: Path | None = None) -> dict:
    """Accept either raw IDispatch or existing pycatia wrappers."""
    started = perf_counter()
    document, target = _raw(document), _raw(target)
    with TemporaryDirectory(prefix="F88_Python_", dir=work_parent) as temporary:
        folder = Path(temporary)
        bridge = BRIDGE.strip().replace("\n", "\r\n").encode("ascii")
        (folder / BRIDGE_NAME).write_bytes(KERNEL_SOURCE.read_bytes() + b"\r\n" + bridge + b"\r\n")
        reply = _invoke(app, folder, "ExportPythonCloud", document, target, temporary)
        sampled = perf_counter()
        sampling, axes, *paths = reply.split("|")
        points, planes = read_cloud(paths)
        engineering = np.fromstring(axes, sep=" ").reshape(-1, 3, 3) if axes else ()
        parsed = perf_counter()
        basis, rank = find_basis(points, engineering, planes)
        solved = perf_counter()
        encoded = " ".join(format(float(x), ".17g") for x in basis.flat)
        output = _invoke(app, folder, "WritePythonBox", document, target, encoded)
        written = perf_counter()
    name, *raw_extents = output.split("|")
    return dict(name=name, extents_mm=tuple(map(float, raw_extents)), sample_rank=rank,
                sample_count=len(points), sampling=sampling, sample_s=sampled-started,
                parse_s=parsed-sampled, solve_s=solved-parsed, write_s=written-solved,
                total_s=perf_counter()-started)


def main() -> int:
    parser = argparse.ArgumentParser(description=f"F88 方案二 {VERSION} · 自动近似最小包络")
    parser.add_argument("--from-catia", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        app = win32com.client.GetActiveObject("CATIA.Application")
        document = app.ActiveDocument
        if not document.Name.lower().endswith(".catpart"):
            raise ValueError("请先激活 CATPart。")
        selection = document.Selection
        if selection.Count2 != 1:
            raise ValueError("请在 CATIA 结构树中预选一个实体或几何图形集。")
        target = selection.Item2(1).Value
        answer = input(f"对 {target.Name} 自动求包络并写入当前零件？[y/N] ")
        if answer.strip().casefold() not in {"y", "yes", "是"}:
            print("已取消。")
            return 0
        result = create_box(app, document, target)
        x, y, z = result["extents_mm"]
        print(f'{result["name"]} · {x:.7f} × {y:.7f} × {z:.7f} mm')
        print(f'采样 {result["sample_s"]:.3f} 秒，Python 解析 {result["parse_s"]:.3f} 秒，'
              f'寻优 {result["solve_s"]:.3f} 秒，CATIA 写入 {result["write_s"]:.3f} 秒，'
              f'总耗时 {result["total_s"]:.3f} 秒。')
        return 0
    except EOFError:
        print("已取消。")
        return 0
    except (com_error, RuntimeError, ValueError, OSError, QhullError) as error:
        print(f"F88 运行失败 {error}", file=sys.stderr)
        return 1
    finally:
        if args.from_catia:
            try:
                input("按 Enter 关闭窗口。")
            except (EOFError, KeyboardInterrupt):
                pass


# The temporary adapters share the CATScript transaction and exact measurement.
BRIDGE = r'''
Function ExportPythonCloud(doc, target, folder)
    ExportPythonCloud = RunBox(doc, target, "export", folder, "")
End Function

Function WritePythonBox(doc, target, encoded)
    WritePythonBox = RunBox(doc, target, "write", "", encoded)
End Function
'''


if __name__ == "__main__":
    raise SystemExit(main())

