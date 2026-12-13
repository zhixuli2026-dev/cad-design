"""Rigid translation of the nominal Ø32 shaft, restricted to the registered H01 B assembly."""

from functools import lru_cache
from itertools import pairwise
from math import ceil, isfinite, pi, radians, sin
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.GC import GC_MakeArcOfCircle
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_VERTEX
from OCP.TopoDS import TopoDS

from .assembly import bounds, relation
from .boundary import imported, read_release, release
from .engine import digest, encoded, geometry_lock
from .inspection import coordinates, parts, read_shape
from .seat_check import ENVELOPES, ORIGIN, translated

RADIUS, HALF, END = 16, 36, 64
START, FINISH = [0, 0], [0, END]
RULE = "H01-B-axial-v1"
RESERVE = 0.5


def value(x, upper):
    if type(x) not in (int, float) or not isfinite(x) or not 0.1 <= x <= upper or round(x, 1) != x:
        raise ValueError(f"请输入 0.1 至 {upper} mm 的数值，按 0.1 mm 递增")
    return float(x)


def cylinder(z, y, length=2 * HALF):
    axis = gp_Ax2(gp_Pnt(0, y, z), gp_Dir(0, 1, 0))
    return BRepPrimAPI_MakeCylinder(axis, RADIUS, length).Shape()


def sweep(z, start, end):
    """Exact union for one axis-parallel motion. No discretization or convex hull across bends."""
    y0, h0 = start
    y1, h1 = end
    if h0 == h1 and y0 != y1:
        return cylinder(z + h0, min(y0, y1) - HALF, 2 * HALF + abs(y1 - y0))
    if y0 != y1 or h0 == h1:
        raise ValueError("仅支持非零的轴向或竖直平移")
    low, high = sorted([z + h0, z + h1])
    r = RADIUS

    def p(x, h):
        return gp_Pnt(x, y0 - HALF, h)

    a, b, c, d = p(-r, low), p(r, low), p(r, high), p(-r, high)
    wire = BRepBuilderAPI_MakeWire()
    for edge in (
        BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(a, p(0, low - r), b).Value()),
        BRepBuilderAPI_MakeEdge(b, c),
        BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(c, p(0, high + r), d).Value()),
        BRepBuilderAPI_MakeEdge(d, a),
    ):
        wire.Add(edge.Edge())
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 2 * HALF, 0)).Shape()


def volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass()


def lip_limits(head):
    corners = [coordinates(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for v in parts(head, TopAbs_VERTEX)]
    # On the pinned part, the face nearest the shaft axis is the rectangular return lip.
    x = min(p[0] for p in corners)
    lip = {tuple(p) for p in corners if p[0] == x}
    if len(lip) != 4 or not 0 < x < RADIUS:
        raise ValueError("折边形状超出本次取轴试算范围")
    return min(p[1] for p in lip), x, min(p[2] for p in lip), max(p[2] for p in lip)


def witness(z, mid, start, end, body, check):
    """Confirm a pose independently. Distinguish swept common volume from a static collision."""
    options = [start, end]
    if start[0] == end[0] and start[1] < mid - z < end[1]:
        options.insert(0, [start[0], round(mid - z, 6)])
    for point in options:
        y, h = point
        hit = relation(cylinder(z + h, y - HALF), body)
        if hit["status"] == check["status"] and abs(hit["gap"] - check["gap"]) <= 1e-6:
            return {"point": point, **hit}
    raise ValueError("无法复现最小间隙位置，请检查扫掠与工位依据")


def analyze_path(z, points, bodies, clearance, mid):
    segments = []
    length = 0
    for i, (start, end) in enumerate(pairwise(points)):
        motion = sweep(z, start, end)
        dy, dz = abs(end[0] - start[0]), abs(end[1] - start[1])
        expected = (pi * RADIUS**2 + 2 * RADIUS * dz) * (2 * HALF + dy)
        if not BRepCheck_Analyzer(motion).IsValid() or abs(volume(motion) - expected) > 1e-5:
            raise ValueError("扫掠体无效或体积不一致，不能判定")
        checks = {name: relation(motion, body) for name, body in bodies.items()}
        if i == 0:
            if checks["seat"]["status"] != "contact":
                raise ValueError("离座起点不满足接触条件")
            checks["seat"]["release"] = True
        # All seat material lies below the starting axis. Every point separates monotonically
        # during the first vertical lift. Require the full working gap at the turn.
        for row in checks.values():
            row["ok"] = row.get("release", False) or (
                row["status"] == "separate" and row["gap"] >= clearance
            )

        def severity(name, checks=checks):
            r = checks[name]
            return (r.get("release", False), r["status"] != "interference", r["gap"])

        critical = min(checks, key=severity)
        focus = witness(z, mid, start, end, bodies[critical], checks[critical])
        length += dy + dz
        segments.append(
            {
                "checks": checks,
                "critical": critical,
                "focus": focus,
                "ok": all(r["ok"] for r in checks.values()),
            }
        )
    index = min(
        range(len(segments)),
        key=lambda n: (
            segments[n]["focus"]["status"] != "interference",
            segments[n]["focus"]["gap"],
        ),
    )
    return {
        "points": points,
        "segments": segments,
        "limiting": index,
        "length": round(length, 2),
        "ok": all(s["ok"] for s in segments),
    }


@lru_cache(maxsize=24)
def _calculate(raw, step, z, angle, clearance, lift, offset):
    with geometry_lock, TemporaryDirectory(prefix="cad-route-") as tmp:
        path = Path(tmp) / "part.step"
        head = imported(path, raw, "B")
        path.write_bytes(step)
        seat = translated(read_shape(path), ORIGIN)
        if (
            bounds(seat).CornerMax().Z() >= z
            or relation(cylinder(z, -HALF), seat)["status"] != "contact"
        ):
            raise ValueError("未能确认离座单调分离条件")
        base = BRepPrimAPI_MakeBox(*(gp_Pnt(*v) for v in ENVELOPES["base"])).Shape()
        bodies = {"head": head, "seat": seat, "base": base}
        edge, inner, bottom, top = lip_limits(head)
        mid = (bottom + top) / 2
        reach = (RADIUS**2 - inner**2) ** 0.5
        # The closest part of the registered lip is a rectangular face at X=inner.
        # This independent interval drives highlighting, never the acceptance decision.
        band = [round(bottom - reach - z, 6), round(top + reach - z, 6)]
        goal = clearance + RESERVE
        recommendation = {
            "edge": edge,
            "half": HALF,
            "reserve": RESERVE,
            "angle": angle,
            "lift": ceil(goal / sin(radians(angle / 2))),
            "offset": ceil(HALF - edge + goal),
        }
        if lift is None:
            lift, offset = float(recommendation["lift"]), float(recommendation["offset"])
        direct = analyze_path(z, [START, FINISH], bodies, clearance, mid)
        detour = analyze_path(
            z, [START, [0, lift], [-offset, lift], [-offset, END], FINISH], bodies, clearance, mid
        )
        return {
            "lipBand": band,
            "suggestion": recommendation,
            "straight": direct,
            "detour": detour,
            "lift": lift,
            "offset": offset,
            "clearance": clearance,
            "rule": RULE,
        }


def plan(boundary, item, angle, dev, locked, clearance, lift=None, offset=None):
    if boundary["pin"] != release("B"):
        raise ValueError("此演练针对已采用的检测头 B。请先核对上游修订，原工位未变。")
    if (lift is None) != (offset is None):
        raise ValueError("手改时须同时给出首抬和轴向让位量")
    if lift is not None:
        lift, offset = value(lift, 63.9), value(offset, 24)
    # PostgreSQL and STEP readers may represent the same nominal angle as 120 or 120.0.
    angle = float(angle)
    dev = float(dev)
    result = _calculate(
        read_release(boundary["pin"]),
        item["step"],
        item["shaftZ"],
        angle,
        value(clearance, 5),
        lift,
        offset,
    )
    basis = digest(
        encoded(
            [
                boundary["basis"],
                dev,
                locked,
                digest(item["step"]),
                round(item["shaftZ"], 8),
                angle,
                ENVELOPES["base"],
                RADIUS,
                HALF,
                END,
                RESERVE,
                RULE,
            ]
        )
    )
    return {**result, "basis": basis}


def recipe(report):
    return {k: report[k] for k in ("basis", "clearance", "lift", "offset", "rule")}


def adopted(data, boundary, item, angle, dev, locked):
    if data is None:
        return None
    report = plan(
        boundary, item, angle, dev, locked, data["clearance"], data["lift"], data["offset"]
    )
    if recipe(report) != data or not report["detour"]["ok"]:
        raise ValueError("路径依据过期或净空不足，不能沿用")
    return report
