"""Generate independent OCCT reference solids and binary float32 STL in a scratch directory."""

from pathlib import Path
from math import pi, comb, sqrt, sin, cos
import json, sys
import numpy as np
import trimesh
from OCP.gp import gp_Pnt as P, gp_Ax1, gp_Ax2, gp_Ax3, gp_Dir, gp_Torus, gp_Cylinder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeRevol, BRepPrimAPI_MakeCylinder
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeFace as Face,
    BRepBuilderAPI_MakeEdge as Edge,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_Sewing,
    BRepBuilderAPI_MakeSolid,
)
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse, BRepAlgoAPI_Cut
from OCP.Geom import Geom_BezierSurface, Geom_ToroidalSurface, Geom_CylindricalSurface
from OCP.GC import GC_MakeArcOfCircle
from OCP.BRepLib import BRepLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.TColgp import TColgp_Array2OfPnt
from OCP.TColStd import TColStd_Array2OfReal
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box

Z = gp_Dir(0, 0, 1)


def parts(shape, kind):
    it = TopExp_Explorer(shape, kind)
    while it.More():
        yield it.Current()
        it.Next()


def poly(points):
    b = BRepBuilderAPI_MakePolygon()
    for xyz in points:
        b.Add(P(*xyz))
    b.Close()
    return Face(b.Wire()).Face()


def solid(faces):
    b = BRepBuilderAPI_Sewing(1e-6)
    for f in faces:
        b.Add(f)
    b.Perform()
    assert b.NbFreeEdges() == b.NbMultipleEdges() == 0, (b.NbFreeEdges(), b.NbMultipleEdges())
    s = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(b.SewedShape())).Solid()
    assert BRepLib.OrientClosedSolid_s(s) and BRepCheck_Analyzer(s).IsValid()
    return s


def housing():
    box = BRepPrimAPI_MakeBox(P(-60, -45, 0), 120, 90, 8).Shape()
    blend = BRepFilletAPI_MakeFillet(box)
    for e in parts(box, TopAbs_EDGE):
        if not blend.Contour(TopoDS.Edge_s(e)):
            blend.Add(2.5, TopoDS.Edge_s(e))
    body = blend.Shape()
    poles = TColgp_Array2OfPnt(1, 3, 1, 3)
    for i, x in enumerate((-40, 0, 40), 1):
        for j, y in enumerate((-34, 0, 34), 1):
            poles.SetValue(i, j, P(x, y, 21 + (32 if i == j == 2 else 0)))
    roof = Geom_BezierSurface(poles)
    rect = lambda x, y, z: [(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    base, top = rect(41.4, 35.4, 7), rect(40, 34, 21)
    walls = [poly([base[i - 1], base[i], top[i], top[i - 1]]) for i in range(4)]
    dome = solid([poly(base), *walls, Face(roof, 1e-7).Face()])
    body = BRepAlgoAPI_Fuse(body, dome).Shape()
    body = BRepAlgoAPI_Cut(body, BRepPrimAPI_MakeBox(P(-36, -30, -1), 72, 60, 18).Shape()).Shape()
    for x, y in [(-49.5, -26), (49.5, 26), (-49.5, 26), (49.5, -26)]:
        point = lambda r, z: P(x + r, y, z)
        w = BRepBuilderAPI_MakeWire()
        path = [(0, 7), (7.5, 7), (7.5, 8)]
        for a, b in zip(path, path[1:]):
            w.Add(Edge(point(*a), point(*b)).Edge())
        arc = GC_MakeArcOfCircle(point(7.5, 8), point(7.5 - sqrt(2), 10 - sqrt(2)), point(5.5, 10)).Value()
        w.Add(Edge(arc).Edge())
        path = [(5.5, 10), (5.5, 15), (0, 15), (0, 7)]
        for a, b in zip(path, path[1:]):
            w.Add(Edge(point(*a), point(*b)).Edge())
        boss = BRepPrimAPI_MakeRevol(Face(w.Wire()).Face(), gp_Ax1(P(x, y, 0), Z)).Shape()
        body = BRepAlgoAPI_Fuse(body, boss).Shape()
        bore = BRepPrimAPI_MakeCylinder(gp_Ax2(P(x, y, -1), Z), 3.1, 18).Shape()
        body = BRepAlgoAPI_Cut(body, bore).Shape()
    assert BRepCheck_Analyzer(body).IsValid()
    BRepMesh_IncrementalMesh(body, 0.065, False, 0.32, False)
    triangles = []
    for f in parts(body, TopAbs_FACE):
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(TopoDS.Face_s(f), loc)
        nodes = np.array(
            [tri.Node(i + 1).Transformed(loc.Transformation()).Coord() for i in range(tri.NbNodes())]
        )
        faces = np.array([tri.Triangle(i + 1).Get() for i in range(tri.NbTriangles())]) - 1
        if f.Orientation() == TopAbs_REVERSED:
            faces = faces[:, ::-1]
        triangles.extend(nodes[faces])
    return body, triangles


def saddle(a, b, z, amp, quarter):
    # Exact homogeneous rational Bezier annulus. tan(theta/2)=s, r=a+(b-a)t.
    # z=z0+4 amp t(1-t) cos(2 theta); no polygonal reference geometry.
    def bern(n):
        return np.array(
            [[comb(n, i) * u**i * (1 - u) ** (n - i) for i in range(n + 1)] for u in np.linspace(0, 1, n + 1)]
        )

    h = np.zeros((5, 3, 4))
    for i, s in enumerate(np.linspace(0, 1, 5)):
        d = 1 + s * s
        x, y = (1 - s * s) / d, 2 * s / d
        for _ in range(quarter):
            x, y = -y, x
        for j, t in enumerate([0, 0.5, 1]):
            r = a + (b - a) * t
            h[i, j] = np.array([r * x, r * y, z + amp * 4 * t * (1 - t) * (x * x - y * y), 1]) * d * d
    control = np.einsum("ij,jkp,lk->ilp", np.linalg.inv(bern(4)), h, np.linalg.inv(bern(2)))
    poles, weights = TColgp_Array2OfPnt(1, 5, 1, 3), TColStd_Array2OfReal(1, 5, 1, 3)
    for i, j in np.ndindex(5, 3):
        q = control[i, j]
        poles.SetValue(i + 1, j + 1, P(*(q[:3] / q[3])))
        weights.SetValue(i + 1, j + 1, q[3])
    return Geom_BezierSurface(poles, weights)


def gasket():
    faces, triangles = [], []

    def band(surface, u, v):
        face = Face(surface, float(u[0]), float(u[-1]), float(v[0]), float(v[-1]), 1e-7).Face()
        faces.append(face)
        grid = np.array([[surface.Value(i, j).Coord() for j in v] for i in u])
        for i, j in np.ndindex(len(u) - 1, len(v) - 1):
            quad = grid[[i, i + 1, i + 1, i], [j, j, j + 1, j + 1]]
            if (i + j) % 2:
                quad = np.roll(quad, 1, axis=0)
            triangles.extend(quad[[[0, 1, 2], [0, 2, 3]]])

    ax = lambda z: gp_Ax3(P(0, 0, z), Z)
    # Tighter spacing near the wave extrema and the ends of the rounds.
    u = np.linspace(0, 2 * pi, 81)
    u += 0.022 * np.sin(4 * u)
    for q in range(4):
        s = np.tan((u[20 * q : 20 * q + 21] - q * pi / 2) / 2)
        s[0], s[-1] = 0, 1
        for a, b, z, h in [(19.5, 39, 8, 2.1), (19.5, 43.5, 0, 2.25)]:
            band(saddle(a, b, z, h, q), s, 0.5 - 0.5 * np.cos(np.linspace(0, pi, 9)))
    for R, z, start, end in [
        (19.5, 1.5, pi, 1.5 * pi),
        (19.5, 6.5, pi / 2, pi),
        (43.5, 1.5, -pi / 2, 0),
        (43.5, 6.5, 0, pi / 2),
        (41.25, 8, 0, pi),
    ]:
        r = 2.25 if z == 8 else 1.5
        band(Geom_ToroidalSurface(gp_Torus(ax(z), R, r)), u, np.linspace(start, end, 7 if z == 8 else 4))
    for R in [18, 45]:
        band(Geom_CylindricalSurface(gp_Cylinder(ax(0), R)), u, [1.5, 6.5])
    return solid(faces), triangles


def generate(root):
    root.mkdir(parents=True, exist_ok=True)
    for name, fn in [("DieCastHousing", housing), ("RubberGasket", gasket)]:
        shape, tri = fn()
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, props, 1.0e-9)
        bounds = Bnd_Box()
        BRepBndLib.AddOptimal_s(shape, bounds, False, False)
        xyz = np.asarray(tri).reshape(-1, 3)
        xyz[abs(xyz) < 1.0e-10] = 0.0
        m = trimesh.Trimesh(xyz.astype("f4"), np.arange(len(xyz)).reshape(-1, 3))
        m.update_faces(m.nondegenerate_faces())
        edges = {}
        adj = [[] for _ in m.faces]
        for i, (a, b, c) in enumerate(m.faces):
            for j, k in [(a, b), (b, c), (c, a)]:
                key = min(j, k), max(j, k)
                if key in edges:
                    prev, rev = edges.pop(key)
                    adj[prev].append((i, rev == (j < k)))
                    adj[i].append((prev, rev == (j < k)))
                else:
                    edges[key] = (i, j < k)
        queue = [0]
        flips = {0: False}
        for i in queue:
            for j, reverse in adj[i]:
                if j not in flips:
                    flips[j] = flips[i] ^ reverse
                    queue.append(j)
        mask = [i for i, v in flips.items() if v]
        if mask:
            m.faces[mask] = m.faces[mask, ::-1]
        if m.volume < 0:
            m.invert()
        assert m.is_volume
        p = root / ("F89_" + name + ".stl")
        m.export(p)
        truth = dict(
            name=p.name,
            volume=props.Mass(),
            bbox=bounds.Get(),
            triangles=len(m.faces),
            mesh_volume=float(m.volume),
            faces=len(list(parts(shape, TopAbs_FACE))),
        )
        print(truth, flush=True)
        p.with_suffix(".json").write_text(json.dumps(truth, indent=2))


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
