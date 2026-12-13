"""Replay controlled straight-adjustment trials with elementary geometry and no CAD runtime."""

import argparse
import csv
import json
import math
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from .check_adjustments import STATION, origin, precise, validate
from .check_deviation import RESERVE, check_row, distance
from .check_incoming import HEIGHTS, check, near, relation
from .check_neighbors import FILES, fixed_check
from .check_reviews import DATA, fingerprint

ROOT = DATA / "v017"
SEAT = "58dee269c13725aeb972f39e21910337a2c0f95df2fc38385bc915e5b245ad54"
# Fixed tabs C and H. Independently specified terminal and on-machine choices.
CASES = {
    "cross": ("H", [0, 40], 1, None),
    "quarter": ("H", [0, 80], 1, None),
    "probe": ("H", [0, 6, 40], 1, 1),
    "start": ("C", [0, 0.5, 1, 1.5, 2, 2.25, 2.5], 5, None),
    "finish": ("H", [0, 12], 1, None),
    "threshold": ("H", [0, 12], 1, None),
    "rounded": ("H", [0, 12], 1, None),
    "single": (None, [0, 0.5, 1, 1.5, 2, 2.5], 4, 4),
    "reverse": (None, [0, 1.5], 0, 1),
    "old": ("H", [0, 40], 1, 1),
}
FIELDS = (
    "case",
    "direction",
    "distance_mm",
    "terminal_ok",
    "travel",
    "body",
    "where",
    "required_mm",
    "start_gap_mm",
    "end_gap_mm",
    "at_mm",
    "gap_mm",
    "deficit_mm",
    "overlap_mm3",
    "lower_mm",
    "eligible",
    "recommended",
)


def gap(key, x, issue, block):
    if key == "neighbor-0":
        center = 19 if block == "C" else 45
        main = max(0, abs(x - center) - 7)
        # B's inner lug extends 3.5 beyond the left face and ends 3 below the tab.
        lug = math.hypot(max(0, x - 9.5 - (center + 1), center - 1 - (x - 6)), 3)
        return min(main, lug)
    if key == "site-base":
        body = math.hypot(max(0, x - 6 - 36), 30)
        lug = math.hypot(max(0, x + (-9.5 if issue == "B" else 6) - 36), 53)
        return min(body, lug)
    if key == "site-seat":
        # The retained OCCT seat measurements are checked against their own
        # endpoint results. No second surface evaluator is used for this part.
        return None
    return distance(key, x, issue, block)


def terminal(row, issue, block, req):
    d = row["offset"]
    x = 25 - d if issue == "A" else 25 + d
    pose = {**origin(issue), "x": float(x)}
    report = row["report"]
    check(row["pose"] == pose and report["sha256"] == pose["sha256"], "source pose")
    check(
        report["seat"] == SEAT
        and report["station"] == STATION
        and report["basis"] == fingerprint({"pose": pose, "seat": SEAT, "station": STATION})
        and row["proof"] == fingerprint(report),
        "measurement identity",
    )
    if "deviation" in req:
        check_row(
            {**row, "eligible": row["terminal"]}, issue, block, req["deviation"], req["limit"]
        )
        return row["terminal"]
    check("deviation" not in row, "unrequested deviation")
    issues = ["leg-0"] if issue == "B" and d < 1.5 else []
    if x <= 42:
        validate({**row, "issues": list(issues), "eligible": not issues}, issue, x, 60)
    else:
        # The base has finite width, so z - 30 alone is no longer the gap.
        check(report["matrix"] == [0, -1, 0, x, 1, 0, 0, 0, 0, 0, 1, 60], "far pose")
        check(report["bounds"] == [x - 9.5, -6, 60, x + 6, 6, 92], "far bounds")
        relation(report["installed"]["base"], "separate", gap("site-base", x, issue, block))
        relation(report["installed"]["shaft"], "separate", gap("site-shaft", x, issue, block))
        check(report["installed"]["seat"]["status"] == "separate", "far seat")
        precise(row["minimum"], x - 25.5)
        (leg,) = report["segments"]
        relation(leg, "separate", x - 25.5)
        for i, sample in enumerate(report["samples"]):
            check(sample["point"] == [0, HEIGHTS[i]], "sample")
            relation(sample, "separate", gap(f"sample-{i}", x, issue, block))
    if block:
        (pair,) = row["neighbors"]
        g = gap("neighbor-0", x, issue, block)
        check(row["withoutNeighbors"] is (not issues), "without tab")
        precise(pair["exactGap"], g)
        relation(pair, "separate", g)
        check(pair["passed"] is (g >= 1), "nominal tab")
        if g < 1:
            issues.append("neighbor-0")
    check(row["issues"] == issues, "nominal vetoes")
    return not issues


def verify_cover(c, d, expected, target):
    end = 0
    floors = []
    for a, b, t, raw, lower in c["spans"]:
        check(a == end < b <= d and 0 <= t <= d, "contiguous cover")
        value = expected(t)
        if value is not None:
            precise(raw, value)
        if t == 0:
            precise(raw, c["start"])
        if t == d:
            precise(raw, c["finish"])
        radius = max(abs(a - t), abs(b - t))
        precise(lower, raw - radius - RESERVE)
        check(lower >= target and lower > RESERVE and lower <= raw - radius, "sufficient bound")
        floors.append(lower)
        end = b
    check(end == d and floors and min(floors) == c["lower"], "entire stroke")


def verify_trip(label, row, first, issue, block, target):
    t = row["travel"]
    d = row["offset"]
    if not d:
        check(t == {"distance": 0, "status": "stationary"}, "zero movement")
        return False
    sign = -1 if issue == "A" else 1
    check(
        t["stage"] == "seated"
        and t["distance"] == d
        and t["required"] == target
        and t["reserve"] == RESERVE,
        "stage",
    )
    keys = {"site-seat", "site-base", "site-shaft"} | ({"neighbor-0"} if block else set())
    ids = [c["id"] for c in t["checks"]]
    check(set(ids) == keys and len(ids) == len(keys), "stationary bodies")
    for c in t["checks"]:
        k = c["id"]

        def expected(at, k=k):
            return gap(k, 25 + sign * at, issue, block)

        for point, endpoint, field in [(0, first, "start"), (d, row, "finish")]:
            measured = (
                endpoint["neighbors"][0]["exactGap"] if k == "neighbor-0" else endpoint["gaps"][k]
            )
            precise(c[field], measured)
            if k == "site-seat":
                near(measured, endpoint["report"]["installed"]["seat"]["gap"], "seat")
            else:
                precise(c[field], expected(point))
        at = c["at"]
        check(0 <= at <= d, "within stroke")
        if expected(at) is not None:
            precise(c["gap"], expected(at))
        if k != "neighbor-0" or d == 6:
            check(c["status"] == "pass", "clear stroke")
            verify_cover(c, d, expected, target)
        elif label == "threshold":
            a, b = c["unresolved"]
            check(
                0 <= a < b == d and c["gap"] == 1 and c["status"] == "review" and "spans" not in c,
                "uncertain equality",
            )
        else:
            # For H the tab spans X=44..46. At 20 mm the head fully
            # covers it in XY and overlaps 4 mm of its height.
            location = 0 if block == "C" else 20 if d >= 40 else d
            check(c["status"] == "fail" and c["gap"] < target and at == location, "counterexample")
            precise(c["deficit"], target - c["gap"])
    control = next(c for c in t["checks"] if c["id"] == t["id"])
    check(all(t[k] == v for k, v in control.items() if k != "spans"), "controlling evidence")
    if t["status"] == "pass":
        check(all(c["status"] == "pass" for c in t["checks"]), "all bodies")
        check(t["lower"] == min(c["lower"] for c in t["checks"]), "tightest bound")
        check(t["id"] == "site-shaft" and t["at"] == (d if sign < 0 else 0), "clearance witness")
    else:
        check(t["id"] == "neighbor-0", "restricting body")
    at = t["at"]
    check(
        t["where"] == ("start" if at == 0 else "finish" if at == d else "inside"), "travel location"
    )
    check(t["shift"] == [sign * (at - d), 0, 0], "view at measured point")
    witness = t["witness"]
    precise(witness["exactGap"], t["gap"])
    if t["gap"] == 0:
        zone = [19, -3, 88, 20, 3, 92] if block == "C" else [44, -3, 88, 46, 3, 92]
        check(witness["zone"] == zone, "overlap box")
        relation(witness, "interference", 0, math.prod(zone[i + 3] - zone[i] for i in range(3)))
    else:
        relation(witness, "separate", t["gap"])
        u, v = witness["closest"]
        near(math.dist(u, v), t["gap"], "nearest points")
        precise(u[0], 25 + sign * at + (-6 if t["id"] == "site-shaft" else 6))
        precise(v[0], 16 if t["id"] == "site-shaft" else 44)
    return t["status"] == "pass"


def study(p, label):
    block, offsets, first, choice = CASES[label]
    issue, before = ("A", "B") if label == "reverse" else ("B", "A")
    direction = "-X" if issue == "A" else "+X"
    req = p["request"]
    pair = req["comparison"]
    check(
        pair["before"]["id"] != pair["after"]["id"]
        and pair["reference"] == "before"
        and pair["base"] == 1
        and pair["sameDatum"] is True,
        "comparison",
    )
    reference = {"station": STATION, "seat": SEAT}
    target = {"finish": "1.2", "rounded": "1.0000001"}.get(label, "1")
    signed = label in ("start", "single")
    task = {
        "comparison": pair,
        "basis": fingerprint(
            {
                **reference,
                "pose": origin(before),
                "after": origin(issue)["sha256"],
                "comparison": pair,
            }
        ),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "permission": "布置许可 M02" if label == "start" else "布置许可 M03",
        "authorized": True,
        "direction": direction,
        "limit": str(offsets[-1]),
        "step": "0.5" if signed else "80" if label == "quarter" else "40",
        "manual": {"start": "2.25", "probe": "6"}.get(label),
    }
    moves = []
    job = {"target": 1.0, "moves": moves, "requestHash": fingerprint(req)}
    if signed:
        dev = {
            "datum": "安装面 A",
            "source": "装配规范 P04",
            "axis": "+X",
            "low": "-0.2",
            "high": "+0.2",
            "scope": "actual",
            "confirmed": True,
        }
        task["deviation"] = dev
        job["deviation"] = {**dev, "direction": direction, "limit": task["limit"]}
    active = label != "old"
    if active:
        task["travel"] = {
            "source": "调节工序 S06",
            "stage": "seated",
            "confirmed": True,
            "clearance": target,
        }
        job["travel"] = {"stage": "seated", "required": float(target), "direction": direction}
    if block:
        (fixed,) = p["neighbors"]
        item = fixed["item"]
        check(
            fixed["id"] == item["ref"]["id"]
            and fixed["id"] not in (pair["before"]["id"], pair["after"]["id"]),
            "tab identity",
        )
        check(fixed["clearance"] == 1 and not fixed["issues"], "fixed preflight")
        if block == "C":
            fixed_check(fixed, "C", reference)
        else:
            placement = {**origin("B"), "x": 45.0, "z": 88.0, "sha256": FILES["tab"][1]}
            check(
                item["placement"] == placement and item["issue"] == "H" and fixed["minimum"] == 28,
                "tab location",
            )
            report = fixed["report"]
            check(
                report["bounds"] == [44, -3, 88, 46, 3, 94]
                and report["basis"] == fingerprint({**reference, "pose": placement})
                and fixed["proof"] == item["proof"] == fingerprint(report),
                "fixed tab proof",
            )
        task["neighbors"] = [
            {"ref": item["ref"], "source": "邻件边界 K03", "confirmed": True, "clearance": "1"}
        ]
        job["neighbors"] = [{"pose": item["placement"], "id": fixed["id"], "clearance": 1.0}]
    check(
        req == task and p["target"] == 1 and p["before"] == before and p["after"] == issue,
        "authorized inputs",
    )
    check(p["refinement"] is None, "no unverified selection")
    options = p["options"]
    terminals = []
    for i, (row, d) in enumerate(zip(options, offsets, strict=True)):
        check(row["offset"] == d, "offset schedule")
        moves.append({"pose": row["pose"], "offset": float(d)})
        if block:
            check(row["neighbors"][0]["id"] == fixed["id"], "pair reference")
        end_ok = terminal(row, issue, block, req)
        terminals.append(end_ok)
        if active:
            check(row["terminal"] is end_ok, "terminal decision")
            legal = verify_trip(label, row, options[0], issue, block, float(target))
        else:
            check(
                "travel" not in row and "terminal" not in row and "terminalRecommended" not in p,
                "old scope",
            )
            legal = True
        check(row["eligible"] is (legal and end_ok), "combined decision")
        t = row.get("travel", {})
        yield (
            label,
            direction,
            float(d),
            end_ok,
            t.get("status", "not_checked"),
            t.get("id", ""),
            t.get("where", ""),
            t.get("required", ""),
            t.get("start", ""),
            t.get("finish", ""),
            t.get("at", ""),
            t.get("gap", ""),
            t.get("deficit", ""),
            t.get("witness", {}).get("volume", ""),
            t.get("lower", ""),
            row["eligible"],
            i == choice,
        )
    check(
        first == terminals.index(True) and (not active or first == p["terminalRecommended"]),
        "terminal selection",
    )
    check(
        p["recommended"]
        == choice
        == next((i for i, r in enumerate(options) if r["eligible"]), None),
        "selected position",
    )
    check(
        p["basis"] == fingerprint({**reference, "pose": origin(issue), "adjustment": job}),
        "job fingerprint",
    )
    check(p["receipt"] == fingerprint({k: v for k, v in p.items() if k != "receipt"}), "receipt")


def history(item, p):
    trace = item["adjustment"]
    index = p["recommended"]
    row = p["options"][index]
    check(
        item["placement"] == row["pose"]
        and item["proof"] == row["proof"]
        and item["parent"] == p["request"]["comparison"]["after"],
        "saved pose",
    )
    for field in (
        "request",
        "receipt",
        "recommended",
        "terminalRecommended",
        "target",
        "nominalRecommended",
        "withoutNeighbors",
    ):
        check(trace.get(field) == p.get(field), "saved authority")
    for field in ("offset", "minimum", "travel", "deviation"):
        check(trace.get(field) == row.get(field), "saved evidence")
    check(trace["selected"] == index and trace["travel"]["status"] == "pass", "saved move")
    if "neighbors" in p:
        check(
            trace["pairs"] == row["neighbors"]
            and trace["neighbors"][0]["item"] == p["neighbors"][0]["item"],
            "fixed history",
        )
    for r, s in zip(p["options"], trace["options"], strict=True):
        expected = {
            k: r[k]
            for k in ("offset", "minimum", "limit", "issues", "proof", "terminal", "neighbors")
            if k in r
        }
        for k in ("travel", "deviation"):
            if k in r:
                expected[k] = {
                    name: v for name, v in r[k].items() if name not in ("checks", "witness")
                }
        check(s == expected, "history summary")
    check(
        trace["key"]
        == fingerprint(
            {
                "operation": item["ref"]["id"],
                "receipt": p["receipt"],
                "request": p["request"],
                "selected": index,
                "confirmed": True,
                "title": item["title"],
            }
        ),
        "operation",
    )


def browser(folder, label, original):
    doc = json.loads((folder / f"travel-{label}.json").read_bytes())
    check(doc["format"] == "cad-design/adjustment-4", "download format")
    p = doc["plan"]
    check("neighborMeshes" not in p, "display geometry")
    for role, issue in (("after", "B"), ("before", "A")):
        check(
            doc[role]["placement"] == origin(issue)
            and doc[role]["ref"] == p["request"]["comparison"][role],
            "download origins",
        )
    # These are independent browser runs. Match all geometry before
    # restoring numeric types lost in browser JSON for the receipt check.
    comparable = deepcopy(original)
    guard = comparable["neighbors"][0]
    guard["id"] = p["neighbors"][0]["id"]
    guard["item"]["ref"] = p["neighbors"][0]["item"]["ref"]
    for row in comparable["options"]:
        row["neighbors"][0]["id"] = guard["id"]
    for k in ("options", "neighbors", "target"):
        check(p[k] == comparable[k], "browser reconciliation")
        p[k] = comparable[k]
    return p


def audit(folder=ROOT):
    for name in ("outer", "bridge", "tab"):
        sub, expected = FILES[name]
        check(
            sha256((DATA / sub / (name + ".step")).read_bytes()).hexdigest() == expected,
            "STEP fingerprint",
        )
    data = json.loads((folder / "travel-cases.json").read_bytes())
    cases = data["cases"]
    check(cases.keys() == CASES.keys(), "case inventory")
    for name in CASES:
        yield from study(cases[name], name)
    for item, name in zip(data["saved"], ("probe", "single", "reverse"), strict=True):
        history(item, cases[name])
    for name in ("cross", "probe"):
        p = browser(folder, name, cases[name])
        for r in study(p, name):
            yield ("web_" + name, *r[1:])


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
