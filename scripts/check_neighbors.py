"""Check retained H01 pair studies using analytic solids, with no service or CAD kernel."""

import argparse
import csv
import json
import math
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from .check_adjustments import STATION, origin, precise, validate
from .check_incoming import AXIS, HEIGHTS, check, near, relation
from .check_reviews import DATA, fingerprint
from .check_revisions import CORE, LUG, SOURCES

ROOT = DATA / "v015"
FILES = {
    "outer": ("v013", SOURCES["outer"]),
    "bridge": ("v011", SOURCES["bridge"]),
    "tab": ("v015", "933294329ea26563bb7f6c71a102ba2183527c4a75811958337f6de9ddd29749"),
    "gauge": ("v015", "35ea22be548db91178ee002fef05df2485313c452910078118fffc92777b2dbe"),
}
# STEP source, assembly origin, shaft clearance, physical envelope
FIXED = {
    "C": ("tab", 19, 0, 88, 2, [18, -3, 88, 20, 3, 94]),
    "D": ("bridge", 43, 0, 60, 17.5, [33.5, -6, 60, 49, 6, 92]),
    "E": ("bridge", 42, 0, 60, 16.5, [32.5, -6, 60, 48, 6, 92]),
    "F": ("gauge", 25, 0, 67, 7, [23, -1.5, 65.5, 27, 1.5, 68.5]),
    "G": ("bridge", 25, 18, 60, 0, [15.5, 12, 60, 31, 24, 92]),
}
CASES = [
    ("single", None, None),
    ("tab", "C", "1"),
    ("repeat", "D", "1"),
    ("near", "E", "1"),
    ("pin", "F", "0.9"),
    ("rounding", "C", "1.0000001"),
    ("preexisting", "G", "1"),
    ("pin_limit", "F", "1"),
]
FIELDS = (
    "case",
    "offset_mm",
    "shaft_mm",
    "fixed_shaft_mm",
    "required_mm",
    "pair",
    "analytic_mm",
    "raw_mm",
    "overlap_mm3",
    "aabb",
    "issues",
    "eligible",
    "selected",
)


def fixed_check(record, issue, source):
    name, x, y, z, minimum, bounds = FIXED[issue]
    placement = {
        **origin("B"),
        "x": float(x),
        "y": float(y),
        "z": float(z),
        "sha256": FILES[name][1],
    }
    report = record["report"]
    item = record["item"]
    check(
        item["issue"] == issue
        and item["placement"] == placement
        and item["ref"]["id"] == record["id"],
        "fixed review",
    )
    check(
        report["matrix"] == [0, -1, 0, x, 1, 0, 0, y, 0, 0, 1, z] and report["bounds"] == bounds,
        "fixed transform",
    )
    check(
        report["station"] == STATION
        and report["seat"] == source["seat"]
        and report["sha256"] == placement["sha256"]
        and report["basis"] == fingerprint({**source, "pose": placement}),
        "fixed input",
    )
    check(record["proof"] == item["proof"] == fingerprint(report), "fixed digest")
    near(
        report["volume"],
        {"tab": 72, "gauge": 9 * math.pi, "bridge": CORE + LUG}[name],
        "fixed volume",
    )
    check(
        all(r["status"] == "separate" for r in report["installed"].values()), "fixed installation"
    )
    check(
        record["issues"] == (["leg-0"] if issue == "G" else []) and record["limit"] == "leg-0",
        "fixed issues",
    )
    precise(record["minimum"], minimum)
    precise(record["gaps"]["leg-0"], minimum)
    (leg,) = report["segments"]
    relation(leg, "interference" if issue == "G" else "separate", minimum, 8 if issue == "G" else 0)
    for i, (s, lift) in enumerate(zip(report["samples"], HEIGHTS, strict=True)):
        center = AXIS + lift

        def radial(left, lo, hi, center=center):
            return math.hypot(left, max(0, lo - center, center - hi)) - 16

        if name == "tab":
            gap = radial(18, 88, 94)
        elif name == "gauge":
            gap = radial(23, 65.5, 68.5)
        else:
            gap = min(radial(x - 6, 60, 92), radial(x - 9.5, 83, 85))
        check(s["point"] == [0, lift] and gap >= 1, "fixed sample")
        relation(s, "separate", gap)
        precise(record["gaps"]["sample-" + str(i)], gap)


def geometry(pair, issue, d, required):
    # Signed axial face separation or radial bore clearance. The tab lies
    # above the ear, even when their overall bounding boxes overlap.
    signed = {"C": d - 1, "D": 2.5 - d, "E": 1.5 - d, "F": 2.5 - 1.5, "G": 6}[issue]
    expected = max(0, signed)
    overlap = max(0, -signed) * (24 if issue == "C" else 16)
    status = "contact" if signed == 0 else "separate" if signed > 0 else "interference"
    relation(pair, status, expected, overlap)
    precise(pair["exactGap"], expected)
    check(pair["boxOverlap"] is (issue in ("C", "F") or signed <= 0), "bounding envelope")
    if overlap:
        zone = [19 + d, -3, 88, 20, 3, 92] if issue == "C" else [32.5, -4, 83, 31 + d, 4, 85]
        check(pair["zone"] == zone and "closest" not in pair, "intersection location")
    else:
        a, b = pair["closest"]
        check("zone" not in pair, "unexpected intersection")
        near(math.dist(a, b), expected, "closest pair")
        if issue == "C":
            check(
                a[0] == 19 + d and b[0] == 20 and abs(a[1]) <= 3 and 88 <= a[2] <= 92, "tab faces"
            )
        elif issue in ("D", "E"):
            check(
                a[0] == 31 + d
                and b[0] == FIXED[issue][1] - 9.5
                and abs(b[1]) <= 4
                and 83 <= b[2] <= 85,
                "ear faces",
            )
        elif issue == "F":
            for (x, y, z), r in zip((a, b), (2.5, 1.5), strict=True):
                check(23 <= x <= 27, "gauge station")
                near(math.hypot(y, z - 67), r, "bore surface")
        else:
            check(a[1] == 6 and b[1] == 12, "adjacent side faces")
    # Use analytic geometry for the distance, and the original unrounded
    # result for thresholding when roundoff is very close to the limit.
    allowed = status == "separate" and pair["exactGap"] >= float(required)
    check(pair["passed"] is allowed, "unrounded verdict")
    return status, expected, pair["exactGap"], overlap, pair["boxOverlap"]


def audit_plan(plan, case, seat, browser=False):
    label, issue, required = case
    req = plan["request"]
    pair = req["comparison"]
    source = {"seat": seat, "station": STATION}
    keys = [UUID(pair[k]["id"]) for k in ("before", "after")]
    check(
        keys[0] != keys[1]
        and pair["reference"] == ("before" if browser else "after")
        and pair["sameDatum"] is True
        and pair["base"] == 1,
        "comparison",
    )
    expected = {
        "comparison": pair,
        "basis": fingerprint(
            {**source, "pose": origin("A"), "after": origin("B")["sha256"], "comparison": pair}
        ),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "permission": "布置许可 M02",
        "authorized": True,
        "direction": "+X",
        "limit": "2",
        "step": "0.5",
        "manual": None,
    }
    check([plan["before"], plan["after"]] == ["A", "B"] and plan["target"] == 1, "goal")
    moves = []
    job = {"moves": moves, "target": 1.0, "requestHash": fingerprint(req)}
    if issue:
        (fixed,) = plan["neighbors"]
        item = fixed["item"]
        check(
            UUID(fixed["id"]) not in keys and fixed["clearance"] == float(required),
            "independent instance",
        )
        expected["neighbors"] = [
            {"ref": item["ref"], "source": "邻件边界 K03", "confirmed": True, "clearance": required}
        ]
        check(req["neighbors"][0]["confirmed"] is True, "consent")
        job["neighbors"] = [
            {"pose": item["placement"], "clearance": float(required), "id": fixed["id"]}
        ]
        fixed_check(fixed, issue, source)
        check(plan["withoutNeighbors"] == 3, "counterfactual")
    else:
        check("withoutNeighbors" not in plan and "neighbors" not in plan, "single part")
    check(req == expected and req["authorized"] is True, "conditions")
    valid = []
    for i, (r, d) in enumerate(zip(plan["options"], (0.0, 0.5, 1.0, 1.5, 2.0), strict=True)):
        p = {**origin("B"), "x": 25 + d}
        report = r["report"]
        moves.append({"offset": d, "pose": p})
        check(
            r["pose"] == p and r["offset"] == d and report["sha256"] == SOURCES["bridge"],
            "position",
        )
        check(
            report["seat"] == seat
            and report["basis"] == fingerprint({**source, "pose": p})
            and r["proof"] == fingerprint(report),
            "measurement",
        )
        issues = [] if d >= 1.5 else ["leg-0"]
        validate({**r, "eligible": not issues, "issues": list(issues)}, "B", 25 + d, 60)
        metrics = ("",) * 5
        if issue:
            check(r["withoutNeighbors"] is (not issues), "shaft only")
            (contact,) = r["neighbors"]
            check(contact["id"] == fixed["id"], "pair identity")
            metrics = geometry(contact, issue, d, required)
            if issue == "G":
                issues.append("fixed-0")
            if not contact["passed"]:
                issues.append("neighbor-0")
        else:
            check("neighbors" not in r, "single check")
        check(r["eligible"] is (not issues) and r["issues"] == issues, "candidate verdict")
        if not issues:
            valid.append(i)
        yield (
            label,
            d,
            r["minimum"],
            fixed["minimum"] if issue else "",
            required or "",
            *metrics,
            "|".join(issues),
            not issues,
            plan["recommended"] == i,
        )
    check(
        plan["recommended"] == (valid[0] if valid else None) and plan["refinement"] is None,
        "selection",
    )
    check(
        plan["basis"] == fingerprint({**source, "pose": origin("B"), "adjustment": job}),
        "study input",
    )
    check(
        plan["receipt"] == fingerprint({k: v for k, v in plan.items() if k != "receipt"}),
        "study receipt",
    )


def saved(item, plan):
    trace = item["adjustment"]
    chosen = plan["options"][4]
    check(
        item["parent"] == plan["request"]["comparison"]["after"]
        and item["proof"] == chosen["proof"]
        and item["placement"] == chosen["pose"],
        "saved instance",
    )
    fixed = plan["neighbors"][0]
    expected = {k: fixed[k] for k in ("item", "clearance", "minimum", "issues", "limit")}
    check(
        trace["neighbors"] == [{**expected, "bounds": fixed["report"]["bounds"]}]
        and trace["pairs"] == chosen["neighbors"],
        "saved context",
    )
    check(
        trace["request"] == plan["request"]
        and trace["receipt"] == plan["receipt"]
        and trace["target"] == 1
        and trace["offset"] == 2
        and trace["minimum"] == 1.5
        and trace["selected"] == trace["recommended"] == 4
        and trace["withoutNeighbors"] == 3,
        "saved decision",
    )
    check(
        trace["options"]
        == [
            {k: r[k] for k in ("offset", "minimum", "limit", "issues", "proof", "neighbors")}
            for r in plan["options"]
        ],
        "alternatives",
    )
    check(
        trace["key"]
        == fingerprint(
            {
                "operation": item["ref"]["id"],
                "receipt": plan["receipt"],
                "request": plan["request"],
                "title": item["title"],
                "confirmed": True,
                "selected": 4,
            }
        ),
        "saved binding",
    )


def audit(folder=ROOT):
    for name, (version, digest) in FILES.items():
        check(
            sha256((DATA / version / (name + ".step")).read_bytes()).hexdigest() == digest,
            "STEP " + name,
        )
    data = json.loads((folder / "neighbor-cases.json").read_bytes())
    plans = data["trials"]
    seat = plans[0]["options"][0]["report"]["seat"]
    for plan, case in zip(plans, CASES, strict=True):
        yield from audit_plan(plan, case, seat)
    saved(data["saved"], plans[1])
    export = json.loads((folder / "neighbor-export.json").read_bytes())
    check(export["format"] == "cad-design/adjustment-2", "export")
    p = export["plan"]
    for key, issue in (("before", "A"), ("after", "B")):
        item = export[key]
        check(
            item["placement"] == origin(issue)
            and item["issue"] == issue
            and item["ref"] == p["request"]["comparison"][key],
            "exported inputs",
        )
    # Browser and API exercises have different review IDs. Compare all
    # numerical fields before restoring the JSON float types for hashing.
    template = deepcopy(plans[1])
    fixed = template["neighbors"][0]
    uid = p["neighbors"][0]["id"]
    fixed["id"] = uid
    fixed["item"]["ref"] = p["neighbors"][0]["item"]["ref"]
    for r in template["options"]:
        r["neighbors"][0]["id"] = uid
    for key in ("neighbors", "options", "target"):
        check(p[key] == template[key], "browser data")
        p[key] = template[key]
    list(audit_plan(p, CASES[1], seat, browser=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT)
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
