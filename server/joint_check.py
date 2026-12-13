"""OCCT verification of a wider carrier, two underside fasteners and their insertion space."""

from itertools import pairwise
from math import pi
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from .assembly import relation
from .carrier_check import faces, patch
from .chain_check import box, checked, dimensions, evidence, mesh, near, section, sourced
from .engine import digest, encoded
from .incoming_check import extent, hardware, measure, read_part, require, segment
from .route import volume
from .seat_check import translated
from .sight_check import channel


def cyl(x, y, z, r, h):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), gp_Dir(0, 0, 1)), r, h).Shape()


def f2():
    # Local origin at the bearing face of the head. No helical threads or drive recess.
    part = cyl(0, 0, -2, 2.2, 2)
    for shank in (cyl(0, 0, 0, 1.2, 9.75), cyl(0, 0, 9.75, 1, 3.25)):
        part = checked(BRepAlgoAPI_Fuse(part, shank))
    path = Path("F2.step")
    writer = STEPControl_Writer()
    require(
        writer.Transfer(part, STEPControl_AsIs) == IFSelect_RetDone
        and writer.Write(str(path)) == IFSelect_RetDone,
        "紧固件占位体写出失败",
    )
    actual, n = read_part(path, path.read_bytes())
    require(n == 7, "紧固件占位体面数不符")
    dimensions(actual, [-2.2, -2.2, -2, 2.2, 2.2, 13])
    near(volume(actual), pi * (2 * 2.2**2 + 9.75 * 1.2**2 + 3.25))
    return actual


def holes(part, vertical, head):
    expected = list(vertical)
    if head:
        expected.append(head)
    cylinders = []
    for face, surf in faces(part):
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        c = surf.Cylinder()
        d = c.Axis().Direction()
        along = "x" if abs(d.X()) > 1 - 1e-9 else "z" if abs(d.Z()) > 1 - 1e-9 else "other"
        cylinders.append((along, round(c.Radius(), 7), extent(face)))
    require(len(cylinders) == len(expected), "接口孔数错误")
    for (axis, r, bounds), (want, rad, where) in zip(
        sorted(cylinders), sorted(expected), strict=True
    ):
        require(axis == want, "接口孔方向不符")
        near(r, rad)
        for a, b in zip(bounds, where, strict=True):
            near(a, b)
    return [v[2] for v in sorted(cylinders)]


def evaluate_joint(job):
    spec = job["chain"]
    v, a, joint = spec["values"], spec["inputs"], spec["joint"]
    c, span, pitch, depth = (joint[k] for k in ("axis", "span", "pitch", "depth"))
    f, w, t, p = job["pose"]["x"] + 6, v["wall"], v["toe"], v["extra"]
    e, h, j = a["mount"], a["toe"], a["wall"]
    half = span / 2
    places = [-pitch / 2, pitch / 2]
    state = job["station"]
    fixed = hardware(Path("seat.step"), state)
    head, _ = measure(job, Path("part.step"))
    if spec["neighbors"]:
        guard = spec["neighbors"][0]
        fixed["neighbor"], _ = measure({**job, "pose": guard["pose"]}, Path("fixed-0.step"))
    xf = gp_Trsf()
    xf.SetValues(-1, 0, 0, f + w, 0, -1, 0, -half, 0, 0, 1, 30)
    plate = BRepBuilderAPI_Transform(sourced("carrier", spec["mountSha"], 13), xf, False).Shape()
    base = translated(sourced("base", spec["baseSha"], 8), [-36, -24, 20])
    dimensions(plate, [f - t, -half, 30, f + w, half, 76])
    dimensions(base, [-36, -24, 20, 36 + p, 24, 30])
    near(volume(plate), span * w * (46 + t) - pi * (6.25 * w + 8))
    near(volume(base), (72 + p) * 480 - 2 * pi * 1.4**2 * 10)
    blind = holes(
        plate,
        [("z", 1, [c - 1, y - 1, 30, c + 1, y + 1, 34]) for y in places],
        ("x", 2.5, [f, -2.5, 64.5, f + w, 2.5, 69.5]),
    )
    through = holes(
        base, [("z", 1.4, [c - 1.4, y - 1.4, 20, c + 1.4, y + 1.4, 30]) for y in places], None
    )
    near(patch(plate, head, 1, f), 192 - pi * 6.25)
    require(relation(plate, head)["status"] == "contact", "检测头不再贴合")
    area = patch(plate, base, 3, 30)
    width = min(36 + p, f + w) - f + t
    near(area, width * span - 2 * pi * 1.4**2)
    # Check the original strip itself, excluding any benefit of the wider section.
    strip = box([-36, -8, 20], [36 + p, 8, 30])
    near(patch(plate, strip, 3, 30), 16 * width)
    cover = section(f - e - t - h, f - e, f + e + w + j, w + j, half)
    cert = {}
    for name, s in fixed.items():
        if name == "base":
            continue
        required = (
            spec["target"] if name == "shaft" else guard["clearance"] if name == "neighbor" else 1
        )
        cert["carrier-" + name] = evidence(relation(cover, s, exact=True), required)
    legs = list(pairwise(state["points"]))
    require(legs, "缺少取轴轨迹")
    for i, (start, end) in enumerate(legs):
        travel = segment(state["shaftZ"], start, end, cover, spec["target"], exact=True)
        cert[f"carrier-leg-{i}"] = evidence(travel, spec["target"])
    rays = []
    for ray in spec["rays"]:
        origin = list(ray["origin"])
        origin[0] += e
        require(ray["direction"] == [-1, 0, 0] and origin[2] > 34, "无法复验测量通道")
        length = ray["distance"] + e
        at = [origin[0] - length, *origin[1:]]
        path = channel("carrier", cover, origin, ray["direction"], at, length)
        rays.append({"code": ray["code"], "origin": origin, "end": at, **path})
    bolt = f2()
    length = joint.get("driver", 16)
    driver = cyl(0, 0, -2 - length, 2.5, length)
    floor = box([20, -18, 19 - depth], [44, 18, 20 - depth])
    placements = []
    for index, y in enumerate(places):
        placed = translated(bolt, [c, y, 20])
        for target in (base, plate):
            require(relation(placed, target)["status"] == "contact", "紧固件公称接合不成立")
        head_area = patch(placed, base, 3, 20)
        near(head_area, pi * (2.2**2 - 1.4**2))
        # From 4 - length through the seated head at Z 20, including the full feed.
        # The shoulder and ideal thread pass through the bore, checked by radial bounds.
        occupied = cyl(c, y, 4 - length, 2.5 + e + joint["radial"], 16 + length)
        wall = relation(occupied, floor, exact=True)
        near(wall["exactGap"], max(0, depth - 16 - length))
        for name, s in {**fixed, "head": head}.items():
            if name == "base":
                continue
            gap = (
                guard["clearance"]
                if name == "neighbor"
                else spec["target"]
                if name == "shaft"
                else 0
            )
            cert[f"driver{index}-{name}"] = evidence(
                relation(occupied, s, exact=True), gap, movement=e if name == "head" else 0
            )
        for i, (start, end) in enumerate(legs):
            sweep = segment(state["shaftZ"], start, end, occupied, spec["target"], exact=True)
            cert[f"driver{index}-leg-{i}"] = evidence(sweep, spec["target"])
        placements.append({"origin": [c, y, 20], "annulus": round(head_area, 7), "floor": wall})
    return {
        "basis": digest(encoded(job)),
        "proof": {
            "blindAndHead": blind,
            "through": through,
            "plateVolume": round(volume(plate), 6),
            "baseVolume": round(volume(base), 6),
            "contact": round(area, 6),
            "protected": round(width * 16, 6),
            "plate": [round(xf.Value(i, j), 10) for i in range(1, 4) for j in range(1, 5)],
            "base": [1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20],
            "rays": rays,
            "certificates": cert,
            "positions": placements,
        },
        "meshes": {
            k: mesh(v)
            for k, v in {
                "carrier": plate,
                "base": base,
                "fastener": bolt,
                "driver": driver,
                "floor": floor,
            }.items()
        },
    }
