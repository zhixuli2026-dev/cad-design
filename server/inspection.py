"""Independent STEP inspection of the controlled sample. No driver is used as a measurement."""

from __future__ import annotations

import math
from pathlib import Path

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

# The thresholds refer only to readback of this analytic sample, not manufacturing tolerances.
TOL = 1e-5
PROBES = [(12, -10), (25, -30), (35, -50)]
BORES = [(25, -15), (25, -45)]


def parts(shape, kind):
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def near(x, y):
    return abs(x - y) <= TOL


def coordinates(point):
    return [round(v, 6) for v in (point.X(), point.Y(), point.Z())]


def read_shape(file: Path):
    reader = STEPControl_Reader()
    if reader.ReadFile(str(file)) != IFSelect_RetDone or not reader.TransferRoots():
        raise ValueError("独立读取 STEP 失败")
    shape = reader.OneShape()
    if shape.IsNull():
        raise ValueError("STEP 无实体")
    return shape


def measure(shape, target: float) -> dict:
    """Measure nominal interfaces and hole clearances with surface and ray checks."""
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    bbox = coordinates(box.CornerMin()) + coordinates(box.CornerMax())
    solid_count = sum(1 for _ in parts(shape, TopAbs_SOLID))
    valid = solid_count == 1 and BRepCheck_Analyzer(shape).IsValid()
    envelope = all(near(x, y) for x, y in zip(bbox, [0, -60, -30, 40, 0, 0], strict=True))
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props, 1e-9)
    volume = props.Mass()
    # Cross-section of an L minus a rounded corner, then two full cylinders.
    reference = (34 * target + 180 - (4 - math.pi)) * 60 - 32 * math.pi * target
    cylinders = []
    datum_area = 0
    for native in parts(shape, TopAbs_FACE):
        face = TopoDS.Face(native)
        surface = BRepAdaptor_Surface(face)
        if surface.GetType() == GeomAbs_Plane:
            plane = surface.Plane()
            if near(abs(plane.Axis().Direction().Z()), 1) and near(plane.Location().Z(), 0):
                area = GProp_GProps()
                BRepGProp.SurfaceProperties_s(face, area)
                datum_area += area.Mass()
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surface.Cylinder()
        if not near(abs(cyl.Axis().Direction().Z()), 1):
            continue
        if abs(surface.LastUParameter() - surface.FirstUParameter()) < math.tau - TOL:
            continue
        origin = cyl.Location()
        cylinders.append(
            (
                origin.X(),
                origin.Y(),
                2 * cyl.Radius(),
                abs(surface.LastVParameter() - surface.FirstVParameter()),
            )
        )

    intersector = IntCurvesFace_ShapeIntersector()
    intersector.Load(shape, 1e-7)

    def hits(x, y):
        intersector.Perform(gp_Lin(gp_Pnt(x, y, 5), gp_Dir(0, 0, -1)), 0.0, 45.0)
        if not intersector.IsDone():
            raise ValueError("剖面求交失败")
        return sorted({round(intersector.Pnt(i + 1).Z(), 7) for i in range(intersector.NbPnt())})

    rays = [hits(*position) for position in PROBES]
    datum_ok = all(len(z) == 2 and near(z[1], 0) for z in rays) and near(
        datum_area, 2400 - 32 * math.pi
    )
    thicknesses = [round(z[1] - z[0], 6) for z in rays if len(z) == 2]
    thickness_ok = len(thicknesses) == len(PROBES) and all(near(t, target) for t in thicknesses)

    holes = []
    for x, y in BORES:
        matches = [c for c in cylinders if near(c[0], x) and near(c[1], y)]
        xyr = matches[0] if len(matches) == 1 else None
        obstruction = [
            hits(x + dx, y + dy) for dx, dy in [(0, 0), (2, 0), (-2, 0), (0, 2), (0, -2)]
        ]
        holes.append(
            {
                "center": [round(xyr[0], 6), round(xyr[1], 6)] if xyr else None,
                "diameter": round(xyr[2], 6) if xyr else None,
                "depth": round(xyr[3], 6) if xyr else None,
                "clearRays": sum(not z for z in obstruction),
                "through": bool(
                    xyr and thicknesses and near(xyr[3], thicknesses[0]) and not any(obstruction)
                ),
            }
        )
    checks = {
        "solid": valid,
        "envelope": envelope,
        "mount": datum_ok,
        "thickness": thickness_ok,
        "bores": len(cylinders) == 2
        and all(h["diameter"] is not None and near(h["diameter"], 8) for h in holes),
        "through": all(h["through"] for h in holes),
        "volume": abs(volume - reference) < 0.001,
    }
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "requested": target,
        "samples": thicknesses,
        "mountZ": [z[-1] if z else None for z in rays],
        "mountArea": round(datum_area, 6),
        "holes": holes,
        "volume": round(volume, 6),
        "expectedVolume": round(reference, 6),
        "bounds": [round(v, 6) for v in bbox],
        "solids": solid_count,
    }


def display_mesh(shape, *, classify=None, require_mount=True) -> dict:
    """Keep triangles grouped by actual boundary for exact face selection in the client."""
    mesher = BRepMesh_IncrementalMesh(shape, 0.035, False, 0.16, False)
    if not mesher.IsDone():
        raise ValueError("无法生成三维视图")
    faces = []
    lines = []
    seen = set()
    for index, raw in enumerate(parts(shape, TopAbs_FACE)):
        face = TopoDS.Face(raw)
        surface = BRepAdaptor_Surface(face)
        label = "surface"
        if surface.GetType() == GeomAbs_Plane:
            plane = surface.Plane()
            if near(abs(plane.Axis().Direction().Z()), 1):
                z = plane.Location().Z()
                label = "mount" if near(z, 0) else ("sole" if z > -20 else "back")
        elif surface.GetType() == GeomAbs_Cylinder:
            cyl = surface.Cylinder()
            if near(cyl.Radius(), 4):
                label = "hole1" if near(cyl.Location().Y(), -15) else "hole2"
            else:
                label = "fillet"
        if classify is not None:
            label = classify(surface)
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is None:
            raise ValueError("边界三角化缺失")
        corners = []
        for k in range(1, tri.NbNodes() + 1):
            corners.extend(coordinates(tri.Node(k).Transformed(loc.Transformation())))
        cells = []
        for k in range(1, tri.NbTriangles() + 1):
            i, j, l = tri.Triangle(k).Get()
            if face.Orientation() == TopAbs_REVERSED:
                j, l = l, j
            cells.extend([i - 1, j - 1, l - 1])
        faces.append({"id": index, "role": label, "positions": corners, "indices": cells})
    if require_mount and sum(f["role"] == "mount" for f in faces) != 1:
        raise ValueError("无法唯一识别安装面")
    for native in parts(shape, TopAbs_EDGE):
        curve = BRepAdaptor_Curve(TopoDS.Edge(native))
        poly = GCPnts_QuasiUniformDeflection(curve, 0.024)
        if not poly.IsDone():
            continue
        line = [coordinates(poly.Value(i + 1)) for i in range(poly.NbPoints())]
        key = tuple(tuple(p) for p in line)
        if key in seen or key[::-1] in seen:
            continue
        seen.add(key)
        lines.append(line)
    return {"faces": faces, "edges": lines}
