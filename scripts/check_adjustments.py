"""Independently audit retained Ø32 installation choices with elementary geometry."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from .check_incoming import AXIS, HEIGHTS, check, near, relation
from .check_reviews import DATA, fingerprint
from .check_revisions import CORE, LUG, SOURCES, lug, pose

# Independent expected lists include the endpoint, irrespective of the grid.
CASES = [
    ("unique", "A", "B", "+X", "1.5", "0.5", None, [0, 0.5, 1, 1.5], 3),
    ("short", "A", "B", "+X", "1.3", "0.5", None, [0, 0.5, 1, 1.3], None),
    ("rounded", "A", "B", "+X", "2", "1", "1.4999996", [0, 1, 1.4999996, 2], 3),
    ("refined", "A", "B", "+X", "2", "1", "1.5", [0, 1, 1.5, 2], 2),
    ("reverse", "A", "B", "-X", "1.5", "1.5", None, [0, 1.5], None),
    ("keep", "B", "A", "+X", "1.5", "1", None, [0, 1, 1.5], 0),
    ("seat", "A3", "B3", "+X", "2", "2", None, [0, 2], None),
]
FIELDS = (
    "case",
    "direction",
    "offset_mm",
    "x_mm",
    "z_mm",
    "min_gap_mm",
    "display_mm",
    "swept_mm3",
    "witness_lift_mm",
    "static_mm3",
    "violations",
    "eligible",
    "chosen",
)
STATION = {
    "adopted": False,
    "diameter": 32,
    "original": "A",
    "points": [[0, 0], [0, 64]],
    "shaftZ": AXIS,
    "stop": None,
    "target": None,
}


def arc(u, x):
    limit = math.sqrt(256 - x * x)
    t = min(limit, max(-limit, u))
    return 0.5 * (t * math.sqrt(256 - t * t) + 256 * math.asin(t / 16)) - x * t


def precise(observed, expected):
    check(math.isclose(observed, expected, abs_tol=1e-10, rel_tol=0), "unrounded distance")


def static(row, x, z, tip, h):
    check(row["point"] == [0, h] and 0 <= h <= 64, "probe height")
    a, b = tip[2] - AXIS - h, tip[5] - AXIS - h
    body = math.hypot(x - 6, max(0, z - AXIS - h, AXIS + h - z - 32))
    gap = min(body, math.hypot(tip[0], max(0, a, -b))) - 16
    if gap < -1e-6:
        relation(row, "interference", volume=8 * (arc(b, tip[0]) - arc(a, tip[0])))
    elif gap <= 1e-6:
        relation(row, "contact")
    else:
        relation(row, "separate", gap)
    return max(gap, 0.0)


def validate(r, issue, x, z):
    report = r["report"]
    check(report["matrix"] == [0, -1, 0, x, 1, 0, 0, 0, 0, 0, 1, z], "transform")
    check(
        report["base"] == 1
        and report["station"] == STATION
        and report["unit"] == "mm"
        and report["axisChain"] == "unverified",
        "station",
    )
    near(report["volume"], CORE + LUG, "part volume")
    tip = lug(issue, x, z)
    issues = []
    fixed = report["installed"]
    relation(fixed["base"], "separate", z - 30)
    check(fixed["seat"]["status"] == ("contact" if z == 36 else "separate"), "seat")
    static(fixed["shaft"], x, z, tip, 0)
    for key in ("seat", "base", "shaft"):
        if fixed[key]["status"] != "separate":
            issues.append("site-" + key)
    (leg,) = report["segments"]
    check(leg["start"] == [0, 0] and leg["end"] == [0, 64] and r["limit"] == "leg-0", "path")
    low = min(x - 6, tip[0])
    clearance = max(low - 16, 0.0)
    if low < 16:
        # Full stroke spans the ear, except below the initial center for B3.
        volume = (
            16 * (16 - low)
            if z == 60
            else 8 * (arc(0, low) - arc(59 - AXIS, low) + (61 - AXIS) * (16 - low))
        )
        relation(leg, "interference", volume=volume)
    else:
        relation(leg, "contact" if low == 16 else "separate", clearance)
    precise(r["minimum"], clearance)
    precise(r["gaps"]["leg-0"], clearance)
    if clearance < 1:
        issues.append("leg-0")
    witness = leg["witness"]
    h = witness["point"][1]
    near(static(witness, x, z, tip, h), clearance, "witness distance")
    for i, (s, lift) in enumerate(zip(report["samples"], HEIGHTS, strict=True)):
        gap = static(s, x, z, tip, lift)
        key = f"sample-{i}"
        precise(r["gaps"][key], gap)
        if gap < 1:
            issues.append(key)
    check(r["issues"] == issues and r["eligible"] is (not issues), "vetoes")
    return (
        round(clearance, 7),
        leg["gap"],
        leg["volume"],
        h,
        witness["volume"],
        "|".join(issues),
        not issues,
    )


def origin(issue):
    return {**pose(issue[0]), "z": 36.0 if issue.endswith("3") else 60.0}


def audit_plan(plan, case, seat):
    label, old, new, direction, limit, step, manual, offsets, choice = case
    req = plan["request"]
    pair = req["comparison"]
    check(UUID(pair["before"]["id"]) != UUID(pair["after"]["id"]), "distinct reviews")
    check(
        pair["reference"] == "before" and pair["sameDatum"] is True and pair["base"] == 1,
        "reference",
    )
    check(
        req
        == {
            "comparison": pair,
            "basis": req["basis"],
            "instruction": "取轴至少留 1 mm，看看能怎么避让",
            "source": "工位任务 T01",
            "permission": "布置确认 M02",
            "authorized": True,
            "limit": limit,
            "step": step,
            "direction": direction,
            "manual": manual,
        }
        and req["authorized"] is True,
        "authority",
    )
    check([plan["before"], plan["after"]] == [old, new] and plan["target"] == 1, "intent")
    source = {"seat": seat, "station": STATION}
    check(
        req["basis"]
        == fingerprint(
            {**source, "pose": origin(old), "after": origin(new)["sha256"], "comparison": pair}
        ),
        "paired input",
    )
    moves = []
    for i, (r, d) in enumerate(zip(plan["options"], offsets, strict=True)):
        x = 25.0 + (d if direction == "+X" else -d)
        p = {**origin(new), "x": x}
        report = r["report"]
        check(r["pose"] == p and r["offset"] == d and report["sha256"] == p["sha256"], "candidate")
        check(
            report["seat"] == seat and report["basis"] == fingerprint({**source, "pose": p}),
            "measurement basis",
        )
        row = validate(r, new, x, p["z"])
        check(r["proof"] == fingerprint(report), "measurement digest")
        moves.append({"offset": float(d), "pose": p})
        yield (label, direction, float(d), x, p["z"], *row, i == choice)
    best = next((i for i, r in enumerate(plan["options"]) if r["eligible"]), None)
    check(best == choice == plan["recommended"] and plan["refinement"] is None, "recommendation")
    job = {
        **source,
        "pose": origin(new),
        "adjustment": {"moves": moves, "target": 1.0, "requestHash": fingerprint(req)},
    }
    check(plan["basis"] == fingerprint(job), "provenance")
    check(
        plan["receipt"] == fingerprint({k: v for k, v in plan.items() if k != "receipt"}),
        "plan receipt",
    )


def audit(folder=DATA / "v014"):
    for name, base in (("outer", "v013"), ("bridge", "v011")):
        check(
            sha256((DATA / base / (name + ".step")).read_bytes()).hexdigest() == SOURCES[name],
            "STEP",
        )
    data = json.loads((folder / "adjust-cases.json").read_bytes())
    plans = data["trials"]
    seat = plans[0]["options"][0]["report"]["seat"]
    for plan, case in zip(plans, CASES, strict=True):
        yield from audit_plan(plan, case, seat)
    first = plans[0]
    item = data["saved"]
    trace = item["adjustment"]
    chosen = first["options"][3]
    check(
        item["parent"] == first["request"]["comparison"]["after"]
        and item["placement"] == chosen["pose"]
        and item["proof"] == chosen["proof"],
        "saved parent and position",
    )
    check(
        trace["receipt"] == first["receipt"]
        and trace["request"] == first["request"]
        and trace["recommended"] == trace["selected"] == 3
        and trace["target"] == trace["minimum"] == 1
        and trace["offset"] == 1.5,
        "saved constraints",
    )
    expected = [
        {k: r[k] for k in ("offset", "minimum", "limit", "issues", "proof")}
        for r in first["options"]
    ]
    check(trace["options"] == expected, "saved alternatives")
    check(
        trace["key"]
        == fingerprint(
            {
                "operation": item["ref"]["id"],
                "receipt": first["receipt"],
                "request": first["request"],
                "title": item["title"],
                "confirmed": True,
                "selected": 3,
            }
        ),
        "save binding",
    )
    # Browser JSON numbers have lost Python's float/int distinction. Compare
    # all numerical fields before restoring types for the receipt digest.
    export = json.loads((folder / "adjust-export.json").read_bytes())
    check(export["format"] == "cad-design/adjustment-1", "download format")
    p = export["plan"]
    for key, issue in (("before", "A"), ("after", "B")):
        ref = export[key]
        check(
            ref["placement"] == origin(issue)
            and ref["ref"] == p["request"]["comparison"][key]
            and ref["issue"] == issue,
            "download input",
        )
    check(p["options"] == plans[3]["options"], "downloaded results")
    list(audit_plan({**p, "target": 1.0, "options": plans[3]["options"]}, CASES[3], seat))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DATA / "v014")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = [FIELDS, *audit(args.folder)]
    if args.output:
        with args.output.open("x", encoding="ascii", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    else:
        csv.writer(sys.stdout, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    main()
