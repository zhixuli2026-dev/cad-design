"""Check the declared V0.18 shaft rays without starting OCCT or the project server."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from pathlib import Path

from .check_adjustments import STATION, origin, precise, validate
from .check_incoming import AXIS, check, relation
from .check_neighbors import FILES
from .check_reviews import DATA, fingerprint
from .check_travel import SEAT, gap, verify_cover

ROOT = DATA / "v018"
X_HIT = math.sqrt(16**2 - (63 - AXIS) ** 2)
# The test cylinder extends along assembly Y. All emitting points
# in the retained cases use a +90° mounting rotation about assembly Z.
SPEC = {
    "target": "seated-od",
    "x": "0",
    "y": "6",
    "z": "3",
    "axis": "+Y",
    "yLow": "-2",
    "yHigh": "2",
    "near": "3",
    "far": "7",
    "source": "检测方案 Q08",
    "confirmed": True,
}
CHANGES = {
    "lost": {},
    "probe": {},
    "signed": {},
    "far": {"far": "6.4"},
    "screen": {},
    "away": {"axis": "-Y"},
    "parallel": {"axis": "+X"},
    "band": {"yLow": "1", "yHigh": "3"},
    "edge": {"yLow": "0"},
    "self": {"y": "-6"},
    "close": {"near": "6.5"},
    "lateral": {"yLow": "-5", "yHigh": "5"},
    "alone": {},
    "old": {},
}
FIELDS = (
    "case",
    "offset_mm",
    "mechanical_ok",
    "sight",
    "reason",
    "proof",
    "sample_error_mm",
    "origin_x_mm",
    "origin_y_mm",
    "hit_x_mm",
    "distance_mm",
    "near_mm",
    "far_mm",
    "deficit_mm",
    "obstruction",
    "eligible",
    "recommended",
)


def point(coords, expected):
    check(len(coords) == 3, "point dimensions")
    for a, b in zip(coords, expected, strict=True):
        precise(a, b)


def channels(s, x, y, guard, label):
    by_id = {r["id"]: r for r in s["channels"]}
    ids = {"site-base", "site-seat", "head"} | ({"neighbor-0"} if guard else set())
    check(set(by_id) == ids and len(ids) == len(s["channels"]), "channel inventory")
    obstruction = "head" if label == "self" else "neighbor-0" if guard == "C" else None
    for key, c in by_id.items():
        if key == obstruction:
            t = 0.0001 if key == "head" else max(0, x - 20)
            check(c == s["block"] and c["status"] == "blocked", "first obstacle")
            precise(c["at"], t)
            point(c["point"], (x - t, y, 63))
        else:
            check(c["status"] == "clear" and c["gap"] > 1e-6, "open channel")
            if key == "site-base":
                precise(c["gap"], 33)
            if key == "head":
                precise(c["gap"], 0.0001)
            if key == "neighbor-0":
                precise(c["gap"], math.hypot(44 - x, 25))
    check(("block" in s) == bool(obstruction), "obstacle scope")
    return obstruction


def reading(label, row, task, guard):
    spec = task["sight"]
    result = row["sight"]
    dx, dy = (-1, 0) if spec["axis"] == "+Y" else (1, 0) if spec["axis"] == "-Y" else (0, 1)
    check(result["direction"] == [dx, dy, 0] and result["reserve"] == 1e-6, "rotated ray")
    lateral = label == "lateral"
    offsets = [0, -0.2, 0.2] if "deviation" in task else [0]
    verdicts = []
    for sample, e in zip(result["samples"], offsets, strict=True):
        check(
            sample["at"] == e and sample["shift"] == ([0, e, 0] if lateral else [e, 0, 0]),
            "installed offset",
        )
        x = 25 + (0 if lateral else row["offset"] + e) - float(spec["y"])
        y = float(spec["x"]) + (row["offset"] + e if lateral else 0)
        point(sample["origin"], [x, y, 63])
        state = "fail"
        if dx != -1:
            reach = float(spec["far"])
            point(sample["end"], (x + dx * reach, y + dy * reach, 63))
            check(not {"distance", "channels", "block"} & sample.keys(), "no forward entry")
            reason = label
        else:
            point(sample["end"], (X_HIT, y, 63))
            length = x - X_HIT
            precise(sample["distance"], length)
            obstruction = channels(sample, x, y, guard, label)
            margins = {
                "long": float(spec["far"]) - length,
                "short": length - float(spec["near"]),
                "below": y - float(spec["yLow"]),
                "above": float(spec["yHigh"]) - y,
            }
            reason = min(margins, key=margins.get)
            if obstruction:
                reason = "blocked"
            elif margins[reason] < -1e-6:
                precise(sample["deficit"], -margins[reason])
            elif margins[reason] <= 1e-6:
                check(sample["boundary"] == reason, "boundary")
                state, reason = "review", "edge"
            else:
                precise(sample["margin"], margins[reason])
                state, reason = "pass", "hit"
        check(sample["status"] == state and sample["reason"] == reason, "ray decision")
        verdicts.append((state, reason, sample.get("margin", 0)))
    k = min(
        range(len(verdicts)),
        key=lambda i: (["fail", "review", "pass"].index(verdicts[i][0]), verdicts[i][2]),
    )
    status, reason, _ = verdicts[k]
    proof = "none"
    if status == "pass":
        if lateral:
            status, reason = "review", "unproven"
        elif len(offsets) > 1:
            proof = "nested"
        else:
            proof = "nominal"
    check(
        (result["status"], result["reason"], result["proof"], result["selected"])
        == (status, reason, proof, k),
        "functional recommendation",
    )
    return status == "pass"


def mechanical(row, task, issue, guard, offset):
    lateral = issue == "A"
    x, y = (25.0, float(offset)) if lateral else (25.0 + offset, 0.0)
    pose = {**origin(issue), "x": x, "y": y}
    report = row["report"]
    check(
        row["offset"] == offset and row["pose"] == pose and report["sha256"] == pose["sha256"],
        "nominal pose",
    )
    check(
        report["basis"] == fingerprint({"seat": SEAT, "station": STATION, "pose": pose})
        and row["proof"] == fingerprint(report)
        and report["station"] == STATION,
        "nominal report",
    )
    issues = ["leg-0"] if not lateral and offset == 0 else []
    if not lateral:
        validate({**row, "issues": list(issues), "eligible": not issues}, issue, x, 60)
    else:
        check(
            report["matrix"] == [0, -1, 0, 25, 1, 0, 0, y, 0, 0, 1, 60] and row["minimum"] == 3,
            "axial shift",
        )
    if guard:
        (pair,) = row["neighbors"]
        check(
            row["withoutNeighbors"] is (not issues)
            and pair["id"] == task["neighbors"][0]["ref"]["id"],
            "independent fixed part",
        )
        if guard == "C" and not offset:
            # 1 x 6 x 6 overlap minus the circular cap of the Ø5 bore at z=67.
            cap = 2.5**2 * math.acos(1 / 2.5) - math.sqrt(2.5**2 - 1)
            relation(pair, "interference", 0, 36 - cap)
            check(not pair["passed"], "screen overlap")
            issues.append("neighbor-0")
        else:
            precise(pair["exactGap"], 13 - offset if guard == "H" else offset - 1)
            check(pair["passed"] is True, "pair clearance")
    check(row["issues"] == issues, "installation and removal")
    end_ok = not issues
    if "deviation" in task:
        expected = (
            "skipped"
            if issues
            else "outside"
            if task["deviation"]["scope"] == "actual" and offset == float(task["limit"])
            else "pass"
        )
        dev = row["deviation"]
        check(row["nominal"] is end_ok and dev["status"] == expected, "installation tolerance")
        point([*dev["physical"], 0], (offset - 0.2, offset + 0.2, 0))
        check(dev["reserve"] == 1e-6, "deviation reserve")
        if expected == "outside":
            check(
                dev["id"] == "permission" and dev["shift"] == [0.2, 0, 0] and dev["deficit"] == 0.2,
                "actual limit",
            )
        if expected == "pass":
            # All retained passing cases have a single span from a nominal anchor.
            gaps = dict(row["gaps"])
            if guard:
                gaps["neighbor-0"] = 13 - offset
            check(
                len(gaps) == len(dev["checks"]) and {c["id"] for c in dev["checks"]} == gaps.keys(),
                "tolerance scope",
            )
            for c in dev["checks"]:
                key = c["id"]
                (span,) = c["spans"]
                check(
                    c["status"] == "pass"
                    and c["required"] == int(not key.startswith("site-"))
                    and c["at"] == 0
                    and span[:3] == [-0.2, 0.2, 0],
                    "deviation interval",
                )
                precise(c["gap"], gaps[key])
                precise(span[3], gaps[key])
                precise(span[4], gaps[key] - 0.2 - 1e-6)
                check(c["lower"] == span[4] and c["lower"] > c["required"], "deviation bound")
            check(
                dev["id"] == "leg-0"
                and dev["lower"] == min(c["lower"] for c in dev["checks"])
                and dev["at"] == -0.2
                and dev["shift"] == ([0, -0.2, 0] if lateral else [-0.2, 0, 0]),
                "critical condition",
            )
            precise(dev["gap"], 3 if lateral else offset - 0.7)
        end_ok = expected == "pass"
    if "travel" in task:
        t = row["travel"]
        check(row["terminal"] is end_ok, "terminal gate")
        if not offset:
            check(t == {"distance": 0, "status": "stationary"}, "reference pose")
            return False
        check(
            t["status"] == "pass"
            and t["required"] == 1
            and t["distance"] == offset
            and t["stage"] == "seated",
            "seated movement",
        )
        ids = {"site-base", "site-seat", "site-shaft"} | ({"neighbor-0"} if guard else set())
        check(
            len(t["checks"]) == len(ids) and {c["id"] for c in t["checks"]} == ids,
            "movement inventory",
        )
        for c in t["checks"]:
            check(c["status"] == "pass", "motion verdict")
            verify_cover(
                c, offset, lambda at, c=c: gap(c["id"], 25 if lateral else 25 + at, issue, guard), 1
            )
        check(t["lower"] == min(c["lower"] for c in t["checks"]), "motion bound")
    return end_ok


def fixed_tab(p, guard, pair, ref, task, job):
    if guard:
        (fixed,) = p["neighbors"]
        item = fixed["item"]
        check(
            fixed["id"] == item["ref"]["id"]
            and fixed["id"] not in (pair["before"]["id"], pair["after"]["id"]),
            "tab identity",
        )
        check(fixed["clearance"] == 1 and not fixed["issues"], "fixed preflight")
        x, z = (45.0, 88.0) if guard == "H" else (19.0, 60.0)
        placement = {**origin("B"), "x": x, "z": z, "sha256": FILES["tab"][1]}
        check(
            item["placement"] == placement
            and item["issue"] == guard
            and fixed["minimum"] == (28 if guard == "H" else 2),
            "tab location",
        )
        report = fixed["report"]
        check(
            report["bounds"] == [x - 1, -3, z, x + 1, 3, z + 6]
            and report["basis"] == fingerprint({**ref, "pose": placement})
            and fixed["proof"] == item["proof"] == fingerprint(report),
            "fixed tab proof",
        )
        task["neighbors"] = [
            {"ref": item["ref"], "source": "邻件边界 K03", "confirmed": True, "clearance": "1"}
        ]
        job["neighbors"] = [{"pose": placement, "id": fixed["id"], "clearance": 1.0}]


def study(p, label):
    lateral = label == "lateral"
    issue, before = ("A", "B") if lateral else ("B", "A")
    direction = "+Y" if lateral else "+X"
    offsets = (
        [0, 3, 6]
        if label in ("probe", "signed", "far", "alone")
        else [0, 6]
        if label in ("old", "lost")
        else [0, 3]
    )
    guard = None if label in ("lateral", "alone") else "C" if label == "screen" else "H"
    req = p["request"]
    pair = req["comparison"]
    check(
        pair["before"]["id"] != pair["after"]["id"]
        and pair["reference"] == "before"
        and pair["base"] == 1
        and pair["sameDatum"] is True,
        "comparison",
    )
    ref = {"station": STATION, "seat": SEAT}
    task = {
        "comparison": pair,
        "basis": fingerprint(
            {**ref, "pose": origin(before), "after": origin(issue)["sha256"], "comparison": pair}
        ),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "permission": "布置许可 M03",
        "authorized": True,
        "direction": direction,
        "limit": str(offsets[-1]),
        "step": "6",
        "manual": "3" if len(offsets) == 3 else None,
    }
    moves = []
    job = {"target": 1.0, "moves": moves, "requestHash": fingerprint(req)}
    active = label != "old"
    if active:
        spec = {**SPEC, **CHANGES[label]}
        task["sight"] = spec
        job["sight"] = {
            "local": [float(spec[k]) for k in "xyz"],
            "axis": spec["axis"],
            "window": [float(spec["near"]), float(spec["far"])],
            "band": [float(spec["yLow"]), float(spec["yHigh"])],
            "target": "seated-od",
        }
        check(p["mechanicalRecommended"] == 1, "mechanical selection")
    else:
        check("mechanicalRecommended" not in p, "legacy scope")
    if label in ("signed", "far", "lateral"):
        dev = {
            "datum": "安装面 A",
            "source": "装配规范 P04",
            "axis": direction,
            "low": "-0.2",
            "high": "+0.2",
            "scope": "nominal" if lateral else "actual",
            "confirmed": True,
        }
        task["deviation"] = dev
        job["deviation"] = {**dev, "direction": direction, "limit": task["limit"]}
    if label not in ("screen", "alone"):
        task["travel"] = {
            "source": "调节工序 S06",
            "stage": "seated",
            "confirmed": True,
            "clearance": "1",
        }
        job["travel"] = {"stage": "seated", "required": 1.0, "direction": direction}
        check(p["terminalRecommended"] == int(not lateral), "terminal selection")
    fixed_tab(p, guard, pair, ref, task, job)
    check(
        req == task and p["target"] == 1 and p["before"] == before and p["after"] == issue,
        "authorized inputs",
    )
    check(p["refinement"] is None, "no unverified selection")
    choice = 1 if label in ("probe", "signed", "alone", "old") else None
    for i, (row, d) in enumerate(zip(p["options"], offsets, strict=True)):
        for key in ("travel", "neighbors", "deviation", "sight"):
            check((key in row) == (key in req), "scope")
        moves.append({"pose": row["pose"], "offset": float(d)})
        ok = mechanical(row, task, issue, guard, d)
        if active:
            check(row["mechanical"] is ok, "mechanical verdict")
            passed = reading(label, row, task, guard)
        else:
            check("mechanical" not in row, "legacy decision")
            passed = True
        check(row["eligible"] is (ok and passed), "combined verdict")
        s = row.get("sight", {})
        sample = s["samples"][s["selected"]] if s else {}
        spec = task.get("sight", {})
        yield (
            label,
            d,
            ok,
            s.get("status", "not_checked"),
            s.get("reason", ""),
            s.get("proof", ""),
            sample.get("at", ""),
            *sample.get("origin", ["", ""])[:2],
            sample["end"][0] if "distance" in sample else "",
            sample.get("distance", ""),
            spec.get("near", ""),
            spec.get("far", ""),
            sample.get("deficit", ""),
            sample.get("block", {}).get("id", ""),
            row["eligible"],
            i == choice,
        )
    check(
        p["recommended"]
        == choice
        == next((i for i, r in enumerate(p["options"]) if r["eligible"]), None),
        "final selection",
    )
    check(
        p["basis"] == fingerprint({**ref, "pose": origin(issue), "adjustment": job}),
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
        "mechanicalRecommended",
        "target",
        "nominalRecommended",
        "withoutNeighbors",
    ):
        check(trace.get(field) == p.get(field), "saved authority")
    for field in ("offset", "minimum", "travel", "deviation", "sight"):
        check(trace.get(field) == row.get(field), "saved evidence")
    check(trace["selected"] == index and trace["sight"]["status"] == "pass", "saved move")
    if "neighbors" in p:
        check(
            trace["pairs"] == row["neighbors"]
            and trace["neighbors"][0]["item"] == p["neighbors"][0]["item"],
            "fixed history",
        )
    for r, s in zip(p["options"], trace["options"], strict=True):
        expected = {
            k: r[k]
            for k in (
                "offset",
                "minimum",
                "limit",
                "issues",
                "proof",
                "terminal",
                "mechanical",
                "neighbors",
            )
            if k in r
        }
        for k in ("travel", "deviation", "sight"):
            if k in r:
                expected[k] = {
                    name: v
                    for name, v in r[k].items()
                    if name not in ("checks", "witness", "samples")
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


def browser(folder, label):
    doc = json.loads((folder / f"sight-{label}.json").read_bytes())
    check(doc["format"] == "cad-design/adjustment-5", "download format")
    # Use the original HTTP response for the hash, as JavaScript rewrites 1.0 as 1.
    p = json.loads((folder / f"sight-{label}-plan.json").read_bytes())
    check("neighborMeshes" not in p and doc["plan"] == p, "download reconciliation")
    for role, issue in (("after", "B"), ("before", "A")):
        check(
            doc[role]["placement"] == origin(issue)
            and doc[role]["ref"] == p["request"]["comparison"][role],
            "download origins",
        )
    return p


def audit(folder=ROOT):
    for name in ("outer", "bridge", "tab"):
        sub, expected = FILES[name]
        check(
            sha256((DATA / sub / (name + ".step")).read_bytes()).hexdigest() == expected,
            "STEP fingerprint",
        )
    data = json.loads((folder / "sight-cases.json").read_bytes())
    cases = data["cases"]
    check(cases.keys() == CHANGES.keys(), "case inventory")
    for name in CHANGES:
        yield from study(cases[name], name)
    for item, name in zip(data["saved"], ("signed", "alone"), strict=True):
        history(item, cases[name])
    for name in ("lost", "probe", "screen"):
        p = browser(folder, name)
        for a, b in zip(p["options"], cases[name]["options"], strict=True):
            check(a["sight"] == b["sight"], "browser functional result")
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
