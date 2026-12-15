"""Offline exercise audit. Read the transferred solids without importing the web solver."""

import argparse
import json
from functools import lru_cache
from math import ceil, floor
from pathlib import Path
from zipfile import ZipFile

from OCP.gp import gp_Dir, gp_Lin, gp_Pnt

from .check_changeover import DATA, cases, sha, signed
from .check_fence import distance, end_area, envelope, near, overlap
from .check_retainer import check_archive
from .check_retainer import envelope as tool_limits
from .check_shaft import first, inputs, move
from .check_workpiece import check_position, compare_sections, load, profile, station

ROOT = DATA / "v041"
BUDGET = (0.4, 0.1, 0.1, 0.1, 0.05, 0.2)
# The duties here come from the exercise, never from a solver-selected answer.
BRIEF = "测 Ø32，左端定位，两把套筒同时操作"
BOTH = {"diameter": 32, "side": "left", "drive": "together"}
DUTIES = {
    "choose": (BRIEF, BOTH, {}, None),
    "twoEnds": (
        "检测 Ø32 的 L2，依次操作",
        {"diameter": 32, "land": "L2", "drive": "separate"},
        {},
        1,
    ),
    "right": ("测L4，右端定位", {"land": "L4", "side": "right"}, {}, 3),
    "blockedSide": (
        "测L4，左端定位，仅从右侧安装",
        {"land": "L4", "side": "left", "access": "right"},
        {},
        3,
    ),
    "tools": (BRIEF, BOTH, {"land": "L4", "tool": 13}, 3),
    "locked": (BRIEF, BOTH, {"land": "L4", "reach": 7}, 3),
    "short": ("测Ø32", {"diameter": 32}, {}, 1),
    "clash": ("测量直径32", {"diameter": 32}, {}, 1),
    "shifted": (
        "测L4，左端定位，双套筒同时操作",
        {"land": "L4", "side": "left", "drive": "together"},
        {},
        3,
    ),
    "small": ("测L2，右端定位", {"land": "L2", "side": "right"}, {}, 1),
    "proposal": (BRIEF, BOTH, {"land": "L4"}, 3),
    "final": (BRIEF, BOTH, {"land": "L4", "reach": 17.2}, 3),
}


@lru_cache(maxsize=30)
def inspect_solid(raw, y, d):
    _, part, (a, b, c), _ = profile(raw)
    z = cases(d, 30)[40][1]
    body = move(part, 1, 0, 0, -a, 0, 0, 1, y - c, 0, -1, 0, z + b)
    scene = station().copy()
    if d == 20:
        scene["seat"] = inputs(int(d), sha(raw), raw)[2]
    solids = {
        name: (distance(component, body), overlap(component, body))
        for name, component in scene.items()
    }
    rays = [first(body, gp_Lin(gp_Pnt(22, t, 63), gp_Dir(-1, 0, 0))) for t in (0, 2)]
    return solids, rays, z


def contact(raw, row, sign, land):
    proof = row["geometry"]
    sections = profile(raw)[3]
    solids, rays, z = inspect_solid(raw, row["y"], land[2])
    assert proof["ok"] and all(hit[1] == land[3] for hit in rays)
    for k, (gap, vol) in solids.items():
        item = proof["contacts"][k]
        near(item["gap"], gap)
        near(item["volume"], vol)
        assert vol < 1e-6 and item["status"] == ("contact" if gap < 1e-6 else "separate")
    assert proof["contacts"]["stop"] == {"gap": 0, "volume": 0, "status": "contact"}
    near(proof["area"], end_area(sections[0 if sign < 0 else -1][2] / 2, z))
    assert row["axes"] == [[-6, 19.5 * sign], [6, 19.5 * sign]]


def corners(row, sign, land):
    # Reverse the contact and entry directions for the right-hand stop.
    for index, (d, case) in enumerate(zip((0, -1, 1, -sign), row["extremes"], strict=True)):
        face = 0.2 * d + (-0.1 * sign if d * sign < 0 else 0)
        slide = -0.5 * sign if index == 3 else 0
        near(case["y"], row["y"] + face + 0.2 * d + slide)
        assert case["entry"] == bool(slide)
        a, b = (row["y"] + u + face + slide + (0 if u == 36 * sign else 0.4 * d) for u in land[:2])
        for i, margin in enumerate(case["edges"]):
            probe = i * 2 - 0.05 * d
            near(margin, min(probe - a, b - probe))
        assert len(case["edges"]) == 2
        if row["geometry"]:
            assert case["support"] == "seated" and case["hits"] == ["target", "target"]
            assert min(case["edges"]) >= 0.5 - 1e-6


def check_tools(r, requirements):
    drive = requirements.get("drive", "separate")
    diameter = requirements.get("tool", 11.5 if drive == "together" else 13)
    setup = {
        "length": 11,
        "diameter": diameter,
        "setback": 12,
        "drop": 33,
        "drive": drive,
        "advance": 3,
        "spread": 200,
        "relief": 0.6,
        "thread": True,
    }
    assert r["setup"] == setup
    results, band, suggested, cap = tool_limits(setup)
    limits = r["limits"]
    assert (
        limits["length"] == band
        and limits["suggested"] == suggested
        and limits["maxDiameter"] == cap
    )
    assert {x["id"] for x in r["toolChecks"]} == set(results) and len(r["toolChecks"]) == 10
    failures = []
    for x in r["toolChecks"]:
        key = x["id"]
        actual = 3 if key == "travel" else results[key]
        minimum = {"engagement": 4, "travel": 2.7}.get(key, 0.5)
        near(x["actual"], actual)
        near(x["required"], minimum)
        near(x["slack"], actual - minimum)
        if actual < minimum - 1e-8:
            failures.append(key)
    return failures


def side(raw, idx, sign, r, row, failures):
    end = row["end"]
    direction = "left" if sign < 0 else "right"
    lands = profile(raw)[3]
    face = 0 if sign < 0 else 2 * len(lands)
    assert (end["at"], end["side"], end["face"], end["name"]) == (
        sign * 36,
        direction,
        face,
        f"F{face // 2 + 1}",
    )
    constraints = envelope(lands, idx, sign, BUDGET)
    lo = max(a for a, _ in constraints.values())
    hi = min(b for _, b in constraints.values())
    for key, value, level in (("lower", lo, "low"), ("upper", hi, "high")):
        row_limit = row[key]
        assert row_limit[level] == value
        assert [row_limit["low"], row_limit["high"]] == constraints[row_limit["name"]]
    req = r["requirements"]
    if req.get("access", direction) != direction:
        issues = ["access"]
        assert row["y"] is row["slack"] is None and not row["extremes"]
    elif lo >= hi:
        issues = ["support" if any(k.startswith("shoulder") for k in constraints) else "short"]
        assert row["y"] == 0
        near(row["slack"], min(-lo, hi))
    else:
        x0, x1 = sorted(round(12 + sign * y, 8) for y in (lo, hi))
        assert row["window"] == [lo, hi] and row["available"] == [x0, x1]
        reach = req.get("reach", (ceil(1000 * x0 - 1e-6) + floor(1000 * x1 + 1e-6)) // 2 / 1000)
        y = sign * (reach - 12)
        near(row["y"], y)
        near(row["reach"], reach)
        near(row["slack"], min(y - lo, hi - y))
        issues = failures if lo <= y <= hi else ["outside"]
    assert row["issues"] == issues
    if issues in (["access"], ["short"], ["support"]):
        assert row["window"] is row["available"] is row["reach"] is None
    if issues and issues != ["adjacent"]:
        assert row["geometry"] is row["axes"] is row["fixed"] is row["parent"] is None
    else:
        assert len(row["fixed"]) == len(row["parent"]) == 64
        assert (
            row["checks"] == r["toolChecks"]
            and row["critical"] == min(row["checks"], key=lambda c: c["slack"])["id"]
        )
        contact(raw, row, sign, lands[idx])
    if row["y"] is not None:
        corners(row, sign, lands[idx])
    return {
        "end": end["name"],
        "low": lo,
        "high": hi,
        "reach": row["reach"],
        "slack": row["slack"],
        "issues": issues,
    }


def review(key, receipt, raw):
    r = receipt["report"]
    assert (
        signed(r) == receipt["fingerprint"]
        and r["provisional"]
        and r["format"] == "cad-design/M12-start-1"
    )
    digest, _, center, lands = profile(raw)
    d = 20 if key == "small" else 32
    assert (r["diameter"], r["axis"], r["length"], r["center"]) == (d, "Z", 72, center)
    assert r["rotation"] == [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
    assert r["budget"] == {
        "part": 400,
        "mount": 100,
        "cut": 100,
        "repeat": 100,
        "beam": 50,
        "common": 200,
    }
    text, interpreted, extra, idx = DUTIES[key]
    req = interpreted | extra
    assert r["interpreted"] == interpreted and r["requirements"] == req
    options = {f"L{i + 1}": land for i, land in enumerate(lands) if land[2] == d}
    assert [x["name"] for x in r["choices"]] == list(options)
    for choice in r["choices"]:
        assert (
            tuple(choice[k] for k in ("low", "high", "diameter", "face")) == options[choice["name"]]
        )
    locks = None
    if extra:
        locks = {
            "basis": r["basis"],
            "target": r["target"]["key"],
            "side": None,
            "drive": None,
            "reach": extra.get("reach"),
            "tool": extra.get("tool"),
        }
    assert r["query"] == {"sha256": digest, "size": len(raw), "brief": text, "locks": locks}
    failures = check_tools(r, req)
    if idx is None:
        assert (
            len(options) > 1
            and not r["alternatives"]
            and r["target"] is r["chosen"] is None
            and r["outcome"] == "choose"
        )
        return list(options)
    assert r["target"] in r["choices"] and r["target"]["name"] == f"L{idx + 1}"
    options = [
        side(raw, idx, sign, r, row, failures)
        for sign, row in zip((-1, 1), r["alternatives"], strict=True)
    ]
    eligible = [
        x for x in r["alternatives"] if req.get("side", x["end"]["side"]) == x["end"]["side"]
    ]
    best = max(eligible, key=lambda x: (not x["issues"], x["slack"], -(x["reach"] or 0)))
    assert r["chosen"] == best and r["outcome"] == ("blocked" if best["issues"] else "ready")
    return {"rows": options, "selected": best["end"]["name"]}


def edition(entry, raw, reach, label, mid):
    report = entry["report"]
    outer = report["request"]["parent"]
    request = outer["request"]
    trial = request["trial"]
    assert not entry["issues"] and entry["land"] == label and entry["datum"] == "F1"
    assert (
        entry["reason"].strip()
        and entry["title"].strip()
        and entry["fingerprint"] == signed(report)
    )
    assert entry["dependencies"]["files"]["workpiece.step"] == trial["sha256"] == sha(raw)
    assert report["reach"] == reach and report["axes"] == [[-6, -19.5], [6, -19.5]]
    location = entry["location"]
    assert location["midY"] == mid and location["rays"] == ["P01", "P02"]
    assert location["targetKey"] == trial["target"] and location["endKey"] == trial["datumKey"]
    assert entry["revision"] == (1 if label == "L4" else 2)
    if label == "L4":
        assert (
            entry["base"] is None
            and entry["mode"] == "new"
            and entry["series"] == entry["ref"]["id"]
        )
        proof = entry["start"]
        r = proof["report"]
        assert proof["fingerprint"] == signed(r)
        assert trial["basis"] == r["basis"] and trial["source"] == r["source"]
        chosen = r["chosen"]
        assert r["target"]["key"] == trial["target"] and chosen["end"]["key"] == trial["datumKey"]
        assert chosen["fixed"] == entry["fingerprint"] and chosen["parent"] == outer["expected"]
        assert chosen["window"] == location["window"] and chosen["slack"] == location["slack"]
        assert chosen["checks"] == report["checks"] and r["setup"] == report["request"]["setup"]
    else:
        assert (
            entry["mode"] == "append"
            and entry["base"] == entry["change"]["report"]["query"]["base"]
        )
        assert "start" not in entry and location["window"] == [4.4, 7] and location["slack"] == 1.3


def replacement(c, d, v1, v2):
    assert v2["base"] == v1["ref"] and v2["series"] == v1["series"]
    receipt = v2["change"]
    r = receipt["report"]
    assert receipt["fingerprint"] == signed(r)
    q = r["query"]
    assert q["base"] == v1["ref"] and q["sha256"] == sha(d) and q["size"] == len(d)
    assert r["old"]["sha256"] == sha(c) and r["new"]["sha256"] == sha(d)
    assert r["outcome"] == "rebuild" and r["changes"] == compare_sections(
        profile(c)[3], profile(d)[3], -5.2
    )
    assert r["before"] == v1["start"]["report"]["chosen"]["geometry"]
    prop = r["proposal"]
    assert prop["fixed"] == v2["fingerprint"] and prop["reach"] == 6.3 and prop["slack"] == 1.3
    assert prop["parent"] == v2["report"]["request"]["parent"]["expected"]
    assert (
        q["selection"]["target"] == v2["location"]["targetKey"]
        and q["selection"]["end"] == v2["location"]["endKey"]
    )
    corners(prop, -1, profile(d)[3][1])
    return {
        "C": check_position(c, r["original"], r["before"], -5.2, 3),
        "D at C": check_position(d, r["current"], r["after"], -5.2, 1),
        "D": check_position(d, prop["at"], prop["geometry"], 5.7, 1),
    }


def package(path, entry, raw):
    with ZipFile(path) as z:
        assert json.loads(z.read("study.json")) == entry["report"]
    return check_archive(path, local=(raw, entry["land"], entry["report"]["reach"]))


def audit(root):
    data = load(root / "chain.json")
    assert set(data["cases"]) == set(DUTIES)
    parts = {path.stem: path.read_bytes() for path in root.glob("*.step")}
    assert set(parts) == {"C", "D", "small", "short", "clash", "shifted"}
    c, d = parts["C"], parts["D"]
    assert (
        profile(c)[2] != profile(parts["shifted"])[2]
        and profile(c)[3] == profile(parts["shifted"])[3]
    )
    reviewed = {k: review(k, v, parts.get(k, c)) for k, v in data["cases"].items()}
    assert reviewed["proposal"] == reviewed["shifted"]
    one, two = data["versions"]
    assert one["start"] == data["cases"]["final"] and two["change"] == data["change"]
    edition(one, c, 17.2, "L4", -5.2)
    edition(two, d, 6.3, "L2", 5.7)
    check = replacement(c, d, one, two)
    docs = {"C": package(root / "C.zip", one, c), "D": package(root / "D.zip", two, d)}
    series = {one["series"]}
    for screen in ("gl", "cpu"):
        journal = load(root / screen / "journal.json")
        assert journal["cpu"] == (screen == "cpu")
        stored = journal["first"]
        edition(stored, c, 17.2, "L4", -5.2)
        assert stored["report"] == one["report"] and stored["start"] == one["start"]
        assert stored["dependencies"] == one["dependencies"]
        series.add(stored["series"])
        docs[screen] = package(root / screen / "first.zip", stored, c)
    delay = load(root / "delay" / "delay.json")
    assert delay["deferred"] == sha(d) and delay["retained"] == sha(c) and delay["records"] == 0
    faces = load(root / "delay" / "faces.json")
    assert faces["records"] == 0
    reference = data["cases"]["twoEnds"]["report"]
    for name, side_lock, index in (("before", None, 1), ("pinned", "left", 0)):
        picked = faces[name]
        assert picked["query"]["brief"] == "" and picked["interpreted"] == {}
        assert picked["query"]["sha256"] == sha(c)
        assert picked["query"]["locks"]["side"] == side_lock
        assert picked["query"]["locks"]["target"] == reference["target"]["key"]
        assert picked["requirements"] == (
            {"land": "L2", "side": "left"} if side_lock else {"land": "L2"}
        )
        assert (
            picked["target"] == reference["target"]
            and picked["alternatives"] == reference["alternatives"]
        )
        assert picked["chosen"] == reference["alternatives"][index]
    transfer = root / "transfer"
    handover = load(transfer / "handover.json")
    assert (
        handover["planned"] == "nt"
        and handover["created"] == "linux"
        and handover["exported"] == {"C": "linux", "D": "nt"}
    )
    assert handover["revise"]["edits"] == {"length": [11, 10.5]}
    old, new = handover["versions"]
    series.add(old["series"])
    assert len(series) == 4 and old["start"] == one["start"]
    edition(old, c, 17.2, "L4", -5.2)
    edition(new, d, 6.3, "L2", 5.7)
    assert replacement(c, d, old, new) == check
    for name, entry, ref in (("C", old, one), ("D", new, two)):
        assert entry["report"] == ref["report"] and entry["dependencies"] == ref["dependencies"]
        result = package(transfer / (name + ".zip"), entry, parts[name])
        assert result == handover["artifacts"][name]
        docs["transfer" + name] = result
    for tag, doc in docs.items():
        compare = docs["D" if tag.endswith("D") else "C"]
        for k in ("parent", "screw", "jaw", "neighborGap"):
            assert doc[k] == compare[k]
    return {"sections": check, "archives": docs, "cases": reviewed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), sort_keys=True, indent=2))
