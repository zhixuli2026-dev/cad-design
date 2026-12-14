"""OCCT witnesses for the joined saddle and the local jaw/stop working volumes."""

from math import hypot, radians, sin

from OCP.GeomAbs import GeomAbs_Plane
from OCP.TopAbs import TopAbs_VERTEX

from .assembly import relation
from .attitude_check import bound_channels
from .carrier_check import faces, patch
from .chain_check import box, dimensions, evidence, mesh, near, sourced
from .incoming_check import extent, require
from .inspection import parts
from .route import volume
from .seat_check import translated


def profile(body, w, d):
    dimensions(body, [0, 0, 0, d, w, 32])
    near(volume(body), (w * 4 + 168) * d)
    require(all(s.GetType() == GeomAbs_Plane for _, s in faces(body)), "托架截面必须为平面")
    points = {
        (round(x, 5), round(y, 5), z)
        for x in (0, d)
        for y, z in (
            (0, 0),
            (w, 0),
            (w, 4),
            (w / 2 + 3, 4),
            (w / 2 + 3, 32),
            (w / 2 - 3, 32),
            (w / 2 - 3, 4),
            (0, 4),
        )
    }
    actual = {tuple(round(x, 5) for x in extent(v)[:3]) for v in parts(body, TopAbs_VERTEX)}
    require(points == actual, "托架轮廓未按两翼和顶面定位")


def mate(tool, body, axis, at, area):
    seat = relation(tool, body, exact=True)
    measured = patch(tool, body, axis, at)
    near(measured, area)
    require(seat["status"] == "contact" and measured > 0, "托架连接或夹持界面失效")
    return {"seat": seat, "area": round(measured, 6), "axis": axis, "at": at}


def inspect_saddle(spec, block, base, mount, obstacles, need, motion, control):
    a, p = spec["saddle"], spec["setting"]
    b = p["basis"]
    width, depth = a["width"], a["depth"]
    raw = sourced("saddle", spec["saddleSha"], 10)
    profile(raw, width, depth)
    x, y, z = a["origin"]
    support = translated(raw, [x, y, z])
    dimensions(support, [b["skin"] + 1.5, -width / 2, 18, b["skin"] + 1.5 + depth, width / 2, 50])
    bodies = {f"setting{i}": translated(block, t) for i, t in enumerate(p["origins"])}
    joints = {k: mate(v, support, 3, 22, 4 * min(4.5, depth)) for k, v in bodies.items()}
    pads = {k: box(v[:3], v[3:]) for k, v in a["tools"].items()}
    meshes = {"saddle": mesh(support), **{k: mesh(v) for k, v in pads.items()}}
    travel = p["release"]
    jaws = {}
    for i, s in enumerate((-1, 1)):
        name = f"jaw{i}"
        pad = pads[name]
        lo = a["tools"][name][:3]
        hi = a["tools"][name][3:]
        dy = s * a["open"]
        lo[1] += min(0, dy)
        hi[1] += max(0, dy)
        # Relative sweep at X+8 in the co-moving saddle frame.
        cover = box(lo, hi)
        jaws[name] = {
            **mate(pad, support, 2, s * 3, 15),
            "sweep": relation(cover, support, exact=True),
            "opened": relation(translated(pad, [0, dy, 0]), support, exact=True),
            "clear": {
                k: evidence(relation(cover, v, exact=True), 0)
                for k, v in {
                    **bodies,
                    "stop": pads["stop"],
                    "opposite": pads[f"jaw{1 - i}"],
                }.items()
            },
        }
    crown = mate(pads["stop"], support, 3, 50, 10)
    crown["blocks"] = {
        k: evidence(relation(pads["stop"], v, exact=True), 0) for k, v in bodies.items()
    }
    # A conservative union cover for the entire foot, grip, both pads from closed
    # to fully open, and top stop. It covers approach, supported hold and exit.
    guard = b["stock"] + 0.2
    cover = box(
        [x - guard, -max(9, width / 2) - p["yTol"], 18 - p["zTol"]],
        [x + depth + travel + guard, max(9, width / 2) + p["yTol"], 52 + p["zTol"]],
    )
    for body in [support, *pads.values()]:
        bounds = extent(body)
        require(bounds[0] >= x - 1e-6 and bounds[3] <= x + depth + 1e-6, "工具超出托架厚度")
    require(a["open"] == 3 and travel == 8, "夹指行程超出全程包络")
    all_bodies = {**obstacles, "base": base, "carrier": mount}
    bounds = extent(mount)
    radius = max(
        hypot(q - b["axis"], r) for q in (bounds[0], bounds[3]) for r in (bounds[1], bounds[4])
    )
    movement = {"head": motion, "carrier": b["x"] + 2 * radius * sin(radians(b["yaw"]) / 2)}
    checks = {
        k: evidence(
            relation(cover, v, exact=True),
            need.get(k, 0),
            movement=movement.get(k, 0),
        )
        for k, v in all_bodies.items()
    }
    channels = {}
    for point in spec["points"]:
        cert = bound_channels(
            point, obstacles["head"], mount, {"saddle": cover}, b["axis"], control
        )
        channels[point["code"]] = cert["saddle"]
    return {
        "meshes": meshes,
        "proof": {
            "volume": round(volume(raw), 6),
            "bounds": extent(support),
            "envelope": extent(cover),
            "checks": checks,
            "channels": channels,
            "joints": joints,
            "grip": jaws,
            "stop": crown,
        },
    }
