"""Conservative bounds over a signed interval of one assembly translation."""

from collections import deque
from decimal import Decimal
from itertools import pairwise
from math import inf, isfinite, nextafter
from pathlib import Path

from . import route
from .assembly import relation
from .boundary import LIFTS
from .incoming_check import hardware, require, segment
from .seat_check import translated

# Trial numerical reserve in mm, independent of the specified installation error.
RESERVE = 1e-6
CONTACT = 1e-6
MAX_PROBES = 12


def constraints(job, fixed):
    state = job["station"]
    plan = job["adjustment"]
    z = state["shaftZ"]
    obstacles = {}
    if fixed:
        obstacles["neighbor-0"] = (fixed[0], plan["neighbors"][0]["clearance"])
    points = state["points"]
    for i, (a, b) in enumerate(pairwise(points)):
        obstacles[f"leg-{i}"] = (route.sweep(z, a, b), plan["target"])
    for k, shape in hardware(Path("seat.step"), state).items():
        obstacles["site-" + k] = (shape, 0)
    for i, (y, h) in enumerate(points if state["adopted"] else [[0, h] for h in LIFTS]):
        obstacles[f"sample-{i}"] = (route.cylinder(z + h, y - route.HALF), plan["target"])
    return obstacles


def interval(lo, hi, required, nominal, probe, budget):
    """Certify a cover, exhibit a violating point, or return unresolved.

    Distance to a fixed set is 1-Lipschitz under rigid translation. Each
    leaf retains the anchor and radius needed to replay its lower bound.
    The nominal anchor can lie outside the specified interval.
    """
    samples = {0.0: nominal}
    leaves = []
    pending = deque([(lo, hi)])
    while pending:
        a, b = pending.popleft()

        def bound(t, a=a, b=b):
            radius = nextafter(max(abs(a - t), abs(b - t)), inf)
            return max(0.0, nextafter(samples[t] - radius - RESERVE, -inf))

        def best(a=a, b=b):
            anchor = max(samples, key=bound)
            return [a, b, anchor, samples[anchor], bound(anchor)]

        leaf = best()
        if leaf[-1] >= required and leaf[-1] > CONTACT:
            leaves.append(leaf)
            continue
        # Probe the endpoints first for directional installation errors,
        # then bisect. Passing samples alone never establish an interval.
        for value in (a, b, (a + b) / 2):
            if value in samples or not budget[0]:
                continue
            budget[0] -= 1
            m = probe(value)
            gap = m["exactGap"]
            require(isfinite(gap) and gap >= 0, "偏差位置净空无效")
            samples[value] = gap
            if m["status"] != "separate" or gap < required:
                return {
                    "status": "fail",
                    "at": value,
                    "gap": gap,
                    "deficit": max(0, required - gap),
                }
            leaf = best()
            if leaf[-1] >= required and leaf[-1] > CONTACT:
                break
        if leaf[-1] >= required and leaf[-1] > CONTACT:
            leaves.append(leaf)
            continue
        mid = (a + b) / 2
        if not budget[0] or not a < mid < b:
            at = min((t for t in samples if lo <= t <= hi), key=samples.get, default=None)
            return {"status": "review", "unresolved": [a, b], "at": at, "gap": samples.get(at)}
        pending.extend(((a, mid), (mid, b)))
    at = min((t for t in samples if lo <= t <= hi), key=samples.get, default=None)
    return {
        "status": "pass",
        "lower": min(cell[-1] for cell in leaves),
        "spans": sorted(leaves),
        "at": at,
        "gap": samples.get(at),
    }


def verify(job, row, part, obstacles):
    dev = job["adjustment"]["deviation"]
    axis = "XYZ".index(dev["axis"][1])
    sign = 1 if dev["axis"][0] == "+" else -1
    toward = 1 if dev["axis"] == dev["direction"] else -1
    lo, hi = Decimal(dev["low"]), Decimal(dev["high"])
    d = Decimal(str(row["offset"]))
    limit = Decimal(dev["limit"])
    ends = sorted((d + toward * e, e) for e in (lo, hi))
    physical = [float(t) for t, _ in ends]

    def shift(value):
        vector = [0.0, 0.0, 0.0]
        vector[axis] = sign * value
        return vector

    result = {"physical": physical, "reserve": RESERVE}
    if not row["nominal"]:
        return {**result, "status": "skipped"}
    if dev["scope"] == "actual":
        for t, e in ends:
            if t < 0 or t > limit:
                return {
                    **result,
                    "status": "outside",
                    "id": "permission",
                    "at": float(e),
                    "shift": shift(float(e)),
                    "deficit": float(max(-t, t - limit)),
                }
    bounds = row["report"]["bounds"]
    coord = row["pose"]["xyz"[axis]]
    for e in (float(lo), float(hi)):
        require(
            all(abs(u + sign * e) <= 1000 for u in (coord, bounds[axis], bounds[axis + 3])),
            "偏差范围超过工位坐标限制，无法核查",
        )
    exact = {**row["gaps"]}
    if "neighbors" in row:
        exact["neighbor-0"] = row["neighbors"][0]["exactGap"]
    budget = [MAX_PROBES]
    checks = []
    for key, (body, target) in obstacles.items():

        def probe(value, body=body):
            return relation(translated(part, shift(value)), body, exact=True)

        require(isfinite(exact[key]) and exact[key] >= 0, "原位距离无效")
        evidence = interval(float(lo), float(hi), target, exact[key], probe, budget)
        checks.append({"id": key, "required": target, **evidence})
    priority = {"fail": 0, "review": 1, "pass": 2}
    worst = min(
        checks,
        key=lambda c: (
            priority[c["status"]],
            -c.get("deficit", 0) if c["status"] != "pass" else c["lower"] - c["required"],
        ),
    )
    key = worst["id"]
    # Show the tighter measured endpoint for a certified candidate. This
    # point need not realize the conservative lower bound over the interval.
    value = worst["at"]
    candidates = (
        [float(lo), float(hi)]
        if worst["status"] == "pass"
        else [value if value is not None else float(lo)]
    )
    readings = []
    for at in candidates:
        body = translated(part, shift(at))
        sample = relation(body, obstacles[key][0], exact=True, locate=True)
        require(isfinite(sample["exactGap"]) and sample["exactGap"] >= 0, "无法复核偏差限制位置")
        if worst["status"] == "pass":
            require(
                sample["status"] == "separate" and sample["exactGap"] >= worst["lower"],
                "偏差界与复查不一致",
            )
        readings.append((at, body, sample))
    value, actual, witness = min(readings, key=lambda r: r[2]["exactGap"])
    delta = shift(value)
    gap = witness["exactGap"]
    if worst["status"] == "review" and (witness["status"] != "separate" or gap < worst["required"]):
        worst.pop("unresolved")
        worst.update(status="fail", at=value, gap=gap, deficit=max(0, worst["required"] - gap))
    elif worst["status"] == "fail":
        require(witness["status"] != "separate" or gap < worst["required"], "未能复现偏差反例")
    if key.startswith("leg-"):
        leg = row["report"]["segments"][int(key[4:])]
        witness["sample"] = segment(
            job["station"]["shaftZ"], leg["start"], leg["end"], actual, worst["required"]
        )["witness"]
    if key.startswith("sample-"):
        witness["sample"] = {"point": row["report"]["samples"][int(key[7:])]["point"]}
    return {
        **result,
        "checks": checks,
        "probes": MAX_PROBES - budget[0],
        **{k: v for k, v in worst.items() if k not in ("spans", "gap", "at")},
        "gap": gap,
        "at": value,
        "shift": delta,
        "witness": witness,
    }
