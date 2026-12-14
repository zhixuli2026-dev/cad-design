"""Evaluate a bounded set of pull directions on the same measured STEP. OCCT worker only."""

from . import guide_check as oc
from . import guide_choices as choices
from . import guide_plan as gp
from .chain_check import box, evidence, mesh
from .engine import encoded
from .incoming_check import require
from .registration import identity


def compare(req, fixed):
    q = gp.Comparison.model_validate_json(encoded(req))
    rules = choices.scope(q, fixed)
    base = oc.base_copy(fixed)
    known = oc.read_tool()
    rows = []
    models = {}
    for axis in q.directions:
        row, (old, new, rail, grip, _) = assess(q, rules, axis, fixed, base, known)
        rows.append(row)
        models[axis] = {
            "original": mesh(old),
            "candidate": mesh(new),
            "grip": mesh(grip) if grip else None,
        }
    result = {
        "request": req,
        "rules": rules,
        "rows": rows,
        **choices.decisions(rows, rules["reference"]),
    }
    return {
        "comparison": {**result, "preview": identity(result)},
        "models": models,
        "beam": mesh(rail) if rail else None,
    }


def assess(q, rules, axis, fixed, base, known):
    _, tool = known
    task = choices.nominal(q, fixed, rules, axis)
    nominal = gp.Task.model_validate_json(encoded(task))
    p = gp.design(nominal.model_dump(), fixed, tool)
    axial = choices.axial(q, tool, fixed)
    reach, neighbor = choices.proposed(q, p, tool, rules)
    review, old, chosen, _, beam = oc.evaluate(task, fixed, base, known=known, proposed=reach)
    after = review["after"]
    issues = list(after["issues"])
    if axial is None:
        issues.append("noAxial")
    else:
        for reason, margin in zip(
            ["shortGuide", "shortStroke", "tip"], axial["margins"], strict=True
        ):
            if margin < 0:
                issues.append(reason)
    grip = None
    proof = None
    grip_path = None
    travel = choices.travel_limit(q)
    depth = q.axial.pinMax if q.axial else tool["depth"]
    datum = p["placement"]["center"]
    swept = gp.handle(p, tool, reach, travel)
    # Cover the maximum stroke and longest spindle, even when they occur on different parts.
    path = oc.body(oc.cylinder(datum, tool["diameter"], depth), box(swept[:3], swept[3:]))
    if oc.relation(path, base, exact=True)["status"] != "contact":
        issues.append("sweepBase")
    sweep = distance(path, beam, q)
    if sweep and not sweep["safe"] and "rail" not in issues:
        issues.append("longRail")
    gaps = []
    if sweep:
        gaps.append(sweep["lower"])
    if not q.grip:
        issues.append("noGrip")
    else:
        g = q.grip
        bounds = choices.grip_bounds(g, p, tool, reach)
        grip = box(bounds[:3], bounds[3:])
        hull = choices.grip_bounds(g, p, tool, reach, travel)
        grip_path = box(hull[:3], hull[3:])
        seat = distance(grip_path, base, q)
        toolbeam = distance(grip_path, beam, q)
        if g.bite > reach:
            issues.append("bite")
        if not seat["safe"]:
            issues.append("toolBase")
        x, y, a, b = g.window
        window = round(min(hull[0] - x, hull[1] - y, a - hull[3], b - hull[4]), 9)
        if window < q.clearance:
            issues.append("window")
        gaps.append(window)
        if toolbeam:
            if not toolbeam["safe"]:
                issues.append("toolBeam")
            gaps.append(toolbeam["lower"])
        proof = {"base": seat, "beam": toolbeam, "window": window, "bounds": bounds, "sweep": hull}
    allowed = axis == rules["reference"] or rules["policy"] == "open"
    state = "blocked" if issues else "ready" if allowed else "ask"
    before_gaps = choices.gaps(q, p, tool, p["reach"]) if q.beam and q.grip else None
    info = {
        "axis": axis,
        "state": state,
        "review": review,
        "issues": issues,
        "axial": axial,
        "grip": proof,
        "beforeGaps": before_gaps,
        "adjacent": neighbor,
        "sweep": sweep,
        "removed": round(review["before"]["volume"] - after["volume"], 7),
        "margin": round(min(gaps) - q.clearance, 8) if gaps and q.grip and q.beam else None,
    }
    return {**info, "witness": identity(info)}, (
        old,
        chosen,
        beam,
        grip,
        {"sweep": path, "grip": grip_path, "beam": beam},
    )


def distance(body, other, q):
    return (
        evidence(oc.relation(body, other, exact=True), q.clearance) if other is not None else None
    )


def selected(query, fixed, base):
    req = query["selection"]
    q = gp.Comparison.model_validate_json(encoded(req["request"]))
    row, (_, chosen, _, _, bodies) = assess(
        q, choices.scope(q, fixed), req["axis"], fixed, base, oc.read_tool()
    )
    require(
        row["state"] == "ready"
        and row["witness"] == req["witness"]
        and row["review"]["request"] == query["task"],
        "所选方向、操作窗口或轴向极限已变化",
    )
    return row["review"], chosen, bodies
