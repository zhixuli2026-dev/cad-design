"""Read and independently verify a removable headed pin and its axial sweep. Worker only."""

from math import hypot, pi, radians, sin
from pathlib import Path

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
from OCP.TopoDS import TopoDS

from . import guide_plan as plan
from . import registration as reg
from .assembly import relation
from .attitude_check import bound_channels
from .carrier_check import patch
from .chain_check import box, checked, evidence, mesh
from .datum_check import catalog, coords
from .engine import digest, encoded
from .incoming_check import extent, read_part, require
from .inspection import parts
from .route import volume
from .seat_check import translated


def cylinders(body):
    values = []
    for i, raw in enumerate(parts(body, TopAbs_FACE), 1):
        f = TopoDS.Face(raw)
        a = BRepAdaptor_Surface(f)
        if a.GetType() != GeomAbs_Cylinder:
            continue
        cyl = a.Cylinder()
        require(abs(a.LastUParameter() - a.FirstUParameter() - 2 * pi) < 1e-7, "只支持完整单圆柱面")
        values.append(
            {
                "id": i,
                "diameter": round(2 * cyl.Radius(), 8),
                "direction": coords(cyl.Axis().Direction()),
                "inside": f.Orientation() == TopAbs_REVERSED,
                "line": coords(cyl.Location()),
                "length": round(a.LastVParameter() - a.FirstVParameter(), 8),
            }
        )
    return values


def cylinder(center, d, length):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*center), gp_Dir(0, 0, 1)), d / 2, length).Shape()


def base_copy(fixed):
    b = fixed["bounds"]
    shape = box(b[:3], b[3:])
    for h in fixed["bores"]:
        drill = cylinder([h["x"], h["y"], b[2] - 1], h["diameter"], b[5] - b[2] + 2)
        shape = checked(BRepAlgoAPI_Cut(shape, drill))
    return shape


def sockets(base, meta):
    faces = meta["planes"]
    holes = cylinders(base)
    bounds = meta["bounds"]
    bottom, top = bounds[2], bounds[5]
    bores = []
    require(len(holes) == 2 and len(faces) == 6 and meta["count"] == 8, "需要当前双孔基座")
    for h in holes:
        require(
            h["inside"]
            and abs(h["direction"][2]) > 1 - 1e-10
            and abs(h["length"] - top + bottom) < 1e-6,
            "基座需为竖直通孔",
        )
        x, y, _ = h["line"]
        bores.append({"id": h["id"], "diameter": h["diameter"], "x": x, "y": y})
    bores.sort(key=lambda b: b["y"])
    sides = [{"id": p["id"], "n": p["n"]} for p in faces if abs(p["n"][2]) < 1e-10]
    require(len(sides) == 4 and all(max(map(abs, p["n"])) == 1 for p in sides), "基座定向面异常")
    (seat,) = [p["id"] for p in faces if p["n"][2] == -1]
    fixed = {
        "sha256": meta["sha256"],
        "bounds": bounds,
        "bottom": bottom,
        "top": top,
        "seat": seat,
        "directions": sides,
        "bores": bores,
    }
    require(abs(volume(base_copy(fixed)) - volume(base)) < 1e-5, "基座外形不匹配")
    return fixed


def move(s, m):
    tr = gp_Trsf()
    tr.SetValues(*m)
    return BRepBuilderAPI_Transform(s, tr, True).Shape()


def body(pin, handle):
    (shape,) = parts(checked(BRepAlgoAPI_Fuse(pin, handle)), TopAbs_SOLID)
    return shape


def same(a, b):
    common = BRepAlgoAPI_Common(a, b)
    require(common.IsDone() and not common.Shape().IsNull(), "无法核对导向外形")
    v = volume(common.Shape())
    require(max(abs(volume(a) - v), abs(volume(b) - v)) < 1e-6, "实体与重建轮廓不符")


def read_tool():
    path = Path("tool.step")
    raw = path.read_bytes()
    part, _ = read_part(path, raw)
    meta = catalog(part, digest(raw))
    values = cylinders(part)
    require(
        len(values) == 1
        and not values[0]["inside"]
        and len(meta["planes"]) == 7
        and meta["count"] == 8,
        "请选择一体式矩形手柄、单外圆柱的直肩销",
    )
    c = values[0]
    d = c["diameter"]
    depth = c["length"]
    require(
        0.2 <= d <= 20 and 0.5 <= depth <= 50 and max(map(abs, meta["bounds"])) <= 500,
        "来件超出临时销尺寸范围",
    )

    def on_axis(f):
        return hypot(*reg.cross(reg.add(f["center"], c["line"], -1), c["direction"])) < 1e-6

    caps = [
        f
        for f in meta["planes"]
        if abs(f["area"] - pi * (d / 2) ** 2) < 1e-6
        and on_axis(f)
        and abs(reg.dot(f["n"], c["direction"])) > 0.99999999
    ]
    require(len(caps) == 1, "无法唯一确定销端")
    cap = caps[0]
    axis = cap["n"]
    center = reg.clean(reg.add(cap["center"], axis, -depth))
    front = [f for f in meta["planes"] if f != cap and reg.dot(axis, f["n"]) > 0.99999999]
    rear = [f for f in meta["planes"] if reg.dot(axis, f["n"]) < -0.99999999]
    require(len(front) == len(rear) == 1, "需要单一平面止肩")
    t = round(reg.dot(reg.add(center, rear[0]["center"], -1), axis), 8)
    require(0.25 <= t <= 20, "手柄厚度超出范围")
    wall = [f for f in meta["planes"] if abs(reg.dot(axis, f["n"])) < 1e-8]
    require(len(wall) == 4, "需要四个手柄侧面")
    sides = []
    for f in wall:
        x = f["n"]
        y = reg.cross(axis, x)

        def edge(direction):
            hits = [u for u in wall if reg.dot(direction, u["n"]) > 0.99999999]
            require(len(hits) == 1, "手柄需为矩形")
            return round(reg.dot(direction, reg.add(hits[0]["center"], center, -1)), 8)

        span = [edge(x), edge([-v for v in x]), edge([-v for v in y]), edge(y)]
        require(min(span) > d / 2 + 0.05 and max(span) <= 50, "需保留完整销肩")
        sides.append({"id": f["id"], "n": x, "span": span})
    current = sides[0]
    a, b, l, r = current["span"]
    ref = body(cylinder([0, 0, 0], d, depth), box([-b, -l, -t], [a, r, 0]))
    rotation = reg.align([0, 0, 1], [1, 0, 0], axis, current["n"])
    same(part, move(ref, reg.matrix(rotation, center)))
    facts = {
        "sha256": meta["sha256"],
        "bounds": meta["bounds"],
        "diameter": d,
        "depth": depth,
        "thickness": t,
        "origin": center,
        "axis": axis,
        "pin": c["id"],
        "shoulder": front[0]["id"],
        "cap": cap["id"],
        "count": meta["count"],
        "planes": meta["planes"],
        "sides": sides,
    }
    return part, facts


def stage(q, p, tool, base, beam, reach):
    x, y, z = p["placement"]["center"]
    length = tool["depth"]
    d = tool["diameter"]
    a = plan.handle(p, tool, reach)
    b = plan.handle(p, tool, reach, q.travel)
    seated = body(cylinder([x, y, z], d, length), box(a[:3], a[3:]))
    out = translated(seated, [0, 0, -q.travel])
    # Sweeping each component separately is exact here. The cylinder and box translate along Z.
    sweep = body(cylinder([x, y, z], d, length), box(b[:3], b[3:]))
    entered = min(length, extent(base)[5] - z)
    footprint = round(patch(seated, base, 3, z), 7)
    contact = relation(seated, base, exact=True)
    relation_path = relation(sweep, base, exact=True)
    release = relation(out, base, exact=True)
    issues = []

    def check(good, code):
        if not good:
            issues.append(code)

    check(q.phase == "temporary", "phase")
    check(p["fit"].get("ok") is True, "limits" if q.limits else "unknown")
    check(
        p["fit"]["nominalRadial"] > 1e-6
        and contact["status"] == "contact"
        and relation_path["status"] == "contact",
        "diameter",
    )
    check(entered >= q.length - 1e-9, "guide")
    check(footprint >= q.area - 1e-8, "area")
    check(reach >= p["minimum"] - 1e-9, "retain")
    check(
        release["status"] == "separate"
        and release["exactGap"] + 1e-9 >= q.clearance
        and q.travel >= length + q.clearance - 1e-9,
        "stroke",
    )
    check(beam is not None, "boundary")
    obstruction = None
    if beam is not None:
        rail = evidence(relation(sweep, beam, exact=True), q.clearance)
        check(rail["safe"], "rail")
        check(evidence(relation(beam, base, exact=True), q.clearance)["safe"], "survey")
        intervals = []
        for what, lower, upper, overlap in (
            (
                "handle",
                a[2],
                a[5],
                all(min(a[i + 3], q.beam.hi[i]) - max(a[i], q.beam.lo[i]) >= -1e-9 for i in (0, 1)),
            ),
            (
                "shaft",
                z,
                z + length,
                hypot(*(max(q.beam.lo[i] - v, v - q.beam.hi[i], 0) for i, v in enumerate((x, y))))
                <= d / 2 + 1e-9,
            ),
        ):
            begin = max(0, lower - q.beam.hi[2])
            end = min(q.travel, upper - q.beam.lo[2])
            if overlap and begin <= end:
                intervals.append(
                    {
                        "feature": what,
                        "exit": [round(begin, 8), round(end, 8)],
                        "entry": [round(q.travel - end, 8), round(q.travel - begin, 8)],
                    }
                )
        obstruction = {
            "path": rail,
            "intervals": intervals,
            "start": evidence(relation(seated, beam, exact=True), q.clearance),
            "end": evidence(relation(out, beam, exact=True), q.clearance),
        }
    return (
        {
            "reach": reach,
            "pad": footprint,
            "length": entered,
            "bounds": extent(seated),
            "volume": round(volume(seated), 7),
            "issues": issues,
            "seat": contact["status"],
            "basePath": relation_path["status"],
            "released": evidence(release, q.clearance),
            "rail": obstruction,
        },
        seated,
        sweep,
    )


def evaluate(task, fixed, base=None, *, known=None, proposed=None):
    q = plan.Task.model_validate_json(encoded(task))
    original, tool = known if known is not None else read_tool()
    require(q.sha256 == tool["sha256"], "来件已变")
    p = plan.design(q.model_dump(), fixed, tool)
    if base is None:
        base = base_copy(fixed)
    beam = box(q.beam.lo, q.beam.hi) if q.beam else None
    before, installed, path = stage(q, p, tool, base, beam, p["reach"])
    same(installed, move(original, p["placement"]["matrix"]))
    after = before
    chosen = installed
    origin_issues = set(before["issues"])
    trial = None
    if proposed is not None:
        require(
            proposed == p["reach"]
            or (p["mode"] == "trim" and p["minimum"] <= proposed < p["reach"]),
            "候选超出缩短许可",
        )
        trial = proposed
    elif q.manual is not None or origin_issues == {"rail"}:
        trial = plan.shorten(q, p, tool)
    if trial is not None and trial != p["reach"]:
        after, chosen, path = stage(q, p, tool, base, beam, trial)
        # Restrict the actual transformed solid to the authorized end plane.
        x, y, z = p["placement"]["center"]
        a, b, _ = p["placement"]["clock"]
        low = [x - 100, y - 100, z - 100]
        high = [x + 100, y + 100, z + 100]
        for k, v in enumerate((a, b)):
            if v:
                (low if v < 0 else high)[k] = [x, y][k] + v * trial
        same(chosen, checked(BRepAlgoAPI_Common(installed, box(low, high))))
    why = (
        "check"
        if p["mode"] == "check"
        else "review"
        if after["issues"]
        else "manual"
        if q.manual is not None
        else "trim"
        if after != before
        else "keep"
    )
    neighbor = None
    if why == "trim" and proposed is None:
        larger = min(p["reach"], round(trial + 0.1, 8))
        other, _, _ = stage(q, p, tool, base, beam, larger)
        require("rail" in other["issues"], "相邻端距也能通过，需复核最小改动")
        neighbor = {"reach": larger, "gap": other["rail"]["path"]["lower"]}
    report = {
        "neighbor": neighbor,
        "request": task,
        "baseSha": fixed["sha256"],
        "plan": p,
        "before": before,
        "after": after,
        "state": why,
        "shape": plan.signature(tool, p["placement"]["side"]),
    }
    return {**report, "preview": reg.identity(report)}, installed, chosen, path, beam


def inspect(job):
    query = job["guide"]
    result = {"basis": reg.identity(job)}
    if "comparison" in query:
        from .guide_screen import compare

        return {**result, **compare(query["comparison"], query["fixed"])}
    if "task" not in query:
        item, tool = read_tool()
        require(tool["sha256"] == query["sha256"], "原件摘要不符")
        return {**result, "tool": tool, "mesh": mesh(item)}
    review, old, new, _, beam = evaluate(query["task"], query["fixed"])
    return {
        **result,
        "review": review,
        "original": mesh(old),
        "candidate": mesh(new),
        "beam": mesh(beam) if beam else None,
    }


def verify(spec, block, base, mount, obstacles, need, motion, control):
    q = spec["guide"]
    fixed = sockets(base, catalog(base, spec["baseSha"], assembly=True))
    require(fixed == q["fixed"], "原孔位置或基座外形有变")
    if "selection" in q:
        from .guide_screen import selected

        review, chosen, bodies = selected(q, fixed, base)
    else:
        review, _, chosen, path, beam = evaluate(q["task"], fixed, base)
        bodies = {"sweep": path, "beam": beam}
    require(
        review["preview"] == q["preview"]
        and review["state"] in ("manual", "keep", "trim")
        and bodies["beam"] is not None,
        "原件、工位或预览已变，请重算",
    )
    clearance = q["task"]["clearance"]
    b = spec["setting"]["basis"]
    bore = review["plan"]["placement"]["bore"]
    i = fixed["bores"].index(bore)
    require(
        abs(bore["x"] - b["axis"]) < 1e-6 and abs(bore["y"] - (i - 0.5) * b["pitch"]) < 1e-6,
        "借孔不对应原紧固位置",
    )
    excluded = [f"shank{i}", f"driver{i}"]
    others = {**obstacles, "carrier": mount}
    for k, o in enumerate(spec["setting"]["origins"]):
        others[f"setting{k}"] = translated(block, o)
    h = extent(mount)
    radius = max(hypot(x - b["axis"], y) for x in (h[0], h[3]) for y in (h[1], h[4]))
    shifts = {"head": motion, "carrier": b["x"] + 2 * radius * sin(radians(b["yaw"]) / 2)}
    checks = {}
    for name, body_ in bodies.items():
        checks[name] = {}
        for key, other in others.items():
            if name in {"sweep", "grip"} and key in excluded:
                continue
            result = evidence(
                relation(body_, other, exact=True),
                max(need.get(key, 0), clearance),
                movement=shifts.get(key, 0),
            )
            require(result["safe"], f"{name} 与工位 {key} 间隙不足，请协商")
            checks[name][key] = result
    channels = {}
    for point in spec["points"]:
        proof = bound_channels(point, obstacles["head"], mount, bodies, b["axis"], control)
        channels[point["code"]] = {name: proof[name] for name in bodies}
        require(
            all(proof[n]["safe"] and proof[n]["lower"] >= clearance for n in bodies),
            "导向销或现场横梁影响测线",
        )
    saved = Path("fitted.step")
    writer = STEPControl_Writer()
    require(
        writer.Transfer(chosen, STEPControl_AsIs) == IFSelect_RetDone
        and writer.Write(str(saved)) == IFSelect_RetDone,
        "无法导出结果",
    )
    raw = saved.read_bytes()
    roundtrip, _ = read_part(saved, raw)
    same(chosen, roundtrip)
    return {
        "preview": review["preview"],
        **({"choice": q["selection"]["witness"]} if "selection" in q else {}),
        "omittedDuringSetup": excluded,
        "checks": checks,
        "channels": channels,
        "step": digest(raw),
        "bounds": extent(roundtrip),
    }
