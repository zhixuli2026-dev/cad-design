"""Audit trusted handoffs offline. Do not import the application's parser or impact calculator."""

import argparse
import json
from itertools import product
from math import hypot, radians, tan
from pathlib import Path

from . import check_metrology as h

ROOT = h.ROOT.parent / "v056"
sha = h.h.sha
unpack = h.h.unpack


def screen(obj, states):
    assert not obj["qualified"] and obj["increment"] == 0.01
    viable = []
    for d, s in zip((20, 32), states, strict=True):
        candidates = []
        rows = obj["windows"][str(d)]
        assert [x["angle"] for x in rows] == [90, 100, 110, 120]
        for row in rows:
            angle = row["angle"]
            extremes = []
            contacts = []
            # Each corner is defined by an actual radius, flank slope and assembly offset.
            for sign, k, t in product((-1, 1), repeat=3):
                r = (d + sign * 0.1) / 2
                slope = tan(radians(90 - angle / 2 + k * 0.02))
                normal = hypot(1, slope)
                contacts.append(r * slope / normal)
                extremes.append(r * normal + t * s["chain"]["rootUm"] / 1000)
            low, high = 59.9 - min(extremes), 60.1 - max(extremes)
            h.compare(row["interval"], [low, high])
            h.compare(row["contacts"], [min(contacts), max(contacts)])
            allowed = all(5.5 < x < 12 for x in contacts)
            # Exhaustive 0.01 mm stations over the full machine height.
            grid = [n / 100 for n in range(6001) if low < n / 100 < high]
            assert grid == row["grid"] and allowed == row["flank"]
            assert row["possible"] == (bool(grid) and allowed)
            if allowed and grid:
                candidates.append(angle)
        viable.append(set(candidates))
    assert obj["common"] == sorted(set.intersection(*viable))


def trace(r, basis):
    assert r["format"] == "cad-design/M12-impact-1" and r["basis"] == basis["fingerprint"]
    for k in ("accepted", "production", "qualified"):
        assert r[k] is False
    assert r["modifiedBodies"] == []
    original = basis["report"]
    after = r["after"]["report"]
    assert original["source"] == after["source"]
    screen(r["screen"], after["states"])
    uses = []
    physical = []
    source = []
    focus = []
    for v, b, t in zip(r["states"], original["states"], after["states"], strict=True):
        d = v["diameter"]
        assert d == b["diameter"] == t["diameter"] and b["heldSha256"] == t["heldSha256"]
        changed = b["chain"]["rootUm"] != t["chain"]["rootUm"]
        assert v["rootChanged"] == v["contactReview"] == changed
        assert v["seat"] == (
            "redesign" if not t["chain"]["axisOk"] else "verify" if changed else "same"
        )
        h.near(v["axisBefore"], b["chain"]["axisMargin"])
        h.near(v["axisAfter"], t["chain"]["axisMargin"])
        for line, p, n in zip(v["lines"], b["lines"], t["lines"], strict=True):
            code = line["code"]
            assert code == p["code"] == n["code"]
            reasons = []
            if changed:
                reasons.append("root")
            if p["test"] != n["test"]:
                reasons.append("window")
            if original["spec"]["reserve"] != after["spec"]["reserve"]:
                reasons.append("reserve")
            assert line["reasons"] == reasons
            if reasons:
                uses.append(f"{d}-{code}")
            before, now = p["candidate"]["net"], n["candidate"]["net"]
            assert line["from"] == before and line["to"] == now
            assert line["changed"] == (
                abs(before["margin"] - now["margin"]) > 1e-10
                or before["state"] != now["state"]
                or before["side"] != now["side"]
            )
            assert line["source"] == p["fixed"]["full"] and line["gap"] == n["gap"]
            source.append(line["source"]["margin"])
            lo, hi = t["chain"]["interval"]
            near, far = lo - n["window"][0], n["window"][1] - hi
            test = line["physical"]
            h.near(test["margin"], min(near, far))
            assert test["side"] == ("near" if near < far else "far")
            assert test["state"] == h.classification(min(near, far))
            physical.append([d, code, test["side"], test["margin"]])
            assert line["action"] == (
                "none" if not reasons else "check" if now["state"] == "inside" else "coordinate"
            )
            focus.append((now["margin"], d, code, now["side"], bool(reasons)))
        assert v["affected"] == any(k.startswith(str(d) + "-") for k in uses)
    assert uses == r["affected"] and r["canTry"] == bool(uses)
    assert r["originalCoverage"] == h.classification(min(source))
    worst = min(physical, key=lambda x: x[3])
    assert r["physicalFocus"] == worst and r["physicalMargin"] == worst[3]
    assert r["physicalCoverage"] == h.classification(worst[3])
    expected = ["measurand", "release"]
    if r["physicalCoverage"] != "inside" or after["coverage"] != "inside":
        expected.insert(0, "metrology")
    if not after["axisOk"]:
        expected.insert(0, "process")
        assert r["primary"] == "height"
        chosen = [after["selected"]["diameter"], "P01", after["selected"]["pose"], "seat"]
    else:
        assert r["primary"] == (
            "coverage"
            if not after["distanceOnly"]
            else "physical"
            if worst[3] <= 0.000001
            else "method"
        )
        _, d, code, side, _ = min(v for v in focus if not uses or v[4])
        chosen = [d, code, side, "head"]
    if r["kind"] == "explain":
        chosen = [r["query"]["target"], r["query"]["line"], "nominal", "shaft"]
    assert r["focus"] == chosen and r["pending"] == expected


def analyze(doc, base, held, j):
    assert h.h.signed(doc["report"]) == doc["fingerprint"]
    report = doc["report"]
    assert report["query"]["meter"] == j["first"]["ref"]
    h.check_proof(report["after"], j, held)
    trace(report, base)
    return report


def note(raw, j, key, source, base, held):
    n = j[key]
    files = unpack(raw, n["sha256"])
    assert (
        set(files) == {"source.zip", "impact.json", "readme.txt"} and files["source.zip"] == source
    )
    text = files["readme.txt"].decode()
    assert "未采用" in text and "不用于生产放行" in text
    doc = json.loads(files["impact.json"])
    form = n["form"]
    assert n["ref"]["id"] == form["operation"] and doc["form"] == form
    assert doc["record"] == {k: j["first"][k] for k in ("ref", "revision", "sha256")}
    assert doc["analysis"]["fingerprint"] == form["expected"]
    r = analyze(doc["analysis"], base, held, j)
    assert r["query"] == form["query"] and r["query"]["intent"] in text
    assert all(k in text for k in r["affected"])
    expected = base["report"]["spec"].copy()
    if key == "root":
        assert (
            "大轴" in r["query"]["intent"]
            and "±32 μm" in r["query"]["intent"]
            and r["kind"] == "root"
        )
        assert r["affected"] == ["32-P01", "32-P02"] and r["hardpoints"]["fixed"]
        expected["root32"] = 32
        assert not r["screen"]["common"] and r["screen"]["windows"]["32"][-1]["grid"] == [
            41.52,
            41.53,
        ]
        assert r["primary"] == "height" and r["states"][1]["axisAfter"] < 0
    else:
        assert (
            "P01" in r["query"]["intent"]
            and "12.5 mm" in r["query"]["intent"]
            and r["kind"] == "window"
        )
        assert (
            r["affected"] == ["20-P01", "32-P01"] and r["states"][1]["lines"][0]["changed"] is False
        )
        expected["p01"] = expected["p01"] | {"far": 12.5}
        assert r["primary"] == "coverage" and r["after"]["report"]["margin"] < -0.34
    assert r["after"]["report"]["spec"] == expected
    return r


def inspect(folder):
    j = json.loads((folder / "journal.json").read_bytes())
    root = (folder / "root.zip").read_bytes()
    line = (folder / "line.zip").read_bytes()
    source = unpack(root, j["root"]["sha256"])["source.zip"]
    original = unpack(source, j["first"]["sha256"])["holding.zip"]
    held = unpack(original, j["parent"]["sha256"])
    assert j["first"]["revision"] == 1 and j["first"]["form"]["base"] is None
    assert j["second"]["revision"] == 2 and j["second"]["form"]["base"] == j["first"]["ref"]
    base = h.edition(source, j, "first", original)
    second = h.edition((folder / "second.zip").read_bytes(), j, "second", original)
    a = note(root, j, "root", source, base, held)
    b = note(line, j, "line", source, base, held)
    assert a["after"] != second == b["after"]
    assert base["report"]["distanceOnly"] and base["report"]["spec"]["reserve"] == 0.2
    if "legacy" in j:
        assert j["legacy"] == "0.55.0" and j["unchanged"] == sha(source)
        assert j["stale"] == 409 and j["replayed"] and j["restarted"]
        assert (folder / "windows.zip").read_bytes() == line
        assert sha(line) == j["windows"] == j["linux"]
        assert j["counts"] == {"20": 24, "32": 24}
    else:
        for k, row in j["cases"].items():
            reply = row.get("outcome", row)
            if reply["analysis"]:
                r = analyze(reply["analysis"], base, held, j)
                if k == "root":
                    assert r == a
                if k == "line":
                    assert r == b
                if k == "keep":
                    assert r["kind"] == "original" and r["physicalMargin"] < -5.64
            else:
                assert reply["kind"] == ("guard" if k in ("move", "sign") else "clarify")
        if "initial" in j:
            w = j["initial"]
            assert w["data"]["preview"] == base and w["counts"] == {"20": 24, "32": 24}
            assert j["warm"] == [20, 32] and j["stale"] == 409 and j["replayed"]
            assert [s["ref"] for s in w["project"]["history"]] == [
                j[k]["ref"] for k in ("review", "mechanical", "mount", "parent", "first")
            ]
        else:
            assert (
                j["cpu"] == (folder.name == "cpu") and j["undo"] and j["readonly"] and j["restored"]
            )
            assert all(
                (folder / (stem + ".png")).stat().st_size > 1000
                for stem in (
                    "width-320",
                    "panel-390",
                    "width-820",
                    "history",
                    "picked",
                    "trial",
                    "installed",
                    "height",
                    "line",
                    "root",
                    "note",
                    "versions",
                )
            )
    return {
        "root": a["affected"],
        "line": b["affected"],
        "axisMargin": round(a["states"][1]["axisAfter"], 9),
        "distanceMargin": round(b["after"]["report"]["margin"], 9),
        "physicalMargin": round(b["physicalMargin"], 9),
        "extra": len(j.get("cases", {})),
        "mechanical": h.basis(j, original),
    }


def audit(root):
    reports = {name: inspect(root / name) for name in ("service", "cpu", "gl", "transfer")}
    hashes = {
        p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.glob("*/*.zip"))
    }
    assert len(hashes) == 13 and len(set(hashes.values())) == 12
    return {"reports": reports, "archiveSha256": hashes, "gridPerBatch": 81}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    print(json.dumps(audit(args.root), indent=2, sort_keys=True))
