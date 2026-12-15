"""Offline review of trusted synthetic STEP samples and browser downloads. No server imports."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from .check_changeover import DATA, sha, signed
from .check_fence import envelope, near, volume
from .check_retainer import check_archive
from .check_workpiece import ASSETS, AXES, check_position, compare_sections, extremal, load, profile

ROOT = DATA / "v040"
ROUTES = {
    "A": "choose",
    "A-L2": "keep",
    "A-L4": "rebuild",
    "short": "choose",
    "short-L2": "blocked",
    "moved": "choose",
    "moved-L4": "keep",
    "B": "choose",
    "B-L2": "rebuild",
    "groove-L1": "keep",
}
# The exercise's fixed installation and target assignments, independent of the reports.
POSE = {"groove": (4.575, 0), "A": (-5.925, 3), "B": (5.45, 1)}
BUDGET = (0.4, 0.1, 0.1, 0.1, 0.05, 0.2)


def stock(folder):
    result = {k: (folder / f"{k}.step").read_bytes() for k in ("A", "B", "moved", "short")}
    known = {sha(f.read_bytes()) for f in (ASSETS / "studies").glob("shaft-*.step")}
    assert len(set(result.values())) == 4 and not any(sha(v) in known for v in result.values())
    result["groove"] = (ASSETS / "studies/shaft-32-groove.step").read_bytes()
    assert profile(result["A"])[3] == profile(result["moved"])[3]
    assert profile(result["A"])[2] != profile(result["moved"])[2]
    return result


def validate(shape, geometry):
    identity, solid, origin, lands = profile(shape)
    assert geometry["sha256"] == identity and geometry["center"] == origin
    assert geometry["rotation"] == [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
    near(volume(solid), geometry["volume"])
    return lands


def review(parts, key, receipt, original):
    r = receipt["report"]
    name, _, label = key.partition("-")
    parent = "A" if name in ("B", "moved") else "B" if name == "groove" else "groove"
    pos, prior = POSE[parent]
    old, new = parts[parent], parts[name]
    q = r["query"]
    assert receipt["fingerprint"] == signed(r)
    assert r["format"] == "cad-design/M12-replacement-1" and r["provisional"]
    assert q["base"] == original["ref"] and original["location"]["midY"] == pos
    assert r["source"] == original["fingerprint"] == signed(original["report"])
    assert r["setup"] == original["report"]["request"]["setup"] and r["axes"] == AXES
    assert r["outcome"] == ROUTES[key]
    near(r["reach"], 12 - pos)
    if name == "groove":
        assert q["sample"] == "groove"
    else:
        assert q["sample"] == "local" and q["sha256"] == sha(new)
        assert q["size"] == len(new) and q["axis"] == ("Z" if label else None)
    left = validate(old, r["old"])
    right = validate(new, r["new"])
    orig = r["original"]
    assert orig["target"]["key"] == original["location"]["targetKey"]
    assert orig["end"]["key"] == original["location"]["endKey"]
    assert r["old"]["basis"] == original["report"]["request"]["parent"]["request"]["trial"]["basis"]
    assert r["changes"] == compare_sections(left, right, pos)
    check_position(old, orig, r["before"], pos, prior)
    idx = int(label[1:]) - 1 if label else None
    now = check_position(new, r["current"], r["after"], pos, idx)
    found = {"originalY": pos, "atOriginal": now, "outcome": r["outcome"]}
    choices = [(n, l) for n, l in enumerate(right) if l[2] == 32]
    for option, (number, (low, high, diameter, face)) in zip(r["choices"], choices, strict=True):
        land = option["land"]
        assert (land["name"], land["low"], land["high"], land["diameter"], land["face"]) == (
            f"L{number + 1}",
            low,
            high,
            diameter,
            face,
        )
        assert option["hits"] == [f"P0{i + 1}" for i, hit in enumerate(now["faces"]) if hit == face]
        near(option["overlap"], max(0, min(high, left[prior][1]) - max(low, left[prior][0])))
    if not label:
        assert q["selection"] is r["limits"] is r["proposal"] is None
        return found
    selected = r["current"]["target"]
    assert selected["name"] == label and selected in [o["land"] for o in r["choices"]]
    assert q["selection"] == {
        "basis": r["new"]["basis"],
        "target": selected["key"],
        "end": r["current"]["end"]["key"],
    }
    limits = envelope(right, idx, -1, BUDGET)
    lo = max(x[0] for x in limits.values())
    hi = min(x[1] for x in limits.values())
    actual = r["limits"]
    assert (actual["lower"]["low"], actual["upper"]["high"]) == (lo, hi)
    near(actual["slack"], min(pos - lo, hi - pos))
    extremal(actual["extremes"], right[idx], pos)
    p = r["proposal"]
    if hi <= lo:
        assert name == "short" and p is None and actual["window"] is None
        assert right[idx][1] - right[idx][0] - 1 < 2
        return found
    assert actual["window"] == [lo, hi]
    y = pos if lo <= pos <= hi else (lo + hi) / 2
    near(p["y"], y)
    near(p["reach"], 12 - y)
    near(p["slack"], min(y - lo, hi - y))
    assert p["axes"] == AXES and not p["fixedIssues"]
    assert p["rebuild"] == ([] if pos == y else ["jaw.sc", "jaw.step"])
    assert p["at"]["target"] == selected and p["at"]["end"] == r["current"]["end"]
    extremal(p["extremes"], right[idx], y)
    found["window"] = [lo, hi]
    found["recalculated"] = check_position(new, p["at"], p["geometry"], y, idx)
    return found


def handover(parts, original, derived, receipt, key, path):
    label = key.split("-")[1]
    source = key.split("-")[0]
    expected_y = POSE[source][0]
    raw = parts[source]
    assert derived["base"] == original["ref"] and derived["series"] == original["series"]
    assert derived["revision"] == original["revision"] + 1 and derived["mode"] == "append"
    assert derived["ref"]["id"] != original["ref"]["id"] and derived["reason"].strip()
    assert derived["change"] == receipt
    review(parts, key, receipt, original)
    r = receipt["report"]
    p = r["proposal"]
    item = derived["report"]
    assert derived["fingerprint"] == p["fixed"] == signed(item)
    assert derived["land"] == label and derived["location"]["midY"] == expected_y
    assert derived["location"]["targetKey"] == r["current"]["target"]["key"]
    assert derived["location"]["endKey"] == r["current"]["end"]["key"]
    assert derived["dependencies"]["sample"] == "workpiece.step"
    assert derived["dependencies"]["files"]["workpiece.step"] == sha(raw)
    assert item["request"]["parent"]["expected"] == p["parent"] and item["axes"] == AXES
    assert item["request"]["setup"] == r["setup"]
    with ZipFile(path) as z:
        assert json.loads(z.read("study.json")) == item
        assert [o["xyz"] for o in json.loads(z.read("checks.json"))["screws"]] == [
            [-6, -19.5, 9],
            [6, -19.5, 9],
        ]
    archive = check_archive(path, local=(raw, label, round(12 - expected_y, 6)))
    assert archive["parent"] == p["parent"] and archive["neighborGap"] == 0.5
    return archive


def audit(folder, *, service_only=False):
    parts = stock(folder)
    log = load(folder / "chain.json")
    older, installed, latest = log["versions"]
    assert [v["revision"] for v in log["versions"]] == [2, 3, 4]
    assert len({v["ref"]["id"] for v in log["versions"]}) == 3
    cases = log["cases"]
    assert set(cases) == set(ROUTES)
    observed = {}
    for key, record in cases.items():
        root = (
            installed
            if key.split("-")[0] in ("B", "moved")
            else latest
            if key == "groove-L1"
            else older
        )
        observed[key] = review(parts, key, record, root)
    files = {
        "A": handover(parts, older, installed, cases["A-L4"], "A-L4", folder / "A.zip"),
        "B": handover(parts, installed, latest, cases["B-L2"], "B-L2", folder / "B.zip"),
    }
    if not service_only:
        for variant in ("web", "cpu"):
            d = folder / variant
            journal = load(d / "journal.json")
            assert journal["cpu"] == (variant == "cpu")
            assert journal["original"]["report"] == older["report"]
            assert journal["derived"]["report"] == installed["report"]
            files[variant] = handover(
                parts,
                journal["original"],
                journal["derived"],
                load(d / "comparison.json"),
                "A-L4",
                d / "changed.zip",
            )
            assert files["A"]["jaw"] == files[variant]["jaw"]
    assert len({f["screw"] for f in files.values()}) == 1
    assert files["A"]["jaw"] != files["B"]["jaw"]
    return {
        "identity": {k: sha(v) for k, v in parts.items()},
        "observations": observed,
        "files": files,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().folder), sort_keys=True, indent=2))
