"""Independent checks on the synthetic M12 decisions. Uses no server or geometry kernel."""

import argparse
import json
from hashlib import sha256
from math import cos, hypot, radians, sin
from pathlib import Path

from .check_attitude import CHANNELS, hit, near
from .check_practice import DATA, SOURCE, TASK, require, signed

ROOT = DATA.parent / "v025"
VOTES = {
    "unchanged": ("x", "keep"),
    "fixedYaw": ("x", "x"),
    "limited": ("yaw", "yaw"),
    "declined": ("yaw", "yaw"),
    "relaxed": ("keep", "keep"),
    "manual": ("x", "pair"),
    "v023": ("x", "x"),
}
BODIES = {"head-base"} | {
    part + "-" + source
    for part in ("carrier", "head")
    for source in ("seat", "shaft", "leg-0", "neighbor")
}


def clearance(shaft, source, u, a, reserve):
    start, end, d = hit(source, shaft, u, a)
    spec = source["source"]
    low, high = float(spec["yLow"]), float(spec["yHigh"])
    gap = min(d - float(spec["near"]), float(spec["far"]) - d)
    return start, end, d, gap, min(gap - reserve, end[1] - low, high - end[1], 36 - abs(end[1]))


def minimum(task, x, y, target):
    # For this particular 0 to 0.24 degree range P01 also has a stationary
    # reading at zero. P02 is monotone in angle (2 mm offset). Include both.
    return min(
        clearance(task["station"]["shaftZ"], source, u / 10000, a / 10000, target / 10000)[-1]
        for source in task["rays"]
        for u in (-x, x)
        for a in (-y, 0, y)
    )


def check_bounds(task, doc):
    cfg = doc["params"]
    target = cfg["target"]
    guard = cfg["guard"]
    for key, entry in doc["limits"].items():
        is_x = key == "x"

        def margin(i, extra, xaxis=is_x):
            return minimum(task, i if xaxis else 400, 2400 if xaxis else i, target + extra)

        for kind, buf in (("targetOnly", 0), ("guarded", guard)):
            n = entry[kind]
            require(margin(n, buf) > 1e-6, "bound misses")
            if n < (400 if is_x else 2400):
                require(margin(n + 1, buf) <= 1e-6, "next tick still feasible")
        require(entry["floor"] == cfg["bestX" if is_x else "bestYaw"], "capacity")
        require(
            (entry.get("reason") == "capacity") == (entry["floor"] > entry["guarded"]), "ownership"
        )
    for row in doc["rows"]:
        key, x, y = row["key"], row["travel"], row["yaw"]
        require(cfg["bestX"] <= x <= 400 and cfg["bestYaw"] <= y <= 2400, "outside capability")
        if key == "pair":
            floor = cfg["bestX"]

            def along(a, lo=floor):
                return lo + (400 - lo) * (a - 500) // 1900

            require(x == along(y), "allocation")
            require(
                minimum(task, along(y + 1), y + 1, target + guard) <= 1e-6, "allocation not maximal"
            )
        else:
            expected = (
                doc["limits"]["x"]["guarded"] if key == "x" else 400,
                doc["limits"]["yaw"]["guarded"] if key == "yaw" else 2400,
            )
            require((x, y) == expected, "locked axis")
        near(row["effort"], max((400 - x) / (400 - cfg["bestX"]), (2400 - y) / 1900))
        margin = minimum(task, x, y, target + guard)
        near(row["gap"], margin + (target + guard) / 10000)
        near(row["spare"], row["gap"] - target / 10000)
        rejected = key in doc["brief"]["rejected"]
        why = "declined" if rejected else "limit" if margin <= 1e-6 else None
        require(row["reason"] == why, "invalid candidate")
        require(row["objection"] == ("capability" if rejected else None), "veto reason")
        near(row["proof"]["points"][1]["margin"], margin)


def check(label, doc, task, old):
    data = {k: v for k, v in doc.items() if k not in {"preview", "held", "choice", "trial"}}
    require(doc["format"] == "cad-design/performance-1" and doc["origin"] == "practice", "format")
    require(doc["reference"] == SOURCE and signed(data) == doc["preview"], "preview")
    require(doc["axis"] == 34 and doc["driver"] == 13 and doc["mount"] == 0.1, "basis")
    prior = old["21" if label == "v023" else "22"]
    require((doc["suggested"], doc["choice"]) == VOTES[label], "decision")
    cfg, b = doc["params"], doc["brief"]
    require((b["owner"], b["process"]) == ("检测组 M01", "工装组 L01"), "responsibility")
    require(b["rejected"] == (["x"] if label == "declined" else []), "veto")
    require(b["objections"] == ({"x": "capability"} if label == "declined" else {}), "objection")
    require(
        cfg["guard"] == 10 and cfg["target"] == (2300 if label == "relaxed" else 2400), "target"
    )
    require(cfg["mode"] == ("x" if label == "fixedYaw" else "both"), "locks")
    for key in ("guard", "travel", "yaw", "bestX", "bestYaw"):
        near(float(b[key]) * 10000, cfg[key])
    require(set(doc["limits"]) == ({"x"} if label == "fixedYaw" else {"x", "yaw"}), "range")
    keys = {"fixedYaw": ["keep", "x"], "limited": ["keep", "yaw", "pair"], "relaxed": ["keep"]}
    require(
        [r["key"] for r in doc["rows"]] == keys.get(label, ["keep", "x", "yaw", "pair"]),
        "candidate list",
    )
    check_bounds(task, doc)
    chosen = next(r for r in doc["rows"] if r["key"] == doc["choice"])
    held = doc["held"]
    require(
        signed({k: v for k, v in held.items() if k != "receipt"}) == held["receipt"], "held receipt"
    )
    require(
        held["parent"] == prior["receipt"]
        and held["pitch"] == doc["pitch"] == prior["choice"]["pitch"],
        "old connection",
    )
    ctl = held["control"]
    require(ctl["source"] == b["process"] and ctl["budget"] == b["owner"], "source")
    require(ctl["confirmed"] and not ctl["compare"] and ctl["datum"] == "pattern-midpoint", "datum")
    require(doc["trial"] == (ctl["kind"] == "trial") == (label != "unchanged"), "no promotion")
    require(held["state"] == ("fail" if label == "unchanged" else "pass"), "verdict")
    require(held["reasons"] == (["reserve"] if label == "unchanged" else []), "reason")
    x, y = chosen["travel"] / 10000, chosen["yaw"] / 10000
    reserve = (cfg["target"] + cfg["guard"]) / 10000
    require(
        [float(ctl[k]) for k in ("travel", "yaw", "reserve")] == [x, y, reserve],
        "chosen conditions",
    )
    p = held["proof"]
    require(p["critical"] == 1 and len(p["points"]) == 2, "control")
    expected = {(0, 0)} | {(u, a) for u in (-x, x) for a in (-y, 0, y)}
    require(
        len(p["frames"]) == 7 and {(f["u"], f["angle"]) for f in p["frames"]} == expected, "frames"
    )
    require(
        set(p["clearances"]) == BODIES and all(c["safe"] for c in p["clearances"].values()),
        "body clearance",
    )
    near(
        p["bounds"]["xUse"],
        x + prior["layout"]["span"] / 2 * sin(radians(y)) + 5.8 * (1 - cos(radians(y))),
    )
    require(p["bounds"]["xUse"] <= 0.1, "stack")
    z = task["station"]["shaftZ"]
    deltas = []
    margins = []
    for frame, preview in zip(p["frames"], chosen["proof"]["frames"], strict=True):
        u, a = frame["u"], frame["angle"]
        require((u, a) == (preview["u"], preview["angle"]), "mixed poses")
        for side in (-1, 1):
            h = side * doc["pitch"] / 2
            deltas.append(hypot(u - h * sin(radians(a)), h * (1 - cos(radians(a)))))
        for r, source, prior_hit in zip(frame["rays"], task["rays"], preview["rays"], strict=True):
            start, end, d, gap, margin = clearance(z, source, u, a, reserve)
            require(r["code"] == source["code"] == prior_hit["code"], "point")
            require({v["id"] for v in r["channels"] if v["status"] == "clear"} == CHANNELS, "sight")
            for v, expected_val in zip(r["start"] + r["end"], start + end, strict=True):
                near(v, expected_val)
            for actual in (r["solidDistance"], r["distance"], prior_hit["distance"]):
                near(actual, d)
            near(r["rangeLeft"], gap)
            near(r["margin"], margin)
            margins.append(margin)
    near(p["bounds"]["fit"], 0.145 - max(deltas))
    require(p["bounds"]["fit"] >= 0.02 and y <= doc["play"], "assembly limit")
    near(min(margins), p["points"][1]["margin"])
    require((min(margins) > 1e-6) == (held["state"] == "pass"), "reserve")
    return len(margins)


def verify(cases, raw):
    old = json.loads((DATA / "practice-cases.json").read_bytes())["cases"]
    task = json.loads((TASK / "task.json").read_bytes())
    require(set(cases) == set(VOTES), "case list")
    count = sum(check(k, r, task, old) for k, r in cases.items())
    web = json.loads(raw)
    require(signed(web) == sha256(raw).hexdigest(), "browser bytes")
    require(web["brief"]["point"] == web["params"]["point"] == "P02", "attention")
    require(
        web["held"] == cases["manual"]["held"] and web["rows"] == cases["manual"]["rows"],
        "browser decision",
    )
    return count + check("manual", web, task, old)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("record", type=Path, nargs="?", default=ROOT / "decision.json")
    args = cli.parse_args()
    n = verify(json.loads((ROOT / "performance-cases.json").read_bytes()), args.record.read_bytes())
    print(
        f"M12 verified. Seven proposals, one browser decision, {n} solid readings and adjacent limits."
    )


if __name__ == "__main__":
    main()
