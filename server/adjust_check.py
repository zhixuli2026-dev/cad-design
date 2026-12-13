"""Verify all positions and the fixed context in one bounded, read-only process."""

from pathlib import Path

from .assembly import relation
from .engine import digest, encoded
from .incoming_check import measure, require


def assess(job, pose, path):
    source = {"pose": pose, "station": job["station"], "seat": job["seat"]}
    solid, report = measure(source, path, exact=True)
    mesh = report.pop("mesh")
    issues = []
    gaps = {}
    for name, check in report["installed"].items():
        gap = check.pop("exactGap")
        if "deviation" in job["adjustment"] or "travel" in job["adjustment"]:
            gaps["site-" + name] = gap
        if check["status"] != "separate":
            issues.append("site-" + name)
    for group, prefix in (("segments", "leg-"), ("samples", "sample-")):
        for i, check in enumerate(report[group]):
            key = prefix + str(i)
            gap = check.pop("exactGap")
            gaps[key] = gap
            if check["status"] != "separate" or gap < job["adjustment"]["target"]:
                issues.append(key)
    # The continuous minimum controls the path. Samples can only veto.
    limit = min((f"leg-{i}" for i in range(len(report["segments"]))), key=gaps.get)
    return (
        solid,
        mesh,
        {
            "report": report,
            "proof": digest(encoded(report)),
            "minimum": gaps[limit],
            "gaps": gaps,
            "limit": limit,
            "issues": issues,
        },
    )


def evaluate_offsets(job):
    plan = job["adjustment"]
    require(2 <= len(plan["moves"]) <= 8, "候选数量超出本轮试算范围")
    fixed = []
    meshes = []
    preflight = []
    for i, spec in enumerate(plan.get("neighbors", [])):
        solid, mesh, check = assess(job, spec["pose"], Path(f"fixed-{i}.step"))
        fixed.append(solid)
        meshes.append(mesh)
        preflight.append({**check, "id": spec["id"], "clearance": spec["clearance"]})
    if "deviation" in plan:
        from .deviation_check import constraints, verify

        obstacles = constraints(job, fixed)
    if "travel" in plan or "sight" in plan or "inspection" in plan:
        from .travel_check import static_bodies, traverse

        bodies = static_bodies(job, fixed)
    rows = []
    for move in plan["moves"]:
        part, _, evaluation = assess(job, move["pose"], Path("part.step"))
        issues = evaluation["issues"]
        if fixed:
            evaluation["withoutNeighbors"] = not issues
            pairs = []
            for i, neighbor in enumerate(fixed):
                spec = preflight[i]
                pair = relation(part, neighbor, exact=True, locate=True)
                passed = pair["status"] == "separate" and pair["exactGap"] >= spec["clearance"]
                pairs.append({**pair, "id": spec["id"], "passed": passed})
                if spec["issues"]:
                    issues.append(f"fixed-{i}")
                if not passed:
                    issues.append(f"neighbor-{i}")
            evaluation["neighbors"] = pairs
        row = {**move, **evaluation, "eligible": not issues}
        if "deviation" in plan:
            row["nominal"] = row["eligible"]
            result = verify(job, row, part, obstacles)
            row["deviation"] = result
            row["eligible"] = row["nominal"] and result["status"] == "pass"
        if "travel" in plan:
            if not rows:
                origin = part
            row["terminal"] = row["eligible"]
            trip = traverse(plan["travel"], bodies, origin, rows[0] if rows else row, row)
            row["travel"] = trip
            row["eligible"] = row["terminal"] and trip["status"] == "pass"
        if "sight" in plan:
            from .sight_check import inspect_sight

            row["sight"] = inspect_sight(job, row, part, bodies)
        if "inspection" in plan:
            from .sight_check import inspect_sight

            row["readings"] = [
                {"code": task["code"], **inspect_sight(job, row, part, bodies, spec=task["sight"])}
                for task in plan["inspection"]
            ]
        rows.append(row)
    result = {"basis": digest(encoded(job)), "options": rows}
    if fixed:
        result.update(neighbors=preflight, neighborMeshes=meshes)
    return result
