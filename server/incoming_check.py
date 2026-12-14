"""Native STEP checks run in incoming_worker, never against an untrusted path in the API."""

import math
import re
from itertools import pairwise
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.collections import Sequence_TCollection_AsciiString
from OCP.gp import gp_Pnt, gp_Trsf
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID

from . import route, stop
from .assembly import bounds, relation
from .boundary import LIFTS
from .engine import digest, encoded
from .inspection import coordinates, display_mesh, parts, read_shape
from .seat_check import ENVELOPES, ORIGIN, translated


class Rejected(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Rejected(message)


def read_part(path, raw):
    # Check explicit length declarations as well as the units OCCT actually resolved.
    require(
        raw.strip().startswith(b"ISO-10303-21;")
        and raw.strip().endswith(b"END-ISO-10303-21;")
        and b"\0" not in raw,
        "仅支持完整的 STEP 文本交换文件",
    )
    records = re.sub(rb"(?s)/\*.*?\*/|'(?:''|[^'])*+'", b" ", raw).upper()
    require(
        not re.search(rb"\b(?:REFERENCE|ANCHOR|EXTERNAL_SOURCE|DOCUMENT_FILE)\b", records),
        "不支持带外部引用的文件，请导出独立实体",
    )
    require(
        0 < len(re.findall(rb"#\d+\s*=", records)) <= 25000
        and records.count(b"ADVANCED_FACE") <= 240,
        "文件拓扑超限，限 25000 条记录及 240 个面",
    )
    require(
        len(re.findall(rb"\b(?:MANIFOLD_SOLID_BREP|BREP_WITH_VOIDS|FACETED_BREP)\s*\(", records))
        == 1,
        "请仅选择一个独立的 B-rep 实体，不接受装配或多实体",
    )
    require(
        b"LENGTH_UNIT" in records
        and b"CONVERSION_BASED_UNIT" not in records
        and all(
            re.search(rb"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", clause)
            for clause in records.split(b";")
            if b"LENGTH_UNIT" in clause
        ),
        "长度单位须明确且统一为毫米，未换算外来件",
    )
    reader = STEPControl_Reader()
    require(reader.ReadFile(str(path)) == IFSelect_RetDone, "STEP 无法读取")
    model = reader.StepModel()
    require(
        1 <= model.NbEntities() <= 25000
        and not model.GlobalCheck().HasFailed()
        and not any(model.IsErrorEntity(i) for i in range(1, model.NbEntities() + 1)),
        "STEP 记录不完整或存在读取错误",
    )
    units = [Sequence_TCollection_AsciiString() for _ in range(3)]
    reader.FileUnits(*units)
    require(
        units[0].Length() == 1
        and units[0].Value(1).ToCString().lower() in ("millimetre", "millimeter", "mm"),
        "无法确认 STEP 单位为毫米",
    )
    require(
        reader.NbRootsForTransfer() == 1 and reader.TransferRoots() == 1 and reader.NbShapes() == 1,
        "只接受单根单实体 STEP",
    )
    shape = reader.OneShape()
    require(
        not shape.IsNull()
        and shape.ShapeType() == TopAbs_SOLID
        and BRepCheck_Analyzer(shape).IsValid(),
        "请提供一个拓扑有效的独立实体",
    )
    count = sum(1 for _ in parts(shape, TopAbs_FACE))
    require(1 <= count <= 240, "外来件限 240 个面")
    return shape, count


def extent(shape):
    box = bounds(shape)
    require(not box.IsVoid() and not box.IsOpen(), "外形范围无法确认")
    return coordinates(box.CornerMin()) + coordinates(box.CornerMax())


def rigid(p):
    # Fixed assembly axes, first X then Y then Z, followed by assembly translation.
    x, y, z = (math.radians(p[k]) for k in ("rx", "ry", "rz"))
    a, b, c = map(math.cos, (x, y, z))
    i, j, k = map(math.sin, (x, y, z))
    transform = gp_Trsf()
    transform.SetValues(
        c * b,
        c * j * i - k * a,
        c * j * a + k * i,
        p["x"],
        k * b,
        k * j * i + c * a,
        k * j * a - c * i,
        p["y"],
        -j,
        b * i,
        b * a,
        p["z"],
    )
    return transform


def at(z, point, part, *, exact=False):
    y, h = point
    return {"point": point, **relation(route.cylinder(z + h, y - route.HALF), part, exact=exact)}


def segment(z, start, end, part, target, *, exact=False):
    motion = route.sweep(z, start, end)
    require(BRepCheck_Analyzer(motion).IsValid(), "扫掠实体无效")
    check = relation(motion, part, exact=exact)
    matches = None
    meets = False
    # Use the swept overlap or nearest point to propose a position. Verify it again
    # with the actual static shaft. Never report swept volume as a static overlap.
    axis = 1 if start[0] != end[0] else 2
    if check["status"] == "interference":
        common = BRepAlgoAPI_Common(motion, part)
        require(common.IsDone() and not common.Shape().IsNull(), "无法定位扫掠交叠")
        box = extent(common.Shape())
        coordinate = (box[axis] + box[axis + 3]) / 2
    else:
        distance = BRepExtrema_DistShapeShape(motion, part)
        require(distance.IsDone() and distance.NbSolution() > 0, "无法定位最近点")
        # A rounded displayed gap must not turn a miss into a pass.
        meets = check["status"] == "separate" and (target is None or distance.Value() >= target)
        coordinate = distance.PointOnShape1(1).Coord(axis + 1)
    if axis == 2:
        coordinate -= z
    low, high = sorted([start[axis - 1], end[axis - 1]])
    for value in (min(high, max(low, coordinate)), low, high, (high + low) / 2):
        p = list(start)
        p[axis - 1] = round(value, 6)
        sample = at(z, p, part)
        if sample["status"] == check["status"] and abs(sample["gap"] - check["gap"]) <= 1e-6:
            matches = sample
            break
    return {
        "start": start,
        "end": end,
        **check,
        "witness": matches,
        "meets": meets,
    }


def evaluate(job):
    if "shaft" in job:
        from .shaft_check import inspect

        return inspect(job)

    if "guide" in job:
        from .guide_check import inspect

        return inspect(job)
    if "datum" in job:
        from .datum_check import scan

        return scan(job)
    if "passage" in job:
        from .passage_check import survey

        return survey(job)
    if "setting" in job.get("chain", {}):
        from .locator_check import evaluate_setting

        return evaluate_setting(job)
    if "attitude" in job.get("chain", {}):
        from .attitude_check import evaluate_attitude

        return evaluate_attitude(job)
    if "joint" in job.get("chain", {}):
        from .joint_check import evaluate_joint

        return evaluate_joint(job)
    if "chain" in job:
        from .chain_check import evaluate_chain

        return evaluate_chain(job)
    if "carrier" in job:
        from .carrier_check import evaluate_carrier

        return evaluate_carrier(job)
    if "adjustment" in job:
        from .adjust_check import evaluate_offsets

        return evaluate_offsets(job)
    if "comparison" in job:
        from .revision_check import compare_shapes

        return compare_shapes(job)
    return measure(job, Path("part.step"))[1]


def hardware(seat_file, state):
    z = state["shaftZ"]
    fixtures = {
        "seat": translated(read_shape(seat_file), ORIGIN),
        "base": BRepPrimAPI_MakeBox(*(gp_Pnt(*v) for v in ENVELOPES["base"])).Shape(),
        "shaft": route.cylinder(z, -route.HALF),
    }
    if spec := state["stop"]:
        solids = stop.solids(spec["diameter"], spec["foot"], z)
        fixtures["guide"] = translated(solids["guide"], (0, spec["foot"], stop.TOP))
        fixtures["pin"] = translated(solids["pin"], (0, route.HALF, z))
        fixtures["retracted"] = translated(solids["pin"], (0, route.HALF + spec["stroke"], z))
    return fixtures


def external(path, raw, pose):
    local, count = read_part(path, raw)
    local_box = extent(local)
    size = [round(local_box[i + 3] - local_box[i], 6) for i in range(3)]
    require(
        min(size) > 0 and max(size) <= 500 and max(map(abs, local_box)) <= 2000,
        "本工位限单向尺寸 500 mm，原件坐标不超过 ±2000 mm",
    )
    tr = rigid(pose)
    part = BRepBuilderAPI_Transform(local, tr, False).Shape()
    box = extent(part)
    require(max(map(abs, box)) <= 1000, "外来件超出本次工位坐标范围 ±1000 mm")
    volume = route.volume(part)
    require(volume > 1e-6 and math.isfinite(volume), "外来件体积无效")
    return part, count, local_box, size, tr, box, volume


def measure(job, path, *, exact=False):
    pose = job["pose"]
    state = job["station"]
    raw = path.read_bytes()
    seat_file = Path("seat.step")
    require(
        digest(raw) == pose["sha256"] and digest(seat_file.read_bytes()) == job["seat"],
        "文件摘要不符",
    )
    part, count, local_box, size, tr, box, volume = external(path, raw, pose)
    z = state["shaftZ"]
    fixtures = hardware(seat_file, state)
    installed = {k: relation(shape, part, exact=exact) for k, shape in fixtures.items()}
    installed["shaft"]["point"] = [0, 0]
    points = state["points"]
    checks = points if state["adopted"] else [[0, h] for h in LIFTS]
    samples = [at(z, p, part, exact=exact) for p in checks]
    segments = [segment(z, a, b, part, state["target"], exact=exact) for a, b in pairwise(points)]
    mesh = display_mesh(part, classify=lambda _: "surface", require_mount=False)
    triangles = sum(len(f["indices"]) // 3 for f in mesh["faces"])
    require(0 < triangles <= 80000, "显示网格超出 80000 个三角形的限制")
    return part, {
        "basis": digest(encoded(job)),
        "base": pose["base"],
        "sha256": digest(raw),
        "bytes": len(raw),
        "unit": "mm",
        "solids": 1,
        "faces": count,
        "size": size,
        "volume": round(volume, 6),
        "localBounds": local_box,
        "bounds": box,
        "matrix": [round(tr.Value(i, j), 12) for i in range(1, 4) for j in range(1, 5)],
        "station": state,
        "seat": job["seat"],
        "installed": installed,
        "samples": samples,
        "segments": segments,
        "axisChain": "unverified",
        "mesh": mesh,
    }
