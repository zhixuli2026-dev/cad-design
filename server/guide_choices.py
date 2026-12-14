"""Direction authority, axial bounds and swept space of a rigid pull tool. No CAD dependencies."""

import re
from math import ceil

from . import guide_plan as gp

AXES = {"+X": [1, 0, 0], "-X": [-1, 0, 0], "+Y": [0, 1, 0], "-Y": [0, -1, 0]}
SCOPE = {"方向固定": "fixed", "换向需协商": "ask", "方向可选": "open"}


def parse(text):
    s = re.sub(r"[\s，,、。；;]+", "", text)
    m = re.fullmatch(
        r"(?:沿用|保留)原孔(?:优先不改料|尽量保留原件)?(方向固定|换向需协商|方向可选)(仅保留原件|不许改料|必要时只许缩短手柄)",
        s,
    )
    if not m:
        raise ValueError(
            "请明确方向与改料权限，例如「沿用原孔，优先不改料，换向需协商，必要时只许缩短手柄」"
        )
    return SCOPE[m[1]], m[2] == "必要时只许缩短手柄"


def scope(q, fixed):
    policy, trim = parse(q.instruction)
    reference = next(
        (
            k
            for k, n in AXES.items()
            if any(d["id"] == q.links.clock and d["n"] == n for d in fixed["directions"])
        ),
        None,
    )
    if not reference or reference not in q.directions:
        raise ValueError("请保留已定位方向作为比选基准")
    if policy == "fixed" and len(q.directions) > 1:
        raise ValueError("固定方向时只允许当前朝向")
    return {"reference": reference, "policy": policy, "cut": trim}


def nominal(q, fixed, rules, axis):
    if axis not in q.directions:
        raise ValueError("所选方向不在本次范围")
    task = q.model_dump(mode="json", exclude={"grip", "axial", "directions"})
    task["instruction"] = (
        "沿原孔导向，能抽出，只许缩短手柄" if rules["cut"] else "沿原孔导向，仅保留原件"
    )
    task["links"]["clock"] = next(f["id"] for f in fixed["directions"] if f["n"] == AXES[axis])
    return task


def axial(q, tool, fixed):
    a = q.axial
    if not a:
        return None
    if not (
        a.pinMin <= tool["depth"] <= a.pinMax
        and a.plateMin <= round(fixed["top"] - fixed["bottom"], 8) <= a.plateMax
        and a.travelMin <= q.travel <= a.travelMax
    ):
        raise ValueError("请确认轴伸、板厚与抽出量的上下限覆盖公称值")
    length = min(a.pinMin, a.plateMin)
    free = a.travelMin - a.pinMax
    tip = a.plateMin - a.pinMax
    return {
        "length": round(length, 8),
        "release": round(free, 8),
        "recess": round(tip, 8),
        "margins": [round(x, 8) for x in (length - q.length, free - q.clearance, tip - a.recess)],
    }


def grip_bounds(g, plan, tool, reach, travel=0):
    # At the end of the tab a rigid tool engages its underside. The footprint follows the end cut.
    x, y, z = plan["placement"]["center"]
    a, b, _ = plan["placement"]["clock"]
    top = z - tool["thickness"]
    corners = [
        (x + a * u - b * v, y + b * u + a * v)
        for u in (reach - g.bite, reach + g.overhang)
        for v in (-g.width / 2, g.width / 2)
    ]
    return [
        round(n, 9)
        for n in (
            min(i for i, _ in corners),
            min(j for _, j in corners),
            top - g.drop - travel,
            max(i for i, _ in corners),
            max(j for _, j in corners),
            top,
        )
    ]


def travel_limit(q):
    return q.axial.travelMax if q.axial else q.travel


def gaps(q, p, tool, reach):
    g = q.grip
    rail = list(q.beam.lo + q.beam.hi)
    h = gp.handle(p, tool, reach, travel_limit(q))
    b = grip_bounds(g, p, tool, reach, travel_limit(q))
    x, y, x1, y1 = g.window
    return {
        "handle": round(gp.distance(h, rail), 9),
        "tool": round(gp.distance(b, rail), 9),
        "window": round(min(b[0] - x, b[1] - y, x1 - b[3], y1 - b[4]), 9),
    }


def proposed(q, p, tool, rules):
    reach = p["reach"]
    if not (q.grip and q.beam and q.axial):
        return reach, None
    prior = gaps(q, p, tool, reach)
    if not rules["cut"] or min(prior.values()) >= q.clearance:
        return reach, None
    stop = max(p["minimum"], q.grip.bite)
    # Moving the tool can hit the opposite edge. No monotonicity is assumed.
    for n in range(ceil(reach * 10) - 1, ceil(stop * 10 - 1e-9) - 1, -1):
        now = gaps(q, p, tool, n / 10)
        if min(now.values()) >= q.clearance:
            return n / 10, {"reach": reach, "gaps": prior}
        prior = now
        reach = n / 10
    return p["reach"], None


def decisions(rows, reference):
    def rank(row):
        return (row["removed"], -row["margin"], row["axis"] != reference, row["axis"])

    allowed = sorted([r for r in rows if r["state"] == "ready"], key=rank)
    pending = sorted([r for r in rows if r["state"] == "ask"], key=rank)
    order = [r["axis"] for r in allowed]
    # Surface only a real improvement, never treat a discussion item as an allowed choice.
    discuss = None
    if pending and (not allowed or rank(pending[0])[:2] < rank(allowed[0])[:2]):
        discuss = pending[0]["axis"]
    return {"order": order, "discuss": discuss, "recommended": order[0] if order else None}
