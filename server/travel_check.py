"""Verify one straight adjustment at the seated, stationary assembly stage."""

from math import isfinite
from pathlib import Path

from .assembly import relation
from .deviation_check import RESERVE, interval
from .incoming_check import hardware, require
from .seat_check import translated

# Per body and candidate. A missing proof blocks the move.
PROBES = 16


def static_bodies(job, fixed):
    # The pin is engaged. Its retracted position is a different stage.
    bodies = {
        "site-" + key: shape
        for key, shape in hardware(Path("seat.step"), job["station"]).items()
        if key != "retracted"
    }
    if fixed:
        bodies["neighbor-0"] = fixed[0]
    return bodies


def endpoint(row, key):
    if key == "neighbor-0":
        check = row["neighbors"][0]
        return check["status"], check["exactGap"]
    return row["report"]["installed"][key[5:]]["status"], row["gaps"][key]


def traverse(spec, bodies, origin, first, row):
    distance = row["offset"]
    direction = spec["direction"]
    required = spec["required"]
    if not distance:
        return {"status": "stationary", "distance": 0}
    axis = "XYZ".index(direction[1])
    sign = 1 if direction[0] == "+" else -1

    def shift(delta):
        vector = [0.0] * 3
        vector[axis] = sign * delta
        return vector

    def check(key, fixed):
        start, a = endpoint(first, key)
        finish, b = endpoint(row, key)
        require(all(isfinite(x) and x >= 0 for x in (a, b)), "行程端点距离无效")
        info = {"id": key, "start": a, "finish": b}
        for state, at, gap in ((start, 0.0, a), (finish, distance, b)):
            if state != "separate" or gap < required:
                return {**info, "status": "fail", "at": at, "gap": gap}

        def probe(at):
            if at == distance:
                return {"status": finish, "exactGap": b}
            return relation(translated(origin, shift(at)), fixed, exact=True)

        budget = [PROBES]
        outcome = interval(0.0, distance, required, a, probe, budget)
        # Both endpoints are verified even when a single anchor proved the span.
        if outcome["status"] != "fail" and b < outcome["gap"]:
            outcome.update(gap=b, at=distance)
        return {**info, **outcome}

    checks = [check(key, body) for key, body in bodies.items()]

    def priority(c):
        if c["status"] == "fail":
            return (0 if c["at"] == 0 else 1, c["at"], c["gap"])
        if c["status"] == "review":
            return (2, 0, c["gap"])
        return (3, 0, c["lower"])

    control = min(checks, key=priority)
    key, value = control["id"], control["at"]
    witness = relation(translated(origin, shift(value)), bodies[key], exact=True, locate=True)
    gap = witness["exactGap"]
    require(isfinite(gap) and abs(gap - control["gap"]) <= RESERVE, "无法复现行程限制位置")
    bad = witness["status"] != "separate" or gap < required
    require(bad == (control["status"] == "fail"), "直移复核与原判定不一致")
    if control["status"] == "pass":
        require(gap >= control["lower"], "直移下界与实测不符")
    if bad:
        for entry in checks:
            if entry["status"] == "fail":
                entry["deficit"] = max(0.0, required - entry["gap"])
    return {
        **{k: v for k, v in control.items() if k != "spans"},
        "stage": spec["stage"],
        "distance": distance,
        "required": required,
        "reserve": RESERVE,
        "checks": checks,
        "witness": witness,
        "gap": gap,
        "where": "start" if not value else "finish" if value == distance else "inside",
        # The viewer has already translated the new part to the nominal point.
        "shift": shift(value - distance),
    }
