"""Offline check of the authored V0.42 station handover. No production solver imports."""

import argparse
import json
from functools import lru_cache
from pathlib import Path

from .check_changeover import DATA, sha, signed
from .check_fence import envelope, near
from .check_station import BUDGET, corners, edition, package
from .check_workpiece import check_position, compare_sections, load, profile

ROOT = DATA / "v042"
PARTS = DATA / "v041"
SOURCE = "接口 IC-17，左端装配面 Y −41.2 mm"
CHANGE = "接口 IC-18 已协调，允许移动止挡并保持 F1 定位"


def samples():
    return {k: (PARTS / (k + ".step")).read_bytes() for k in ("C", "shifted", "D")}


@lru_cache(maxsize=8)
def grid(lands, idx, original):
    # Enumerate the entire allowable manufacturing grid. No inverse mapping from
    # production limits, and no rounding a proposed value back onto the grid.
    bounds = envelope(lands, idx, -1, BUDGET)
    low = max(row[0] for row in bounds.values())
    high = min(row[1] for row in bounds.values())
    valid = []
    for microns in range(4000, 20001):
        y = (12000 - microns) / 1000
        if all(a <= y <= b for a, b in bounds.values()):
            valid.append(microns)
    assert valid
    best = min(valid, key=lambda tick: abs(tick - round(original * 1000)))
    middle = max(
        valid,
        key=lambda tick: min(12000 - tick - round(low * 1000), round(high * 1000) - 12000 + tick),
    )
    return {
        "window": [low, high],
        "available": [valid[0] / 1000, valid[-1] / 1000],
        "nearest": best / 1000,
        "middle": middle / 1000,
        "count": len(valid),
    }


def review(old, receipt, source, new, idx, *, nearest=False):
    r = receipt["report"]
    assert receipt["fingerprint"] == signed(r)
    assert r["format"] == "cad-design/M12-replacement-1" and r["provisional"]
    q = r["query"]
    assert q["base"] == old["ref"] and r["source"] == old["fingerprint"]
    assert q["selection"] == {
        "basis": r["new"]["basis"],
        "end": r["current"]["end"]["key"],
        "target": r["current"]["target"]["key"],
    }
    assert q.get("strategy") == ("nearest" if nearest else None)
    assert q["sample"] == "local" and q["axis"] == "Z"
    assert q["sha256"] == r["new"]["sha256"] == sha(new) and q["size"] == len(new)
    assert r["old"]["sha256"] == sha(source) == old["dependencies"]["files"]["workpiece.step"]
    assert r["control"] == old["control"] and r["control"]["scope"] == "hard"
    original = old["report"]["reach"]
    assert r["reach"] == original == old["control"]["reach"]
    y = round(12 - original, 6)
    near(y, old["location"]["midY"])
    a, b = profile(source), profile(new)
    assert r["old"]["center"] == a[2] and r["new"]["center"] == b[2]
    assert r["changes"] == compare_sections(a[3], b[3], y)
    old_idx = int(old["land"][1:]) - 1
    first = check_position(source, r["original"], r["before"], y, old_idx)
    original_pose = check_position(new, r["current"], r["after"], y, idx)
    limits = grid(b[3], idx, original)
    lo, hi = limits["window"]
    keep = lo <= y <= hi
    expected = original if keep else limits["nearest" if nearest else "middle"]
    after = round(12 - expected, 6)
    slack = round(min(after - lo, hi - after), 6)
    assert r["impact"] == {
        "available": limits["available"],
        "nearest": limits["nearest"],
        "delta": round(expected - original, 6),
        "requiresChange": not keep,
    }
    assert r["outcome"] == ("keep" if keep else "rebuild") and r["limits"]["window"] == [lo, hi]
    assert not keep or (not r["changes"] and a[2] != b[2])
    p = r["proposal"]
    assert p["reach"] == expected and p["slack"] == slack and p["y"] == after
    assert p["rebuild"] == ([] if keep else ["jaw.sc", "jaw.step"])
    assert p["axes"] == r["axes"] == [[-6, -19.5], [6, -19.5]]
    assert (
        not p["fixedIssues"]
        and p["geometry"]["ok"]
        and r["setup"] == old["report"]["request"]["setup"]
    )
    corners(p, -1, b[3][idx])
    trial = check_position(new, p["at"], p["geometry"], after, idx)
    assert trial["faces"] == [b[3][idx][3]] * 2
    assert (original_pose["faces"] == trial["faces"]) == keep
    return {
        "before": first,
        "originalPose": original_pose,
        "proposed": trial,
        "grid": limits,
        "selected": expected,
        "slack": slack,
        "datumY": round(after - 36, 6),
    }


def series(items, raw):
    one, two, three, four, five = items
    c, m, d = (raw[k] for k in ("C", "shifted", "D"))
    edition(one, c, 17.2, "L4", -5.2)
    assert "control" not in one and one["start"] == load(PARTS / "chain.json")["cases"]["final"]
    assert len({e["ref"]["id"] for e in items}) == 5
    for i, e in enumerate(items):
        assert e["revision"] == i + 1 and e["series"] == one["ref"]["id"]
        if i:
            assert e["base"] == items[i - 1]["ref"] and e["mode"] == "append"
        assert not e["issues"] and e["land"] == ("L2" if i == 4 else "L4") and e["datum"] == "F1"
        report = e["report"]
        assert e["fingerprint"] == signed(report)
        assert report["request"]["setup"]["length"] == (11 if i < 2 else 10.5)
        assert report["reach"] == (6.3 if i == 4 else 17.2)
        assert e["dependencies"]["files"]["workpiece.step"] == sha((c, c, c, m, d)[i])
        if i:
            rule = e["control"]
            assert rule["unit"] == "mm" and rule["side"] == "left"
            assert rule["reach"] == report["reach"]
            near(e["location"]["midY"] - 36, rule["datumY"])
            near(rule["datumY"], -24 - rule["reach"])
        if i >= 3:
            change = e["change"]["report"]
            assert change["proposal"]["fixed"] == e["fingerprint"]
            assert change["proposal"]["parent"] == report["request"]["parent"]["expected"]
            assert change["query"]["selection"]["target"] == e["location"]["targetKey"]
            assert change["query"]["selection"]["end"] == e["location"]["endKey"]
            assert change["limits"]["window"] == e["location"]["window"]
    assert one["report"] == two["report"] and one["location"] == two["location"]
    assert two["delta"]["edits"] == {} and three["delta"]["edits"] == {"length": [11, 10.5]}
    root = two["ref"]["id"]
    original = {
        "format": "cad-design/M12-reach-1",
        "scope": "hard",
        "unit": "mm",
        "side": "left",
        "source": SOURCE,
        "reach": 17.2,
        "datumY": -41.2,
        "origin": root,
        "updated": root,
        "event": "declare",
        "reason": SOURCE,
        "base": one["ref"],
        "prior": None,
    }
    assert two["control"] == three["control"] == four["control"] == original
    expected = original | {
        "reach": 6.3,
        "datumY": -30.3,
        "event": "amend",
        "reason": CHANGE,
        "base": four["ref"],
        "updated": five["ref"]["id"],
        "prior": {"scope": "hard", "rule": root, "reach": 17.2},
    }
    assert five["control"] == expected
    return {
        "same": review(three, four["change"], c, m, 3),
        "middle": review(four, five["change"], m, d, 1),
    }


def fork(data):
    independent = data["fork"]
    locked = data["versions"][1]
    assert independent["mode"] == "fork" and independent["revision"] == 1
    assert independent["series"] == independent["ref"]["id"] != locked["series"]
    assert independent["base"] == locked["ref"] and independent["control"] == locked["control"]
    assert (
        independent["report"] == locked["report"]
        and independent["dependencies"] == locked["dependencies"]
    )


def audit(root, *, service_only=False):
    raw = samples()
    main = load(root / "series.json")
    items = main["versions"]
    result = series(items, raw)
    fork(main)
    assert "硬点" in main["refused"]["detail"]
    result["nearest"] = review(items[3], main["nearest"], raw["shifted"], raw["D"], 1, nearest=True)
    result["back"] = review(items[4], main["return"], raw["D"], raw["C"], 3)
    assert result["middle"]["grid"] == result["nearest"]["grid"]
    assert (result["nearest"]["slack"], result["middle"]["slack"]) == (0, 1.3)
    archives = {
        k: package(root / (k + ".zip"), e, raw[k])
        for k, e in (("shifted", items[3]), ("D", items[4]))
    }
    assert archives["shifted"]["screw"] == archives["D"]["screw"]
    assert archives["shifted"]["jaw"] != archives["D"]["jaw"]
    if not service_only:
        series_ids = {items[0]["series"]}
        for label in ("web", "cpu", "transfer"):
            dest = root / label
            evidence = load(dest / ("handover.json" if label == "transfer" else "journal.json"))
            versions = evidence["versions"]
            series_ids.add(versions[0]["series"])
            assert series(versions, raw) == {k: result[k] for k in ("same", "middle")}
            for actual, reference in zip(versions, items, strict=True):
                assert (
                    actual["report"] == reference["report"]
                    and actual["dependencies"] == reference["dependencies"]
                )
            if label == "transfer":
                fork(evidence)
                assert evidence["amendedOn"] == "linux" and evidence["client"] == "nt"
                assert evidence["exported"] == {"shifted": "linux", "D": "nt"}
                assert (
                    evidence["deniedOrdinary"] == evidence["deniedStale"] == 409
                    and evidence["recordCountAfterRetry"] == 6
                )
                assert (
                    review(
                        versions[3], evidence["nearest"], raw["shifted"], raw["D"], 1, nearest=True
                    )
                    == result["nearest"]
                )
                archives[label + "/shifted"] = package(
                    dest / "shifted.zip", versions[3], raw["shifted"]
                )
            else:
                assert evidence["cpu"] == (label == "cpu")
            archives[label + "/D"] = package(dest / "D.zip", versions[4], raw["D"])
        assert len(series_ids) == 4
        for k, v in archives.items():
            ref = archives[k.split("/")[-1]]
            assert all(v[n] == ref[n] for n in ("screw", "jaw", "parent", "neighborGap"))
    return {"results": result, "archives": archives}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=ROOT)
    parser.add_argument("--service-only", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(args.root, service_only=args.service_only), sort_keys=True, indent=2))
