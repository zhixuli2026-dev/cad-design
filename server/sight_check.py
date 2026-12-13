"""A declared ideal measuring ray to the lateral surface of the seated Ø32 shaft."""

from math import isfinite, sqrt

from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_OUT

from .incoming_check import require, rigid
from .route import HALF, RADIUS
from .seat_check import translated

EPS = 1e-6  # mm, controlled study only
TOL = 1e-7
EXIT = 1e-4  # trim the launch face only for the independent distance check


def vector(axis):
    delta = [0.0] * 3
    delta["XYZ".index(axis[1])] = 1.0 if axis[0] == "+" else -1.0
    return delta


def along(point, ray, t):
    return [p + u * t for p, u in zip(point, ray, strict=True)]


def launch(spec, pose, head):
    transform = rigid(pose)
    p = gp_Pnt(*spec["local"]).Transformed(transform)
    axis = gp_Dir(*vector(spec["axis"])).Transformed(transform)
    require(
        BRepClass3d_SolidClassifier(head, p, TOL).State() == TopAbs_ON,
        "测量发出点必须在新件的实际表面，请核对局部坐标",
    )
    orthogonal = all(pose[k] % 90 == 0 for k in ("rx", "ry", "rz"))
    unit = [round(v, 0) if orthogonal else v for v in axis.Coord()]
    return list(p.Coord()), unit, orthogonal


def first_hit(start, unit, z):
    """First entry into the infinite cylinder, then require a finite lateral hit."""
    x, _, h = start
    h -= z
    a = unit[0] ** 2 + unit[2] ** 2
    b = x * unit[0] + h * unit[2]
    c = x * x + h * h - RADIUS**2
    if c <= 2 * RADIUS * EPS:
        return "inside" if c < -2 * RADIUS * EPS else "edge", None
    if a < 1e-14:
        return "parallel", None
    if b >= 0:
        return "away", None
    disc = b * b - a * c
    if disc < -2 * RADIUS * EPS * a:
        return "miss", None
    if disc <= 2 * RADIUS * EPS * a:
        return "edge", None
    # Stable positive near root. The back surface must never rescue a miss.
    length = c / (-b + sqrt(disc))
    if length <= EXIT:
        return "edge", None
    y = abs(start[1] + unit[1] * length)
    if y > HALF + EPS:
        return "end", None
    if y >= HALF - EPS:
        return "edge", None
    return "hit", length


def channel(key, body, start, unit, end, length):
    # The emitting surface is the sole permitted contact. Start other
    # objects at zero. A head ray going into the solid is self-blocked.
    offset = EXIT if key == "head" else 0.0
    p = gp_Pnt(*along(start, unit, offset))
    state = BRepClass3d_SolidClassifier(body, p, TOL).State()
    require(state in (TopAbs_IN, TopAbs_ON, TopAbs_OUT), "无法确定测量通道入口")
    ray = gp_Lin(gp_Pnt(*start), gp_Dir(*unit))
    cuts = IntCurvesFace_ShapeIntersector()
    cuts.Load(body, TOL)
    cuts.Perform(ray, 0.0, length)
    require(cuts.IsDone(), "测量通道求交失败")
    hits = [cuts.WParameter(i) for i in range(1, cuts.NbPnt() + 1)]
    hits = [max(0, t) for t in hits if (key != "head" or t > TOL) and t <= length]
    if state != TopAbs_OUT:
        hits.append(offset)
    if hits:
        t = min(hits)
        return {"id": key, "status": "blocked", "at": t, "point": along(start, unit, t)}
    edge = BRepBuilderAPI_MakeEdge(p, gp_Pnt(*end)).Edge()
    result = BRepExtrema_DistShapeShape(edge, body)
    require(result.IsDone() and result.NbSolution() > 0, "测量通道的间隙无法复核")
    gap = result.Value()
    require(isfinite(gap) and gap >= 0, "测量通道距离无效")
    return {"id": key, "status": "clear" if gap > EPS else "review", "gap": gap}


def evaluate(spec, z, unit, origin, head, objects, at, shift):
    start = along(origin, shift, at)
    status, length = first_hit(start, unit, z)
    near, far = spec["window"]
    row = {
        "at": at,
        "shift": [s * at for s in shift],
        "origin": start,
        "end": along(start, unit, far),
    }
    if status != "hit":
        return {**row, "status": "review" if status == "edge" else "fail", "reason": status}
    end = along(start, unit, length)
    low, high = spec["band"]
    row.update(end=end, distance=length)
    channels = [channel(k, b, start, unit, end, length) for k, b in objects.items()]
    part = head if at == 0 else translated(head, row["shift"])
    channels.append(channel("head", part, start, unit, end, length))
    row["channels"] = channels
    blocked = [r for r in channels if r["status"] == "blocked"]
    if blocked:
        obstruction = min(blocked, key=lambda r: r["at"])
        return {**row, "status": "fail", "reason": "blocked", "block": obstruction}
    margins = {
        "below": end[1] - low,
        "above": high - end[1],
        "short": length - near,
        "long": far - length,
    }
    key = min(margins, key=margins.get)
    if margins[key] < -EPS:
        return {**row, "status": "fail", "reason": key, "deficit": -margins[key]}
    if any(c["status"] == "review" for c in channels):
        return {**row, "status": "review", "reason": "grazing"}
    if margins[key] <= EPS:
        return {**row, "status": "review", "reason": "edge", "boundary": key}
    return {**row, "status": "pass", "reason": "hit", "margin": margins[key]}


def inspect_sight(job, row, part, bodies, *, spec=None):
    plan = job["adjustment"]
    if spec is None:
        spec = plan["sight"]
    objects = {k: b for k, b in bodies.items() if k != "site-shaft"}
    origin, ray, cardinal = launch(spec, row["pose"], part)
    dev = plan.get("deviation")
    shift = vector(dev["axis"]) if dev else [0.0] * 3
    offsets = [0.0]
    if dev:
        offsets.extend(e for e in (float(dev["low"]), float(dev["high"])) if e != 0)
    samples = [
        evaluate(spec, job["station"]["shaftZ"], ray, origin, part, objects, e, shift)
        for e in offsets
    ]
    order = {"fail": 0, "review": 1, "pass": 2}
    limiting = min(
        range(len(samples)),
        key=lambda i: (order[samples[i]["status"]], samples[i].get("margin", 0)),
    )
    point = samples[limiting]
    state, reason = point["status"], point["reason"]
    proof = "none"
    if state == "pass":
        if not dev:
            proof = "nominal"
        elif cardinal and (ray == shift or ray == [-v for v in shift]):
            # Collinear displacement preserves the hit. The longest ray
            # segment contains all shorter rays, both in the assembly and
            # relative to the emitter. Distance is affine on this interval.
            proof = "nested"
        else:
            state, reason = "review", "unproven"
    return {
        "status": state,
        "reason": reason,
        "proof": proof,
        "direction": ray,
        "selected": limiting,
        "samples": samples,
        "reserve": EPS,
    }
