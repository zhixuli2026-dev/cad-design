"""Reconcile the retained dual-duty plans, independently of the application solver."""

import argparse
import csv
import json
import sys
from hashlib import sha256
from pathlib import Path

from .check_adjustments import STATION, origin
from .check_incoming import check
from .check_neighbors import FILES
from .check_reviews import DATA, fingerprint
from .check_sight import SPEC, fixed_tab, mechanical, reading
from .check_travel import SEAT

ROOT = DATA / "v019"
# These outcomes are the expected fixture decisions for the retained job cards.
STATES = {
    "common": "disjoint",
    "probe": "ready",
    "split": "ready",
    "either": "ready",
    "conflict": "conflict",
    "pending": "pending",
    "stranded": "capacity",
    "empty": "uncovered",
    "screen": "uncovered",
    "edge": "review",
    "signed": "ready",
    "trim": "uncovered",
    "solo": "ready",
    "legacy": "legacy",
}
MANUAL = {"probe", "either", "conflict", "screen", "edge", "signed", "trim", "solo"}
FIELDS = (
    "case",
    "offset_mm",
    "duty",
    "revision",
    "owner",
    "mechanical_ok",
    "ray_status",
    "cause",
    "error_mm",
    "distance_mm",
    "deficit_mm",
    "jointly_passed",
    "state",
    "assigned",
    "saved_position_eligible",
    "recommended",
)


def geometry(s):
    return {
        "local": [float(s[k]) for k in "xyz"],
        "axis": s["axis"],
        "band": [float(s["yLow"]), float(s["yHigh"])],
        "window": [float(s["near"]), float(s["far"])],
        "target": "seated-od",
    }


def contract(p, label):
    req = p["request"]
    pair = req["comparison"]
    check(
        pair["before"]["id"] != pair["after"]["id"]
        and pair["base"] == 1
        and pair["reference"] == "before"
        and pair["sameDatum"] is True,
        "comparison",
    )
    ref = {"station": STATION, "seat": SEAT}
    task = {
        "comparison": pair,
        "basis": fingerprint(
            {**ref, "pose": origin("A"), "after": origin("B")["sha256"], "comparison": pair}
        ),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "direction": "+X",
        "step": "2",
        "limit": "4",
        "manual": "3" if label in MANUAL else None,
        "permission": "布置许可 M03",
        "authorized": True,
    }
    job = {"requestHash": fingerprint(req), "moves": [], "target": 1.0}
    guard = None if label == "solo" else "C" if label == "screen" else "H"
    fixed_tab(p, guard, pair, ref, task, job)
    if label in ("signed", "trim"):
        dev = {
            "datum": "安装面 A",
            "axis": "+X",
            "low": "-0.2",
            "high": "+0.2",
            "scope": "actual",
            "source": "装配规范 P04",
            "confirmed": True,
        }
        task["deviation"] = dev
        job["deviation"] = {**dev, "direction": "+X", "limit": "4"}
    if label not in ("solo", "screen"):
        task["travel"] = {
            "stage": "seated",
            "confirmed": True,
            "source": "调节工序 S06",
            "clearance": "1",
        }
        job["travel"] = {"stage": "seated", "required": 1.0, "direction": "+X"}
        check(p["terminalRecommended"] == 1, "terminal alternative")
    if label == "legacy":
        task["sight"] = SPEC
        job["sight"] = geometry(SPEC)
    else:
        two = {
            **SPEC,
            "source": "检测方案 Q09",
            "x": "2",
            "yLow": "1",
            "yHigh": "3",
            "near": "6",
            "far": "10",
            **{"trim": {"near": "6.2"}, "edge": {"yLow": "2"}, "empty": {"axis": "-Y"}}.get(
                label, {}
            ),
        }
        owner = {
            "split": "B",
            "conflict": "B",
            "stranded": "A",
            "pending": "pending",
        }.get(label, "either")
        tasks = [
            {"code": "P01", "revision": "R1", "owner": "A", "sight": SPEC},
            {"code": "P02", "revision": "R2", "owner": owner, "sight": two},
        ]
        task["inspection"] = {
            "mode": "split"
            if label in ("split", "either", "empty", "stranded", "pending")
            else "same",
            "confirmed": True,
            "source": "分工纪要 M12",
            "tasks": tasks,
        }
        job["inspection"] = [{"code": d["code"], "sight": geometry(d["sight"])} for d in tasks]
    check(
        task == req and p["target"] == 1 and p["before"] == "A" and p["after"] == "B",
        "requirements",
    )
    check(p["refinement"] is None and p["mechanicalRecommended"] == 1, "mechanical alternative")
    return job, guard


def reconcile(p, label):
    job, guard = contract(p, label)
    task = p["request"]
    legacy = label == "legacy"
    duties = (
        [{"code": "single", "revision": "", "owner": "", "sight": SPEC}]
        if legacy
        else task["inspection"]["tasks"]
    )
    refs = [{"code": d["code"], "passed": [], "review": []} for d in duties]
    steps = [0, 2, 3, 4] if label in MANUAL else [0, 2, 4]
    for i, (d, row) in enumerate(zip(steps, p["options"], strict=True)):
        for key in ("neighbors", "deviation", "travel", "sight"):
            check((key in row) == (key in task), "scope")
        verified = mechanical(row, task, "B", guard, d)
        check(verified is row["mechanical"], "mechanical verdict")
        job["moves"].append({"offset": float(d), "pose": row["pose"]})
        for duty, test, record in zip(
            duties, [row["sight"]] if legacy else row["readings"], refs, strict=True
        ):
            check(test.get("code", "single") == duty["code"], "task identity")
            spec = duty["sight"]
            passed = reading(
                "away" if spec["axis"] == "-Y" else label,
                {**row, "sight": test},
                {**task, "sight": spec},
                guard,
            )
            if verified:
                if passed:
                    record["passed"].append(i)
                elif test["status"] == "review":
                    record["review"].append(i)
    check(
        p["basis"]
        == fingerprint({"station": STATION, "seat": SEAT, "pose": origin("B"), "adjustment": job}),
        "solver inputs",
    )
    check(p["receipt"] == fingerprint({k: v for k, v in p.items() if k != "receipt"}), "receipt")
    state = STATES[label]
    together = sorted(set.intersection(*(set(r["passed"]) for r in refs)))
    layouts = []
    if legacy:
        check("coverage" not in p and all("readings" not in r for r in p["options"]), "single duty")
        eligible = set(together)
    else:
        if label in ("split", "pending"):
            # P01 and P02 use the earliest position in each independent set.
            for station, r in zip("AB", refs, strict=True):
                layouts.append(
                    {"station": station, "index": min(r["passed"]), "codes": [r["code"]]}
                )
        elif state == "ready":
            layouts = [{"station": "A", "index": min(together), "codes": ["P01", "P02"]}]
        expected = {
            "tasks": refs,
            "state": state,
            "common": together,
            "layouts": layouts,
            "pending": ["P02"] if label == "pending" else [],
            "uncovered": [r["code"] for r in refs if not r["passed"]],
        }
        check(p["coverage"] == expected, "responsibilities and coverage")
        eligible = {v["index"] for v in layouts} if state == "ready" else set()
    check(p["recommended"] == min(eligible, default=None), "recommendation")
    for i, row in enumerate(p["options"]):
        check(row["eligible"] is (i in eligible), "save permission")
        for duty, test in zip(duties, [row["sight"]] if legacy else row["readings"], strict=True):
            limiting = test["samples"][test["selected"]]
            role = next(
                (v["station"] for v in layouts if v["index"] == i and duty["code"] in v["codes"]),
                "",
            )
            yield (
                label,
                row["offset"],
                duty["code"],
                duty["revision"],
                duty["owner"],
                row["mechanical"],
                test["status"],
                test["reason"],
                limiting["at"],
                limiting.get("distance", ""),
                limiting.get("deficit", ""),
                i in together,
                state,
                role if state == "ready" else "",
                row["eligible"],
                i == p["recommended"],
            )


def history(item, p):
    trace = item["adjustment"]
    index = 2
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
    check(trace["selected"] == index and row["eligible"], "valid anchor")
    positions = [
        {
            k: r[k]
            for k in (
                "offset",
                "pose",
                "minimum",
                "proof",
                "readings",
                "travel",
                "neighbors",
                "deviation",
            )
            if k in r
        }
        for r in p["options"]
        if r["eligible"]
    ]
    check(
        trace["inspection"] == {"coverage": p["coverage"], "positions": positions},
        "saved complete group",
    )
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
        expected["readings"] = [
            {k: v for k, v in x.items() if k != "samples"} for x in r["readings"]
        ]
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
    doc = json.loads((folder / f"inspection-{label}.json").read_bytes())
    check(doc["format"] == "cad-design/adjustment-6", "download format")
    # Use the original HTTP response for the hash, as JavaScript rewrites 1.0 as 1.
    p = json.loads((folder / f"inspection-{label}-plan.json").read_bytes())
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
            "STEP identity",
        )
    data = json.loads((folder / "inspection-cases.json").read_bytes())
    cases = data["cases"]
    check(cases.keys() == STATES.keys(), "case inventory")
    for name in STATES:
        yield from reconcile(cases[name], name)
    for item, name in zip(data["saved"], ("split", "signed", "solo"), strict=True):
        history(item, cases[name])
    for name in ("common", "probe", "split"):
        plan = browser(folder, name)
        for a, b in zip(plan["options"], cases[name]["options"], strict=True):
            check(a["readings"] == b["readings"], "browser measurements")
        for row in reconcile(plan, name):
            yield ("web_" + name, *row[1:])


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
