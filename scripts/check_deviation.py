"""Offline replay of retained signed installation intervals. Uses no native CAD APIs."""

import argparse
import csv
import json
import math
import sys
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from .check_adjustments import STATION, origin, precise, validate
from .check_incoming import AXIS, HEIGHTS, check, near, relation
from .check_neighbors import FILES, fixed_check
from .check_reviews import DATA, fingerprint

ROOT = DATA / "v016"
# Independently specified lists. All steps are nominal installation coordinates.
BASE = [0, 0.5, 1, 1.5, 2]
CASES = [
    ("nominal", "C", "2.5", [*BASE, 2.5], 4, 5),
    ("actual", "C", "2.5", [*BASE, 2.5], 4, None),
    ("extended", "C", "3", [*BASE, 2.5, 3], 4, 5),
    ("threshold", "C", "2.2", [*BASE, 2.2], 4, None),
    ("rounded", "C", "2.1999999", [*BASE, 2.1999999], 4, None),
    ("interior", "H", "2", [0, 2], 1, None),
    ("shaft", None, "2", BASE, 3, 4),
    ("reverse", None, "1.5", BASE[:-1], 0, 1),
    ("probe", "C", "2.5", [*BASE, 2.25, 2.5], 4, 5),
]
FIELDS = (
    "case",
    "nominal_mm",
    "low_mm",
    "high_mm",
    "nominal_ok",
    "state",
    "object",
    "witness_error_mm",
    "witness_gap_mm",
    "bound_mm",
    "short_mm",
    "eligible",
    "selected",
)
RESERVE = 1e-6


def distance(key, x, issue, block):
    # Analytic clearances to the swept cylinder, rectangular tab or shaft
    # at a sample height. Here x denotes actual B/A origin in assembly axes.
    if key == "neighbor-0":
        center = 19 if block == "C" else 47
        body = max(0, abs(x - center) - 7)
        # When B has passed the tab, its low projecting ear can be
        # nearer than the main block despite 3 mm of vertical clearance.
        ear = math.hypot(max(0, x - 9.5 - (center + 1), center - 1 - (x - 6)), 3)
        return min(body, ear)
    if key == "leg-0":
        return max(0, x - (22 if issue == "A" else 25.5))
    if key.startswith("sample-") or key == "site-shaft":
        z = AXIS + (HEIGHTS[int(key[7:])] if key.startswith("sample-") else 0)
        main = math.hypot(x - 6, max(0, 60 - z, z - 92))
        ear = math.hypot(x + (6 if issue == "A" else -9.5), max(0, 83 - z, z - 85))
        return max(0, min(main, ear) - 16)
    # Nontrivial seat geometry and the finite base reuse the recorded
    # nominal measurement. Interval coverage is still checked for both.
    return None


def cover(rows, row, issue, block, lo, hi):
    keys = set(row["gaps"]) | ({"neighbor-0"} if block else set())
    expected = {"site-seat", "site-base", "site-shaft", "leg-0", *(f"sample-{i}" for i in range(6))}
    check(keys == expected | ({"neighbor-0"} if block else set()), "object inventory")
    check(len(rows) == len(keys) and {c["id"] for c in rows} == keys, "complete checks")
    x = row["pose"]["x"]
    for c in rows:
        key = c["id"]
        target = 0 if key.startswith("site-") else 1
        check(c["required"] == target, "target")
        if c["status"] == "review":
            a, b = c["unresolved"]
            check(lo <= a < b <= hi, "unresolved subinterval")
            continue
        if c["status"] == "fail":
            e = c["at"]
            check(lo <= e <= hi and c["gap"] < max(RESERVE, target), "adverse point")
            d = distance(key, x + e, issue, block)
            if d is not None:
                precise(c["gap"], d)
            precise(c["deficit"], max(0, target - c["gap"]))
            continue
        check(c["status"] == "pass", "range verdict")
        end = lo
        bounds = []
        for a, b, e, g, floor in c["spans"]:
            check(end == a < b <= hi and (e == 0 or lo <= e <= hi), "complete contiguous interval")
            if e == 0:
                raw = row["neighbors"][0]["exactGap"] if key == "neighbor-0" else row["gaps"][key]
                precise(g, raw)
            d = distance(key, x + e, issue, block)
            if d is not None:
                precise(g, d)
            radius = max(abs(a - e), abs(b - e))
            precise(floor, g - radius - RESERVE)
            check(RESERVE < floor <= g - radius and floor >= target, "bound cannot certify")
            end = b
            bounds.append(floor)
        check(end == hi and min(bounds) == c["lower"], "minimum bound")


def check_row(row, issue, block, spec, limit):
    d = row["offset"]
    x = 25 - d if issue == "A" else 25 + d
    p = {**origin(issue), "x": float(x)}
    check(
        row["pose"] == p
        and row["report"]["sha256"] == p["sha256"]
        and row["proof"] == fingerprint(row["report"]),
        "part",
    )
    # The reference cases all have a single vertical stroke.
    issues = ["leg-0"] if issue == "B" and d < 1.5 else []
    validate({**row, "issues": list(issues), "eligible": not issues}, issue, x, 60)
    for name, m in row["report"]["installed"].items():
        near(row["gaps"]["site-" + name], m["gap"], "installed clearance")
    if block:
        (pair,) = row["neighbors"]
        signed = d - 1 if block == "C" else 15 - d
        relation(
            pair,
            "interference" if signed < 0 else "contact" if signed == 0 else "separate",
            max(0, signed),
            max(0, -signed) * 24,
        )
        precise(pair["exactGap"], max(0, signed))
        check(
            pair["passed"] is (signed >= 1) and row["withoutNeighbors"] is (not issues),
            "nominal pair",
        )
        if signed < 1:
            issues.append("neighbor-0")
    check(row["issues"] == issues and row["nominal"] is (not issues), "nominal decision")
    lo, hi = map(float, (spec["low"], spec["high"]))
    e0, e1 = map(Decimal, (spec["low"], spec["high"]))
    base = Decimal(str(d))
    a, b = (base - e1, base - e0) if issue == "A" else (base + e0, base + e1)
    r = row["deviation"]
    check(r["reserve"] == RESERVE and r["physical"] == [float(a), float(b)], "physical limits")
    if issues:
        status = "skipped"
    elif spec["scope"] == "actual" and (a < 0 or b > Decimal(limit)):
        status = "outside"
        check(r["id"] == "permission", "limit cause")
        precise(r["deficit"], float(max(-a, b - Decimal(limit))))
        check(
            r["at"] == (hi if issue == "A" and a < 0 else lo if issue == "A" or a < 0 else hi),
            "limit witness",
        )
    else:
        cover(r["checks"], row, issue, block, lo, hi)
        if block == "H":
            check(
                r["at"] == 20
                and r["witness"]["volume"] == 48
                and r["witness"]["zone"] == [46, -3, 88, 48, 3, 92],
                "interior overlap",
            )
            check(
                all(distance("neighbor-0", x + e, issue, block) > 1 for e in (lo, hi)),
                "endpoints clear",
            )
            status = "fail"
        else:
            # For the small signed ranges here, both restricting distances
            # increase with X. Use exact decimal offsets at the limiting end.
            least = (
                Decimal(str(x))
                + e0
                - (Decimal(26) if block else Decimal(22) if issue == "A" else Decimal("25.5"))
            )
            status = "fail" if least < 1 else "review" if least == 1 else "pass"
        key = "neighbor-0" if block else "leg-0"
        check(r["id"] == key and r["required"] == 1, "controlling relation")
        c = next(k for k in r["checks"] if k["id"] == key)
        check(c["status"] == status, "controlling verdict")
        check(lo <= r["at"] <= hi, "witness in interval")
        measured = distance(key, x + r["at"], issue, block)
        precise(r["gap"], measured)
        precise(r["witness"]["exactGap"], measured)
        if block != "H":
            check(r["at"] == lo, "limiting end")
            u, v = r["witness"]["closest"]
            near(math.dist(u, v), measured, "nearest points")
        if status == "pass":
            check(all(k["status"] == "pass" for k in r["checks"]), "unresolved approval")
            check(r["lower"] == c["lower"] and r["lower"] <= float(least), "conservative margin")
        if status == "fail":
            precise(r["deficit"], max(0, 1 - measured))
    if status in ("outside", "skipped"):
        check("checks" not in r and "witness" not in r, "unmeasured geometry")
    if "at" in r:
        check(r["shift"] == [r["at"], 0, 0], "assembly direction")
    check(r["status"] == status and row["eligible"] is (status == "pass"), "final state")


def trial(p, case, seat):
    label, block, limit, offsets, first, winner = case
    rev = label == "reverse"
    issue = "A" if rev else "B"
    before = "B" if rev else "A"
    req = p["request"]
    pair = req["comparison"]
    source = {"station": STATION, "seat": seat}
    check(
        pair["before"]["id"] != pair["after"]["id"]
        and pair["base"] == 1
        and pair["reference"] == "before"
        and pair["sameDatum"] is True,
        "comparison",
    )
    spec = {
        "datum": "安装面 A",
        "source": "装配规范 P04",
        "axis": "+X",
        "confirmed": True,
        "low": "-0.1" if rev else "0" if block == "H" else "-0.2",
        "high": "0.25" if rev else "40" if block == "H" else "+0.2",
        "scope": "actual" if label in ("actual", "extended", "reverse", "probe") else "nominal",
    }
    direction = "-X" if rev else "+X"
    expected = {
        "comparison": pair,
        "basis": fingerprint(
            {**source, "pose": origin(before), "after": origin(issue)["sha256"], "comparison": pair}
        ),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "permission": "布置许可 M02",
        "authorized": True,
        "direction": direction,
        "limit": limit,
        "step": "2" if block == "H" else "0.5",
        "deviation": spec,
        "manual": "2.25" if label == "probe" else None,
    }
    moves = []
    job = {
        "moves": moves,
        "target": 1.0,
        "requestHash": fingerprint(req),
        "deviation": {**spec, "direction": direction, "limit": limit},
    }
    if block:
        (fixed,) = p["neighbors"]
        item = fixed["item"]
        check(
            fixed["id"] == item["ref"]["id"]
            and fixed["id"] not in (pair["before"]["id"], pair["after"]["id"]),
            "independent neighbor",
        )
        check(
            fixed["clearance"] == 1
            and all(r["neighbors"][0]["id"] == fixed["id"] for r in p["options"]),
            "locked neighbor",
        )
        if block == "C":
            fixed_check(fixed, "C", source)
        else:
            check(
                fixed["report"]["bounds"] == [46, -3, 88, 48, 3, 94]
                and item["issue"] == "H"
                and item["placement"]
                == {**origin("B"), "x": 47, "z": 88, "sha256": FILES["tab"][1]},
                "middle tab",
            )
            check(
                fixed["proof"] == item["proof"] == fingerprint(fixed["report"])
                and not fixed["issues"]
                and fixed["minimum"] == 30,
                "tab verification",
            )
        expected["neighbors"] = [
            {"ref": item["ref"], "clearance": "1", "source": "邻件边界 K03", "confirmed": True}
        ]
        job["neighbors"] = [{"pose": item["placement"], "id": fixed["id"], "clearance": 1.0}]
    check(
        req == expected and req["authorized"] is True and req["deviation"]["confirmed"] is True,
        "signed source",
    )
    check(p["target"] == 1 and p["before"] == before and p["after"] == issue, "engineering input")
    for i, (row, d) in enumerate(zip(p["options"], offsets, strict=True)):
        check(row["offset"] == d and row["report"]["seat"] == seat, "nominal position")
        check(
            row["report"]["basis"] == fingerprint({**source, "pose": row["pose"]}),
            "measurement basis",
        )
        moves.append({"offset": float(d), "pose": row["pose"]})
        check_row(row, issue, block, spec, limit)
        r = row["deviation"]
        yield (
            label,
            float(d),
            *r["physical"],
            row["nominal"],
            r["status"],
            r.get("id", ""),
            r.get("at", ""),
            r.get("gap", ""),
            r.get("lower", ""),
            r.get("deficit", ""),
            row["eligible"],
            winner == i,
        )
    for key, name, expected_idx in (
        ("nominal", "nominalRecommended", first),
        ("eligible", "recommended", winner),
    ):
        check(
            p[name]
            == expected_idx
            == next((i for i, r in enumerate(p["options"]) if r[key]), None),
            "recommendation",
        )
    check(
        p["basis"] == fingerprint({**source, "pose": origin(issue), "adjustment": job}),
        "study basis",
    )
    check(p["receipt"] == fingerprint({k: v for k, v in p.items() if k != "receipt"}), "receipt")


def saved(item, p):
    trace = item["adjustment"]
    row = p["options"][5]
    check(
        trace["request"] == p["request"]
        and trace["receipt"] == p["receipt"]
        and trace["deviation"] == row["deviation"],
        "saved interval",
    )
    check(
        trace["recommended"] == trace["selected"] == 5
        and trace["nominalRecommended"] == 4
        and trace["offset"] == 2.5
        and trace["target"] == 1,
        "selection",
    )
    check(
        row["pose"] == item["placement"]
        and row["proof"] == item["proof"]
        and item["parent"] == p["request"]["comparison"]["after"],
        "saved intent",
    )
    check(
        trace["pairs"] == row["neighbors"]
        and trace["neighbors"][0]["item"] == p["neighbors"][0]["item"],
        "saved neighbor",
    )
    for a, b in zip(p["options"], trace["options"], strict=True):
        expected = {k: a[k] for k in ("offset", "minimum", "limit", "issues", "proof", "neighbors")}
        expected["deviation"] = {
            k: v for k, v in a["deviation"].items() if k not in ("checks", "witness")
        }
        check(b == expected, "candidate history")
    check(
        trace["key"]
        == fingerprint(
            {
                "operation": item["ref"]["id"],
                "receipt": p["receipt"],
                "request": p["request"],
                "title": item["title"],
                "confirmed": True,
                "selected": 5,
            }
        ),
        "save binding",
    )


def download(folder, label):
    data = json.loads((folder / f"deviation-{label}.json").read_bytes())
    check(data["format"] == "cad-design/adjustment-3", "download format")
    p = data["plan"]
    for key, issue in (("before", "A"), ("after", "B")):
        check(
            data[key]["placement"] == origin(issue)
            and data[key]["ref"] == p["request"]["comparison"][key],
            "input identity",
        )
    return p


def audit(folder=ROOT):
    for name in ("outer", "bridge", "tab"):
        sub, expected = FILES[name]
        check(
            sha256((DATA / sub / (name + ".step")).read_bytes()).hexdigest() == expected,
            "original STEP",
        )
    data = json.loads((folder / "deviation-cases.json").read_bytes())
    trials = data["trials"]
    seat = trials[0]["options"][0]["report"]["seat"]
    for p, case in zip(trials, CASES[:-1], strict=True):
        yield from trial(p, case, seat)
    saved(data["saved"], trials[0])
    # Reconcile browser number serialization and the separate temporary IDs.
    p = download(folder, "export")
    template = deepcopy(trials[0])
    fixed = template["neighbors"][0]
    fixed["id"] = p["neighbors"][0]["id"]
    fixed["item"]["ref"] = p["neighbors"][0]["item"]["ref"]
    for row in template["options"]:
        row["neighbors"][0]["id"] = fixed["id"]
    for k in ("neighbors", "options", "target"):
        check(p[k] == template[k], "downloaded measurements")
        p[k] = template[k]
    list(trial(p, CASES[0], seat))
    response = json.loads((folder / "deviation-probe-plan.json").read_bytes())
    check(response == download(folder, "probe"), "confirmed manual trial")
    yield from trial(response, CASES[-1], seat)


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
