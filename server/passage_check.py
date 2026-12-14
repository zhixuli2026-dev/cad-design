"""Independent fixed STEP against the exact axis-aligned sections of a setting assembly.

All STEP input is parsed inside incoming_worker. No mesh contributes to a decision.
"""

from math import ceil, hypot, radians, sin
from pathlib import Path

from .assembly import relation
from .attitude_check import bound_channels
from .chain_check import box, evidence, mesh
from .engine import digest, encoded
from .incoming_check import extent, external, require


def incoming(q):
    path = Path("boundary.step")
    raw = path.read_bytes()
    pose = q["request"]["pose"]
    require(digest(raw) == pose["sha256"], "边界件与本次位姿引用的原件不符")
    shape, n, local, size, tr, world, volume = external(path, raw, pose)
    info = {
        "sha256": digest(raw),
        "bytes": len(raw),
        "unit": "mm",
        "faces": n,
        "size": size,
        "local": local,
        "bounds": world,
        "volume": round(volume, 6),
        "matrix": [round(tr.Value(i, j), 12) for i in range(1, 4) for j in range(1, 5)],
    }
    return shape, info


def regions(q, width):
    a = q["saddle"]
    p = q["setting"]
    x = a["origin"][0]
    m = x + a["depth"]
    shapes = {
        "wing": [x, -width / 2, 18, m, width / 2, 22],
        "stem": [x, -3, 22, m, 3, 50],
        **a["tools"],
    }
    skin = p["basis"]["skin"]
    for i, (u, v, z) in enumerate(p["origins"]):
        for key, lo, bottom, top in (
            ("land", u, z, z + p["land"]),
            ("neck", skin + 2, z + p["land"], 34),
            ("upper", skin, 34, 42),
        ):
            shapes[f"setting{i}.{key}"] = [lo, v - 4, bottom, skin + 6, v, top]
    require(
        a["release"] == p["release"] == 8 and a["open"] == 3 and len(shapes) == 11,
        "动作与截面不完整",
    )
    return shapes


def envelope(name, r, x0, x1, j0=0, j1=0):
    s = {"jaw0": -1, "jaw1": 1}.get(name, 0)
    u, v, z, m, n, h = r
    return [
        u + min(x0, x1),
        v + min(j0 * s, j1 * s),
        z,
        m + max(x0, x1),
        n + max(j0 * s, j1 * s),
        h,
    ]


def compare(body, r, expand=(0, 0, 0), locate=False):
    dims = box([r[i] - expand[i] for i in range(3)], [r[i + 3] + expand[i] for i in range(3)])
    result = relation(dims, body, exact=True, locate=locate)
    data = {
        "status": result["status"],
        "gap": round(result["exactGap"], 9),
        "volume": result["volume"],
    }
    if locate:
        if "zone" in result:
            data["zone"] = result["zone"]
        elif "closest" in result:
            data["closest"] = result["closest"]
    return data


def enough(row, gap):
    return row["status"] == "separate" and row["gap"] >= gap


def scan(body, name, r, guard, gap):
    span = envelope(name, r, 0, 8)
    nominal = compare(body, span)
    protected = compare(body, span, guard)
    row = {"sweep": nominal, "protected": protected, "clear": enough(protected, gap)}
    if name.startswith("jaw"):
        spread = envelope(name, r, 8, 8, 0, 3)
        row["open"] = compare(body, spread)
        row["openProtected"] = compare(body, spread, guard)
        row["clear"] = row["clear"] and enough(row["openProtected"], gap)
    return row


def contact(body, name, r, phase, start, end, axis):
    # Prefix containment is monotone even for disconnected collision windows.
    # Work in progress measured from the pertinent end, also for reversed travel.
    def bounds(a, b):
        u = start + a * (1 if end > start else -1)
        v = start + b * (1 if end > start else -1)
        return envelope(name, r, u, v) if axis == "x" else envelope(name, r, 8, 8, u, v)

    low, high = 0, abs(end - start)
    if compare(body, bounds(0, 0))["status"] != "separate":
        high = 0
    else:
        while high - low > 0.001:
            mid = (low + high) / 2
            if compare(body, bounds(0, mid))["status"] == "separate":
                low = mid
            else:
                high = mid
    # Report an actual static witness. A sweep volume is not a volume at a pose.
    best = None
    for d in (0, 0.0005, 0.01, 0.2):
        a = min(abs(end - start), high + d)
        hit = compare(body, bounds(a, a), locate=True)
        if hit["status"] == "separate":
            continue
        position = start + a * (1 if end > start else -1)
        best = {
            "x": position if axis == "x" else 8,
            "open": position if axis == "jaw" else 0,
            **hit,
        }
        if hit["status"] == "interference" and (d >= 0.01 or high == 0):
            break
    return {
        "name": name,
        "phase": phase,
        "axis": axis,
        "start": start,
        "end": end,
        "progress": [low, high],
        "pose": best,
    }


def first(body, pieces, rows, reverse, handoff_hits):
    order = [("withdraw", "sweep", 0, 8, "x"), ("release", "open", 0, 3, "jaw")]
    if reverse:
        order = [("grip", "open", 3, 0, "jaw"), ("seat", "sweep", 8, 0, "x")]
    for phase, key, start, end, axis in order:
        events = [
            contact(body, k, pieces[k], phase, start, end, axis)
            for k, v in rows.items()
            # At the start of the return trip the gripper is already open. The stationary
            # saddle and locators can be obstructed before either finger starts to close.
            if (phase == "grip" and k in handoff_hits)
            or (key in v and v[key]["status"] != "separate")
        ]
        if events:
            events.sort(key=lambda e: (e["progress"][1], e["name"]))
            # Do not impose an order below the bisection resolution.
            hit = events[0]
            hit["ties"] = [e["name"] for e in events if e["progress"][0] <= hit["progress"][1]]
            return hit
    return None


def assessment(q, body, width, *, detail=True):
    parts = regions(q, width)
    guard = [q["saddle"]["guard"], 0.1, 0.1]
    gap = q["gap"]
    rows = {k: scan(body, k, v, guard, gap) for k, v in parts.items()}
    failing = sorted(k for k, v in rows.items() if not v["clear"])
    statuses = [r[k]["status"] for r in rows.values() for k in ("sweep", "open") if k in r]
    state = next(
        (k for k in ("interference", "contact") if k in statuses), "margin" if failing else "clear"
    )
    rawmin = min(r[k]["gap"] for r in rows.values() for k in ("sweep", "open") if k in r)
    minimum = min(
        r[k]["gap"] for r in rows.values() for k in ("protected", "openProtected") if k in r
    )
    all_boxes = [envelope(k, v, 0, 8, 0, 3) for k, v in parts.items()]
    union = [min(b[i] for b in all_boxes) for i in range(3)] + [
        max(b[i] for b in all_boxes) for i in range(3, 6)
    ]
    result = {
        "width": width,
        "state": state,
        "fails": failing,
        "rows": rows,
        "minimum": minimum,
        "nominal": rawmin,
        "hull": compare(body, union, guard),
    }
    if detail:
        ends = {}
        for key, x, j in (("seat", 0, 0), ("pulled", 8, 0), ("handoff", 8, 3)):
            vals = {k: compare(body, envelope(k, v, x, x, j, j)) for k, v in parts.items()}
            ends[key] = {
                "gap": min(v["gap"] for v in vals.values()),
                "hits": sorted(k for k, v in vals.items() if v["status"] != "separate"),
            }
        result["exit"] = first(body, parts, rows, False, ())
        result["entry"] = first(body, parts, rows, True, ends["handoff"]["hits"])
        result["endpoints"] = ends
    return result


def widest(q, body, original):
    # Shrinking the two wing ends leaves all other regions unchanged.
    a = q["saddle"]
    if original["state"] == "clear":
        return a["width"], []
    if original["fails"] != ["wing"]:
        return None, []
    lo = ceil(a["minWidth"] * 10 - 1e-8) - 1
    hi = round(a["width"] * 10)
    attempts = []
    while hi - lo > 1:
        mid = (lo + hi) // 2
        r = envelope("wing", regions(q, mid / 10)["wing"], 0, 8)
        test = compare(body, r, [a["guard"], 0.1, 0.1])
        attempts.append({"width": mid / 10, **test})
        if enough(test, q["gap"]):
            lo = mid
        else:
            hi = mid
    return (lo / 10 if lo / 10 + 1e-8 >= a["minWidth"] else None), attempts


def negotiate(q, body, bounds):
    # A sufficient change to negotiate: clearance along Y from this shift
    # onwards. Sweep each protected prism in the opposite direction in the
    # fixed part frame. Tail containment is monotone even for a hooked STEP.
    a = q["saddle"]
    width = a["width"] if q["request"]["locked"] else a["minWidth"]
    gap = q["gap"]
    guard = [a["guard"], 0.1, 0.1]
    candidates = []
    for name, r in regions(q, width).items():
        spans = [envelope(name, r, 0, 8)]
        if name.startswith("jaw"):
            spans.append(envelope(name, r, 8, 8, 0, 3))
        for b in spans:
            if all(
                b[k + 3] + guard[k] + gap >= bounds[k] and b[k] - guard[k] - gap <= bounds[k + 3]
                for k in (0, 2)
            ):
                candidates.append((name, b))

    def trial(side, shift):
        for name, r in candidates:
            cover = r.copy()
            if side == 1:
                cover[4] -= shift
                if cover[4] + guard[1] + gap < bounds[1]:
                    continue
                cover[1] = bounds[1] - gap - 1
            else:
                cover[1] += shift
                if cover[1] - guard[1] - gap > bounds[4]:
                    continue
                cover[4] = bounds[4] + gap + 1
            if not enough(compare(body, cover, guard), gap):
                return name
        return None

    edge = max(9, width / 2, a["spacing"] / 2 + 2) + 0.1 + gap
    options = []
    for side, total in [(1, edge - bounds[1]), (-1, edge + bounds[4])]:
        lo, hi = 0, ceil(max(0, total) * 100) + 1
        hit = trial(side, 0)
        require(hit is not None, "未能重现协商边界")
        while hi - lo > 1:
            mid = (lo + hi) // 2
            blocker = trial(side, mid / 100)
            if blocker is None:
                hi = mid
            else:
                lo = mid
                hit = blocker
        require(trial(side, hi / 100) is None, "协商范围未核实")
        options.append({"shift": side * hi / 100, "previous": side * lo / 100, "blockedBy": hit})
    options.sort(key=lambda item: abs(item["shift"]))
    return {"atWidth": width, **options[0], "other": options[1]["shift"]}


def measured(q):
    from .datum_check import catalog
    from .datum_compare import compact, compare
    from .incoming_check import read_part
    from .registration import Binding, verify

    ref = q["datum"]
    path = Path("boundary.step")
    raw = path.read_bytes()
    current = catalog(read_part(path, raw)[0], digest(raw))
    part = compact(current)
    request = q["request"]
    result = verify(
        request["source"],
        ref["fixed"],
        part,
        Binding.model_validate(ref["binding"]),
        request["pose"],
    )
    require(result == ref["expected"], "实际基准与试摆结果有变")
    return {
        "binding": ref["binding"],
        "part": part,
        "fixed": ref["fixed"],
        "result": result,
        "reference": ref["reference"],
        "history": compare(ref["prior"], current) if ref["prior"] else None,
    }


def survey(job):
    q = job["passage"]
    body, info = incoming(q)
    a = q["saddle"]
    before = assessment(q, body, a["width"])
    check = q["mode"] == "check"
    locked = q["request"]["locked"]
    proposal, search = (None, []) if check or locked else widest(q, body, before)
    manual = q["manual"]
    chosen = a["width"] if check or locked else manual if manual is not None else proposal
    if chosen is None or chosen == a["width"]:
        after = before
    else:
        after = assessment(q, body, chosen)
    if after["state"] == "clear":
        result = "keep" if chosen == a["width"] else "resize"
    else:
        result = "review" if check or locked or manual is not None else "blocked"
    display = mesh(body)
    count = sum(len(f["indices"]) // 3 for f in display["faces"])
    require(0 < count <= 80000, "边界显示超过 80000 个三角形")
    data = {
        "boundary": info,
        "before": before,
        "after": after,
        "advice": result,
        "proposed": None if locked or check else proposal,
        "search": [] if locked or check else search,
        "negotiate": negotiate(q, body, info["bounds"])
        if result == "blocked" or (not check and locked and before["fails"])
        else None,
    }
    if "datum" in q:
        data["registration"] = measured(q)
    return {"basis": digest(encoded(job)), "review": data, "mesh": display}


def confirm(spec, base, mount, obstacles, need, motion, control):
    q = spec["passage"]
    body, info = incoming(q)
    width = spec["saddle"]["width"]
    require(spec["setting"] == q["setting"], "定位硬点已变")
    for k in ("depth", "tools", "release", "open", "spacing", "land", "limit", "guard"):
        require(spec["saddle"][k] == q["saddle"][k], "托架参数或许可有变")
    result = assessment(q, body, width)
    require(result["state"] == "clear", "候选托架与现场边界的运动间隙不足")
    b = spec["setting"]["basis"]
    skin = b["skin"]
    # Use the actual mount bounds for its rotation radius.
    h = extent(mount)
    require(abs(h[3] - skin) < 1e-5, "安装件右面有变")
    radius = max(hypot(x - b["axis"], y) for x in (h[0], h[3]) for y in (h[1], h[4]))
    shift = {"carrier": b["x"] + 2 * radius * sin(radians(b["yaw"]) / 2), "head": motion}
    checks = {
        k: evidence(
            relation(body, part, exact=True),
            max(need.get(k, 0), q["gap"]),
            movement=shift.get(k, 0),
        )
        for k, part in {**obstacles, "base": base, "carrier": mount}.items()
    }
    for k, v in checks.items():
        require(v["safe"], f"现场边界与原工位 {k} 间隙不足，需回查现场位姿或上游")
    channels = {}
    for point in spec["points"]:
        v = bound_channels(point, obstacles["head"], mount, {"boundary": body}, b["axis"], control)[
            "boundary"
        ]
        require(v["safe"] and v["lower"] >= q["gap"], "现场边界阻挡测线 " + point["code"])
        channels[point["code"]] = v
    proof = {"boundary": info, "motion": result, "checks": checks, "channels": channels}
    if "datum" in q:
        from .datum_check import catalog

        require(
            catalog(base, spec["baseSha"], assembly=True) == q["datum"]["fixed"],
            "上游装配基准与实体不符",
        )
        proof["registration"] = measured(q)
    return proof
