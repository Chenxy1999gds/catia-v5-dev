"""Reconstruct editable CATIA solids and surfaces from lightweight geometry."""

from __future__ import annotations

VERSION = "v0.2"

import argparse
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
    BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire,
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
from OCP.gp import gp_Ax2, gp_Ax3, gp_Circ, gp_Cylinder, gp_Dir, gp_Pln, gp_Pnt, gp_Pnt2d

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
from OCP.gp import gp_Cone, gp_Trsf
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

BRIDGE = "F89_CatiaBridge.CATScript"
SOURCE_DIR = Path(__file__).resolve().parent
FORMATS = {".stl", ".obj", ".wrl", ".cgr"}
CGR_HINT = ("CGR 导出的 WRL 没有可用网格。请检查组件已加载，并关闭 CATIA "
            "Tools > Options > Infrastructure > CGR Management > "
            "Optimize cgr for large assembly visualization 后重试。")


class VRML:
    """Recursive VRML97 scene reader for static geometry nodes and fields."""

    token = re.compile(r'#[^\r\n]*|"(?:\\.|[^"\\])*"|[{}\[\]]|[^\s,{}\[\]"#]+')
    vector_fields = {"translation": 3, "rotation": 4, "scale": 3,
                     "center": 3, "scaleOrientation": 4, "bboxCenter": 3,
                     "bboxSize": 3, "diffuseColor": 3, "emissiveColor": 3,
                     "specularColor": 3}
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
        undo = catia_scaling and not restored and np.allclose(scale, .001, rtol=0, atol=1e-12)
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
        descendants = children[selected:selected + 1] if selected >= 0 else []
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
            if any(all(sign * signed(xy[v] - xy[u], xy[p] - xy[u]) >= 0
                       for u, v in ((a, b), (b, c), (c, a)))
                   for p in remaining if p not in (a, b, c)):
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
        result = [item for scene in VRML(content).scenes()
                  for item in walk_vrml(scene, np.eye(4), catia_scaling=True)]
    else:
        try:
            scene = trimesh.load_scene(path, process=False)
            result = [(str(node), scene.geometry[key].copy().apply_transform(matrix))
                      for node in scene.graph.nodes_geometry
                      for matrix, key in [scene.graph[node]]
                      if isinstance(scene.geometry[key], trimesh.Trimesh)]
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
                if i == j or area[i] >= .01 * area[j]:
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


def planar_regions(mesh, min_faces=1):
    # Group true facets before testing curvature. A finely sampled cylinder
    # must not be absorbed by a succession of almost coplanar strips.
    adj = mesh.face_adjacency
    normals = mesh.face_normals
    dot = np.einsum("ij,ij->i", normals[adj[:, 0]], normals[adj[:, 1]])
    good = adj[dot > np.cos(np.deg2rad(.03))]
    planes, remainder = [], set()
    for ids in components(len(normals), good):
        pts = mesh.vertices[np.unique(mesh.faces[ids])]
        center = pts.mean(0)
        normal = normals[ids[0]]
        if len(ids) > 1:
            fitted = np.linalg.svd(pts - center, full_matrices=False)[2][-1]
            normal = fitted if fitted @ normal >= 0 else -fitted
        if np.max(abs((pts - center) @ normal)) > 1e-4:
            for i in ids:
                if min_faces <= 1:
                    planes.append(([i], mesh.triangles[i, 0], normals[i]))
                else:
                    remainder.add(i)
        elif len(ids) >= min_faces:
            planes.append((ids, center, normal))
        else:
            remainder.update(ids)
    return planes, remainder


def frame(axis):
    x = np.cross(axis, np.eye(3)[np.argmin(abs(axis))])
    x /= np.linalg.norm(x)
    return np.array([x, np.cross(axis, x), axis])


def primitive(mesh, ids, partial=False):
    normals = mesh.face_normals[ids]
    _, singular, axes = np.linalg.svd(normals - normals.mean(0), full_matrices=False)
    if len(singular) < 3 or singular[1] < .001 or singular[2] > .08 * singular[1]:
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
    slope = np.tan(np.arcsin(min(1., sine))) if sine > .04 else 0.
    matrix = np.column_stack([2 * xy, np.ones(len(z))])
    if slope:
        matrix = np.column_stack([matrix, z, z*z])
    sol = np.linalg.lstsq(matrix, (xy * xy).sum(1), rcond=None)[0]
    radius = np.linalg.norm(xy - sol[:2], axis=1)
    initial = [*sol[:2], radius.mean()]
    if slope:
        initial.append(np.polyfit(z, radius, 1)[0])

    def residual(p):
        return np.linalg.norm(xy - p[:2], axis=1) - p[2] - (p[3] * z if slope else 0.)

    fit = least_squares(residual, initial, max_nfev=40).x
    if np.max(abs(residual(fit))) > .05 or fit[2] <= 0:
        return None
    base = origin + fit[:2] @ frame(axis)[:2]
    rel = mesh.triangles_center[ids] - base
    radial = rel - (rel @ axis)[:, None] * axis
    radial /= np.maximum(np.linalg.norm(radial, axis=1)[:, None], 1e-12)
    tangent = fit[3] if slope else 0.
    expected = (radial - tangent * axis) / np.hypot(1., tangent)
    if np.min(abs(np.einsum("ij,ij->i", expected, normals))) < np.cos(np.deg2rad(6)):
        return None
    angles = np.sort(np.arctan2(*(xy - fit[:2]).T))
    gaps = np.diff(np.r_[angles, angles[0] + 2*np.pi])
    span = 360 - np.rad2deg(gaps.max())
    if not np.isfinite(span) or span < (6 if partial else 44.999):
        return None
    if span > 300 and gaps.max() <= 1.8 * np.median(gaps[gaps > 1e-5]):
        span = 360.
    if tangent < 0:
        axis, z, tangent = -axis, -z, -tangent
    center = (base + axis * z.min()).tolist()
    if slope:
        angle = np.rad2deg(np.arctan(tangent))
        small_radius = fit[2] + tangent*z.min()
        if not 4.99999 <= angle <= 80.00001 or small_radius < -1e-6:
            return None
        return Cone(center, axis.tolist(), float(angle), float(height), max(0., float(small_radius)))
    return Cylinder(center, axis.tolist(), float(fit[2]), float(height), float(span))


def peel_primitives(mesh, planes):
    # Collapse each planar strip to a graph node. Grow through shallow bends,
    # splitting at sharp edges and changes in local turning angle.
    owner = np.empty(len(mesh.faces), int)
    for i, (ids, _, _) in enumerate(planes):
        owner[ids] = i
    graph = [dict() for _ in planes]
    for (a, b), angle in zip(owner[mesh.face_adjacency], mesh.face_adjacency_angles):
        if a != b and .0005 < angle < .42:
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

    fitted, used = [], set()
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
            for seed in rng.choice(group, min(len(group), 40), replace=False):
                sample = [seed]
                for i in sample:
                    for j, angle in graph[i].items():
                        if j in sample or j in used or j not in group:
                            continue
                        if len(sample) > 1 and not .65 < angle / ref_angle < 1.55:
                            continue
                        if len(sample) == 1:
                            ref_angle = angle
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
                k = np.tan(np.deg2rad(trial.half_angle_deg)) if isinstance(trial, Cone) else 0.
                err = abs(np.linalg.norm(d - z[..., None]*axis, axis=2) - trial.radius - k*z)
                # Estimate the inlier band from this seed rather than letting
                # the full engineering tolerance absorb a tangent neighbor.
                sample_error = err[np.isin(owner[ids], sample)].max()
                band = min(.05, max(1.e-4, 5 * sample_error))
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
    return .5 * np.sum(uv[:, 0] * np.roll(uv[:, 1], -1) - uv[:, 1] * np.roll(uv[:, 0], -1))


def corners(points, angle=30):
    directions = np.roll(points, -1, axis=0) - points
    directions /= np.maximum(np.linalg.norm(directions, axis=1)[:, None], 1e-14)
    return np.flatnonzero((directions * np.roll(directions, 1, axis=0)).sum(1) < np.cos(np.deg2rad(angle)))


def simplify(points):
    incoming = points - np.roll(points, 1, axis=0)
    chord = np.roll(points, -1, axis=0) - np.roll(points, 1, axis=0)
    height = np.linalg.norm(np.cross(incoming, chord), axis=1) / np.maximum(np.linalg.norm(chord, axis=1), 1e-12)
    keep = height > 1e-4
    keep[corners(points, .5)] = True
    return points[keep] if keep.sum() >= 3 else points


def pcurve_wire(surface, uv, periodic=False):
    wire = BRepBuilderAPI_MakeWire()
    cuts = corners(uv)
    if periodic:
        # A slanted profile can be nearly tangent to the seam in UV.
        # Keep each meridian a separate straight edge in both directions.
        on_seam = np.isclose(uv[:, 0], 0., atol=1e-9) | np.isclose(uv[:, 0], 2*np.pi, atol=1e-9, rtol=0)
        cuts = np.unique(np.r_[cuts, np.flatnonzero(on_seam)])
    if len(cuts) < 2:
        cuts = np.unique(np.r_[cuts, 0, len(uv)//2])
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


def curved_face(mesh, ids, feature):
    axis = np.array(feature.axis)
    axes = frame(axis)
    pos = gp_Ax3(gp_Pnt(*feature.center), gp_Dir(*axis), gp_Dir(*axes[0]))
    cone = isinstance(feature, Cone)
    alpha = np.deg2rad(feature.half_angle_deg) if cone else 0.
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
            u = np.mod(points[:, 0], 2*np.pi)
            u[np.isclose(u, 2*np.pi, atol=1e-8, rtol=0)] = 0
            order = np.argsort(u)
            u, v = u[order], points[order, 1]
            from scipy.interpolate import CubicSpline
            curve = CubicSpline(np.r_[u, u[0]+2*np.pi], np.r_[v, v[0]], bc_type="periodic")
            seam = curve(0.)
            use = u > 1e-8
            wrap.append(np.vstack(([0., seam], np.column_stack((u[use], v[use])), [2*np.pi, seam])))
        else:
            uv.append(points)
    if wrap:
        if len(wrap) != 2:
            raise ValueError("周期面的上下边界不完整。")
        wrap.sort(key=lambda p: p[:, 1].mean())
        if not cone and not uv and all(np.ptp(p[:, 1]) < 1e-5 for p in wrap):
            return BRepBuilderAPI_MakeFace(gp_Cylinder(pos, feature.radius), 0., 2*np.pi, 0., feature.height).Face()
        uv.insert(0, np.vstack([wrap[0], wrap[1][::-1]]))
    for hole in uv[1:]:
        hole[:, 0] += 2*np.pi*round((uv[0][:, 0].mean() - hole[:, 0].mean()) / (2*np.pi))
    return trimmed(surf, uv, bool(wrap))


def plane_face(mesh, region, center, normal, curves):
    loops = boundary_loops(mesh.faces[region])
    if not loops:
        raise ValueError("平面没有边界。")
    basis = frame(normal)[:2]
    loops.sort(key=lambda r: -abs(signed_area((mesh.vertices[r] - center) @ basis.T)))
    wires = []
    for ring in loops:
        pts = mesh.vertices[ring]
        pts = pts - ((pts - center) @ normal)[:, None] * normal
        # Edge ownership prevents coincident circles elsewhere in the part
        # from changing this wire. Retain each shared tangent endpoint.
        tags = [curves.get((min(a, b), max(a, b))) for a, b in zip(ring, np.roll(ring, -1))]
        if all(tag is None for tag in tags):
            wires.append(polygon_wire(simplify(pts)))
            continue
        cuts = [i for i, tag in enumerate(tags) if tag is not tags[i-1]]
        if not cuts:
            cuts = [0]
        wire = BRepBuilderAPI_MakeWire()
        for start, end in zip(cuts, cuts[1:] + [cuts[0] + len(pts)]):
            xyz = pts[np.arange(start, end+1) % len(pts)]
            tag = tags[start]
            if tag and abs(normal @ tag.axis) > .999999 and len(xyz) > 2:
                if end - start == len(pts):
                    base, axis = np.asarray(tag.center), np.asarray(tag.axis)
                    z = (center - base) @ normal / (axis @ normal)
                    radius = tag.radius + (z*np.tan(np.deg2rad(tag.half_angle_deg)) if isinstance(tag, Cone) else 0.)
                    direction = normal * np.sign(signed_area((pts - center) @ basis.T))
                    circle = gp_Circ(gp_Ax2(gp_Pnt(*(base + z*axis)), gp_Dir(*direction)), radius)
                    wire.Add(BRepBuilderAPI_MakeEdge(circle).Edge())
                else:
                    arc = GC_MakeArcOfCircle(*(gp_Pnt(*p) for p in xyz[[0, len(xyz)//2, -1]])).Value()
                    wire.Add(BRepBuilderAPI_MakeEdge(arc).Edge())
            elif tag and len(xyz) > 3 and abs(normal @ tag.axis) > .001:
                # Oblique end: smooth the planar profile in its own UV space.
                from OCP.GeomAPI import GeomAPI_PointsToBSpline
                from OCP.TColgp import TColgp_Array1OfPnt
                points = TColgp_Array1OfPnt(1, len(xyz))
                for i, pt in enumerate(xyz, 1):
                    points.SetValue(i, gp_Pnt(*pt))
                curve = GeomAPI_PointsToBSpline(points, 3, 8, GeomAbs_C2, 1e-6).Curve()
                wire.Add(BRepBuilderAPI_MakeEdge(curve).Edge())
            else:
                if len(xyz) > 2:
                    inner = simplify(xyz)
                    xyz = np.vstack([xyz[0], *[p for p in inner if np.linalg.norm(p-xyz[0]) > 1e-8 and np.linalg.norm(p-xyz[-1]) > 1e-8], xyz[-1]])
                for a, b in zip(xyz, xyz[1:]):
                    wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*a), gp_Pnt(*b)).Edge())
        wires.append(wire.Wire())
    builder = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*center), gp_Dir(*normal)), wires[0], True)
    for wire in wires[1:]:
        builder.Add(wire)
    return builder.Face()


def subshapes(shape, kind):
    iterator = TopExp_Explorer(shape, kind)
    while iterator.More():
        yield iterator.Current()
        iterator.Next()


def sew(faces, solid):
    faces = list(faces)
    for tol in (1e-4, 1e-3, 1e-2, 5e-2):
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
        fixer.Perform()
        result = fixer.Shape()
        if BRepCheck_Analyzer(result).IsValid():
            return result
    raise ValueError(f"缝合至 0.05 mm 仍未获得有效拓扑，自由边 {sewing.NbFreeEdges()}，多重边 {sewing.NbMultipleEdges()}。")


def unify(shape):
    builder = ShapeUpgrade_UnifySameDomain(shape, True, True, False)
    builder.Build()
    result = builder.Shape()
    return result if BRepCheck_Analyzer(result).IsValid() else shape


def analytic(mesh, planes, fitted, solid, fallbacks):
    faces, curves = [], {}
    for region, feature in fitted:
        try:
            face = curved_face(mesh, region, feature)
            if not BRepCheck_Analyzer(face).IsValid():
                from OCP.ShapeFix import ShapeFix_Face
                fixer = ShapeFix_Face(face)
                fixer.Perform()
                face = fixer.Face()
                if not BRepCheck_Analyzer(face).IsValid():
                    raise ValueError("解析面裁剪无效。")
        except (ValueError, RuntimeError) as exc:
            fallbacks.append(f"{type(feature).__name__} 局部保留 {len(region)} 个三角片：{exc}")
            faces.extend(triangle_face(p) for p in mesh.triangles[region])
            continue
        faces.append(face)
        for ring in boundary_loops(mesh.faces[region]):
            for a, b in zip(ring, np.roll(ring, -1)):
                curves[min(a, b), max(a, b)] = feature
    for ids, center, normal in planes:
        if len(ids) == 1:
            faces.append(triangle_face(mesh.triangles[ids[0]]))
        else:
            faces.append(plane_face(mesh, ids, center, normal, curves))
    return unify(sew(faces, solid))


def triangle_face(points):
    return BRepBuilderAPI_MakeFace(polygon_wire(points), True).Face()


def facet_shape(mesh, solid):
    return unify(sew((triangle_face(points) for points in mesh.triangles), solid))


def spline_patch(mesh, n):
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
    u, v = [np.linspace(a, b, n) for a, b in zip(low, high)]
    sites = np.array(np.meshgrid(u, v, indexing="ij")).reshape(2, -1).T
    # A quadratic trend remains well-conditioned even when every nearby
    # point around a cutout lies on the same circle.
    def design(xy):
        x, y = xy.T
        return np.column_stack((np.ones(len(x)), x, y, x*x, x*y, y*y))

    model = design(uvz[:, :2])
    coeff = np.linalg.lstsq(model, uvz[:, 2], rcond=None)[0]
    residual = uvz[:, 2] - model @ coeff
    height = design(sites) @ coeff
    if np.max(abs(residual)) > 1e-7:
        height += RBFInterpolator(uvz[:, :2], residual, neighbors=min(64, len(uvz)),
                                  degree=1, smoothing=1e-5)(sites)
    grid = TColStd_Array2OfReal(1, n, 1, n)
    for i, row in enumerate(height.reshape(n, n), 1):
        for j, z in enumerate(row, 1):
            grid.SetValue(i, j, float(z))
    surface = GeomAPI_PointsToBSplineSurface(
        grid, u[0], u[1]-u[0], v[0], v[1]-v[0], 3, 3
    ).Surface()
    face = trimmed(surface, [uvz[ring, :2] for ring in rings])
    placement = gp_Trsf()
    placement.SetValues(*np.column_stack((axes.T, origin)).ravel())
    return face.Moved(TopLoc_Location(placement))


def surface_patches(mesh):
    normals = mesh.face_normals
    pca = np.linalg.svd(mesh.vertices - mesh.vertices.mean(0), full_matrices=False)[2][-1]
    if normals.mean(0) @ pca < 0:
        pca = -pca
    if np.mean(normals @ pca < np.cos(np.deg2rad(80))) <= .05:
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


def fit_surface(mesh, safety=.20, stats=None):
    if np.any(mesh.face_adjacency_angles > np.deg2rad(45)):
        raise ValueError("存在大于 45° 的尖折边，保留原折线并转为同域构面。")
    patches = surface_patches(mesh)
    error = ""
    for n in (21, 35, 51):
        try:
            faces = [spline_patch(p, n) for p in patches]
            shape = faces[0] if len(faces) == 1 else sew(faces, False)
            if not BRepCheck_Analyzer(shape).IsValid():
                raise ValueError("曲面裁剪拓扑无效。")
            distance = deviation(shape, mesh, safety, stats)
            if distance <= min(.10, safety):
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
    mesh = BRepMesh_IncrementalMesh(shape, min(.02, safety/4), False, .2)
    if not mesh.IsDone():
        raise ValueError("B-Rep 三角化失败。")
    points = []
    for item in subshapes(shape, TopAbs_FACE):
        location = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(TopoDS.Face_s(item), location)
        if tri is None or not tri.NbTriangles():
            raise ValueError("B-Rep 含无法离散的面。")
        trsf = location.Transformation()
        nodes = np.array([tri.Node(i+1).Transformed(trsf).Coord() for i in range(tri.NbNodes())])
        indices = np.array([tri.Triangle(i+1).Get() for i in range(tri.NbTriangles())]) - 1
        points.extend((nodes, nodes[indices].mean(1)))
    return np.vstack(points)


def deviation(shape, mesh, safety=.20, stats=None):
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
    reverse_points = sampled[np.linspace(0, len(sampled)-1, min(len(sampled), 4000), dtype=int)]
    source = cKDTree(np.vstack((vertices, mesh.triangles_center)))
    reverse = float(source.query(reverse_points)[0].max())
    reverse_limit = max(2*safety, 2*float(np.percentile(mesh.edges_unique_length, 95)))
    if reverse > reverse_limit:
        raise ValueError(f"反向采样距离 {reverse:.6f} mm 超过 {reverse_limit:.6f} mm，疑似鼓包。")
    faces = list(subshapes(shape, TopAbs_FACE))
    distance = BRepExtrema_DistShapeShape()
    distance.LoadS2(compound_of(faces))
    smooth = []
    for item in faces:
        face = TopoDS.Face_s(item)
        surface = BRep_Tool.Surface_s(face)
        if surface.DynamicType().Name() == "Geom_BSplineSurface":
            smooth.append((face, surface, BRepTools.UVBounds_s(face)))
    maximum = 0.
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
        stats.update(reverse_mm=reverse, reverse_limit_mm=reverse_limit, candidates=len(ids),
                     deviation_s=stats.get("deviation_s", 0.) + perf_counter() - started)
    return maximum


def aggregate(records):
    info = {key: sum(r[key] for r in records) for key in (
        "InputTriangles", "OutputFaces", "DetectedPlanes", "DetectedCylinders", "DetectedCones",
        "RepairedDefects", "boundary_edges", "non_manifold", "solids", "surfaces", "deviation_s", "clean_s")}
    for key in ("cylinders", "cones", "fallbacks", "checks"):
        info[key] = [v for r in records for v in r[key]]
    info["OutputType"] = ("Mixed" if info["solids"] and info["surfaces"] else
                          "Solid" if info["solids"] else "Surface")
    info["FaceReductionPct"] = 100 * (1 - info["OutputFaces"] / info["InputTriangles"])
    info["MaxDeviation_mm"] = max(r["MaxDeviation_mm"] for r in records)
    info["ReconstructionMode"] = "+".join(dict.fromkeys(
        method for r in records for method in r["ReconstructionMode"].split("+")))
    return info


def reconstruct(mesh, mode="auto", tolerance=1e-5, safety=.20, repair=True):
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
            planes = planar_regions(chunk)[0]
            coverage = sum(chunk.area_faces[p].sum() for p, _, _ in planes if len(p) >= 3) / chunk.area
            if not solid and (mode == "surface-fit" or (len(planes) > 1 and coverage < .45)):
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
                        planes, fitted = peel_primitives(chunk, planes)
                        shape = analytic(chunk, planes, fitted, solid, fallbacks)
                    else:
                        shape = facet_shape(chunk, solid)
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
        shapes.append(shape)
        cyl = [dict(asdict(f), diameter=f.diameter) for _, f in fitted if isinstance(f, Cylinder)]
        cones = [asdict(f) for _, f in fitted if isinstance(f, Cone)]
        records.append(dict(InputTriangles=len(ids), OutputFaces=sum(1 for _ in subshapes(shape, TopAbs_FACE)),
                            solids=int(solid), surfaces=int(not solid), ReconstructionMode=method,
                            DetectedPlanes=0 if method == "nurbs_fit" else sum(len(p) >= 2 for p, _, _ in planes), DetectedCylinders=len(cyl),
                            DetectedCones=len(cones), cylinders=cyl, cones=cones, MaxDeviation_mm=distance,
                            checks=[stats], fallbacks=fallbacks, deviation_s=stats["deviation_s"],
                            boundary_edges=0, non_manifold=0, RepairedDefects=0, clean_s=0.))
    if not records:
        raise ValueError("网格没有可重建的连通组件。")
    info = aggregate(records)
    info.update(InputTriangles=raw, RepairedDefects=mesh.metadata["RepairedDefects"],
                FaceReductionPct=100 * (1 - info["OutputFaces"] / raw),
                boundary_edges=boundary, non_manifold=nonmanifold, clean_s=clean_s)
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
    result = app.SystemService.ExecuteScript(str(SOURCE_DIR), 1, BRIDGE, function, args)
    if not isinstance(result, str) or result.startswith("ERROR|"):
        raise RuntimeError(f"CATIA {function} 失败：{result}")
    return result


def connect():
    from pycatia import catia
    return catia().com_object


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


def convert(source=None, *, app=None, selected=False, per_component=False, mode="auto",
            tolerance=1e-5, safety=.20, repair=True):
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
            built = [("F89_Reconstructed", str(source or "CATProduct"), combined,
                      aggregate([b[3] for b in built]))]
        prepared = []
        for i, (name, path, shape, info) in enumerate(built):
            step = folder / f"F89_{i + 1:03d}.stp"
            before_step = perf_counter()
            write_step(shape, step)
            info.update(SourceFile=path, SourceFormat=Path(path).suffix.lstrip(".").upper() or "CGR",
                        step_s=perf_counter() - before_step, before_step_s=before_step - started)
            prepared.append((name, step, info))
        app = app if app is not None else connect()
        opened = []
        try:
            for name, step, info in prepared:
                payload = [info[key] for key in (
                    "SourceFile", "SourceFormat", "ReconstructionMode", "OutputType",
                    "InputTriangles", "OutputFaces", "FaceReductionPct", "DetectedPlanes",
                    "DetectedCylinders", "MaxDeviation_mm", "DetectedCones", "RepairedDefects",
                    "solids", "surfaces",
                )]
                rows = []
                for tag, group, field in (("CYL", "cylinders", "radius"), ("CONE", "cones", "half_angle_deg")):
                    for feature in info[group]:
                        data = [*feature["center"], *feature["axis"], feature[field], feature["height"]]
                        if tag == "CYL":
                            data.append(feature["arc_deg"])
                        rows.append(tag + " " + " ".join(format(x, ".16g") for x in data))
                features = "\n".join(rows)
                before_import = perf_counter()
                document = invoke(app, "ImportStep", str(step), name, payload, features)
                opened.append(document)
                info.update(document=document, import_s=perf_counter()-before_import, total_s=perf_counter() - started)
        except Exception:
            for document in reversed(opened):
                invoke(app, "CloseResult", document)
            raise
    return [info for _, _, info in prepared]


def main():
    parser = argparse.ArgumentParser(description=f"F89 轻量化数据参数化 {VERSION}")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--file", type=Path)
    inputs.add_argument("--selected", action="store_true")
    parser.add_argument("--mode", choices=["auto", "surface-fit", "facets"], default="auto")
    parser.add_argument("--per-component", action="store_true")
    parser.add_argument("--yes", action="store_true", help="直接运行，适用于批处理")
    parser.add_argument("--from-catia", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--tolerance", type=float, default=1e-5, help="顶点合并容差 (mm)")
    parser.add_argument("--safety", type=float, default=.20, help="允许的正向偏差 (mm)")
    parser.add_argument("--no-repair", action="store_true", help="发现退化片或重复片时报错")
    args = parser.parse_args()
    try:
        app = connect() if args.selected and not args.yes else None
        if not args.yes:
            description = args.file if args.file else "、".join(name for name, _, _ in selection_sources(app))
            if not description:
                raise ValueError("CATProduct 中没有选中的 CGR 组件。")
            print(f"来源 {description}。目标为新建可编辑 CATPart。")
            try:
                tokens = input("转换？[y/N] 可输入 y surface-fit、y facets 或 y per-component：").casefold().split()
                options = set(tokens[1:])
                modes = options & {"auto", "surface-fit", "facets"}
                confirmed = bool(tokens and tokens[0] in {"y", "yes", "是"}
                                 and len(modes) <= 1 and not options - modes - {"per-component"})
                if confirmed:
                    args.per_component |= "per-component" in options
                    args.mode = next(iter(modes), args.mode)
            except (EOFError, KeyboardInterrupt):
                confirmed = False
            if not confirmed:
                print("已取消。")
                return 0
        results = convert(args.file, app=app, selected=args.selected,
                          per_component=args.per_component, mode=args.mode, tolerance=args.tolerance,
                          safety=args.safety, repair=not args.no_repair)
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0
    except Exception as error:
        print(f"F89 转换失败：{error}", file=sys.stderr)
        return 1
    finally:
        if args.from_catia:
            try:
                input("按 Enter 关闭窗口。")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    raise SystemExit(main())
