"""One-dimensional end location in M12. All interval constraints act on assembly Y."""

from math import ceil, floor
from typing import Literal

from pydantic import Field

from . import chain_plan, changeover, datum, shaft
from .projects import Conflict

FORMAT = "cad-design/M12-fence-1"
APPROACH = 0.5
BASE = 24
MIN_REACH = 4
MAX_REACH = 20
EPS = 1e-6


class Budget(chain_plan.Input):
    # Independent groups, in micrometres. Part dimensions share a single origin.
    part: int = Field(strict=True, ge=0, le=1000)
    mount: int = Field(strict=True, ge=0, le=500)
    cut: int = Field(strict=True, ge=0, le=500)
    repeat: int = Field(strict=True, ge=0, le=500)
    beam: int = Field(strict=True, ge=0, le=200)
    common: int = Field(strict=True, ge=0, le=1000)


class Ask(chain_plan.Input):
    trial: shaft.Trial
    checksum: datum.Sha
    end: datum.Sha | None
    access: Literal["both", "left", "right", "none"]
    reach: float | None = Field(strict=True, ge=MIN_REACH, le=MAX_REACH)
    budget: Budget


class Generate(chain_plan.Input):
    request: Ask
    expected: datum.Sha


def mm(value):
    return round(value, 8)


def direction(end):
    return -1 if end["side"] == "left" else 1


def deviations(end, b, d):
    # d = -1 or +1 moves all material coordinates to the same extreme
    # and the two projected spots to the opposite one. d = 0 is nominal.
    sign = direction(end)
    k = sign * d
    mount = k * b.mount / 1000
    cut = k * b.cut / 1000
    gap = b.repeat / 1000 if k < 0 else 0
    part = -k * b.part / 1000
    clip = sign * (mount + cut)
    origin = clip - sign * gap
    other = origin - sign * part
    return {
        "mount": mount,
        "cut": cut,
        "gap": gap,
        "part": part,
        "clip": mm(clip),
        "datum": mm(origin),
        "edge": mm(other),
        "mid": mm((origin + other) / 2),
        "beam": -d * b.beam / 1000,
        "common": b.common / 1000,
        "commonEffect": 0,
    }


def moved(lands, end, errors):
    def y(value):
        delta = errors["datum"] if abs(value - end["at"]) <= EPS else errors["edge"]
        return mm(value + delta)

    return [{**l, "low": y(l["low"]), "high": y(l["high"])} for l in lands]


def reach_for(end, s):
    return mm(direction(end) * (end["at"] + s) - BASE)


def position(end, reach):
    return mm(direction(end) * (BASE + reach) - end["at"])


def restrict(lands, t, end, c):
    sign = direction(end)
    installed = c.access in ("both", end["side"])
    rows = []

    def add(name, lo, hi):
        rows.append({"name": name, "low": mm(lo), "high": mm(hi)})

    low = deviations(end, c.budget, -1)
    high = deviations(end, c.budget, 1)
    lower = moved(lands, end, low)
    upper = moved(lands, end, high)
    goal = t["target"]
    valid = all(r["high"] - r["low"] > EPS for r in lower + upper)
    at = next(i for i, s in enumerate(lands) if s["key"] == goal["key"])
    for ray in t["rays"]:
        y = ray["origin"][1]
        add(
            ray["code"],
            y + low["beam"] + shaft.RESERVE - lower[at]["high"],
            y + high["beam"] - shaft.RESERVE - upper[at]["low"],
        )
    # Y=0 stays within the target (reserve is greater than the maximum spot shift).
    # The descent is offset inward before sliding to the reference.
    entry = -sign * APPROACH
    for stage, step in (("stroke", 0), ("entry", entry)):
        add(stage, -shaft.STROKE - low["mid"] - step, shaft.STROKE - high["mid"] - step)
    for i, r in enumerate(lands):
        if r["diameter"] <= c.trial.diameter + EPS:
            continue
        if i < at:
            add(
                "shoulder-" + r["name"],
                -shaft.STROKE,
                -14 - shaft.RESERVE - upper[i]["high"] - max(0, entry),
            )
        elif i > at:
            add(
                "shoulder-" + r["name"],
                14 + shaft.RESERVE - lower[i]["low"] - min(0, entry),
                shaft.STROKE,
            )
    # The realised reach, including mount residual, must remain inside the family.
    allowance = (c.budget.cut + c.budget.mount) / 1000
    add(
        "clip",
        *sorted([position(end, MIN_REACH + allowance), position(end, MAX_REACH - allowance)]),
    )
    a = max(rows, key=lambda row: row["low"])
    b = min(rows, key=lambda row: row["high"])
    lo, hi = a["low"], b["high"]
    reason = (
        "access"
        if not installed
        else "order"
        if not valid
        else "diameter"
        if abs(goal["diameter"] - c.trial.diameter) > EPS
        else t["window"]["reason"]
        if not t["window"]["interval"]
        else "budget"
        if hi - lo <= EPS
        else "possible"
    )
    window = [lo, hi] if reason == "possible" else None
    limits = sorted(reach_for(end, s) for s in window) if window else None
    # A realizable midpoint on a 1 micrometre programming grid.
    value = None
    if limits and not t["blockers"]:
        k0 = ceil((limits[0] - 1e-9) * 1000)
        k1 = floor((limits[1] + 1e-9) * 1000)
        if k0 <= k1:
            value = (k0 + k1) // 2 / 1000
    return {
        "end": end,
        "sign": sign,
        "installed": installed,
        "reason": reason,
        "conditions": rows,
        "lower": a,
        "upper": b,
        "window": window,
        "limits": limits,
        "suggested": value,
        "current": reach_for(end, c.trial.offset),
    }


def witness(lands, t, end, budget, reach, d, loading=False):
    sign = direction(end)
    errors = deviations(end, budget, d)
    profile = moved(lands, end, errors)
    target = shaft.selected(profile, t["target"]["key"])
    shift = -sign * APPROACH if loading else 0
    offset = mm(position(end, reach) + shift)
    z = t["placement"]["center"][2]
    rays = []
    for ray in t["rays"]:
        x, y, h = ray["origin"]
        y = mm(y + errors["beam"])
        row = {**ray, "origin": [x, y, h]}
        if ray["hit"] == "screen":
            row["point"] = [19, y, h]
        rays.append(shaft.trace(row, profile, target, offset, z))
    return {
        "direction": d,
        "loading": loading,
        "errors": errors,
        "offset": offset,
        "clipY": mm(sign * (BASE + reach) + errors["clip"]),
        "faceY": mm(end["at"] + offset + errors["datum"]),
        "midY": mm(offset + errors["mid"]),
        "outer": [mm(profile[0]["low"] + offset), mm(profile[-1]["high"] + offset)],
        "support": shaft.contact(profile, t["request"]["diameter"], offset),
        "rays": rays,
        "z": z,
    }


def solve(req):
    parent = shaft.evaluate(req.trial)
    if parent["checksum"] != req.checksum:
        raise Conflict("定位条件已变，请回到轴段重新试算")
    t = parent["study"]
    if not t["target"]:
        raise ValueError("请先在工件上选择目标外圆")
    p = datum.get(shaft.catalog(req.trial), req.trial.basis, req.trial.source)["part"]
    ends = [p["planes"][0], p["planes"][-1]]
    lands = p["lands"]
    options = [restrict(lands, t, end, req) for end in ends]
    # Prefer a shorter projection among options that cover all uncertainties.
    # An explicit datum always takes precedence.
    usable = [a for a in options if a["suggested"] is not None]
    preferred = min(usable, key=lambda a: a["suggested"]) if usable else None
    end_key = req.end or req.trial.datumKey
    if end_key:
        index = next((i for i, e in enumerate(ends) if e["key"] == end_key), None)
        if index is None:
            raise Conflict("端面不属于当前来件或选到了台肩")
    else:
        index = options.index(preferred) if preferred else 0
    opt = options[index]
    end = opt["end"]
    reach = req.reach
    if reach is None:
        reach = (
            opt["current"]
            if t["inside"] and MIN_REACH <= opt["current"] <= MAX_REACH
            else opt["suggested"]
        )
        if reach is None and MIN_REACH <= opt["current"] <= MAX_REACH:
            reach = opt["current"]
    if reach is not None and abs(reach - round(reach, 6)) > 1e-10:
        raise ValueError("外伸量最多六位小数")
    poses = []
    slack = None
    s = None
    issues = list(t["blockers"])
    if opt["reason"] != "possible":
        issues.append(opt["reason"])
    if reach is not None and opt["installed"] and opt["reason"] != "order":
        s = position(end, reach)
        if abs(s) > shaft.STROKE + EPS:
            if "travel" not in issues:
                issues.append("travel")
        else:
            args = (lands, t, end, req.budget, reach)
            poses = [witness(*args, k) for k in (0, -1, 1)]
            poses.append(witness(*args, -direction(end), loading=True))
            slack = mm(min(s - opt["lower"]["low"], opt["upper"]["high"] - s))
            if slack < -EPS and opt["window"]:
                issues.append("outside")
    if not poses and not issues:
        issues.append("grid")
    if not issues and (
        any(p["support"]["state"] != "seated" or abs(p["midY"]) > 8 + EPS for p in poses[:3])
        or any(
            r["hit"] != "target" or r["range"]["state"] != "inside"
            for p in poses[:3]
            for r in p["rays"]
        )
        or poses[3]["support"]["state"] in ("interference", "edge")
    ):
        raise Conflict("尺寸链与极限姿态不一致，停止出件")
    report = changeover.browser_numbers(
        {
            "format": FORMAT,
            "provisional": True,
            "request": req.model_dump(),
            "options": options,
            "selected": index,
            "preferred": options.index(preferred) if preferred else None,
            "reach": reach,
            "position": s,
            "slack": slack,
            "issues": issues,
            "poses": poses,
            "target": t["target"],
            "approach": APPROACH,
            "station": t["geometry"],
            "nominal": t["window"]["interval"],
        }
    )
    return report, lands
