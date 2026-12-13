"""Ø32 end datum. One guided stop at the registered B station, local definitions in mm."""

from functools import lru_cache
from itertools import pairwise
from math import ceil, isfinite, pi
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopAbs import TopAbs_SOLID

from .assembly import bounds, relation
from .boundary import HASHES, imported, read_release, release
from .engine import digest, encoded, geometry_lock
from .inspection import display_mesh, parts, read_shape
from .route import HALF, cylinder, sweep, volume
from .seat_check import ENVELOPES, ORIGIN, translated

RULE = "S01-end-1"
# At seating the nose is 8 mm ahead of a 10 mm guide. Leave 1 mm exposed after retreat.
NOSE, BUSH, TAIL = 8, 10, 4
PIN = NOSE + BUSH + TAIL
LAND = 1
HOLE = 2.25
TOP = ENVELOPES["base"][1][2]
END = ENVELOPES["base"][1][1]
LIMITS = {"diameter": (8, 16), "foot": (12, 26), "stroke": (-3, 12)}


def drivers(data):
    if not isinstance(data, dict) or set(data) != set(LIMITS):
        raise ValueError("请给出销径、底脚前缘和退让行程")
    result = {}
    for key, (a, b) in LIMITS.items():
        value = data[key]
        if (
            type(value) not in (int, float)
            or not isfinite(value)
            or not a <= value <= b
            or round(value, 1) != value
        ):
            raise ValueError("止挡尺寸超出试算范围或精度高于 0.1 mm")
        result[key] = float(value) or 0.0
    return result


def box(x, y, z, dx, dy, dz):
    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), dx, dy, dz).Shape()


def rod(y, z, r, length):
    axis = gp_Ax2(gp_Pnt(0, y, z), gp_Dir(0, 1, 0))
    return BRepPrimAPI_MakeCylinder(axis, r, length).Shape()


def valid(shape):
    if not BRepCheck_Analyzer(shape).IsValid() or len(list(parts(shape, TopAbs_SOLID))) != 1:
        raise ValueError("止挡零件须为单一有效实体")


def solids(diameter, foot, z):
    # Guide origin at the front of its sole. The pin origin is the contact center.
    reach = HALF + NOSE - foot
    bottom = box(-12, 0, 0, 24, reach + BUSH, 6)
    upright = box(-12, reach, 6, 24, BUSH, 36)
    body = BRepAlgoAPI_Fuse(bottom, upright)
    body.SimplifyResult()
    body = body.Shape()
    for x in (-7, 7):
        through = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(x, 4.5, -1), gp_Dir(0, 0, 1)), HOLE, 8
        ).Shape()
        body = BRepAlgoAPI_Cut(body, through).Shape()
    r = diameter / 2
    bore = rod(reach - 1, z - TOP, r + 0.1, BUSH + 2)
    guide = BRepAlgoAPI_Cut(body, bore).Shape()
    pin = rod(0, 0, r, PIN)
    valid(guide)
    valid(pin)
    theory = 24 * ((reach + BUSH) * 6 + BUSH * 36) - pi * (2 * HOLE**2 * 6 + (r + 0.1) ** 2 * BUSH)
    if abs(volume(guide) - theory) > 1e-5 or abs(volume(pin) - pi * r**2 * PIN) > 1e-5:
        raise ValueError("止挡体积与孔或轮廓不符")
    return {"guide": guide, "pin": pin}


def classify(axis):
    def role(surface):
        if surface.GetType() == GeomAbs_Plane:
            p = surface.Plane()
            if (
                abs(p.Axis().Direction().Coord()[axis]) > 0.999999
                and abs(p.Location().Coord()[axis]) < 1e-7
            ):
                return "mount"
        return "surface"

    return role


def paths(z, points, guide, pin, target):
    legs = []
    for a, b in pairwise(points):
        envelope = sweep(z, a, b)
        wall, nose = relation(envelope, guide), relation(envelope, pin)
        gap = min(wall["gap"], nose["gap"])
        legs.append({"guide": wall, "pin": nose, "gap": gap, "ok": gap >= target})
    return legs


def separated(checks):
    return all(r["status"] == "separate" for r in checks.values())


@lru_cache(maxsize=32)
def inspect(large, small, z, points, target, diameter, foot, stroke):
    with geometry_lock, TemporaryDirectory(prefix="cad-stop-") as tmp:
        path = Path(tmp) / "body.step"
        head = imported(path, read_release(release("B")), "B")
        seats = {}
        for key, raw in (("32", large), ("20", small)):
            path.write_bytes(raw)
            seats[key] = translated(read_shape(path), ORIGIN)
        base = BRepPrimAPI_MakeBox(*(gp_Pnt(*v) for v in ENVELOPES["base"])).Shape()
        seat_end = max(bounds(s).CornerMax().Y() for s in seats.values())
        local = solids(diameter, foot, z)
        pose = {"guide": [0, foot, TOP], "pin": [0, HALF, z]}
        guide = translated(local["guide"], pose["guide"])
        pin = translated(local["pin"], pose["pin"])
        moving = translated(pin, [0, stroke, 0])
        shaft = cylinder(z, -HALF)
        obstacles = {"head": head, **seats}
        support = relation(guide, base)
        walls = {k: relation(guide, obj) for k, obj in {**obstacles, "shaft": shaft}.items()}
        seat_gap = round(foot - seat_end, 6)
        overlap = round(max(0, END - foot), 6)
        bolt_y = round(foot + 4.5, 6)
        edge = round(END - bolt_y - HOLE, 6)
        # In this fixture the mounting strip spans the full width of the guide.
        mounted = (
            support["status"] == "contact" and seat_gap >= 1 and edge >= 2 and separated(walls)
        )
        seat = relation(shaft, pin)
        # Exact union of all axial pin positions, including the allowed seated contact.
        slide = rod(HALF + min(0, stroke), z, diameter / 2, PIN + abs(stroke))
        track = {
            k: relation(slide, obj)
            for k, obj in {**obstacles, "base": base, "guide": guide}.items()
        }
        part = relation(slide, shaft)
        clear = relation(moving, shaft)
        if seat["status"] != "contact" or abs(track["guide"]["gap"] - 0.1) > 1e-6:
            raise ValueError("端面接触或导向孔径向间隙异常")
        fixed = paths(z, points, guide, pin, target)
        legs = paths(z, points, guide, moving, target) if stroke else fixed
        exposed = round(NOSE - stroke, 6)
        issues = []
        if support["status"] != "contact":
            issues.append("底脚没有贴合基座")
        if seat_gap < 1 or not separated(walls):
            issues.append("导向座与工位冲突或距换型座不足 1 mm")
        if edge < 2:
            issues.append("紧固孔至基座后缘的净边距不足 2 mm")
        if not separated(track):
            issues.append("销的移动包络与工位冲突")
        if stroke < 0 or part["status"] == "interference":
            issues.append("退让方向反了，销压入轴端")
        elif stroke == 0:
            issues.append("固定销在首抬与回落时沿轴端滑擦")
        elif clear["gap"] < target:
            issues.append("退让后未达到工作净空")
        if exposed < LAND:
            issues.append("退让后销端伸出不足 1 mm")
        if not all(r["ok"] for r in legs) and clear["gap"] >= target:
            issues.append("取轴或回装时距止挡不足")
        definitions = {}
        for k, shape in local.items():
            params = [diameter] if k == "pin" else [diameter, foot, z, TOP, HALF]
            definitions[k] = {
                "instance": f"support/S01/{k}",
                "definition": digest(encoded([RULE, k, params])),
                "translation": pose[k],
                "volume": round(volume(shape), 6),
            }
        return {
            "parts": definitions,
            "mount": {
                "base": support,
                "others": walls,
                "ok": mounted,
                "overlap": overlap,
                "seatGap": seat_gap,
                "boltY": bolt_y,
                "edge": edge,
            },
            "seated": seat,
            "release": {"shaft": part, "others": track, "end": clear, "exposed": exposed},
            "fixed": fixed,
            "legs": legs,
            "issues": issues,
            "ok": not issues,
            "meshes": {
                k: display_mesh(s, classify=classify(1 if k == "pin" else 2))
                for k, s in local.items()
            },
        }


def evaluate(route, chain, items, data):
    if not route or not chain or not chain["ok"] or chain["inputs"]["datum"] != "end":
        raise ValueError("请先采用 Ø32 绕让路径和 +Y 端面定位尺寸链")
    spec = drivers(data)
    target = float(route["clearance"])
    z = float(items["32"]["shaftZ"])
    points = tuple(tuple(p) for p in route["detour"]["points"])
    study = inspect(items["32"]["step"], items["20"]["step"], z, points, target, **spec)
    locator = next(row for row in chain["inputs"]["links"] if row["key"] == "locate")
    basis = digest(
        encoded(
            [
                RULE,
                HASHES["B"],
                chain["basis"],
                route["basis"],
                spec,
                study["parts"],
                [digest(items[k]["step"]) for k in ("20", "32")],
                ENVELOPES["base"],
            ]
        )
    )
    return {
        **study,
        "spec": spec,
        "rule": RULE,
        "basis": basis,
        "target": target,
        "recommended": ceil(target + 0.5),
        "locator": locator,
        "axialMinimum": chain["minimum"],
        "axis": z,
        "contactY": HALF,
        "length": PIN,
    }


def stored(result):
    return {k: result[k] for k in ("spec", "basis")}


def evidence(result):
    return {k: v for k, v in result.items() if k != "meshes"}


def recover(saved, route, chain, items):
    if saved is None:
        return None
    result = evaluate(route, chain, items, saved["spec"])
    if stored(result) != saved or not result["ok"]:
        raise ValueError("止挡设计依据失效，请重新检查")
    return result


def rebuild(result):
    p = result["spec"]
    return solids(p["diameter"], p["foot"], result["axis"])


def exchange(result):
    with geometry_lock, TemporaryDirectory(prefix="cad-stop-out-") as tmp:
        files = {}
        for key, shape in rebuild(result).items():
            writer = STEPControl_Writer()
            file = Path(tmp) / f"{key}.step"
            if (
                writer.Transfer(shape, STEPControl_AsIs) != IFSelect_RetDone
                or writer.Write(str(file)) != IFSelect_RetDone
            ):
                raise ValueError("止挡 STEP 写出失败")
            files[key] = file.read_bytes()
        return files


def verify_exchange(result, files):
    # Rebuild from drivers, check solid validity and actual material in both directions.
    with geometry_lock, TemporaryDirectory(prefix="cad-stop-in-") as tmp:
        path = Path(tmp) / "part.step"
        for key, expected in rebuild(result).items():
            path.write_bytes(files[key])
            received = read_shape(path)
            valid(received)
            for a, b in ((received, expected), (expected, received)):
                cut = BRepAlgoAPI_Cut(a, b)
                if not cut.IsDone() or cut.Shape().IsNull() or abs(volume(cut.Shape())) > 1e-5:
                    raise ValueError("止挡 STEP 实体与局部定义不一致")
