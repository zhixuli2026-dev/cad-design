"""Read the exchange solid without relying on the SolidCraft sketch or tessellation."""

import math

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS

from .assembly import bounds, relation
from .inspection import coordinates, near, parts

ORIGIN = (0, 14, 30)
ENVELOPES = {
    "base": [[-36, -24, 20], [36, 24, 30]],
    "head": [[19, -6, 60], [31, 6, 76]],
    "obstacle": [[-4, -9, 90], [4, 9, 94]],
}


def seat_role(surface):
    if surface.GetType() == GeomAbs_Cylinder:
        return "hole1" if surface.Cylinder().Location().X() < 0 else "hole2"
    if surface.GetType() == GeomAbs_Plane:
        p = surface.Plane()
        n = p.Axis().Direction()
        if near(abs(n.Z()), 1) and near(p.Location().Z(), 0):
            return "mount"
        if abs(n.X()) > 0.1 and abs(n.Z()) > 0.1:
            return "slope"
    return "surface"


def translated(shape, offset):
    tf = gp_Trsf()
    tf.SetTranslation(gp_Vec(*offset))
    return BRepBuilderAPI_Transform(shape, tf, False).Shape()


def path(shape, d, z):
    placed = translated(shape, ORIGIN)
    obstacles = {
        k: BRepPrimAPI_MakeBox(gp_Pnt(*a), gp_Pnt(*b)).Shape() for k, (a, b) in ENVELOPES.items()
    }
    samples = []
    for lift in (0, 1, 16, 32, 48, 64):
        shaft = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0, -36, z + lift), gp_Dir(0, 1, 0)), d / 2, 72
        ).Shape()
        samples.append(
            {
                "lift": lift,
                "seat": relation(shaft, placed),
                "head": relation(shaft, obstacles["head"]),
                "obstacle": relation(shaft, obstacles["obstacle"]),
            }
        )
    changeover = []
    for dy, dz in ((0, 0), (0, 4), (-24, 4), (-48, 4)):
        seat = translated(placed, (0, dy, dz))
        changeover.append(
            {
                "dy": dy,
                "dz": dz,
                "base": relation(seat, obstacles["base"]),
                "head": relation(seat, obstacles["head"]),
            }
        )
    return {
        "envelopes": ENVELOPES,
        "shaftLength": 72,
        "shaftZ": z,
        "samples": samples,
        "changeover": changeover,
    }


def measure_seat(shape, d, angle, height):
    box = bounds(shape)
    bounds_mm = coordinates(box.CornerMin()) + coordinates(box.CornerMax())
    bore = []
    slopes = []
    mount_area = 0
    for raw in parts(shape, TopAbs_FACE):
        face = TopoDS.Face(raw)
        a = BRepAdaptor_Surface(face)
        role = seat_role(a)
        if role.startswith("hole"):
            c = a.Cylinder()
            point = c.Location()
            bore.append(
                (
                    point.X(),
                    point.Y(),
                    2 * c.Radius(),
                    abs(a.LastVParameter() - a.FirstVParameter()),
                    abs(c.Axis().Direction().Z()),
                    abs(a.LastUParameter() - a.FirstUParameter()),
                )
            )
        elif role == "mount":
            area = GProp_GProps()
            BRepGProp.SurfaceProperties_s(face, area)
            mount_area += area.Mass()
        elif role == "slope":
            loc = a.Plane().Location()
            n = a.Plane().Axis().Direction()
            k = -n.X() / n.Z()
            region = bounds(face)
            slopes.append(
                (
                    k,
                    loc.Z() - k * loc.X() + ORIGIN[2],
                    n.Y(),
                    *coordinates(region.CornerMin())[:2],
                    *coordinates(region.CornerMax())[:2],
                )
            )
    probe = IntCurvesFace_ShapeIntersector()
    probe.Load(shape, 1e-7)

    def hits(x):
        probe.Perform(gp_Lin(gp_Pnt(x, -14, 50), gp_Dir(0, 0, -1)), 0.0, 55.0)
        if not probe.IsDone():
            raise ValueError("安装孔检查未收敛")
        return probe.NbPnt()

    checks = {
        "singleSolid": sum(1 for _ in parts(shape, TopAbs_SOLID)) == 1
        and BRepCheck_Analyzer(shape).IsValid(),
        "interface": all(
            near(x, y) for x, y in zip(bounds_mm[:5], [-30, -28, 0, 30, 0], strict=True)
        )
        and near(mount_area, 60 * 28 - 2 * math.pi * 3.3**2),
        "throughHoles": len(bore) == 2
        and all(
            all(near(x, y) for x, y in zip(b, (center, -14, 6.6, 6, 1, math.tau), strict=True))
            and hits(center) == 0
            for b, center in zip(sorted(bore), (-23, 23), strict=True)
        ),
        "planes": len(slopes) == 2,
    }
    report = {
        "checks": checks,
        "ok": False,
        "diameter": d,
        "bounds": bounds_mm,
        "mountArea": mount_area,
        "bores": sorted(bore),
        "translation": ORIGIN,
    }
    if not all(checks.values()):
        return report
    left, right = sorted(slopes)
    measured = 180 - math.degrees(math.atan(right[0]) - math.atan(left[0]))
    root = (left[1] + right[1]) / 2
    checks.update(
        mirror=near(left[0], -right[0])
        and near(left[1], right[1])
        and near(left[2], 0)
        and near(right[2], 0),
        angle=near(measured, angle),
        height=near(root, height),
        span=all(
            near(a, b)
            for a, b in zip(left[3:] + right[3:], (-14, -28, -2, 0, 2, -28, 14, 0), strict=True)
        ),
    )
    report.update(angle=round(measured, 7), height=round(root, 7))
    if not all(checks.values()):
        return report
    z = root + d * math.hypot(1, right[0]) / 2
    study = path(shape, d, z)
    rows = study["samples"]
    checks.update(
        seated=rows[0]["seat"]["status"] == "contact"
        and all(r["seat"]["status"] == "separate" for r in rows[1:]),
        head=all(r["head"]["status"] == "separate" for r in rows),
        changeover=all(
            r["head"]["status"] == "separate"
            and r["base"]["status"] == ("separate" if i else "contact")
            for i, r in enumerate(study["changeover"])
        ),
    )
    report.update(study=study, ok=all(checks.values()))
    return report
