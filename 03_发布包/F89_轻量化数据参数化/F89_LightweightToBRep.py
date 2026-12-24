"""Reconstruct editable CATIA solids and surfaces from lightweight geometry."""

from __future__ import annotations

VERSION = "v0.3"

import argparse
import os
from importlib.metadata import version
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import trimesh
from scipy.interpolate import RBFInterpolator
from scipy.optimize import least_squares
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeSolid,
    BRepBuilderAPI_MakeVertex,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Sewing,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepTools import BRepTools
from OCP.Extrema import Extrema_ExtAlgo_Tree
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepLib import BRepLib
from OCP.GeomAPI import GeomAPI_PointsToBSplineSurface, GeomAPI_ProjectPointOnSurf
from OCP.Interface import Interface_Static
from OCP.ShapeFix import ShapeFix_Shape
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TColStd import TColStd_Array2OfReal
from OCP.TopAbs import TopAbs_FACE, TopAbs_IN, TopAbs_ON, TopAbs_SHELL
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax3, gp_Cylinder, gp_Dir, gp_Pln, gp_Pnt, gp_Pnt2d

from OCP.BRep import BRep_Builder
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GCE2d import GCE2d_MakeSegment
from OCP.GC import GC_MakeArcOfCircle
from OCP.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
from OCP.Geom2dAPI import Geom2dAPI_PointsToBSpline
from OCP.GeomAbs import GeomAbs_C2
from OCP.TColgp import TColgp_Array1OfPnt2d
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Compound
from OCP.gp import gp_Cone, gp_Trsf, gp_Torus, gp_Sphere
from OCP.Geom import Geom_ToroidalSurface, Geom_SphericalSurface
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeFilling
from OCP.ShapeFix import ShapeFix_FixSmallFace
from OCP.GeomAbs import GeomAbs_C0
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_SOLID
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.GeomAPI import GeomAPI_PointsToBSpline
from OCP.TColgp import TColgp_Array1OfPnt
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

BRIDGE = "F89_CatiaBridge.CATScript"
SOURCE_DIR = None


def resolve_bridge_dir(bridge_dir=None) -> Path:
    exe = Path(sys.executable).resolve().parent
    folders = [bridge_dir, os.environ.get("F89_BRIDGE_DIR")]
    if getattr(sys, "frozen", False):
        folders.extend(
            [
                exe,
                exe.parent,
                exe.parent.parent,
                exe.parent.parent / "源码",
                Path(getattr(sys, "_MEIPASS", exe)),
            ]
        )
    else:
        here = Path(__file__).resolve().parent
        folders.extend([here, here / "源码"])
    tried = []
    for root in folders:
        if root:
            path = Path(root).expanduser().resolve()
            if (path / BRIDGE).is_file():
                return path
            tried.append(str(path))
    raise FileNotFoundError(f"找不到 {BRIDGE}，已检索 " + "、".join(tried))


def self_check():
    import pythoncom
    import win32com.client

    folder = resolve_bridge_dir(SOURCE_DIR)
    libs = ("numpy", "scipy", "trimesh", "cadquery-ocp-novtk", "pywin32")
    classes = [
        BRepBuilderAPI_Sewing,
        BRepOffsetAPI_MakeFilling,
        Geom_ToroidalSurface,
        Geom_SphericalSurface,
        ShapeFix_FixSmallFace,
        ShapeUpgrade_UnifySameDomain,
        STEPControl_Writer,
    ]
    return dict(
        version=VERSION,
        frozen=bool(getattr(sys, "frozen", False)),
        executable=sys.executable,
        bridge_dir=str(folder),
        bridge_exists=(folder / BRIDGE).is_file(),
        libraries={name: version(name) for name in libs},
        ocp={c.__name__: callable(c) for c in classes},
    )


FORMATS = {".stl", ".obj", ".wrl", ".cgr"}
CGR_HINT = (
    "CGR 导出的 WRL 没有可用网格。请检查组件已加载，并关闭 CATIA "
    "Tools > Options > Infrastructure > CGR Management > "
    "Optimize cgr for large assembly visualization 后重试。"
)


class VRML:
    """Recursive VRML97 scene reader for static geometry nodes and fields."""

    token = re.compile(r'#[^\r\n]*|"(?:\\.|[^"\\])*"|[{}\[\]]|[^\s,{}\[\]"#]+')
    vector_fields = {
        "translation": 3,
        "rotation": 4,
        "scale": 3,
        "center": 3,
        "scaleOrientation": 4,
        "bboxCenter": 3,
        "bboxSize": 3,
        "diffuseColor": 3,
        "emissiveColor": 3,
        "specularColor": 3,
    }
    # Fields in non-geometry nodes can have unbracketed numeric vectors.
    scalar_number = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")

    def __init__(self, text):
        self.tokens = [t for t in self.token.findall(text) if not t.startswith("#")]
        self.index = 0
        self.definitions = {}

    def peek(self, offset=0):
        index = self.index + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def pop(self, expected=None):
        token = self.peek()
        if token is None or (expected is not None and token != expected):
            raise ValueError(f"WRL 结构不完整，预期 {expected or '字段或节点'}。")
        self.index += 1
        return token

    def node(self):
        kind = self.pop()
        name = ""
        if kind == "USE":
            reference = self.pop()
            if reference not in self.definitions:
                raise ValueError(f"WRL 引用了未定义节点 {reference}。")
            return self.definitions[reference]
        if kind == "NULL":
            return ("NULL", "", {})
        if kind == "DEF":
            name, kind = self.pop(), self.pop()
        self.pop("{")
        fields = {}
        while self.peek() != "}":
            key = self.pop()
            next_token = self.peek()
            if next_token == "[":
                self.pop()
                values = []
                while self.peek() != "]":
                    if self.is_node():
                        values.append(self.node())
                    else:
                        values.append(self.pop())
                self.pop("]")
            elif self.is_node():
                values = self.node()
            elif key in self.vector_fields:
                values = [float(self.pop()) for _ in range(self.vector_fields[key])]
            else:
                values = self.pop()
                if self.scalar_number.fullmatch(values):
                    while self.peek() is not None and self.scalar_number.fullmatch(self.peek()):
                        self.pop()
            fields[key] = values
        self.pop("}")
        node = kind, name, fields
        if name:
            self.definitions[name] = node
        return node

    def is_node(self):
        return self.peek() in {"DEF", "USE", "NULL"} or self.peek(1) == "{"

    def scenes(self):
        while self.peek() is not None:
            if self.peek() == "ROUTE":
                for _ in range(4):
                    self.pop()
                continue
            yield self.node()


def affine_rotation(values):
    values = np.asarray(values)
    magnitude = np.linalg.norm(values[:3])
    if not magnitude:
        if not values[3]:
            return np.eye(3)
        raise ValueError("WRL 旋转轴无效。")
    return Rotation.from_rotvec(values[:3] * (values[3] / magnitude)).as_matrix()


def walk_vrml(node, matrix, name="", catia_scaling=False, restored=False):
    kind, defined, fields = node
    name = defined or name
    if kind == "Transform":
        scale = np.array(fields.get("scale", [1, 1, 1]))
        translation = np.array(fields.get("translation", [0, 0, 0]))
        center = np.array(fields.get("center", [0, 0, 0]))
        undo = catia_scaling and not restored and np.allclose(scale, 0.001, rtol=0, atol=1e-12)
        rotation = affine_rotation(fields.get("rotation", [0, 0, 1, 0]))
        scale_orientation = affine_rotation(fields.get("scaleOrientation", [0, 0, 1, 0]))
        local = np.eye(4)
        local[:3, :3] = rotation @ scale_orientation @ np.diag(scale) @ scale_orientation.T
        local[:3, 3] = translation + center - local[:3, :3] @ center
        if undo:
            local[:3, :] *= 1000
        matrix = matrix @ local
        restored = restored or undo
    if kind == "IndexedFaceSet":
        coord = fields.get("coord")
        if not coord or coord[0] != "Coordinate":
            raise ValueError("WRL 的 IndexedFaceSet 缺少 Coordinate。")
        points = np.asarray(coord[2].get("point", []), dtype=float).reshape(-1, 3)
        polygons, ring = [], []
        for index in map(int, [*fields.get("coordIndex", []), "-1"]):
            if index == -1:
                if len(ring) >= 3:
                    polygons.append(ring)
                ring = []
            elif not 0 <= index < len(points):
                raise ValueError("WRL 面索引越界。")
            else:
                ring.append(index)
        if not polygons:
            return
        reverse = (fields.get("ccw") == "FALSE") != (np.linalg.det(matrix[:3, :3]) < 0)
        faces = [triangle for polygon in polygons for triangle in triangulate_polygon(points, polygon)]
        if not faces:
            return
        mesh = trimesh.Trimesh(points @ matrix[:3, :3].T + matrix[:3, 3], faces, process=False)
        if reverse:
            mesh.invert()
        yield name, mesh
        return
    if kind == "Switch":
        children = fields.get("choice", [])
        selected = int(fields.get("whichChoice", "-1"))
        descendants = children[selected : selected + 1] if selected >= 0 else []
    elif kind == "LOD":
        descendants = fields.get("level", [])[:1]
    else:
        descendants = fields.get("children", [])
        if isinstance(descendants, tuple):
            descendants = [descendants]
        if kind == "Shape" and "geometry" in fields:
            descendants = [fields["geometry"]]
    for child in descendants:
        if isinstance(child, tuple):
            yield from walk_vrml(child, matrix, name, catia_scaling, restored)


def triangulate_polygon(points, polygon):
    if len(polygon) == 3:
        return [polygon]
    if polygon[0] == polygon[-1]:
        polygon = polygon[:-1]
    xyz = points[polygon]
    normal = np.cross(xyz, np.roll(xyz, -1, axis=0)).sum(axis=0)
    xy = np.delete(xyz, np.argmax(np.abs(normal)), axis=1)
    signed = lambda a, b: a[0] * b[1] - a[1] * b[0]
    sign = np.sign(sum(signed(a, b) for a, b in zip(xy, np.roll(xy, -1, axis=0))))
    remaining = list(range(len(polygon)))
    result = []
    while len(remaining) > 3:
        for i, b in enumerate(remaining):
            a, c = remaining[i - 1], remaining[(i + 1) % len(remaining)]
            if sign * signed(xy[b] - xy[a], xy[c] - xy[b]) <= 0:
                continue
            if any(
                all(sign * signed(xy[v] - xy[u], xy[p] - xy[u]) >= 0 for u, v in ((a, b), (b, c), (c, a)))
                for p in remaining
                if p not in (a, b, c)
            ):
                continue
            result.append([polygon[j] for j in (a, b, c)])
            remaining.pop(i)
            break
        else:
            raise ValueError("WRL 多边形自交、重复或退化，无法三角化。")
    return result + [[polygon[j] for j in remaining]]


def read_meshes(path, *, cgr=False):
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in FORMATS - {".cgr"}:
        raise ValueError(f"不支持的输入扩展名 {ext or '（无）'}。")
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(CGR_HINT if cgr else f"文件不存在或为空：{path}")
    if ext == ".wrl":
        content = path.read_text(encoding="utf-8-sig", errors="replace")
        if not content.lstrip().startswith("#VRML V2.0"):
            raise ValueError(CGR_HINT if cgr else "要求 VRML97（#VRML V2.0）。")
        # CATIA geometry is typically wrapped in a 0.001 Transform.
        result = [
            item
            for scene in VRML(content).scenes()
            for item in walk_vrml(scene, np.eye(4), catia_scaling=True)
        ]
    else:
        try:
            scene = trimesh.load_scene(path, process=False)
            result = [
                (str(node), scene.geometry[key].copy().apply_transform(matrix))
                for node in scene.graph.nodes_geometry
                for matrix, key in [scene.graph[node]]
                if isinstance(scene.geometry[key], trimesh.Trimesh)
            ]
        except (ValueError, IndexError, TypeError) as error:
            raise ValueError(f"无法读取网格：{path.name}。{error}") from error
    if not result:
        raise ValueError(CGR_HINT if cgr else "文件没有可转换的网格。")
    return result


def components(n, pairs):
    edges = np.asarray(pairs, int).reshape(-1, 2)
    graph = csr_matrix((np.ones(len(edges)), edges.T), shape=(n, n))
    count, labels = connected_components(graph, directed=False)
    return np.split(np.argsort(labels, kind="stable"), np.cumsum(np.bincount(labels))[:-1])


def clean_mesh(mesh, tolerance=1e-5, repair=True):
    points = np.asarray(mesh.vertices)
    if not len(points) or not np.isfinite(points).all() or not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("网格为空、坐标无效或顶点容差无效。")
    unique, inv, weights = np.unique(points, axis=0, return_inverse=True, return_counts=True)
    pairs = cKDTree(unique).query_pairs(tolerance, output_type="ndarray")
    labels = np.arange(len(unique))
    for group in components(len(unique), pairs) if len(pairs) else ():
        if len(group) > 1:
            labels[group] = group[0]
            unique[group[0]] = np.average(unique[group], axis=0, weights=weights[group])
    result = trimesh.Trimesh(unique, labels[inv.ravel()[mesh.faces]], process=False)
    keep = result.nondegenerate_faces(height=tolerance) & result.unique_faces()
    if not repair and not keep.all():
        raise ValueError("发现重复或退化面片，已禁用轻量修复。")
    result.update_faces(keep)
    result.remove_unreferenced_vertices()
    if not len(result.faces):
        raise ValueError("清洗后没有有效三角面，输入网格为空或完全退化。")
    if repair:
        # Only remove isolated specks or a tiny, coplanar overlapping flap.
        # A genuine three-way junction must survive this filter and fail closed.
        counts = np.bincount(result.edges_unique_inverse)
        degree = counts[result.edges_unique_inverse].reshape(-1, 3)
        area = result.area_faces
        discard = (degree == 1).all(1) & (area < min(tolerance**2 * 100, area.sum() * 1e-8))
        for i in np.flatnonzero(((degree == 3).sum(1) == 1) & ((degree == 1).sum(1) == 2)):
            eid = result.edges_unique_inverse.reshape(-1, 3)[i, degree[i] == 3][0]
            for j in np.flatnonzero(result.edges_unique_inverse == eid) // 3:
                if i == j or area[i] >= 0.01 * area[j]:
                    continue
                tri = result.triangles[j]
                other = result.triangles[i]
                if np.max(abs((other - tri[0]) @ result.face_normals[j])) > tolerance:
                    continue
                bary = trimesh.triangles.points_to_barycentric(np.repeat(tri[None], 3, 0), other)
                if bary.min() >= -1e-7:
                    discard[i] = True
                    break
        if discard.any():
            result.update_faces(~discard)
            result.remove_unreferenced_vertices()
    counts = np.bincount(result.edges_unique_inverse)
    if np.any(counts > 2):
        raise ValueError(f"网格有 {np.sum(counts > 2)} 条非流形边，无法安全清理，请先修复。")
    orient_mesh(result)
    result.metadata["RepairedDefects"] = len(mesh.faces) - len(result.faces)
    return result, int(np.sum(counts == 1)), 0


@dataclass
class Cylinder:
    center: list
    axis: list
    radius: float
    height: float
    arc_deg: float

    @property
    def diameter(self):
        return 2 * self.radius


@dataclass
class Cone:
    center: list
    axis: list
    half_angle_deg: float
    height: float
    radius: float


@dataclass
class Torus:
    center: list
    axis: list
    major: float
    minor: float


@dataclass
class Sphere:
    center: list
    radius: float


def noise_band(mesh, safety):
    scale = max(float(np.linalg.norm(mesh.extents)), 1.0e-3)
    ulp = np.spacing(np.float32(np.abs(mesh.vertices).max()))
    return min(0.02 * safety, max(1.0e-7, 8 * float(ulp), scale * 1.0e-6))


def planar_regions(mesh, min_faces=1, safety=0.20):
    """Area-first flood fill. Limit drift relative to the evolving plane."""
    tol = noise_band(mesh, safety)
    n, tri, area = map(np.asarray, (mesh.face_normals, mesh.triangles, mesh.area_faces))
    length = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2).max(1)
    altitude = 2 * area / np.maximum(length, 1.0e-12)
    angles = np.clip(2 * tol / np.maximum(altitude, tol), 3.0e-5, min(0.012, safety * 0.1))
    limits = np.cos(angles)
    graph = [[] for _ in area]
    adj, bend = mesh.face_adjacency, mesh.face_adjacency_angles
    for (a, b), delta, convex in zip(adj, bend, mesh.face_adjacency_convex):
        if delta <= angles[a] + angles[b]:
            sign = (1 if convex else -1) if delta > max(2.0e-5, tol / max(length[a], length[b])) else 0
            graph[a].append((b, sign))
            graph[b].append((a, sign))
    order = np.argsort(-area, kind="stable")
    used = np.zeros(len(n), bool)
    planes, remainder = [], set()
    for seed in order:
        if used[seed]:
            continue
        used[seed] = True
        origin = tri[seed, 0]
        normal = n[seed]
        total = normal * area[seed]
        queue = [(seed, 0)]
        for i, turn in queue:
            for j, step in graph[i]:
                if used[j] or n[j] @ normal < limits[j]:
                    continue
                if step and step == turn and np.linalg.norm(n[j] - n[seed]) > max(4.0e-5, tol / length[j]):
                    continue
                if abs((tri[j] - origin) @ normal).max() > tol:
                    continue
                used[j] = True
                queue.append((j, step or turn))
                total += area[j] * n[j]
                normal = total / np.linalg.norm(total)
        ids = np.array([i for i, _ in queue])
        while len(ids) > 1:
            xyz = mesh.vertices[np.unique(mesh.faces[ids])]
            origin = np.mean(xyz, axis=0)
            normal = np.linalg.svd(xyz - origin, full_matrices=False)[2][-1]
            if normal @ n[seed] < 0:
                normal = -normal
            bad = abs((tri[ids] - origin) @ normal).max(1) > tol
            if not bad.any():
                break
            for j in ids[bad]:
                if min_faces <= 1:
                    planes.append((np.array([j]), tri[j, 0], n[j]))
                else:
                    remainder.add(j)
            ids = ids[~bad]
        if len(ids) == 1:
            origin, normal = tri[ids[0], 0], n[ids[0]]
        if len(ids) >= min_faces:
            planes.append((ids, origin, normal))
        else:
            remainder.update(ids)
    return planes, remainder


def circle_fit(xy):
    origin = xy.mean(0)
    q = xy - origin
    pars = np.linalg.lstsq(np.c_[2 * q, np.ones(len(q))], (q * q).sum(1), rcond=None)[0]
    center = origin + pars[:2]
    radii = np.linalg.norm(xy - center, axis=1)
    return center, radii.mean(), np.ptp(radii)


def groups_on(mesh, mask, limit=np.pi):
    """Connected components restricted to the active triangles."""
    pairs = mesh.face_adjacency
    pairs = pairs[mask[pairs].all(1) & (mesh.face_adjacency_angles < limit)]
    index = np.flatnonzero(mask)
    inv = np.empty(len(mask), int)
    inv[index] = np.arange(len(index))
    if len(index):
        for group in components(len(index), inv[pairs]):
            yield index[group]


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1.0e-14)


def sphere_fit(mesh, ids, band):
    xyz = mesh.vertices[np.unique(mesh.faces[ids])]
    m = xyz.mean(0)
    q = xyz - m
    a = np.c_[2 * q, np.ones(len(q))]
    if len(xyz) < 7 or np.linalg.matrix_rank(a) < 4:
        return
    center = m + np.linalg.lstsq(a, (q * q).sum(1), rcond=None)[0][:3]
    r = np.linalg.norm(xyz - center, axis=1)
    if np.ptp(r) > band * 5 or r.mean() > np.linalg.norm(mesh.extents):
        return
    p = least_squares(
        lambda x: np.linalg.norm(xyz - x[:3], axis=1) - x[3],
        [*center, r.mean()],
        loss="soft_l1",
        f_scale=band,
    ).x
    dot = (unit(mesh.triangles_center[ids] - p[:3]) * mesh.face_normals[ids]).sum(1)
    if (
        abs(np.linalg.norm(xyz - p[:3], axis=1) - p[3]).max() < band
        and abs(dot.mean()) > 0.98
        and abs(dot).min() > 0.92
    ):
        return Sphere(p[:3].tolist(), float(p[3]))


def torus_fit(mesh, ids, origin, axis, band):
    xyz = np.asarray(mesh.vertices[np.unique(mesh.faces[ids])])
    c, normals = mesh.triangles_center[ids], mesh.face_normals[ids]

    def profile(points, center, direction):
        d = points - center
        h = d @ direction
        return np.c_[np.linalg.norm(d - h[:, None] * direction, axis=1), h]

    q = profile(xyz, origin, axis)
    pos, minor, spread = circle_fit(q)
    if spread > max(8 * band, 0.15 * minor) or minor <= band or pos[0] <= minor:
        return
    if np.linalg.svd(q - q.mean(0), compute_uv=False)[-1] < band * 10:
        return
    basis = frame(axis)[:2]

    def unpack(p):
        return p[:3], unit(axis + p[3:5] @ basis), p[5], p[6]

    def error(p, check=False):
        m, a, R, r = unpack(p)
        profile_pts = profile(xyz, m, a)
        delta = np.linalg.norm(profile_pts - [R, 0], axis=1) - r
        radial = unit((c - m) - ((c - m) @ a)[:, None] * a)
        n = unit(c - m - R * radial)
        dots = (n * normals).sum(1)
        if check:
            return delta, dots
        return np.r_[delta, band * np.cross(n, normals).ravel()]

    p = least_squares(
        error, [*(origin + pos[1] * axis), 0.0, 0.0, pos[0], minor], f_scale=band, loss="soft_l1", max_nfev=30
    ).x
    m, a, R, r = unpack(p)
    distance, dots = error(p, True)
    if 0 < r < R and abs(distance).max() < band and abs(dots.mean()) > 0.95 and abs(dots).min() > 0.86:
        return Torus(m.tolist(), a.tolist(), float(R), float(r))


def ring_tori(mesh, band):
    """Find circular sections of revolved rounds, independent of tessellation pitch."""
    edges = np.asarray(mesh.edges_unique)
    v = np.asarray(mesh.vertices)
    vectors = v[edges[:, 1]] - v[edges[:, 0]]
    dirs = unit(vectors)
    dirs *= np.where(dirs[np.arange(len(dirs)), abs(dirs).argmax(1)] < 0, -1, 1)[:, None]
    buckets, counts = np.unique(np.round(dirs, 4), axis=0, return_counts=True)
    axes = list(np.linalg.svd(v - v.mean(0), full_matrices=False)[2])
    axes.extend(unit(buckets[i]) for i in counts.argsort()[::-1][:8] if counts[i] >= 12)
    used = np.zeros(len(mesh.faces), bool)
    tried = []
    for axis in axes:
        if any(abs(a @ axis) > 1 - 1.0e-10 for a in tried):
            continue
        tried.append(axis)
        horizontal = edges[abs(vectors @ axis) < band]
        if len(horizontal) < 24:
            continue
        # Closed degree-two cycles exclude planar triangulations and radial spokes.
        degree = np.bincount(horizontal.ravel(), minlength=len(v))
        horizontal = horizontal[(degree[horizontal] == 2).all(1)]
        if len(horizontal) < 24:
            continue
        basis = frame(axis)[:2]
        circles = []
        for loop in components(len(v), horizontal):
            if len(loop) < 10:
                continue
            pts = v[loop]
            xy = pts @ basis.T
            center, r, spread = circle_fit(xy)
            if spread < band and np.ptp(pts @ axis) < band:
                circles.append((center, r, np.mean(pts @ axis), loop))
        if len(circles) < 3:
            continue
        # Connect successive rings through actual mesh edges, never by radius order.
        labels = np.full(len(v), -1)
        for i, (_, _, _, loop) in enumerate(circles):
            labels[loop] = i
        bands = {}
        for j, row in enumerate(labels[mesh.faces]):
            if row.min() < 0 or used[j]:
                continue
            a, b = row.min(), row.max()
            if a != b and np.linalg.norm(circles[a][0] - circles[b][0]) < band and len(set(row)) == 2:
                bands.setdefault((a, b), []).append(j)
        links = {i: set() for i in range(len(circles))}
        for a, b in bands:
            links[a].add(b)
            links[b].add(a)
        rz = np.array([x[1:3] for x in circles])
        candidates = {}
        for b, adj in links.items():
            if len(adj) != 2:
                continue
            a, c = sorted(adj)
            center, r, spread = circle_fit(rz[[a, b, c]])
            if spread > band or not band < r < center[0]:
                continue
            selected = set([a, b, c])
            queue = list(selected)
            for i in queue:
                for j in links[i] - selected:
                    if abs(np.linalg.norm(rz[j] - center) - r) < band:
                        selected.add(j)
                        queue.append(j)
            if len(selected) >= 4:
                candidates[tuple(sorted(selected))] = circles[b][0] @ basis
        for chain, origin in sorted(candidates.items(), key=lambda x: -len(x[0])):
            ids = np.array([j for (a, b), rows in bands.items() if a in chain and b in chain for j in rows])
            if len(ids) < 12 or used[ids].any():
                continue
            feature = torus_fit(mesh, ids, origin, axis, band)
            if feature:
                # Grow across interrupted sampling rings using original XYZ.
                d = v - feature.center
                h = d @ feature.axis
                radial = np.linalg.norm(d - h[:, None] * feature.axis, axis=1)
                delta = abs(np.hypot(radial - feature.major, h) - feature.minor)
                active = (delta[mesh.faces].max(1) < band) & ~used
                for patch in groups_on(mesh, active, 0.85):
                    if not np.intersect1d(patch, ids).size:
                        continue
                    refined = torus_fit(mesh, patch, origin, axis, band)
                    if refined:
                        used[patch] = True
                        yield patch, refined


def frame(axis):
    x = np.cross(axis, np.eye(3)[np.argmin(abs(axis))])
    x /= np.linalg.norm(x)
    return np.array([x, np.cross(axis, x), axis])


def primitive(mesh, ids, partial=False):
    normals = mesh.face_normals[ids]
    _, singular, axes = np.linalg.svd(normals - normals.mean(0), full_matrices=False)
    if len(singular) < 3 or singular[1] < 0.001 or singular[2] > 0.08 * singular[1]:
        return None
    axis = axes[2]
    axis *= np.sign(axis[np.argmax(abs(axis))])
    xyz = mesh.vertices[np.unique(mesh.faces[ids])]
    origin = xyz.mean(0)
    local = (xyz - origin) @ frame(axis).T
    xy, z = local[:, :2], local[:, 2]
    height = np.ptp(z)
    if height < 1e-5:
        return None
    # On a cone all normals have the same nonzero axial component.
    sine = abs(np.mean(normals @ axis))
    slope = np.tan(np.arcsin(min(1.0, sine))) if sine > 0.025 else 0.0
    matrix = np.column_stack([2 * xy, np.ones(len(z))])
    if slope:
        matrix = np.column_stack([matrix, z, z * z])
    sol = np.linalg.lstsq(matrix, (xy * xy).sum(1), rcond=None)[0]
    radius = np.linalg.norm(xy - sol[:2], axis=1)
    initial = [*sol[:2], radius.mean()]
    if slope:
        initial.append(np.polyfit(z, radius, 1)[0])

    def residual(p):
        return np.linalg.norm(xy - p[:2], axis=1) - p[2] - (p[3] * z if slope else 0.0)

    fit = least_squares(residual, initial, max_nfev=40).x
    band = max(0.0002, 3 * noise_band(mesh, 0.2))
    if slope and len(xyz) >= 8 and band < np.max(abs(residual(fit))) < 0.3:
        # Facet normals on a cone depend on angular sampling. Refine the
        # direction as well as the radii using the unprojected vertices.
        initial_axis = axis.copy()
        basis = frame(initial_axis)[:2]

        def project(q):
            n = unit(initial_axis + q[4:] @ basis)
            local = (xyz - origin) @ frame(n).T
            return n, local[:, :2], local[:, 2]

        def joint(q):
            n = unit(initial_axis + q[4:] @ basis)
            center = q[:2] @ basis
            offset = xyz - origin - center
            h = offset @ n
            return np.linalg.norm(offset - h[:, None] * n, axis=1) - q[2] - q[3] * h

        q = least_squares(joint, [*fit, 0.0, 0.0], max_nfev=50).x
        if np.max(abs(joint(q))) < band:
            axis, xy, z = project(q)
            base = q[:2] @ basis
            fit = np.r_[base @ frame(axis)[:2].T, q[2] - q[3] * (base @ axis), q[3]]
            height = np.ptp(z)
    if np.max(abs(residual(fit))) > band or fit[2] <= 0:
        return None
    base = origin + fit[:2] @ frame(axis)[:2]
    rel = mesh.triangles_center[ids] - base
    radial = rel - (rel @ axis)[:, None] * axis
    radial /= np.maximum(np.linalg.norm(radial, axis=1)[:, None], 1e-12)
    tangent = fit[3] if slope else 0.0
    expected = (radial - tangent * axis) / np.hypot(1.0, tangent)
    if np.min(abs(np.einsum("ij,ij->i", expected, normals))) < np.cos(np.deg2rad(6)):
        return None
    angles = np.sort(np.arctan2(*(xy - fit[:2]).T))
    gaps = np.diff(np.r_[angles, angles[0] + 2 * np.pi])
    span = 360 - np.rad2deg(gaps.max())
    if (
        not np.isfinite(span)
        or span < (3 if partial else 14.999)
        or fit[2] > 6 * np.linalg.norm(mesh.extents)
    ):
        return None
    if span > 300 and gaps.max() <= 1.8 * np.median(gaps[gaps > 1e-5]):
        span = 360.0
    if tangent < 0:
        axis, z, tangent = -axis, -z, -tangent
    center = (base + axis * z.min()).tolist()
    if slope:
        angle = np.rad2deg(np.arctan(tangent))
        small_radius = fit[2] + tangent * z.min()
        if not 1.49999 <= angle <= 80.00001 or small_radius < -1e-6:
            return None
        return Cone(center, axis.tolist(), float(angle), float(height), max(0.0, float(small_radius)))
    return Cylinder(center, axis.tolist(), float(fit[2]), float(height), float(span))


def peel_primitives(mesh, planes, safety=0.20):
    band = noise_band(mesh, safety)
    rings = list(ring_tori(mesh, band))
    reserved = np.zeros(len(mesh.faces), bool)
    for ids, _ in rings:
        reserved[ids] = True
    planes = [(p[~reserved[p]], c, n) for p, c, n in planes if not reserved[p].all()]
    # Collapse generator strips to nodes and traverse shallow dihedrals.
    owner = np.full(len(mesh.faces), -1, int)
    for i, (ids, _, _) in enumerate(planes):
        owner[ids] = i
    graph = [dict() for _ in planes]
    for (a, b), angle in zip(owner[mesh.face_adjacency], mesh.face_adjacency_angles):
        if (
            min(a, b) >= 0
            and a != b
            and 0.00005 < angle < 0.54
            and min(len(planes[a][0]), len(planes[b][0])) >= 2
        ):
            graph[a][b] = graph[b][a] = angle

    def connected(nodes):
        remaining = set(nodes)
        while remaining:
            queue = [remaining.pop()]
            for i in queue:
                for j in graph[i]:
                    if j in remaining:
                        remaining.remove(j)
                        queue.append(j)
            yield queue

    def ids_of(nodes):
        return np.concatenate([planes[i][0] for i in nodes]).astype(int)

    fitted, used = rings, set()
    rng = np.random.default_rng(89)
    groups = list(connected(i for i, links in enumerate(graph) if links))
    while groups:
        group = groups.pop()
        if len(group) < 4:
            continue
        ids = ids_of(group)
        fit = primitive(mesh, ids)
        chosen = group
        if fit is None:
            # RANSAC on local normal/curvature neighborhoods. Keep only
            # connected inliers and refit on all their original vertices.
            best = 0
            tri = mesh.triangles[ids]
            members = set(group)
            for seed in rng.choice(group, min(len(group), 64), replace=False):
                sample = [seed]
                for i in sample:
                    for j, angle in graph[i].items():
                        if j in sample or j in used or j not in members:
                            continue
                        # Consistent generators, independent of the angular pitch.
                        generator = unit(np.cross(planes[i][2], planes[j][2]))
                        if len(sample) == 1:
                            reference = generator
                        elif abs(generator @ reference) < 0.8:
                            continue
                        sample.append(j)
                        if len(sample) >= 7:
                            break
                    if len(sample) >= 7:
                        break
                if len(sample) < 4:
                    continue
                trial = primitive(mesh, ids_of(sample), True)
                if trial is None:
                    continue
                axis = np.array(trial.axis)
                d = tri - trial.center
                z = d @ axis
                k = np.tan(np.deg2rad(trial.half_angle_deg)) if isinstance(trial, Cone) else 0.0
                err = abs(np.linalg.norm(d - z[..., None] * axis, axis=2) - trial.radius - k * z)
                # Estimate the inlier band from this seed rather than letting
                # the full engineering tolerance absorb a tangent neighbor.
                sample_error = err[np.isin(owner[ids], sample)].max()
                band = min(0.05, max(1.0e-4, 5 * sample_error))
                allowed = set(group) - set(owner[ids[err.max(1) > band]])
                for cluster in connected(allowed):
                    if len(cluster) < 4 or len(cluster) <= best:
                        continue
                    refined = primitive(mesh, ids_of(cluster))
                    if refined is not None:
                        chosen, fit, best = cluster, refined, len(cluster)
                if best == len(group):
                    break
        if fit is not None:
            used.update(chosen)
            fitted.append((ids_of(chosen), fit))
            groups.extend(connected(set(group) - set(chosen)))
    return [plane for i, plane in enumerate(planes) if i not in used], fitted


def orient_mesh(mesh):
    """Propagate winding on two-manifold edges without optional graph packages."""
    faces = mesh.faces.copy()
    edges = np.asarray(mesh.edges)
    inv = mesh.edges_unique_inverse
    pairs = np.argsort(inv)
    interior = np.flatnonzero(np.bincount(inv) == 2)
    offsets = np.cumsum(np.bincount(inv))[interior] - 2
    graph = [[] for _ in faces]
    for a, b in zip(pairs[offsets], pairs[offsets + 1]):
        same = edges[a, 0] == edges[b, 0]
        graph[a // 3].append((b // 3, same))
        graph[b // 3].append((a // 3, same))
    signs = np.zeros(len(faces), dtype=np.int8)
    for start in range(len(faces)):
        if signs[start]:
            continue
        signs[start] = 1
        queue = [start]
        for i in queue:
            for j, same in graph[i]:
                sign = -signs[i] if same else signs[i]
                if not signs[j]:
                    signs[j] = sign
                    queue.append(j)
                elif signs[j] != sign:
                    raise ValueError("网格不可定向，请检查相交或扭转的面片。")
        if all(len(graph[i]) == 3 for i in queue):
            a, b, c = mesh.triangles[queue].transpose(1, 0, 2)
            if np.einsum("ij,ij,i", a, np.cross(b, c), signs[queue]) < 0:
                signs[queue] *= -1
    faces[signs < 0] = faces[signs < 0, ::-1]
    mesh.faces = faces


def boundary_loops(faces):
    directed = {}
    for face in faces:
        for a, b in zip(face, np.roll(face, -1)):
            if (b, a) in directed:
                del directed[b, a]
            else:
                directed[a, b] = True
    successor = {a: b for a, b in directed}
    if len(successor) != len(directed):
        raise ValueError("边界包含分叉。")
    loops = []
    while successor:
        start = next(iter(successor))
        ring = [start]
        current = successor.pop(start)
        while current != start:
            ring.append(current)
            if current not in successor:
                raise ValueError("边界环未闭合。")
            current = successor.pop(current)
        loops.append(np.asarray(ring))
    return loops


def polygon_wire(vertices):
    builder = BRepBuilderAPI_MakePolygon()
    for vertex in vertices:
        builder.Add(gp_Pnt(*vertex))
    builder.Close()
    return builder.Wire()


def signed_area(uv):
    return 0.5 * np.sum(uv[:, 0] * np.roll(uv[:, 1], -1) - uv[:, 1] * np.roll(uv[:, 0], -1))


def corners(points, angle=30):
    directions = np.roll(points, -1, axis=0) - points
    directions /= np.maximum(np.linalg.norm(directions, axis=1)[:, None], 1e-14)
    return np.flatnonzero((directions * np.roll(directions, 1, axis=0)).sum(1) < np.cos(np.deg2rad(angle)))


def pcurve_wire(surface, uv, periodic=False):
    wire = BRepBuilderAPI_MakeWire()
    cuts = corners(uv)
    if periodic:
        # A slanted profile can be nearly tangent to the seam in UV.
        # Keep each meridian a separate straight edge in both directions.
        on_seam = np.isclose(uv[:, 0], 0.0, atol=1e-9) | np.isclose(uv[:, 0], 2 * np.pi, atol=1e-9, rtol=0)
        cuts = np.unique(np.r_[cuts, np.flatnonzero(on_seam)])
    if len(cuts) < 2:
        cuts = np.unique(np.r_[cuts, 0, len(uv) // 2])
    for start, end in zip(cuts, np.r_[cuts[1:], cuts[0] + len(uv)]):
        pts = uv[np.arange(start, end + 1) % len(uv)]
        a, b = pts[0], pts[-1]
        chord = b - a
        flat = np.max(abs((pts - a) @ np.array([-chord[1], chord[0]]))) < 1e-6 * np.linalg.norm(chord)
        if len(pts) >= 4 and not flat:
            args = TColgp_Array1OfPnt2d(1, len(pts))
            for i, point in enumerate(pts, 1):
                args.SetValue(i, gp_Pnt2d(*point))
            spline = Geom2dAPI_PointsToBSpline(args, 3, 8, GeomAbs_C2, 1e-6).Curve()
            wire.Add(BRepBuilderAPI_MakeEdge(spline, surface).Edge())
        else:
            line = [a, b] if flat else pts
            for p, q in zip(line, line[1:]):
                curve = GCE2d_MakeSegment(gp_Pnt2d(*p), gp_Pnt2d(*q)).Value()
                wire.Add(BRepBuilderAPI_MakeEdge(curve, surface).Edge())
    if not wire.IsDone():
        raise ValueError("参数曲线无法连接成环。")
    return wire.Wire()


def trimmed(surface, rings, periodic=False):
    if not rings:
        raise ValueError("曲面没有可裁剪的边界。")
    rings.sort(key=lambda uv: -abs(signed_area(uv)))
    for i, uv in enumerate(rings):
        if (signed_area(uv) > 0) != (i == 0):
            uv = uv[::-1]
        wire = pcurve_wire(surface, uv, periodic and i == 0)
        if not i:
            builder = BRepBuilderAPI_MakeFace(surface, wire, True)
        else:
            builder.Add(wire)
    face = builder.Face()
    if not BRepLib.BuildCurves3d_s(face):
        raise ValueError("无法从参数域构建三维裁剪边。")
    return face


def angular_bounds(angles):
    values = np.sort(np.mod(angles, 2 * np.pi))
    gaps = np.diff(np.r_[values, values[0] + 2 * np.pi])
    index = gaps.argmax()
    start = values[(index + 1) % len(values)]
    return start, start + 2 * np.pi - gaps[index]


def round_face(mesh, ids, feature, rings, safety):
    xyz = mesh.vertices[np.unique(mesh.faces[ids])] - feature.center
    if isinstance(feature, Sphere):
        # Put the patch centroid on the equator. Select the pole with
        # maximum clearance from both the trim and the enclosed vertices.
        front = unit(xyz.mean(0))
        normals = unit(xyz)
        angles = np.linspace(0, np.pi, 48, endpoint=False)
        axes = np.c_[np.cos(angles), np.sin(angles)] @ frame(front)[:2]
        pole = axes[np.argmin(np.max(abs(normals @ axes.T), axis=0))]
        pos = gp_Ax3(gp_Pnt(*feature.center), gp_Dir(*pole), gp_Dir(*-front))
        surface = Geom_SphericalSurface(gp_Sphere(pos, feature.radius))
        return on_surface(surface, rings, safety)
    axis = np.array(feature.axis)
    basis = frame(axis)
    pos = gp_Ax3(gp_Pnt(*feature.center), gp_Dir(*axis), gp_Dir(*basis[0]))
    surface = Geom_ToroidalSurface(gp_Torus(pos, feature.major, feature.minor))
    x, y, z = (xyz @ basis.T).T
    u, v = np.arctan2(y, x), np.arctan2(z, np.hypot(x, y) - feature.major)
    if not rings:
        return BRepBuilderAPI_MakeFace(surface, 1.0e-7).Face()
    if len(rings) == 2:
        profiles = []
        for loop in boundary_loops(mesh.faces[ids]):
            a, b, h = ((mesh.vertices[loop] - feature.center) @ basis.T).T
            angles = np.arctan2(h, np.hypot(a, b) - feature.major)
            profiles.append(np.unwrap(angles))
        if max(np.ptp(p) for p in profiles) < 1.0e-4:
            lo, hi = angular_bounds(v)
            return BRepBuilderAPI_MakeFace(surface, 0.0, 2 * np.pi, lo, hi, 1.0e-7).Face()
    # Place seams in the largest unused angular intervals of partial tori.
    u0, u1 = angular_bounds(u)
    v0, v1 = angular_bounds(v)
    uv = []
    for loop in boundary_loops(mesh.faces[ids]):
        a, b, h = ((mesh.vertices[loop] - feature.center) @ basis.T).T
        U, V = np.unwrap(np.arctan2(b, a)), np.unwrap(np.arctan2(h, np.hypot(a, b) - feature.major))
        for values, mid in ((U, (u0 + u1) / 2), (V, (v0 + v1) / 2)):
            values += (2 * np.pi) * round((mid - values.mean()) / (2 * np.pi))
        uv.append(np.c_[U, V])
    return trimmed(surface, uv)


def chain_edge(points, tol):
    if len(points) > 2:
        d = unit(points[-1] - points[0])
        if np.linalg.norm(np.cross(points - points[0], d), axis=1).max() > tol:
            mid = points.mean(0)
            uvw = (points - mid) @ np.linalg.svd(points - mid, full_matrices=False)[2].T
            if abs(uvw[:, 2]).max() < tol and circle_fit(uvw[:, :2])[2] < tol:
                arc = GC_MakeArcOfCircle(*(gp_Pnt(*p) for p in points[[0, len(points) // 2, -1]])).Value()
                return BRepBuilderAPI_MakeEdge(arc).Edge()
            arr = TColgp_Array1OfPnt(1, len(points))
            for i, p in enumerate(points, 1):
                arr.SetValue(i, gp_Pnt(*p))
            curve = GeomAPI_PointsToBSpline(arr, 3, 8, GeomAbs_C2, min(tol, 0.00001)).Curve()
            return BRepBuilderAPI_MakeEdge(curve).Edge()
    return BRepBuilderAPI_MakeEdge(gp_Pnt(*points[0]), gp_Pnt(*points[-1])).Edge()


class SharedEdges:
    """One canonical 3-D curve per chain, reversed for the adjacent region."""

    def __init__(self, mesh, regions, safety):
        self.mesh = mesh
        self.tol = noise_band(mesh, safety)
        self.cache = {}
        self.owner = {}
        for index, (ids, _) in enumerate(regions):
            for tri in mesh.faces[ids]:
                for a, b in zip(tri, (tri[1], tri[2], tri[0])):
                    self.owner[a, b] = index

    def wires(self, ids, faceted):
        wires = []
        for ring in boundary_loops(self.mesh.faces[ids]):
            n = len(ring)
            tags = [self.owner.get((b, a), -1) for a, b in zip(ring, np.roll(ring, -1))]
            cuts = set(corners(self.mesh.vertices[ring], 38).tolist())
            cuts.update(i for i in range(n) if tags[i] != tags[i - 1] or tags[i] in faceted)
            if len(cuts) < 2:
                # Stable seam and antipode in both orientations.
                k = int(ring.argmin())
                cuts.update(
                    [
                        k,
                        int(
                            np.linalg.norm(
                                self.mesh.vertices[ring] - self.mesh.vertices[ring[k]], axis=1
                            ).argmax()
                        ),
                    ]
                )
            cuts = sorted(cuts)
            wire = BRepBuilderAPI_MakeWire()
            for i, j in zip(cuts, cuts[1:] + [cuts[0] + n]):
                chain = tuple(ring[np.arange(i, j + 1) % n])
                key = min(chain, chain[::-1])
                if key not in self.cache:
                    self.cache[key] = chain_edge(self.mesh.vertices[list(key)], self.tol)
                edge = self.cache[key]
                wire.Add(edge if key == chain else TopoDS.Edge_s(edge.Reversed()))
            if not wire.IsDone():
                raise ValueError("共享边界不闭合")
            wires.append(wire.Wire())
        return wires


def on_surface(surface, wires, safety):
    from OCP.ShapeFix import ShapeFix_Edge, ShapeFix_Face

    fixer = ShapeFix_Edge()
    for wire in wires:
        for edge in subshapes(wire, TopAbs_EDGE):
            fixer.FixAddPCurve(
                TopoDS.Edge_s(edge), surface, TopLoc_Location(), False, min(1.0e-5, safety * 0.01)
            )
    b = BRepBuilderAPI_MakeFace(surface, wires[0], True)
    for wire in wires[1:]:
        b.Add(wire)
    face = b.Face()
    fix = ShapeFix_Face(face)
    fix.SetMaxTolerance(safety * 0.2)
    fix.Perform()
    face = fix.Face()
    BRepLib.BuildCurves3d_s(face)
    return face


def curved_face(mesh, ids, feature):

    axis = np.array(feature.axis)
    axes = frame(axis)
    pos = gp_Ax3(gp_Pnt(*feature.center), gp_Dir(*axis), gp_Dir(*axes[0]))
    cone = isinstance(feature, Cone)
    alpha = np.deg2rad(feature.half_angle_deg) if cone else 0.0
    if cone:
        surf = Geom_ConicalSurface(gp_Cone(pos, alpha, feature.radius))
    else:
        surf = Geom_CylindricalSurface(gp_Cylinder(pos, feature.radius))
    uv, wrap = [], []
    for ring in boundary_loops(mesh.faces[ids]):
        x, y, z = ((mesh.vertices[ring] - feature.center) @ axes.T).T
        angles = np.unwrap(np.arctan2(np.r_[y, y[0]], np.r_[x, x[0]]))
        points = np.column_stack((angles[:-1], z / np.cos(alpha)))
        if abs(angles[-1] - angles[0]) > np.pi:
            # Place the seam at u=0 on both closed profiles. For oblique
            # cuts interpolate the common meridian in periodic coordinates.
            u = np.mod(points[:, 0], 2 * np.pi)
            u[np.isclose(u, 2 * np.pi, atol=1e-8, rtol=0)] = 0
            order = np.argsort(u)
            u, v = u[order], points[order, 1]
            from scipy.interpolate import CubicSpline

            curve = CubicSpline(np.r_[u, u[0] + 2 * np.pi], np.r_[v, v[0]], bc_type="periodic")
            seam = curve(0.0)
            use = u > 1e-8
            wrap.append(np.vstack(([0.0, seam], np.column_stack((u[use], v[use])), [2 * np.pi, seam])))
        else:
            uv.append(points)
    if wrap:
        if len(wrap) != 2:
            raise ValueError("周期面的上下边界不完整。")
        wrap.sort(key=lambda p: p[:, 1].mean())
        if not cone and not uv and all(np.ptp(p[:, 1]) < 1e-5 for p in wrap):
            return BRepBuilderAPI_MakeFace(
                gp_Cylinder(pos, feature.radius), 0.0, 2 * np.pi, 0.0, feature.height
            ).Face()
        uv.insert(0, np.vstack([wrap[0], wrap[1][::-1]]))
    for hole in uv[1:]:
        hole[:, 0] += 2 * np.pi * round((uv[0][:, 0].mean() - hole[:, 0].mean()) / (2 * np.pi))
    return trimmed(surf, uv, bool(wrap))


def subshapes(shape, kind):
    iterator = TopExp_Explorer(shape, kind)
    while iterator.More():
        yield iterator.Current()
        iterator.Next()


def sew(faces, solid, safety=0.20):
    faces = list(faces)
    for tol in sorted({min(safety * 0.25, v) for v in (1e-4, 1e-3, 1e-2, 5e-2)}):
        sewing = BRepBuilderAPI_Sewing(tol)
        for face in faces:
            sewing.Add(face)
        sewing.Perform()
        shape = sewing.SewedShape()
        if shape.IsNull() or sewing.NbMultipleEdges() or sewing.NbDeletedFaces():
            continue
        if solid:
            shells = list(subshapes(shape, TopAbs_SHELL))
            if sewing.NbFreeEdges() or len(shells) != 1:
                continue
            shell = TopoDS.Shell_s(shells[0])
            if not BRep_Tool.IsClosed_s(shell):
                continue
            shape = BRepBuilderAPI_MakeSolid(shell).Solid()
            if not BRepLib.OrientClosedSolid_s(shape):
                continue
        elif len(faces) > 1 and len(list(subshapes(shape, TopAbs_SHELL))) != 1:
            continue
        fixer = ShapeFix_Shape(shape)
        fixer.SetMaxTolerance(0.25 * safety)
        fixer.Perform()
        result = fixer.Shape()
        if BRepCheck_Analyzer(result).IsValid():
            return result
    raise ValueError(
        f"缝合至 {tol:g} mm 仍未获得有效拓扑，自由边 {sewing.NbFreeEdges()}，多重边 {sewing.NbMultipleEdges()}。"
    )


def unify(shape, linear=0.0001, angular=1.0e-5):
    builder = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    builder.SetLinearTolerance(linear)
    builder.SetAngularTolerance(angular)
    builder.SetSafeInputMode(True)
    builder.Build()
    result = builder.Shape()
    if not BRepCheck_Analyzer(result).IsValid():
        raise ValueError("同域合并未获得有效拓扑")
    return result


def volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props, 1.0e-7)
    return props.Mass()


def check_topology(shape, solid):
    if shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
        raise ValueError("拓扑检查失败")
    if solid:
        shells = list(subshapes(shape, TopAbs_SHELL))
        if (
            not shells
            or not list(subshapes(shape, TopAbs_SOLID))
            or not all(BRep_Tool.IsClosed_s(TopoDS.Shell_s(s)) for s in shells)
            or volume(shape) <= 0
        ):
            raise ValueError("未生成正体积闭合实体")


def finish(shape, mesh, solid, safety, stats):
    tol = min(0.05 * safety, max(0.001, noise_band(mesh, safety) * 8), 0.01)
    steps = stats.setdefault("postprocess", [])
    for stage in ("FixSmallFace", "UnifySameDomain"):
        try:
            original = volume(shape) if solid else 0.0
            work = BRepBuilderAPI_Copy(shape).Shape()
            if stage == "FixSmallFace":
                fix = ShapeFix_FixSmallFace()
                fix.Init(work)
                fix.SetPrecision(tol * 0.1)
                fix.SetMaxTolerance(tol)
                fix.Perform()
                result = fix.Shape()
            else:
                result = unify(work, tol, np.deg2rad(0.5))
            check_topology(result, solid)
            if solid and abs(volume(result) - original) > max(0.00001, abs(original) * 1.0e-7):
                raise ValueError("体积变化超限")
            measured = {}
            delta = deviation(result, mesh, safety, measured)
            if delta > safety:
                raise ValueError("后处理偏差超限")
            steps.append(
                dict(
                    step=stage,
                    accepted=True,
                    mm=delta,
                    volume=original,
                    reverse=measured["reverse_mm"],
                    check_s=measured["deviation_s"],
                    tolerance=tol,
                )
            )
            shape = result
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as error:
            steps.append(dict(step=stage, accepted=False, reason=str(error)))
    return shape


def divide_patch(mesh, ids):
    normal = mesh.face_normals[ids]
    avg = unit((normal * mesh.area_faces[ids, None]).sum(0))
    if (normal @ avg).min() > 0.12:
        yield ids
        return
    # Four fan sectors around the axis of least normal variation.
    axis = np.linalg.svd(normal - normal.mean(0), full_matrices=False)[2][-1]
    x, y = (normal @ frame(axis)[:2].T).T
    sector = np.floor(np.mod(np.arctan2(y, x), 2 * np.pi) * 2 / np.pi).astype(int)
    active = np.zeros(len(mesh.faces), bool)
    for i in np.unique(sector):
        active[:] = False
        active[ids[sector == i]] = True
        yield from groups_on(mesh, active)


def partition(mesh, planes, fitted, safety):
    regions = list(fitted)
    mask = np.zeros(len(mesh.faces), bool)
    band = noise_band(mesh, safety)
    for ids, c, n in planes:
        if len(ids) >= 8 or (len(ids) >= 2 and mesh.area_faces[ids].sum() >= 0.0025 * mesh.area):
            regions.append((ids, ("plane", c, n)))
        else:
            mask[ids] = True
    # Keep isolated planar facets at sharp creases. Only smooth connected
    # residual components become candidates for a curved patch.
    for ids in groups_on(mesh, mask, np.deg2rad(32)):
        if len(ids) >= 8:
            ball = sphere_fit(mesh, ids, band)
            if ball and np.ptp(mesh.face_normals[ids], axis=0).max() > 0.20:
                regions.append((ids, ball))
                continue
            round_fit = primitive(mesh, ids)
            if round_fit:
                regions.append((ids, round_fit))
                continue
            # Unstructured meshes may lack any complete parallel of latitude.
            # Try principal directions on the residual cloud as torus seeds.
            coords = mesh.vertices[np.unique(mesh.faces[ids])]
            center = coords.mean(0)
            torus = None
            for axis in np.linalg.svd(coords - center, full_matrices=False)[2]:
                torus = torus_fit(mesh, ids, center, axis, band)
                if torus:
                    break
            if torus:
                regions.append((ids, torus))
                continue
            for patch in divide_patch(mesh, ids):
                regions.append((patch, "patch" if len(patch) >= 6 else "facets"))
        else:
            for group in ids:
                regions.append((np.array([group]), "facets"))
    return regions


def reverse_distance(points, mesh):
    """Exact distance of samples to triangles. Triangle bounding balls prune candidates."""
    triangles = np.asarray(mesh.triangles)
    centers = triangles.mean(1)
    radii = np.linalg.norm(triangles - centers[:, None, :], axis=2).max(1)
    upper = cKDTree(mesh.vertices).query(points)[0]
    # Radius bins prevent one long, thin triangle from defeating pruning.
    if radii.max() > 4 * np.median(radii) and len(triangles) > 512:
        labels = np.floor(np.log2(np.maximum(radii, 1.0e-12))).astype(int)
        for label in np.unique(labels):
            ids = np.flatnonzero(labels == label)
            group = centers[ids]
            tree = cKDTree(group)
            useful = np.flatnonzero(tree.query(points)[0] <= upper + radii[ids].max() + 1.0e-8)
            if not len(useful):
                continue
            upper[useful] = triangle_minima(
                points[useful], triangles[ids], group, radii[ids], tree, upper[useful]
            )
        return float(upper.max())
    return float(triangle_minima(points, triangles, centers, radii, cKDTree(centers), upper).max())


def triangle_minima(points, triangles, centers, radii, tree, upper):
    from trimesh.triangles import closest_point

    answer = np.zeros(len(points))
    for i in range(0, len(points), 128):
        p = points[i : i + 128]
        groups = tree.query_ball_point(p, upper[i : i + len(p)] + radii.max() + 1.0e-8)
        indices = np.concatenate(groups).astype(int)
        rows = np.repeat(np.arange(len(p)), [len(v) for v in groups])
        keep = np.linalg.norm(p[rows] - centers[indices], axis=1) <= radii[indices] + upper[i + rows] + 1.0e-8
        rows, indices = rows[keep], indices[keep]
        q = p[rows]
        if not len(rows):
            answer[i : i + len(p)] = upper[i : i + len(p)]
            continue
        closest = closest_point(triangles[indices], q)
        result = upper[i : i + len(p)].copy()
        np.minimum.at(result, rows, np.linalg.norm(closest - q, axis=1))
        answer[i : i + len(p)] = result
    return answer


def free_face(mesh, ids, wires, safety, history):
    sub = mesh.submesh([ids], append=True, repair=False)
    loops = boundary_loops(sub.faces)
    possible = (["filling"] if len(wires) == 1 else ["annular"] if len(wires) == 2 else []) + [25, 43, 65]
    for attempt in possible:
        try:
            if attempt == "annular":
                face = annular_surface(sub, loops, safety)
            elif attempt == "filling":
                fill = BRepOffsetAPI_MakeFilling(3, 20, 3, False, 1.0e-6, min(0.0001, safety / 20))
                for edge in subshapes(wires[0], TopAbs_EDGE):
                    fill.Add(TopoDS.Edge_s(edge), GeomAbs_C0)
                inside = np.setdiff1d(np.arange(len(sub.vertices)), loops[0])
                pts = sub.vertices[inside]
                if len(pts):
                    nearest = np.full(len(pts), np.inf)
                    index = np.linalg.norm(pts - pts.mean(0), axis=1).argmin()
                    for _ in range(min(45, len(pts))):
                        fill.Add(gp_Pnt(*pts[index]))
                        nearest = np.minimum(nearest, np.linalg.norm(pts - pts[index], axis=1))
                        index = nearest.argmax()
                fill.Build()
                if not fill.IsDone():
                    raise ValueError("Filling 未收敛")
                face = TopoDS.Face_s(fill.Shape())
            else:
                face = spline_patch(sub, attempt, wires, safety)
            check_topology(face, False)
            data = {}
            error = deviation(face, sub, safety, data)
            backward = data["reverse_mm"]
            if error > min(0.09, safety) or backward > safety:
                raise ValueError(f"补面偏差 {error:.6g}/{backward:.6g} mm")
            history.append(dict(method=attempt, triangles=len(ids), forward=error, reverse=backward))
            return face
        except (RuntimeError, ValueError, np.linalg.LinAlgError) as exc:
            history.append(dict(method=attempt, triangles=len(ids), error=str(exc)))
    raise ValueError(history[-1]["error"])


def local_sew(mapping, solid, safety):
    # Track both original and modified edges. SectionToBoundary handles a
    # seam that OCCT split into several sections while sewing.
    owners = {}
    for face, idx in mapping:
        for e in subshapes(face, TopAbs_EDGE):
            owners.setdefault(hash(e), set()).add(idx)
    suspects = set()
    cap = min(0.05, 0.25 * safety)
    for tol in sorted(set(min(cap, x) for x in (1.0e-4, 0.001, 0.005, 0.02, 0.05))):
        tool = BRepBuilderAPI_Sewing(tol)
        for face, _ in mapping:
            tool.Add(face)
        tool.Perform()
        shape = tool.SewedShape()
        suspects = set()
        bad = [tool.MultipleEdge(i + 1) for i in range(tool.NbMultipleEdges())]
        if solid:
            bad += [tool.FreeEdge(i + 1) for i in range(tool.NbFreeEdges())]
        for e in bad:
            suspects.update(owners.get(hash(e), ()))
            if tool.IsSectionBound(e):
                suspects.update(owners.get(hash(tool.SectionToBoundary(e)), ()))
        reason = f"缝合 {tol:g} mm，自由边 {tool.NbFreeEdges()}，多重边 {tool.NbMultipleEdges()}，丢面 {tool.NbDeletedFaces()}"
        if bad or tool.NbDeletedFaces() or shape.IsNull():
            problem_edges = {hash(k) for k in bad}
            for face, idx in mapping:
                modified = tool.Modified(face) if tool.IsModified(face) else face
                if any(hash(e) in problem_edges for e in subshapes(modified, TopAbs_EDGE)):
                    suspects.add(idx)
            continue
        try:
            shells = list(subshapes(shape, TopAbs_SHELL))
            if len(mapping) > 1 and len(shells) != 1:
                raise ValueError("非单一连通壳")
            if solid:
                shell = TopoDS.Shell_s(shells[0])
                if not BRep_Tool.IsClosed_s(shell):
                    raise ValueError("壳未闭合")
                shape = BRepBuilderAPI_MakeSolid(shell).Solid()
                if not BRepLib.OrientClosedSolid_s(shape):
                    raise ValueError("闭壳定向失败")
            fix = ShapeFix_Shape(shape)
            fix.SetMaxTolerance(cap)
            fix.Perform()
            result = fix.Shape()
            check_topology(result, solid)
            return result, set(), reason
        except (ValueError, RuntimeError) as exc:
            reason += " " + str(exc)
            analyzer = BRepCheck_Analyzer(shape)
            for face, idx in mapping:
                modified = tool.Modified(face) if tool.IsModified(face) else face
                if not analyzer.IsValid(modified):
                    suspects.add(idx)
    return None, suspects, reason


def analytic(mesh, planes, fitted, solid, fallbacks, safety, stats):
    regions = partition(mesh, planes, fitted, safety)
    edges = SharedEdges(mesh, regions, safety)
    faceted = {i for i, (_, tag) in enumerate(regions) if tag == "facets"}
    history = stats.setdefault("patch_attempts", [])
    for retry in range(len(regions) + 2):
        mapping = []
        actual = []
        again = False
        for idx, (ids, tag) in enumerate(regions):
            if idx in faceted:
                mapping.extend((triangle_face(t), idx) for t in mesh.triangles[ids])
                continue
            try:
                rings = edges.wires(ids, faceted)
                if isinstance(tag, tuple):
                    _, center, normal = tag
                    if not rings:
                        raise ValueError("平面缺少外环")

                    def size(wire):
                        from OCP.BRepBndLib import BRepBndLib
                        from OCP.Bnd import Bnd_Box

                        box = Bnd_Box()
                        BRepBndLib.Add_s(wire, box)
                        return box.SquareExtent()

                    rings.sort(key=size, reverse=True)
                    b = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*center), gp_Dir(*normal)), rings[0], True)
                    for hole in rings[1:]:
                        b.Add(hole)
                    face = b.Face()
                elif isinstance(tag, (Sphere, Torus)):
                    face = round_face(mesh, ids, tag, rings, safety)
                elif tag == "patch":
                    face = free_face(mesh, ids, rings, safety, history)
                else:
                    face = curved_face(mesh, ids, tag)
                check_topology(face, False)
                mapping.append((face, idx))
                actual.append((ids, tag))
            except (ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
                kind = (
                    tag if isinstance(tag, str) else "Plane" if isinstance(tag, tuple) else type(tag).__name__
                )
                fallbacks.append(f"区域 {idx} {kind} → {len(ids)} 片，{exc}")
                faceted.add(idx)
                again = True
        if again:
            continue
        result, suspects, note = local_sew(mapping, solid, safety)
        if result is not None:
            try:
                preflight = {}
                error = deviation(result, mesh, safety, preflight)
                if error > safety:
                    raise ValueError(f"缝合后顶点偏差 {error:.6g} mm")
                stats["before_postprocess"] = preflight
            except (ValueError, RuntimeError) as problem:
                # Attribute failed global samples to their original regions.
                # Small-radius features elsewhere must survive a local defect.
                for current, idx in mapping:
                    if idx in faceted:
                        continue
                    sub = mesh.submesh([regions[idx][0]], append=True, repair=False)
                    try:
                        if deviation(current, sub, safety) > safety:
                            suspects.add(idx)
                    except (ValueError, RuntimeError):
                        suspects.add(idx)
                if not suspects:
                    raise
                for idx in sorted(suspects):
                    faceted.add(idx)
                    fallbacks.append(f"区域 {idx} → {len(regions[idx][0])} 片，{problem}")
                continue
            stats["sewing"] = note
            stats["patches"] = sum(tag == "patch" for _, tag in actual)
            stats["planes"] = sum(isinstance(tag, tuple) for _, tag in actual)
            stats["local_facets"] = sum(len(regions[i][0]) for i in faceted)
            fitted[:] = [
                (ids, tag) for ids, tag in actual if isinstance(tag, (Sphere, Torus, Cylinder, Cone))
            ]
            return result
        eligible = suspects - faceted
        if not eligible and not suspects:
            # Locate regions involved in a non-manifold connection, even if
            # the sewer did not expose the original underlying edge handle.
            for i, (ids, tag) in enumerate(regions):
                if i in faceted:
                    continue
                for ring in boundary_loops(mesh.faces[ids]):
                    if any(edges.owner.get((b, a)) in faceted for a, b in zip(ring, np.roll(ring, -1))):
                        eligible.add(i)
                        break
        if not eligible and not suspects:
            eligible = {i for i, (_, tag) in enumerate(regions) if tag == "patch"} - faceted
        if not eligible:
            raise ValueError(note + "，无法再定位可修复区域")
        idx = min(eligible, key=lambda i: (regions[i][1] != "patch", len(regions[i][0])))
        faceted.add(idx)
        fallbacks.append(f"区域 {idx} → {len(regions[idx][0])} 片，{note}，涉及 {sorted(suspects)}")
    raise ValueError("局部重缝未得到有效拓扑")


def annular_surface(sub, loops, safety):
    """Periodic tensor spline for a non-planar band bounded by coaxial circles."""
    from OCP.TColgp import TColgp_Array2OfPnt

    if len(loops) != 2 or min(map(len, loops)) < 10:
        raise ValueError("非双环边界")
    band = noise_band(sub, safety)
    origin = sub.vertices[loops[0]].mean(0)
    axes = np.linalg.svd(sub.vertices[loops[0]] - origin, full_matrices=False)[2]
    if np.linalg.det(axes) < 0:
        axes[1] *= -1
    local = (sub.vertices - origin) @ axes.T
    bounds = []
    for loop in loops:
        center, r, spread = circle_fit(local[loop, :2])
        if spread > band or np.ptp(local[loop, 2]) > band:
            raise ValueError("边界不是平面圆")
        bounds.append((r, center, local[loop, 2].mean()))
    (a, c, z0), (b, d, z1) = sorted(bounds, key=lambda x: x[0])
    if np.linalg.norm(d - c) > band or b - a < band:
        raise ValueError("内外环不同轴")
    x, y = (local[:, :2] - c).T
    r, theta = np.hypot(x, y), np.arctan2(y, x)
    t = (r - a) / (b - a)
    if t.min() < -1.0e-4 or t.max() > 1.0001:
        raise ValueError("径向折返")

    def design(angle, q):
        modes = [np.ones_like(q)]
        for k in range(1, 7):
            modes.extend([np.cos(k * angle), np.sin(k * angle)])
        return np.column_stack([u * q * (1 - q) * (2 * q - 1) ** k for u in modes for k in range(3)])

    y0 = local[:, 2] - (z0 * (1 - t) + z1 * t)
    mat = design(theta, t)
    coef = np.linalg.lstsq(mat, y0, rcond=1.0e-7)[0]
    residual = y0 - mat @ coef
    nu, nv = 80, 9
    ang, q = np.meshgrid(np.arange(nu) * 2 * np.pi / nu, np.linspace(0, 1, nv), indexing="ij")
    ang, q = ang.ravel(), q.ravel()
    rad = a + (b - a) * q
    uv = np.c_[rad * np.cos(ang), rad * np.sin(ang)] + c
    h = design(ang, q) @ coef + z0 * (1 - q) + z1 * q
    if abs(residual).max() > band:
        inner = (q > 0) & (q < 1)
        h[inner] += RBFInterpolator(local[:, :2], residual, neighbors=min(64, len(t)), smoothing=1.0e-5)(
            uv[inner]
        )
    grid = (np.c_[uv, h] @ axes + origin).reshape(nu, nv, 3)
    # Use a common, uniform angular parameter for every radius. Chord-length
    # interpolation would place the seam differently on successive isolines.
    from scipy.interpolate import make_interp_spline
    from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCP.Geom import Geom_BSplineSurface

    angular = make_interp_spline(
        np.linspace(0, 1, nu + 1), np.concatenate((grid, grid[:1])), bc_type="periodic"
    )
    radial = make_interp_spline(np.linspace(0, 1, nv), angular.c[:nu].swapaxes(0, 1))
    points = TColgp_Array2OfPnt(1, nu, 1, nv)
    for i, j in np.ndindex(nu, nv):
        points.SetValue(i + 1, j + 1, gp_Pnt(*radial.c[j, i]))

    def knots(values):
        values, mults = np.unique(values, return_counts=True)
        k, m = TColStd_Array1OfReal(1, len(values)), TColStd_Array1OfInteger(1, len(values))
        for i, (value, count) in enumerate(zip(values, mults), 1):
            k.SetValue(i, float(value))
            m.SetValue(i, int(count))
        return k, m

    u, um = knots(np.linspace(0, 1, nu + 1))
    v, vm = knots(radial.t)
    surface = Geom_BSplineSurface(points, u, v, um, vm, 3, 3, True, False)
    return BRepBuilderAPI_MakeFace(surface, 1.0e-7).Face()


def triangle_face(points):
    return BRepBuilderAPI_MakeFace(polygon_wire(points), True).Face()


def facet_shape(mesh, solid, safety=0.20):
    return sew((triangle_face(points) for points in mesh.triangles), solid, safety)


def spline_patch(mesh, n, wires=None, safety=0.20):
    rings = boundary_loops(mesh.faces)
    origin = mesh.vertices.mean(axis=0)
    centered = mesh.vertices - origin
    axes = np.linalg.svd(centered, full_matrices=False)[2]
    if np.linalg.det(axes) < 0:
        axes[2] *= -1
    if axes[2] @ mesh.face_normals.mean(0) < 0:
        axes[1:] *= -1
    uvz = centered @ axes.T
    low, high = uvz[:, :2].min(0), uvz[:, :2].max(0)
    if wires is not None:
        pad = 0.025 * (high - low)
        low, high = low - pad, high + pad
    u, v = [np.linspace(a, b, n) for a, b in zip(low, high)]
    sites = np.array(np.meshgrid(u, v, indexing="ij")).reshape(2, -1).T

    # A quadratic trend remains well-conditioned even when every nearby
    # point around a cutout lies on the same circle.
    def design(xy):
        x, y = xy.T
        return np.column_stack((np.ones(len(x)), x, y, x * x, x * y, y * y))

    model = design(uvz[:, :2])
    coeff = np.linalg.lstsq(model, uvz[:, 2], rcond=None)[0]
    residual = uvz[:, 2] - model @ coeff
    height = design(sites) @ coeff
    if np.max(abs(residual)) > 1e-7:
        height += RBFInterpolator(
            uvz[:, :2], residual, neighbors=min(64, len(uvz)), degree=1, smoothing=1e-5
        )(sites)
    grid = TColStd_Array2OfReal(1, n, 1, n)
    for i, row in enumerate(height.reshape(n, n), 1):
        for j, z in enumerate(row, 1):
            grid.SetValue(i, j, float(z))
    surface = GeomAPI_PointsToBSplineSurface(grid, u[0], u[1] - u[0], v[0], v[1] - v[0], 3, 3).Surface()
    placement = gp_Trsf()
    placement.SetValues(*np.column_stack((axes.T, origin)).ravel())
    if wires is not None:
        interp = GeomAPI_PointsToBSplineSurface()
        interp.Interpolate(grid, u[0], u[1] - u[0], v[0], v[1] - v[0])
        surface = interp.Surface()
        sequence = sorted(range(len(rings)), key=lambda i: -abs(signed_area(uvz[rings[i], :2])))
        try:
            return on_surface(surface.Transformed(placement), [wires[i] for i in sequence], safety)
        except (RuntimeError, ValueError):
            pass
    face = trimmed(surface, [uvz[ring, :2] for ring in rings])
    return face.Moved(TopLoc_Location(placement))


def surface_patches(mesh):
    normals = mesh.face_normals
    pca = np.linalg.svd(mesh.vertices - mesh.vertices.mean(0), full_matrices=False)[2][-1]
    if normals.mean(0) @ pca < 0:
        pca = -pca
    if np.mean(normals @ pca < np.cos(np.deg2rad(80))) <= 0.05:
        return [mesh]
    graph = [[] for _ in normals]
    for i, j in mesh.face_adjacency:
        graph[i].append(j)
        graph[j].append(i)
    remaining = set(range(len(normals)))
    patches = []
    while remaining:
        seed = remaining.pop()
        queue = [seed]
        for i in queue:
            for j in graph[i]:
                if j in remaining and normals[j] @ normals[seed] > np.cos(np.deg2rad(34.99)):
                    remaining.remove(j)
                    queue.append(j)
        patches.append(mesh.submesh([queue], append=True, repair=False))
    return patches


def fit_surface(mesh, safety=0.20, stats=None):
    if np.any(mesh.face_adjacency_angles > np.deg2rad(45)):
        raise ValueError("存在大于 45° 的尖折边，保留原折线并转为同域构面。")
    patches = surface_patches(mesh)
    error = ""
    for n in (21, 35, 51):
        try:
            faces = [spline_patch(p, n) for p in patches]
            shape = faces[0] if len(faces) == 1 else sew(faces, False, safety)
            if not BRepCheck_Analyzer(shape).IsValid():
                raise ValueError("曲面裁剪拓扑无效。")
            distance = deviation(shape, mesh, safety, stats)
            if distance <= min(0.10, safety):
                if stats is not None:
                    stats.update(grid=n, patches=len(patches), distance=distance)
                return shape
            error = f"曲面偏差 {distance:.6g} mm 超限。"
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
            error = str(exc)
    raise ValueError(f"自适应曲面拟合失败：{error}")


def compound_of(shapes):
    compound, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def samples(shape, safety):
    mesh = BRepMesh_IncrementalMesh(shape, min(0.02, safety / 4), False, 0.2)
    if not mesh.IsDone():
        raise ValueError("B-Rep 三角化失败。")
    points = []
    for item in subshapes(shape, TopAbs_FACE):
        location = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(TopoDS.Face_s(item), location)
        if tri is None or not tri.NbTriangles():
            raise ValueError("B-Rep 含无法离散的面。")
        trsf = location.Transformation()
        nodes = np.array([tri.Node(i + 1).Transformed(trsf).Coord() for i in range(tri.NbNodes())])
        indices = np.array([tri.Triangle(i + 1).Get() for i in range(tri.NbTriangles())]) - 1
        points.extend((nodes, nodes[indices].mean(1)))
    return np.vstack(points)


def deviation(shape, mesh, safety=0.20, stats=None):
    """Exact point-to-trimmed-face distances on a bounded candidate set."""
    started = perf_counter()
    vertices = np.asarray(mesh.vertices)
    sampled = samples(shape, safety)
    coarse = cKDTree(sampled).query(vertices)[0]
    order = np.argsort(-coarse)
    counts = np.bincount(mesh.edges_unique_inverse)
    boundary = np.unique(mesh.edges_unique[counts == 1])
    key = order[np.isin(order, boundary)][:64]
    ids = np.union1d(order[:128], key)
    reverse_points = sampled[np.linspace(0, len(sampled) - 1, min(len(sampled), 4000), dtype=int)]
    source = cKDTree(np.vstack((vertices, mesh.triangles_center)))
    reverse = float(source.query(reverse_points)[0].max())
    reverse_limit = max(2 * safety, 2 * float(np.percentile(mesh.edges_unique_length, 95)))
    if reverse > reverse_limit:
        raise ValueError(f"反向采样距离 {reverse:.6f} mm 超过 {reverse_limit:.6f} mm，疑似鼓包。")
    # The point cloud is only a fast gross-error screen. Report physical
    # point-to-triangle distances separately from its spacing-dependent bound.
    sample_ids = np.linspace(0, len(reverse_points) - 1, min(len(reverse_points), 1200), dtype=int)
    back = reverse_distance(reverse_points[sample_ids], mesh)
    if back > safety + 1.0e-7:
        raise ValueError(f"反向面到网格距离 {back:.6g} mm 超过 {safety:.6g} mm")
    faces = list(subshapes(shape, TopAbs_FACE))
    distance = BRepExtrema_DistShapeShape()
    distance.LoadS2(compound_of(faces))
    smooth = []
    for item in faces:
        face = TopoDS.Face_s(item)
        surface = BRep_Tool.Surface_s(face)
        if surface.DynamicType().Name() == "Geom_BSplineSurface":
            smooth.append((face, surface, BRepTools.UVBounds_s(face)))
    maximum = 0.0
    for vertex in vertices[ids]:
        point = gp_Pnt(*vertex)
        distance.LoadS1(BRepBuilderAPI_MakeVertex(point).Vertex())
        if not distance.Perform() or not distance.IsDone():
            raise ValueError("无法计算顶点到 B-Rep 面的距离。")
        minimum = distance.Value()
        for face, surface, bounds in smooth:
            projected = GeomAPI_ProjectPointOnSurf(point, surface, *bounds, 1e-7, Extrema_ExtAlgo_Tree)
            for i in range(1, projected.NbPoints() + 1):
                u, v = projected.Parameters(i)
                classifier = BRepClass_FaceClassifier(face, gp_Pnt2d(u, v), 1e-7)
                if classifier.State() in (TopAbs_IN, TopAbs_ON):
                    minimum = min(minimum, projected.Distance(i))
        maximum = max(maximum, minimum)
    if stats is not None:
        stats.update(
            reverse_mm=back,
            reverse_limit_mm=safety,
            reverse_samples=len(sample_ids),
            cloud_mm=reverse,
            cloud_limit_mm=reverse_limit,
            candidates=len(ids),
            deviation_s=stats.get("deviation_s", 0.0) + perf_counter() - started,
        )
    return maximum


def aggregate(records):
    info = {
        key: sum(r[key] for r in records)
        for key in (
            "InputTriangles",
            "OutputFaces",
            "DetectedPlanes",
            "DetectedCylinders",
            "DetectedCones",
            "DetectedTori",
            "DetectedSpheres",
            "DetectedFreeformPatches",
            "RepairedDefects",
            "boundary_edges",
            "non_manifold",
            "solids",
            "surfaces",
            "deviation_s",
            "clean_s",
        )
    }
    for key in ("cylinders", "cones", "tori", "spheres", "fallbacks", "checks"):
        info[key] = [v for r in records for v in r[key]]
    info["OutputType"] = (
        "Mixed" if info["solids"] and info["surfaces"] else "Solid" if info["solids"] else "Surface"
    )
    info["FaceReductionPct"] = 100 * (1 - info["OutputFaces"] / info["InputTriangles"])
    info["MaxDeviation_mm"] = max(r["MaxDeviation_mm"] for r in records)
    info["ReconstructionMode"] = "+".join(
        dict.fromkeys(method for r in records for method in r["ReconstructionMode"].split("+"))
    )
    return info


def reconstruct(mesh, mode="auto", tolerance=1e-5, safety=0.20, repair=True):
    if mode not in {"auto", "surface-fit", "facets"} or not np.isfinite(safety) or safety <= 0:
        raise ValueError("请检查重建模式与正数安全阈值。")
    start = perf_counter()
    raw = len(mesh.faces)
    mesh, boundary, nonmanifold = clean_mesh(mesh, tolerance, repair)
    clean_s = perf_counter() - start
    shapes, records = [], []
    for ids in components(len(mesh.faces), mesh.face_adjacency):
        chunk = mesh.submesh([ids], append=True, repair=False)
        solid = bool(chunk.is_watertight)
        planes, fitted, candidates, fallbacks = [], [], [], []
        if mode != "facets":
            planes = planar_regions(chunk, safety=safety)[0]
            coverage = sum(chunk.area_faces[p].sum() for p, _, _ in planes if len(p) >= 3) / chunk.area
            if not solid and (mode == "surface-fit" or (len(planes) > 1 and coverage < 0.45)):
                # Prefer an analytic open arc when one primitive accounts
                # for the whole sheet, including non-orthogonal end cuts.
                single = primitive(chunk, np.arange(len(chunk.faces))) if mode == "auto" else None
                if single is None:
                    candidates.append("nurbs_fit")
            if mode != "surface-fit" or solid:
                candidates.append("analytic_brep")
        candidates.append("unified_facet_brep")
        stats = {}
        for method in candidates:
            try:
                if method == "nurbs_fit":
                    shape = fit_surface(chunk, safety, stats)
                    distance = stats["distance"]
                else:
                    if method == "analytic_brep":
                        planes, fitted = peel_primitives(chunk, planes, safety)
                        shape = analytic(chunk, planes, fitted, solid, fallbacks, safety, stats)
                    else:
                        fitted = []
                        stats.update(patches=0, planes=0)
                        shape = facet_shape(chunk, solid, safety)
                    check_topology(shape, solid)
                    shape = finish(shape, chunk, solid, safety, stats)
                    distance = deviation(shape, chunk, safety, stats)
                if not BRepCheck_Analyzer(shape).IsValid():
                    raise ValueError("B-Rep 拓扑校验失败。")
                if distance > safety:
                    raise ValueError(f"候选顶点最大偏差 {distance:.6f} mm 超过 {safety:.3f} mm。")
                break
            except (ValueError, RuntimeError, np.linalg.LinAlgError) as error:
                if method == "unified_facet_brep":
                    raise ValueError(f"B-Rep 重建失败：{error}") from error
                fallbacks.append(f"{method}: {error}")
        if method == "analytic_brep" and stats.get("patches"):
            distance = max(
                [distance] + [p["forward"] for p in stats.get("patch_attempts", []) if "forward" in p]
            )
        if method == "analytic_brep" and stats.get("patches"):
            method = "hybrid_brep"
        shapes.append(shape)
        tori = [asdict(f) for _, f in fitted if isinstance(f, Torus)]
        spheres = [asdict(f) for _, f in fitted if isinstance(f, Sphere)]
        cyl = [dict(asdict(f), diameter=f.diameter) for _, f in fitted if isinstance(f, Cylinder)]
        cones = [asdict(f) for _, f in fitted if isinstance(f, Cone)]
        records.append(
            dict(
                InputTriangles=len(ids),
                OutputFaces=sum(1 for _ in subshapes(shape, TopAbs_FACE)),
                solids=int(solid),
                surfaces=int(not solid),
                ReconstructionMode=method,
                DetectedPlanes=stats.get("planes", 0),
                DetectedTori=len(tori),
                DetectedSpheres=len(spheres),
                DetectedFreeformPatches=stats.get("patches", 0),
                tori=tori,
                spheres=spheres,
                DetectedCylinders=len(cyl),
                DetectedCones=len(cones),
                cylinders=cyl,
                cones=cones,
                MaxDeviation_mm=distance,
                checks=[stats],
                fallbacks=fallbacks,
                deviation_s=stats["deviation_s"],
                boundary_edges=0,
                non_manifold=0,
                RepairedDefects=0,
                clean_s=0.0,
            )
        )
    if not records:
        raise ValueError("网格没有可重建的连通组件。")
    info = aggregate(records)
    info.update(
        InputTriangles=raw,
        RepairedDefects=mesh.metadata["RepairedDefects"],
        FaceReductionPct=100 * (1 - info["OutputFaces"] / raw),
        boundary_edges=boundary,
        non_manifold=nonmanifold,
        clean_s=clean_s,
    )
    return shapes[0] if len(shapes) == 1 else compound_of(shapes), info


def write_step(shape, path):
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP214IS")
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    Interface_Static.SetIVal_s("write.step.assembly", 0)
    if writer.Transfer(shape, STEPControl_AsIs).name != "IFSelect_RetDone":
        raise RuntimeError("STEP 转换失败。")
    if writer.Write(str(path)).name != "IFSelect_RetDone":
        raise RuntimeError("无法写出 STEP 文件。")


def invoke(app, function, *args):
    result = app.SystemService.ExecuteScript(str(resolve_bridge_dir(SOURCE_DIR)), 1, BRIDGE, function, args)
    if not isinstance(result, str) or result.startswith("ERROR|"):
        raise RuntimeError(f"CATIA {function} 失败：{result}")
    return result


def connect():
    import pythoncom
    import win32com.client

    # Importing pythoncom initializes the main STA. Do not spawn a second CATIA.
    try:
        return win32com.client.GetActiveObject("CATIA.Application")
    except pythoncom.com_error as exc:
        raise RuntimeError("无法连接 CATIA，请先启动 CATIA V5，并确保两者使用相同用户和权限。") from exc


def selection_sources(app):
    data = invoke(app, "SelectedSources", "")
    result = []
    for line in data.splitlines():
        name, path, values = line.split("\t")
        placement = np.asarray(values.split(), dtype=float)
        transform = np.eye(4)
        transform[:3, :3] = placement[:9].reshape(3, 3).T
        transform[:3, 3] = placement[9:]
        result.append((name, Path(path), transform))
    return result


def convert(
    source=None,
    *,
    app=None,
    selected=False,
    per_component=False,
    mode="auto",
    tolerance=1e-5,
    safety=0.20,
    repair=True,
):
    """Convert to new open CATParts. Return structured readbacks without prompting."""
    started = perf_counter()
    if selected == (source is not None):
        raise ValueError("请选择一个文件或 CATProduct 中已选的 CGR 组件。")
    if source is not None:
        source = Path(source).resolve()
        if source.suffix.lower() not in FORMATS:
            raise ValueError(f"不支持的输入扩展名 {source.suffix or '（无）'}。")
        if not source.is_file() or not source.stat().st_size:
            raise ValueError(f"文件不存在或为空：{source}")
    with TemporaryDirectory(prefix="F89_") as temporary:
        folder = Path(temporary)
        if selected:
            app = app if app is not None else connect()
            sources = selection_sources(app)
        else:
            sources = [(source.stem, source, np.eye(4))]
        groups = []
        for name, path, transform in sources:
            if path.suffix.lower() == ".cgr":
                app = app if app is not None else connect()
                wrl = folder / "source.wrl"
                try:
                    invoke(app, "ExportCgr", str(path), str(wrl))
                    meshes = read_meshes(wrl, cgr=True)
                finally:
                    wrl.unlink(missing_ok=True)
                groups.append((name, str(path), [m.apply_transform(transform) for _, m in meshes]))
            else:
                groups.extend((component or name, str(path), [m]) for component, m in read_meshes(path))
        if not groups:
            raise ValueError("所选对象没有可转换的 CGR 组件。")
        # Never weld adjacent components. Even in merged mode the first
        # common data structure is a compound of finished B-Rep shapes.
        built = []
        for name, path, meshes in groups:
            item = meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)
            shape, info = reconstruct(item, mode, tolerance, safety, repair)
            built.append((name, path, shape, info))
        if not per_component:
            combined = compound_of(b[2] for b in built) if len(built) > 1 else built[0][2]
            built = [
                ("F89_Reconstructed", str(source or "CATProduct"), combined, aggregate([b[3] for b in built]))
            ]
        prepared = []
        for i, (name, path, shape, info) in enumerate(built):
            step = folder / f"F89_{i + 1:03d}.stp"
            before_step = perf_counter()
            write_step(shape, step)
            info.update(
                SourceFile=path,
                SourceFormat=Path(path).suffix.lstrip(".").upper() or "CGR",
                step_s=perf_counter() - before_step,
                before_step_s=before_step - started,
            )
            prepared.append((name, step, info))
        app = app if app is not None else connect()
        opened = []
        try:
            for name, step, info in prepared:
                payload = [
                    info[key]
                    for key in (
                        "SourceFile",
                        "SourceFormat",
                        "ReconstructionMode",
                        "OutputType",
                        "InputTriangles",
                        "OutputFaces",
                        "FaceReductionPct",
                        "DetectedPlanes",
                        "DetectedCylinders",
                        "MaxDeviation_mm",
                        "DetectedCones",
                        "RepairedDefects",
                        "solids",
                        "surfaces",
                        "DetectedTori",
                        "DetectedSpheres",
                        "DetectedFreeformPatches",
                    )
                ]
                rows = []
                for tag, group, field in (
                    ("CYL", "cylinders", "radius"),
                    ("CONE", "cones", "half_angle_deg"),
                ):
                    for feature in info[group]:
                        data = [*feature["center"], *feature["axis"], feature[field], feature["height"]]
                        if tag == "CYL":
                            data.append(feature["arc_deg"])
                        rows.append(tag + " " + " ".join(format(x, ".16g") for x in data))
                features = "\n".join(rows)
                before_import = perf_counter()
                document = invoke(app, "ImportStep", str(step), name, payload, features)
                opened.append(document)
                info.update(
                    document=document,
                    import_s=perf_counter() - before_import,
                    total_s=perf_counter() - started,
                )
        except Exception:
            for document in reversed(opened):
                invoke(app, "CloseResult", document)
            raise
    return [info for _, _, info in prepared]


def main():
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=f"F89 轻量化数据参数化 {VERSION}")
    global SOURCE_DIR
    parser.add_argument("--bridge-dir", type=Path, help="桥接宏目录")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--self-check", action="store_true", help="无需启动 CATIA，检查运行时与桥接宏")
    inputs.add_argument("--file", type=Path)
    inputs.add_argument("--selected", action="store_true")
    parser.add_argument("--mode", choices=["auto", "surface-fit", "facets"], default="auto")
    parser.add_argument("--per-component", action="store_true")
    parser.add_argument("--yes", action="store_true", help="直接运行，适用于批处理")
    parser.add_argument("--from-catia", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--tolerance", type=float, default=1e-5, help="顶点合并容差 (mm)")
    parser.add_argument("--safety", type=float, default=0.20, help="允许的正向偏差 (mm)")
    parser.add_argument("--no-repair", action="store_true", help="发现退化片或重复片时报错")
    args = parser.parse_args()
    try:
        SOURCE_DIR = resolve_bridge_dir(args.bridge_dir)
        if args.self_check:
            print(json.dumps(self_check(), ensure_ascii=True, indent=2))
            return 0
        app = connect() if args.selected and not args.yes else None
        if not args.yes:
            description = args.file if args.file else "、".join(name for name, _, _ in selection_sources(app))
            if not description:
                raise ValueError("CATProduct 中没有选中的 CGR 组件。")
            print(f"来源 {description}。目标为新建可编辑 CATPart。")
            try:
                tokens = (
                    input("转换？[y/N] 可输入 y surface-fit、y facets 或 y per-component：")
                    .casefold()
                    .split()
                )
                options = set(tokens[1:])
                modes = options & {"auto", "surface-fit", "facets"}
                confirmed = bool(
                    tokens
                    and tokens[0] in {"y", "yes", "是"}
                    and len(modes) <= 1
                    and not options - modes - {"per-component"}
                )
                if confirmed:
                    args.per_component |= "per-component" in options
                    args.mode = next(iter(modes), args.mode)
            except (EOFError, KeyboardInterrupt):
                confirmed = False
            if not confirmed:
                print("已取消。")
                return 0
        results = convert(
            args.file,
            app=app,
            selected=args.selected,
            per_component=args.per_component,
            mode=args.mode,
            tolerance=args.tolerance,
            safety=args.safety,
            repair=not args.no_repair,
        )
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0
    except Exception as error:
        print(f"F89 转换失败：{error}", file=sys.stderr)
        return 1
    finally:
        if args.from_catia and not args.self_check:
            try:
                input("按 Enter 关闭窗口。")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    raise SystemExit(main())
