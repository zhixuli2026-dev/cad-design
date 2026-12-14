"""Setting contacts and continuous straight withdrawal, in the isolated OCCT worker."""

from itertools import pairwise
from math import hypot, radians, sin
from pathlib import Path

from OCP.GeomAbs import GeomAbs_Plane
from OCP.TopAbs import TopAbs_VERTEX

from .assembly import relation
from .attitude_check import bound_channels, moved
from .carrier_check import faces, patch
from .chain_check import box, dimensions, evidence, mesh, near, sourced
from .engine import digest, encoded
from .incoming_check import extent, hardware, measure, require
from .inspection import parts
from .joint_check import cyl
from .route import sweep, volume
from .seat_check import translated


def verify_profile(shape, step, rise):
    dimensions(shape, [0, -4, 0, step + 6, 0, 20])
    near(volume(shape), 4 * ((step + 6) * rise + 4 * (12 - rise) + 6 * 8))
    require(all(s.GetType() == GeomAbs_Plane for _, s in faces(shape)), "台肩必须是平面")
    actual = {tuple(round(x, 5) for x in extent(v)[:3]) for v in parts(shape, TopAbs_VERTEX)}
    contour = [
        (0, 0),
        (0, rise),
        (step + 2, rise),
        (step + 2, 12),
        (step, 12),
        (step, 20),
        (step + 6, 20),
        (step + 6, 0),
    ]
    expected = {(round(x, 5), y, z) for x, z in contour for y in (-4, 0)}
    require(actual == expected, "定位件轮廓未跟随尺寸更新")


def evaluate_setting(job):
    spec = job["chain"]
    p = spec["setting"]
    b = p["basis"]
    state = job["station"]
    block = sourced("block", spec["blockSha"], 10)
    verify_profile(block, p["step"], p["land"])
    mount = moved(
        sourced("carrier", spec["mountSha"], 13),
        [-1, 0, 0, b["skin"], 0, -1, 0, -b["span"] / 2, 0, 0, 1, 30],
    )
    base = translated(sourced("base", spec["baseSha"], 8), [-36, -24, 20])
    near(extent(mount)[3], b["skin"])
    near(extent(base)[3], b["base"])
    near(b["skin"] - b["base"], p["step"])
    head, _ = measure(job, Path("part.step"))
    h = extent(head)
    radius = max(hypot(x - b["axis"], y) for x in (h[0], h[3]) for y in (h[1], h[4]))
    motion = b["x"] + 2 * radius * sin(radians(b["yaw"]) / 2)
    obstacles = hardware(Path("seat.step"), state)
    del obstacles["base"]
    need = {"shaft": spec["target"], "seat": 1}
    obstacles["head"] = head
    if spec["neighbors"]:
        s = spec["neighbors"][0]
        obstacles["neighbor"], _ = measure({**job, "pose": s["pose"]}, Path("fixed-0.step"))
        need["neighbor"] = s["clearance"]
    for i, (a, end) in enumerate(pairwise(state["points"])):
        key = f"leg-{i}"
        obstacles[key] = sweep(state["shaftZ"], a, end)
        need[key] = spec["target"]
    for i, y in enumerate((-b["pitch"] / 2, b["pitch"] / 2)):
        r = spec["inputs"]["mount"] + b["radial"]
        obstacles[f"driver{i}"] = cyl(b["axis"], y, 4 - b["driver"], 2.5 + r, 16 + b["driver"])
        obstacles[f"shank{i}"] = cyl(b["axis"], y, 20, 1.2 + r, 13)
    rows = []
    envelopes = {}
    visuals = {}
    x = b["base"]
    end = b["skin"] + 6 + p["release"]
    for i, origin in enumerate(p["origins"]):
        name = f"setting{i}"
        y = origin[1]
        placed = translated(block, origin)
        visuals[name] = mesh(placed)
        dimensions(placed, [x, y - 4, 22, b["skin"] + 6, y, 42])
        # Each horizontal section is a single interval. Sweeping toward +X
        # extends its right endpoint, including every intermediate position.
        segments = [
            box([lo, y - 4, z0], [end, y, z1])
            for lo, z0, z1 in (
                (x, 22, 22 + p["land"]),
                (b["skin"] + 2, 22 + p["land"], 34),
                (b["skin"], 34, 42),
            )
        ]
        contacts = {}
        removed = translated(placed, [p["release"], 0, 0])
        for k, body, level in (("base", base, x), ("carrier", mount, b["skin"])):
            seated = relation(placed, body, exact=True, locate=True)
            contacts[k] = {
                "seat": seated,
                "area": round(patch(placed, body, 1, level), 7),
                "released": relation(removed, body, exact=True),
                "path": [relation(s, body, exact=True) for s in segments],
            }
        guard = b["stock"] + 0.2
        cover = box(
            [x - guard, y - 4 - p["yTol"], 22 - p["zTol"]],
            [end + guard, y + p["yTol"], 42 + p["zTol"]],
        )
        envelopes[name] = cover
        tests = {
            k: evidence(
                relation(cover, body, exact=True),
                need.get(k, 0),
                movement=motion if k == "head" else 0,
            )
            for k, body in obstacles.items()
        }
        rows.append(
            {"origin": origin, "contacts": contacts, "checks": tests, "envelope": extent(cover)}
        )
    control = {"x": b["x"], "angle": b["yaw"]}
    channels = {}
    for point in spec["points"]:
        cert = bound_channels(point, head, mount, envelopes, b["axis"], control)
        channels[point["code"]] = {k: cert[k] for k in envelopes}
    proof = {
        "placements": rows,
        "between": evidence(relation(*envelopes.values(), exact=True), 0),
        "channels": channels,
        "volume": round(volume(block), 6),
        "bounds": extent(block),
        "count": 2,
    }
    response = {"basis": digest(encoded(job)), "proof": proof, "meshes": visuals}
    if spec.get("datums"):
        from .datum_check import catalog

        response["fixed"] = catalog(base, spec["baseSha"], assembly=True)
        from .guide_check import sockets

        response["sockets"] = sockets(base, response["fixed"])
    if "guide" in spec:
        from .guide_check import verify

        response["guide"] = verify(spec, block, base, mount, obstacles, need, motion, control)
    if "saddle" in spec:
        from .saddle_check import inspect_saddle

        response["saddle"] = inspect_saddle(
            spec, block, base, mount, obstacles, need, motion, control
        )
        if "passage" in spec:
            from .passage_check import confirm

            response["saddle"]["boundary"] = confirm(
                spec, base, mount, obstacles, need, motion, control
            )
    return response
