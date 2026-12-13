"""Read held attitude witnesses and envelope distances in the isolated STEP worker."""

from itertools import pairwise
from math import hypot, radians, sin
from pathlib import Path

from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Trsf
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector

from .assembly import relation
from .attitude_plan import EPS, prepare, study
from .chain_check import box, evidence, mesh, near, section, sourced
from .engine import digest, encoded
from .incoming_check import extent, hardware, measure, require
from .route import sweep
from .seat_check import translated
from .sight_check import along, channel, evaluate


def moved(part, matrix):
    tr = gp_Trsf()
    tr.SetValues(*matrix)
    return BRepBuilderAPI_Transform(part, tr, False).Shape()


def solid_reading(r, shaft, head, objects):
    """Require both OCCT and independent cylinder intersection on every witness."""
    start, unit = r["start"], r["direction"]
    hits = IntCurvesFace_ShapeIntersector()
    hits.Load(shaft, 1e-7)
    hits.Perform(gp_Lin(gp_Pnt(*start), gp_Dir(*unit)), 0, r["distance"] + 0.001)
    require(hits.IsDone() and hits.NbPnt() > 0, "轴体实测未命中，不能核实该范围")
    actual = min(hits.WParameter(i) for i in range(1, hits.NbPnt() + 1))
    near(actual, r["distance"])
    obs = evaluate(
        objects["record"], objects["z"], unit, start, head, objects["solids"], 0, [0, 0, 0]
    )
    require("distance" in obs, "圆柱交点无法复核")
    near(obs["distance"], actual)
    near(obs["end"][1], r["end"][1])
    r.update(
        solidDistance=actual, status=obs["status"], reason=obs["reason"], channels=obs["channels"]
    )


def bound_channels(row, head, cover, fixed, axis, control):
    # The head and the plate move together. Check the longest ray against
    # these two in their local frame. For fixed solids use the maximum
    # displacement of either end, also valid for every point of the segment.
    o = row["origin"]
    unit = [-1, 0, 0]
    d = row["distances"][1]
    radius = hypot(o[0] - axis, o[1])
    motion = max(
        control["x"] + 2 * radius * sin(radians(control["angle"]) / 2),
        *(abs(y - o[1]) for y in row["ys"]),
    )
    results = {}
    for k, part in {**fixed, "head": head, "carrier": cover}.items():
        local = k in {"head", "carrier"}
        distance = d if local else o[0] - row["hitX"]
        path = channel(k, part, o, unit, along(o, unit, distance), distance)
        offset = 0 if local else motion
        lower = path.get("gap", 0) - offset
        results[k] = {
            **path,
            "movement": offset,
            "lower": lower,
            "safe": path["status"] == "clear" and lower > EPS,
        }
    return results


def body_clearances(job, spec, head, cover, fixed, control, axis):
    # A circumradius based on all four XY corners bounds the rigid rotation.
    b = extent(head)
    radius = max(hypot(x - axis, y) for x in (b[0], b[3]) for y in (b[1], b[4]))
    motion = control["x"] + 2 * radius * sin(radians(control["angle"]) / 2)
    state = job["station"]
    result = {}
    targets = {"shaft": spec["target"], "seat": 1.0}
    if spec["neighbors"]:
        targets["neighbor"] = spec["neighbors"][0]["clearance"]

    def compare(name, shape, gap):
        result["head-" + name] = evidence(
            relation(head, shape, exact=True),
            0 if name in {"seat", "guide", "pin", "retracted"} else gap,
            movement=motion,
        )
        if name != "base":
            result["carrier-" + name] = evidence(relation(cover, shape, exact=True), gap)

    for key, part in fixed.items():
        compare(key, part, targets.get(key, 1.0 if key != "base" else 0))
    for i, (start, end) in enumerate(pairwise(state["points"])):
        compare("leg-" + str(i), sweep(state["shaftZ"], start, end), spec["target"])
    return result


def evaluate_attitude(job):
    spec = job["chain"]
    control = spec["attitude"]
    layout = spec["layout"]
    axis = layout["axis"]
    state = job["station"]
    v, a = spec["values"], spec["inputs"]
    face = job["pose"]["x"] + 6
    rec = prepare(spec["rays"], state["shaftZ"], axis, control["x"])
    proof = study(rec, layout, a, v, face, control["x"], control["angle"], control["reserve"])
    require("target" not in proof["issues"], "姿态区间离开轴身，请缩小范围再核查")
    solids = hardware(Path("seat.step"), state)
    head, _ = measure(job, Path("part.step"))
    if spec["neighbors"]:
        pose = spec["neighbors"][0]["pose"]
        solids["neighbor"], _ = measure({**job, "pose": pose}, Path("fixed-0.step"))
    solids["base"] = translated(sourced("base", spec["baseSha"], 8), [-36, -24, 20])
    half = layout["span"] / 2
    plate = moved(
        sourced("carrier", spec["mountSha"], 13),
        [-1, 0, 0, face + v["wall"], 0, -1, 0, -half, 0, 0, 1, 30],
    )
    shaft = solids["shaft"]
    fixed = {k: s for k, s in solids.items() if k != "shaft"}
    # Expand the stationary unperforated section by all allowed section
    # tolerances and by the full motion in X and Y.
    foot = v["toe"] + a["toe"]
    wall = v["wall"] + a["wall"]
    dx, dy = proof["bounds"]["xUse"], proof["bounds"]["ySpread"]
    cover = section(face - foot - dx, face - dx, face + wall + dx, wall, half + dy)
    local = section(face - foot, face, face + wall, wall, half)
    # Fill the drilled base and extend the outer end by its machining tolerance.
    # This is only a clearance envelope. The actual witnesses use the drilled solid.
    envelope = {**fixed, "base": box([-36, -24, 20], [36 + v["extra"] + a["base"], 24, 30])}
    proof["clearances"] = body_clearances(
        job, spec, head, cover, {**envelope, "shaft": shaft}, control, axis
    )
    for point in proof["points"]:
        point["channels"] = bound_channels(point, head, local, envelope, axis, control)
    for frame in proof["frames"]:
        matrix = frame["matrix"]
        sensor = moved(head, matrix)
        mount = moved(plate, matrix)
        objects = {**fixed, "carrier": mount}
        for ray, record in zip(frame["rays"], rec, strict=True):
            solid_reading(
                ray, shaft, sensor, {"record": record, "z": state["shaftZ"], "solids": objects}
            )
    return {
        "basis": digest(encoded(job)),
        "proof": proof,
        "meshes": {k: mesh(v) for k, v in {**solids, "head": head, "carrier": plate}.items()},
    }
