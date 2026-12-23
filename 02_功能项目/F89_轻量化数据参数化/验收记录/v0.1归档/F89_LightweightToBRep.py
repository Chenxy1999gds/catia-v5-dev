"""Reconstruct editable CATIA solids and surfaces from lightweight geometry."""

from __future__ import annotations

VERSION = "v0.1"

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


def clean_mesh(mesh, tolerance=1e-5):
    points = mesh.vertices
    if not len(points) or not np.isfinite(points).all() or tolerance <= 0:
        raise ValueError("网格为空、坐标无效或顶点容差无效。")
    unique, inverse = np.unique(points, axis=0, return_inverse=True)
    parents = np.arange(len(unique))

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for a, b in cKDTree(unique).query_pairs(tolerance, output_type="ndarray"):
        parents[root(b)] = root(a)
    indices = np.fromiter((root(i) for i in range(len(unique))), dtype=int)
    result = trimesh.Trimesh(unique, indices[inverse[mesh.faces]], process=False)
    result.update_faces(result.nondegenerate_faces(height=tolerance) & result.unique_faces())
    result.remove_unreferenced_vertices()
    if not len(result.faces):
        raise ValueError("清洗后没有有效三角面，输入网格为空或完全退化。")
    trimesh.repair.fix_normals(result, multibody=True)
    counts = np.bincount(result.edges_unique_inverse)
    return result, int(np.sum(counts == 1)), int(np.sum(counts > 2))


@dataclass
class Cylinder:
    center: list
    axis: list
    radius: float
    height: float


def planar_regions(mesh, min_faces=1):
    normals = mesh.face_normals
    adjacency = [[] for _ in mesh.faces]
    for a, b in mesh.face_adjacency:
        if normals[a] @ normals[b] >= np.cos(np.deg2rad(1)):
            adjacency[a].append(b)
            adjacency[b].append(a)
    seen = set()
    planes, remainder = [], set()
    for start in range(len(mesh.faces)):
        if start in seen:
            continue
        origin = mesh.triangles[start, 0]
        normal = normals[start]
        region, queue = [start], [start]
        seen.add(start)
        while queue:
            for neighbor in adjacency[queue.pop()]:
                if (neighbor not in seen and normal @ normals[neighbor] >= np.cos(np.deg2rad(1))
                        and np.max(np.abs((mesh.triangles[neighbor] - origin) @ normal)) <= .02):
                    seen.add(neighbor)
                    region.append(neighbor)
                    queue.append(neighbor)
        points = mesh.vertices[np.unique(mesh.faces[region])]
        if len(region) >= min_faces:
            center = points.mean(axis=0)
            _, _, axes = np.linalg.svd(points - center, full_matrices=False)
            fitted = axes[-1] * np.sign(axes[-1] @ normal)
            planes.append((region, center, fitted))
        else:
            remainder.update(region)
    return planes, remainder


def fit_cylinder(mesh, region):
    normals = mesh.face_normals[region]
    _, _, axes = np.linalg.svd(normals, full_matrices=False)
    if len(axes) < 3:
        return None
    x, y, axis = axes
    if np.max(np.abs(normals @ axis)) > np.sin(np.deg2rad(3)):
        return None
    vertices = mesh.vertices[np.unique(mesh.faces[region])]
    origin = vertices.mean(axis=0)
    xy = (vertices - origin) @ np.stack((x, y)).T
    target = np.sum(xy * xy, axis=1)
    result, _, rank, _ = np.linalg.lstsq(np.column_stack((2 * xy, np.ones(len(xy)))), target, rcond=None)
    if rank != 3:
        return None
    guess = result[:2]
    residual = lambda p: np.linalg.norm(xy - p[:2], axis=1) - p[2]
    fit = least_squares(residual, [*guess, np.mean(np.linalg.norm(xy - guess, axis=1))]).x
    if fit[2] <= 0 or np.max(np.abs(residual(fit))) > .05:
        return None
    radial = (mesh.triangles_center[region] - origin) @ np.stack((x, y)).T - fit[:2]
    radial_length = np.linalg.norm(radial, axis=1)
    if np.any(radial_length <= 1e-12):
        return None
    radial /= radial_length[:, None]
    normal_2d = normals @ np.stack((x, y)).T
    if np.min(np.abs(np.sum(radial * normal_2d, axis=1))) < np.cos(np.deg2rad(3)):
        return None
    angles = np.sort(np.arctan2(radial[:, 1], radial[:, 0]))
    span = 2 * np.pi - np.max(np.diff(np.r_[angles, angles[0] + 2 * np.pi]))
    if span < np.deg2rad(30):
        return None
    heights = (vertices - origin) @ axis
    center = origin + fit[0] * x + fit[1] * y + heights.min() * axis
    return Cylinder(center.tolist(), axis.tolist(), float(fit[2]), float(np.ptp(heights)))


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


def plane_face(mesh, region, center, normal, cylinders):
    loops = boundary_loops(mesh.faces[region])
    if not loops:
        raise ValueError("平面没有边界。")
    points = [mesh.vertices[ring] for ring in loops]
    signed_area = lambda p: np.cross(p - center, np.roll(p - center, -1, axis=0)).sum(axis=0) @ normal
    points.sort(key=lambda p: abs(signed_area(p)), reverse=True)
    wires = []
    for ring in points:
        projected = ring - ((ring - center) @ normal)[:, None] * normal
        for cyl in cylinders:
            axis = np.asarray(cyl.axis)
            if abs(axis @ normal) < .9999 or len(ring) < 6:
                continue
            base = np.asarray(cyl.center)
            station = (center - base) @ normal / (axis @ normal)
            circular_center = base + station * axis
            error = np.abs(np.linalg.norm(projected - circular_center, axis=1) - cyl.radius)
            angles = np.sort(np.arctan2(*((projected - circular_center) @ np.linalg.svd(axis[None, :])[2][1:].T).T))
            gap = np.max(np.diff(np.r_[angles, angles[0] + 2 * np.pi]))
            if error.max() < .05 and gap < np.pi / 2 and min(abs(station), abs(station - cyl.height)) < .02:
                direction = normal * np.sign(signed_area(ring))
                circle = gp_Circ(gp_Ax2(gp_Pnt(*circular_center), gp_Dir(*direction)), cyl.radius)
                wires.append(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circle).Edge()).Wire())
                break
        else:
            wires.append(polygon_wire(projected))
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
    sewing = BRepBuilderAPI_Sewing(2e-5)
    for face in faces:
        sewing.Add(face)
    sewing.Perform()
    shape = sewing.SewedShape()
    if shape.IsNull() or sewing.NbMultipleEdges():
        raise ValueError("缝合失败或出现多重边。")
    if solid:
        shells = list(subshapes(shape, TopAbs_SHELL))
        if sewing.NbFreeEdges() or len(shells) != 1:
            raise ValueError("水密网格未能生成单个闭合壳。")
        shell = TopoDS.Shell_s(shells[0])
        if not BRep_Tool.IsClosed_s(shell):
            raise ValueError("B-Rep 壳未闭合。")
        result = BRepBuilderAPI_MakeSolid(shell).Solid()
        if not BRepLib.OrientClosedSolid_s(result):
            raise ValueError("无法确定实体方向。")
        shape = result
    fixer = ShapeFix_Shape(shape)
    fixer.Perform()
    return fixer.Shape()


def analytic(mesh, planes, fitted, solid):
    cylinders, faces = [], []
    for region, candidate in fitted:
        if len(boundary_loops(mesh.faces[region])) != 2:
            raise ValueError("圆柱侧面不是两个完整圆环。")
        cylinders.append(candidate)
        axis = gp_Ax3(gp_Pnt(*candidate.center), gp_Dir(*candidate.axis))
        surface = gp_Cylinder(axis, candidate.radius)
        faces.append(BRepBuilderAPI_MakeFace(surface, 0., 2 * np.pi, 0., candidate.height).Face())
    faces.extend(plane_face(mesh, region, center, normal, cylinders) for region, center, normal in planes)
    return sew(faces, solid)


def triangle_face(points):
    return BRepBuilderAPI_MakeFace(polygon_wire(points), True).Face()


def facet_shape(mesh, solid):
    shape = sew((triangle_face(points) for points in mesh.triangles), solid)
    unify = ShapeUpgrade_UnifySameDomain(shape, True, True, False)
    unify.Build()
    return unify.Shape()


def fit_surface(mesh):
    """Fit a height field to a single open patch using planar UV coordinates."""
    rings = boundary_loops(mesh.faces)
    if len(rings) != 1:
        raise ValueError("曲面拟合要求一条闭合外轮廓。")
    origin = mesh.vertices.mean(axis=0)
    centered = mesh.vertices - origin
    _, _, axes = np.linalg.svd(centered, full_matrices=False)
    if np.linalg.det(axes) < 0:
        axes[2] *= -1
    uvz = centered @ axes.T
    low, high = uvz[:, :2].min(axis=0), uvz[:, :2].max(axis=0)
    u, v = [np.linspace(a, b, 21) for a, b in zip(low, high)]
    sites = np.array(np.meshgrid(u, v, indexing="ij")).reshape(2, -1).T
    # Resample smooth local height rather than interpolating tessellation edges.
    # A quadratic trend preserves gently curved regions between original rows.
    height = RBFInterpolator(
        uvz[:, :2], uvz[:, 2], neighbors=min(40, len(uvz)), degree=2, smoothing=1e-5
    )(sites)
    grid = TColStd_Array2OfReal(1, len(u), 1, len(v))
    for i, row in enumerate(height.reshape(len(u), len(v)), 1):
        for j, z in enumerate(row, 1):
            grid.SetValue(i, j, float(z))
    surface = GeomAPI_PointsToBSplineSurface(
        grid, u[0], u[1] - u[0], v[0], v[1] - v[0], 3, 3
    ).Surface()
    tol = 1e-6
    ring_uv = uvz[rings[0], :2]
    # Keep a rectangular domain intact. For other outlines construct p-curves
    # in the fitted height field so the trim remains on the surface.
    uv_cross = np.cross(
        np.column_stack((ring_uv, np.zeros(len(ring_uv)))),
        np.column_stack((np.roll(ring_uv, -1, axis=0), np.zeros(len(ring_uv)))),
    )
    area = abs(uv_cross[:, 2].sum()) / 2
    if abs(np.prod(high - low) - area) < tol:
        face = BRepBuilderAPI_MakeFace(surface, tol).Face()
    else:
        from OCP.GCE2d import GCE2d_MakeSegment
        from OCP.gp import gp_Pnt2d

        wire = BRepBuilderAPI_MakeWire()
        for a, b in zip(ring_uv, np.roll(ring_uv, -1, axis=0)):
            segment = GCE2d_MakeSegment(gp_Pnt2d(*a), gp_Pnt2d(*b)).Value()
            wire.Add(BRepBuilderAPI_MakeEdge(segment, surface).Edge())
        face = BRepBuilderAPI_MakeFace(surface, wire.Wire(), True).Face()
        BRepLib.BuildCurves3d_s(face)
    from OCP.gp import gp_Trsf

    placement = gp_Trsf()
    matrix = axes.T
    placement.SetValues(*(np.column_stack((matrix, origin)).ravel()))
    return face.Moved(__import__("OCP.TopLoc", fromlist=["TopLoc_Location"]).TopLoc_Location(placement))


def deviation(shape, vertices):
    # Measure against faces/shells, since distance to a solid is zero for interior points.
    faces = list(subshapes(shape, TopAbs_FACE))
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound

    compound, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(compound)
    for face in faces:
        builder.Add(compound, face)
    distance = BRepExtrema_DistShapeShape()
    distance.LoadS2(compound)
    smooth = []
    for item in faces:
        face = TopoDS.Face_s(item)
        surface = BRep_Tool.Surface_s(face)
        if surface.DynamicType().Name() == "Geom_BSplineSurface":
            smooth.append((face, surface, BRepTools.UVBounds_s(face)))
    maximum = 0.
    for vertex in vertices:
        point = gp_Pnt(*vertex)
        distance.LoadS1(BRepBuilderAPI_MakeVertex(point).Vertex())
        if not distance.Perform() or not distance.IsDone():
            raise ValueError("无法计算顶点到 B-Rep 面的距离。")
        minimum = distance.Value()
        # OCC's shape-distance gradient search can miss interior spline extrema.
        for face, surface, bounds in smooth:
            projected = GeomAPI_ProjectPointOnSurf(point, surface, *bounds, 1e-7, Extrema_ExtAlgo_Tree)
            for i in range(1, projected.NbPoints() + 1):
                u, v = projected.Parameters(i)
                classifier = BRepClass_FaceClassifier(face, gp_Pnt2d(u, v), 1e-7)
                if classifier.State() in (TopAbs_IN, TopAbs_ON):
                    minimum = min(minimum, projected.Distance(i))
        maximum = max(maximum, minimum)
    return maximum


def reconstruct(mesh, mode="auto", tolerance=1e-5, safety=.20):
    input_triangles = len(mesh.faces)
    mesh, boundary, nonmanifold = clean_mesh(mesh, tolerance)
    solid = boundary == 0 and nonmanifold == 0
    if nonmanifold:
        raise ValueError(f"网格有 {nonmanifold} 条非流形边，请先修复。")
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound

    compound, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(compound)
    modes, all_cylinders, fallbacks = [], [], []
    all_planes = 0
    maximum = 0.
    chunks = mesh.split(only_watertight=False, repair=False)
    for chunk in chunks:
        chunk_solid = chunk.is_watertight
        planes, remainder = planar_regions(chunk, min_faces=3)
        fitted = []
        cylinder_faces = set()
        for region in trimesh.graph.connected_components(chunk.face_adjacency, nodes=np.asarray(sorted(remainder), dtype=int)):
            fit = fit_cylinder(chunk, region)
            if fit:
                fitted.append((region, fit))
                cylinder_faces.update(region)
        coverage = sum(chunk.area_faces[items].sum() for items, _, _ in planes) / chunk.area
        all_regions, _ = planar_regions(chunk)
        planes = [item for item in all_regions if not cylinder_faces.intersection(item[0])]
        candidates = []
        if mode != "facets":
            if not chunk_solid and (mode == "surface-fit" or coverage < .45):
                candidates.append(("nurbs_fit", lambda: fit_surface(chunk), min(.10, safety)))
            if mode != "surface-fit" and (chunk_solid or coverage >= .45 or fitted):
                candidates.append(("analytic_brep", lambda: analytic(chunk, planes, fitted, chunk_solid), safety))
        candidates.append(("unified_facet_brep", lambda: facet_shape(chunk, chunk_solid), safety))
        for selected, make, limit in candidates:
            try:
                shape = make()
                if not BRepCheck_Analyzer(shape).IsValid():
                    raise ValueError("B-Rep 拓扑校验失败。")
                distance = deviation(shape, chunk.vertices)
                if distance > limit:
                    raise ValueError(f"顶点最大偏差 {distance:.6f} mm 超过 {limit:.3f} mm。")
                break
            except (RuntimeError, ValueError) as error:
                if selected == "unified_facet_brep":
                    raise ValueError(f"B-Rep 重建失败：{error}") from error
                fallbacks.append(f"{selected}: {error}")
        builder.Add(compound, shape)
        modes.append(selected)
        all_cylinders.extend(cyl for _, cyl in fitted)
        all_planes += sum(len(region) >= 2 for region, _, _ in planes)
        maximum = max(maximum, distance)

    if not modes:
        raise ValueError("网格没有可重建的连通组件。")
    modes = list(dict.fromkeys(modes))
    result = shape if len(chunks) == 1 else compound
    output_faces = sum(1 for _ in subshapes(result, TopAbs_FACE))
    return result, {
        "ReconstructionMode": "+".join(modes), "OutputType": "Solid" if solid else "Surface",
        "InputTriangles": input_triangles, "OutputFaces": output_faces,
        "FaceReductionPct": 100 * (1 - output_faces / input_triangles),
        "DetectedPlanes": all_planes, "DetectedCylinders": len(all_cylinders),
        "MaxDeviation_mm": maximum, "boundary_edges": boundary, "non_manifold": nonmanifold,
        "cylinders": [asdict(c) for c in all_cylinders], "fallbacks": fallbacks,
    }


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
            tolerance=1e-5, safety=.20):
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
        if not per_component:
            groups = [("F89_Reconstructed", str(source or "CATProduct"),
                       [mesh for _, _, meshes in groups for mesh in meshes])]
        prepared = []
        for i, (name, path, meshes) in enumerate(groups):
            shape, info = reconstruct(trimesh.util.concatenate(meshes), mode, tolerance, safety)
            step = folder / f"F89_{i + 1:03d}.stp"
            write_step(shape, step)
            info.update(SourceFile=path, SourceFormat=Path(path).suffix.lstrip(".").upper() or "CGR")
            prepared.append((name, step, info))
        app = app if app is not None else connect()
        opened = []
        try:
            for name, step, info in prepared:
                payload = [info[key] for key in (
                    "SourceFile", "SourceFormat", "ReconstructionMode", "OutputType",
                    "InputTriangles", "OutputFaces", "FaceReductionPct", "DetectedPlanes",
                    "DetectedCylinders", "MaxDeviation_mm",
                )]
                features = "\n".join(" ".join(format(x, ".16g") for x in
                                     [*c["center"], *c["axis"], c["radius"]]) for c in info["cylinders"])
                document = invoke(app, "ImportStep", str(step), name, payload, features)
                opened.append(document)
                info.update(document=document, total_s=perf_counter() - started)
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
    args = parser.parse_args()
    try:
        app = connect() if args.selected and not args.yes else None
        if not args.yes:
            description = args.file if args.file else "、".join(name for name, _, _ in selection_sources(app))
            if not description:
                raise ValueError("CATProduct 中没有选中的 CGR 组件。")
            print(f"来源 {description}。目标为新建可编辑 CATPart。")
            try:
                confirmed = input("转换？[y/N] ").strip().casefold() in {"y", "yes", "是"}
            except (EOFError, KeyboardInterrupt):
                confirmed = False
            if not confirmed:
                print("已取消。")
                return 0
        results = convert(args.file, app=app, selected=args.selected,
                          per_component=args.per_component, mode=args.mode)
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
