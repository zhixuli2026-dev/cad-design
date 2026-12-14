"""Extract bounded face references in the isolated OCCT worker. The display mesh is not a datum."""

from math import isfinite
from pathlib import Path

from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import GeomAbs_Line, GeomAbs_Plane
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
from OCP.TopoDS import TopoDS

from .engine import digest, encoded
from .incoming_check import extent, read_part, require
from .inspection import display_mesh, parts
from .route import volume


def coords(v):
    return [round(x, 10) + 0.0 for x in v.Coord()]


def catalog(s, sha, *, assembly=False):
    planes = []
    count = 0
    edges = {}
    total = 0
    simple = not assembly
    for count, raw in enumerate(parts(s, TopAbs_FACE), 1):
        f = TopoDS.Face(raw)
        a = BRepAdaptor_Surface(f)
        if a.GetType() != GeomAbs_Plane:
            simple = False
            continue
        n = coords(a.Plane().Axis().Direction())
        if f.Orientation() == TopAbs_REVERSED:
            n = [-x + 0.0 for x in n]
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(f, g)
        area = round(g.Mass(), 8)
        require(isfinite(area) and area > 1e-9, "存在退化基准面")
        planes.append({"id": count, "n": n, "center": coords(g.CentreOfMass()), "area": area})
        if simple:
            lines = []
            for edge in parts(f, TopAbs_EDGE):
                c = BRepAdaptor_Curve(TopoDS.Edge(edge))
                total += 1
                if c.GetType() != GeomAbs_Line or total > 128:
                    simple = False
                    break
                lines.append([coords(c.Value(t)) for t in (c.FirstParameter(), c.LastParameter())])
            edges[str(count)] = lines
    require(1 <= len(planes) <= 24, "请选有 1 至 24 个有效平面的单件，复杂曲面件仍可手填")
    return {
        "sha256": sha,
        "planes": planes,
        "count": count,
        "bounds": extent(s),
        "volume": round(volume(s), 8),
        "edges": edges if simple else {},
    }


def scan(job):
    path = Path("boundary.step")
    raw = path.read_bytes()
    sha = digest(raw)
    require(sha == job["datum"], "来件摘要不匹配")
    s, _ = read_part(path, raw)
    bounds = extent(s)
    require(
        0 < min(bounds[i + 3] - bounds[i] for i in range(3))
        and max(bounds[i + 3] - bounds[i] for i in range(3)) <= 500
        and max(map(abs, bounds)) <= 2000
        and volume(s) > 1e-6,
        "请核对原件范围、体积与单位",
    )
    info = catalog(s, sha)
    body = display_mesh(s, classify=lambda _: "surface", require_mount=False)
    require(0 < sum(len(f["indices"]) // 3 for f in body["faces"]) <= 80000, "几何显示超限")
    return {"basis": digest(encoded(job)), "part": info, "mesh": body}
