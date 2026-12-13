"""Independent readback of a carrier against a verified head and the seated station."""

import math
from itertools import pairwise
from pathlib import Path

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Trsf
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS

from .assembly import relation
from .engine import digest, encoded
from .incoming_check import extent, hardware, measure, read_part, require, segment
from .inspection import display_mesh, parts
from .route import volume
from .sight_check import channel, first_hit


def faces(shape):
    for item in parts(shape, TopAbs_FACE):
        face = TopoDS.Face(item)
        yield face, BRepAdaptor_Surface(face)


def bore(shape):
    holes = [(extent(f), s.Cylinder()) for f, s in faces(shape) if s.GetType() == GeomAbs_Cylinder]
    require(len(holes) == 1, "安装孔数量不符")
    box, c = holes[0]
    p = c.Location()
    require(
        abs(c.Radius() - 2.5) < 1e-7
        and abs(p.Y()) < 1e-7
        and abs(p.Z() - 67) < 1e-7
        and abs(abs(c.Axis().Direction().X()) - 1) < 1e-9,
        "孔轴与工位依据不符",
    )
    return box


def patch(a, b, axis, level):
    def plane_faces(shape):
        for face, s in faces(shape):
            if s.GetType() != GeomAbs_Plane:
                continue
            p = s.Plane()
            if (
                abs(p.Location().Coord(axis) - level) < 1e-7
                and abs(p.Axis().Direction().Coord(axis)) > 1 - 1e-9
            ):
                yield face

    total = 0
    for x in plane_faces(a):
        for y in plane_faces(b):
            common = BRepAlgoAPI_Common(x, y)
            require(common.IsDone() and not common.Shape().IsNull(), "无法核实安装面")
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(common.Shape(), props)
            total += props.Mass()
    return total


def evaluate_carrier(job):
    spec = job["carrier"]
    wall, toe = spec["wall"], spec["toe"]
    pose = job["pose"]
    face = pose["x"] + 6
    path = Path("carrier.step")
    raw = path.read_bytes()
    require(digest(raw) == spec["stepSha"], "安装件交换文件已改变")
    local, count = read_part(path, raw)
    size = extent(local)
    require(
        all(abs(a - b) < 1e-6 for a, b in zip(size, [0, -16, 0, wall + toe, 0, 46], strict=True)),
        "安装件外形不符合尺寸",
    )
    # Local +X points inward, the upper face of the base is the height datum.
    xf = gp_Trsf()
    xf.SetValues(-1, 0, 0, face + wall, 0, -1, 0, -8, 0, 0, 1, 30)
    carrier = BRepBuilderAPI_Transform(local, xf, False).Shape()
    head, report = measure(job, Path("part.step"))
    fixtures = hardware(Path("seat.step"), job["station"])
    if spec["neighbors"]:
        fixed = spec["neighbors"][0]
        neighbor, _ = measure({**job, "pose": fixed["pose"]}, Path("fixed-0.step"))
        fixtures["neighbor"] = neighbor
    box = extent(carrier)
    expected = 16 * wall * (46 + toe) - math.pi * 2.5**2 * wall
    vol = volume(carrier)
    require(
        abs(vol - expected) < 1e-5
        and count == 9
        and all(
            abs(a - b) < 1e-6
            for a, b in zip(box, [face - toe, -8, 30, face + wall, 8, 76], strict=True)
        ),
        "安装件体积或总装定位不符",
    )
    hole = bore(carrier)
    source_hole = bore(head)
    require(
        abs(hole[0] - face) < 1e-6
        and abs(hole[3] - face - wall) < 1e-6
        and abs(source_hole[3] - face) < 1e-6,
        "通孔端面不符",
    )
    areas = {"head": patch(carrier, head, 1, face), "base": patch(carrier, fixtures["base"], 3, 30)}
    expected_area = 16 * max(0, min(36, face + wall) - (face - toe))
    require(
        abs(areas["base"] - expected_area) < 1e-5
        and abs(areas["head"] - (12 * 16 - math.pi * 2.5**2)) < 1e-5,
        "实际贴合面积与预期不符",
    )
    checks = {}
    issues = []
    if areas["base"] + 1e-10 < 16 * spec["bearing"]:
        issues.append("bearing")
    # Rigid STEP transforms can shift an exact 1 mm gap by a few ULPs.
    # This absolute roundoff guard is independent of display rounding and shop tolerances.
    eps = 1e-12
    if face + wall > spec["outside"] + eps:
        issues.append("outside")
    for key, shape in {"head": head, **fixtures}.items():
        result = relation(shape, carrier, exact=True, locate=key not in areas)
        if key in areas:
            ok = result["status"] == "contact" and areas[key] > 0
        else:
            required = (
                spec["neighbors"][0]["clearance"]
                if key == "neighbor"
                else spec["target"]
                if key == "shaft"
                else 1.0
            )
            ok = result["status"] == "separate" and result["exactGap"] + eps >= required
            result["required"] = required
        checks[key] = {**result, "passed": ok}
        if not ok:
            issues.append(key)
    state = job["station"]
    legs = [
        segment(state["shaftZ"], a, b, carrier, spec["target"], exact=True)
        for a, b in pairwise(state["points"])
    ]
    require(legs, "原工位缺少取轴路径")
    if any(not q["meets"] for q in legs):
        issues.append("path")
    rays = []
    for ray in spec["rays"]:
        start, unit = ray["origin"], ray["direction"]
        status, length = first_hit(start, unit, state["shaftZ"])
        require(status == "hit" and abs(length - ray["distance"]) < 1e-7, "原测量交点未复现")
        check = channel("carrier", carrier, start, unit, ray["end"], length)
        rays.append({**ray, "channel": check})
        if check["status"] != "clear":
            issues.append("ray-" + ray["code"])
    return {
        "basis": digest(encoded(job)),
        "mesh": display_mesh(carrier, classify=lambda _: "surface", require_mount=False),
        "geometry": {
            "bounds": box,
            "volume": round(vol, 6),
            "faces": count,
            "bore": hole,
            "sourceBore": source_hole,
            "matrix": [round(xf.Value(i, j), 10) for i in range(1, 4) for j in range(1, 5)],
            "areas": {name: round(value, 6) for name, value in areas.items()},
            "contacts": checks,
            "segments": legs,
            "rays": rays,
            "issues": issues,
            "station": state,
            "seat": job["seat"],
            "headBounds": report["bounds"],
        },
    }
