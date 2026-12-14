"""Offline M12 change review with original STEP faces, rays, booleans and separate limit enumeration."""

import argparse
import json
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt

from .check_changeover import DATA, sha, signed
from .check_fence import distance, end_area, envelope, near, overlap, volume
from .check_retainer import check_archive
from .check_shaft import bounds, faces, first, move, read

ROOT = DATA / "v039"
ASSETS = DATA.parents[2] / "server"
AXES = [[-6, -19.5], [6, -19.5]]
MID = 4.575
# Expected duties supplied by the exercise. Physical dimensions come from the STEP files.
ROUTES = {
    "groove": "same",
    "translated": "choose",
    "translated-L1": "keep",
    "revision": "choose",
    "revision-L2": "keep",
    "revision-L4": "rebuild",
    "narrow": "choose",
    "narrow-L2": "blocked",
    "shoulder": "choose",
    "shoulder-L2": "rebuild",
}


def load(path):
    return json.loads(path.read_bytes())


@lru_cache(maxsize=1)
def station():
    root = ASSETS / "lessons"
    task = load(root / "task.json")
    result = {}
    for name, pose in (("head", task["pose"]), ("neighbor", task["neighbors"][0]["pose"])):
        data = (root / (name + ".step")).read_bytes()
        assert sha(data) == pose["sha256"] and [pose[k] for k in ("rx", "ry", "rz")] == [0, 0, 90]
        result[name] = move(read(data), 0, -1, 0, pose["x"], 1, 0, 0, pose["y"], 0, 0, 1, pose["z"])
    with ZipFile(DATA / "v02/support-v02.zip") as z:
        result["seat"] = move(
            read(z.read("baseline/32/design.step")), 1, 0, 0, 0, 0, 1, 0, 14, 0, 0, 1, 30
        )
    with ZipFile(DATA / "v033/M12-22.zip") as z:
        result["base"] = move(read(z.read("base.step")), 1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20)
        result["carrier"] = move(
            read(z.read("carrier.step")), -1, 0, 0, 39.75, 0, -1, 0, -14, 0, 0, 1, 30
        )
    return result


@lru_cache(maxsize=5)
def profile(sample):
    # The local handover audit passes only its known, synthetic fixture bytes.
    data = (
        sample
        if isinstance(sample, bytes)
        else (ASSETS / "studies" / f"shaft-32-{sample}.step").read_bytes()
    )
    part = read(data)
    box = bounds(part)
    center = [(box[i] + box[i + 3]) / 2 for i in range(3)]
    axis = []
    for n, f in enumerate(faces(part)):
        s = BRepAdaptor_Surface(f)
        if s.GetType() == GeomAbs_Cylinder:
            b = bounds(f)
            axis.append((b[2] - center[2], b[5] - center[2], 2 * s.Cylinder().Radius(), n))
    axis.sort()
    assert axis[0][0] == -36 and axis[-1][1] == 36
    return sha(data), part, center, tuple(axis)


@lru_cache(maxsize=24)
def physical(sample, pos, z):
    _, part, (a, b, c), lands = profile(sample)
    blank = move(part, 1, 0, 0, -a, 0, 0, 1, pos - c, 0, -1, 0, z + b)
    actual = {}
    for k, s in station().items():
        actual[k] = (distance(s, blank), overlap(s, blank))
    # Shoot both rays at the actual transferred faces in the assembly reference frame.
    rays = [first(blank, gp_Lin(gp_Pnt(22, y, 63), gp_Dir(-1, 0, 0))) for y in (0, 2)]
    area = end_area(lands[0][2] / 2, z)
    return actual, rays, area


def check_position(sample, state, proof, pos, idx):
    x, y, z = state["center"]
    near(x, 0)
    near(y, pos)
    near(z, 60.002393420183296)
    actual, rays, area = physical(sample, pos, z)
    rows = proof["contacts"]
    for name, (gap, vol) in actual.items():
        near(rows[name]["gap"], gap)
        near(rows[name]["volume"], vol)
        expected = "interference" if vol > 1e-6 else "contact" if gap < 1e-6 else "separate"
        assert rows[name]["status"] == expected
    assert proof["ok"] == (actual["seat"][1] < 1e-6)
    assert rows["stop"] == {"gap": 0, "volume": 0, "status": "contact"}
    near(proof["area"], area)
    lands = profile(sample)[3]
    assert (state["end"]["at"], state["end"]["name"], state["end"]["side"]) == (-36, "F1", "left")
    if idx is None:
        assert state["target"] is None
    else:
        goal = state["target"]
        assert (
            goal["name"] == f"L{idx + 1}"
            and tuple(goal[k] for k in ("low", "high", "diameter", "face")) == lands[idx]
        )
    status = (
        "interference"
        if actual["seat"][1] > 1e-6
        else "seated"
        if any(a < -pos < b and dia == 32 for a, b, dia, _ in lands)
        else "unsupported"
    )
    assert state["support"]["state"] == status
    for i, (row, (length, face)) in enumerate(zip(state["rays"], rays, strict=True)):
        assert row["origin"] == [22, 2 * i, 63] and row["code"] == f"P0{i + 1}"
        near(row["length"], length)
        assert row["face"] == face and row["name"] == f"L{(face + 1) // 2}"
        if idx is None:
            assert row["edgeMargin"] is None and row["hit"] == "unassigned"
        else:
            lo, hi, _, goalface = lands[idx]
            margin = min(2 * i - pos - lo, hi + pos - 2 * i)
            near(row["edgeMargin"], margin)
            assert row["hit"] == (
                "other" if goalface != face else "reserve" if margin < 0.5 else "target"
            )
    return {
        "y": pos,
        "area": round(area, 6),
        "head": round(actual["head"][0], 6),
        "overlap": round(actual["seat"][1], 6),
        "faces": [r[1] for r in rays],
    }


def compare_sections(old, new, mid=MID):
    result = []
    for lo, hi, d, _ in old:
        for a, b, other, _ in new:
            if d != other and max(a, lo) < min(b, hi):
                result.append(
                    {
                        "old": d,
                        "new": other,
                        "y": [round(mid + max(a, lo), 6), round(mid + min(b, hi), 6)],
                    }
                )
    return result


def extremal(rows, land, y):
    # Four probes in the lab frame. Original end F1 is held; all three other
    # group effects are applied only once to the remaining section boundaries.
    lo, hi = land[:2]
    for pos, w in zip(
        rows,
        [
            (0, 0, 0, 0, 0),
            (-0.2, -0.6, -0.4, 0.05, 0),
            (0.3, 0.7, 0.5, -0.05, 0),
            (0.3, 0.7, 0.5, -0.05, 0.5),
        ],
        strict=True,
    ):
        datum, edge, mid, beam, slide = w
        near(pos["y"], y + mid + slide)
        assert pos["entry"] == bool(slide)
        a = lo + y + slide + (datum if lo == -36 else edge)
        b = hi + y + slide + edge
        for yy, measured in zip((beam, 2 + beam), pos["edges"], strict=True):
            near(measured, min(yy - a, b - yy))


def review(label, record, original):
    r = record["report"]
    assert record["fingerprint"] == signed(r)
    source, _, land = label.partition("-")
    assert r["outcome"] == ROUTES[label] and r["provisional"] is True
    q = r["query"]
    assert q["sample"] == source and q["base"] == original["ref"]
    assert r["source"] == original["fingerprint"] == signed(original["report"])
    assert (
        r["axes"] == AXES
        and r["reach"] == 7.425
        and r["setup"] == original["report"]["request"]["setup"]
    )
    for k, s in (("old", "groove"), ("new", source)):
        sha256, part, center, lands = profile(s)
        assert r[k]["sha256"] == sha256 and r[k]["center"] == center
        assert r[k]["rotation"] == [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
        near(r[k]["volume"], volume(part))
    assert r["changes"] == compare_sections(profile("groove")[3], lands)
    assert r["old"]["basis"] == original["report"]["request"]["parent"]["request"]["trial"]["basis"]
    assert r["original"]["target"]["key"] == original["location"]["targetKey"]
    assert r["original"]["end"]["key"] == original["location"]["endKey"]
    idx = int(land[1:]) - 1 if land else None
    check_position("groove", r["original"], r["before"], MID, 0)
    now = check_position(source, r["current"], r["after"], MID, idx)
    facts = {"atOriginal": now, "outcome": r["outcome"]}
    eligible = [(i, t) for i, t in enumerate(lands) if t[2] == 32]
    for choice, (i, (a, b, d, face)) in zip(r["choices"], eligible, strict=True):
        item = choice["land"]
        assert item["name"] == f"L{i + 1}" and (
            item["low"],
            item["high"],
            item["diameter"],
            item["face"],
        ) == (a, b, d, face)
        assert choice["overlap"] == max(0, min(1, b) - max(-36, a))
        assert choice["hits"] == [f"P0{k + 1}" for k, f in enumerate(now["faces"]) if f == face]
    if idx is None:
        assert q["selection"] is r["limits"] is r["proposal"] is None
        return facts
    assert q["selection"] == {
        "target": r["current"]["target"]["key"],
        "basis": r["new"]["basis"],
        "end": r["current"]["end"]["key"],
    }
    assert r["current"]["target"] in [v["land"] for v in r["choices"]]
    limits = r["limits"]
    e = envelope(lands, idx, -1, (0.4, 0.1, 0.1, 0.1, 0.05, 0.2))
    low = max(t[0] for t in e.values())
    high = min(t[1] for t in e.values())
    near(limits["slack"], min(MID - low, high - MID))
    assert limits["lower"]["low"] == low and limits["upper"]["high"] == high
    extremal(limits["extremes"], lands[idx], MID)
    p = r["proposal"]
    if high <= low:
        assert p is None and limits["window"] is None and limits["reason"] == "short"
        return facts
    assert limits["window"] == [low, high]
    new_y = MID if low <= MID <= high else (low + high) / 2
    near(p["y"], new_y)
    near(p["reach"], 12 - new_y)
    near(p["slack"], min(new_y - low, high - new_y))
    assert p["axes"] == AXES and not p["fixedIssues"]
    assert p["at"]["target"] == r["current"]["target"] and p["at"]["end"] == r["current"]["end"]
    assert p["rebuild"] == ([] if new_y == MID else ["jaw.sc", "jaw.step"])
    extremal(p["extremes"], lands[idx], new_y)
    facts["proposed"] = check_position(source, p["at"], p["geometry"], p["y"], idx)
    facts["window"] = [low, high]
    return facts


def chain(journal, proof, variant, path):
    old = journal["original"]
    new = journal["derived"]
    assert old["revision"] == 2 and new["revision"] == 3 and new["base"] == old["ref"]
    assert old["series"] == new["series"] and old["ref"]["id"] != new["ref"]["id"]
    assert new["reason"].strip() and new["change"] == proof and new["mode"] == "append"
    assert new["view"] == {"index": 11, "mode": 1, "picked": "shaft", "reverse": False}
    r = proof["report"]
    review("revision-" + variant, proof, old)
    p = r["proposal"]
    assert new["fingerprint"] == p["fixed"] == signed(new["report"])
    assert new["location"]["midY"] == p["y"] and new["land"] == variant
    assert new["report"]["request"]["setup"] == r["setup"] and new["report"]["axes"] == AXES
    assert new["report"]["request"]["parent"]["expected"] == p["parent"]
    assert new["location"]["endKey"] == r["current"]["end"]["key"]
    assert new["location"]["targetKey"] == r["current"]["target"]["key"]
    assert new["dependencies"]["sample"] == "shaft-32-revision.step"
    assert new["report"]["request"]["parent"]["request"]["trial"]["sha256"] == r["new"]["sha256"]
    item = check_archive(path, replacement=variant)
    assert item["parent"] == p["parent"] and item["neighborGap"] == 0.5
    with ZipFile(path) as archive:
        assert json.loads(archive.read("study.json")) == new["report"]
        assert [r["xyz"] for r in json.loads(archive.read("checks.json"))["screws"]] == [
            [-6, -19.5, 9],
            [6, -19.5, 9],
        ]
    return item


def audit(folder):
    cases = load(folder / "cases.json")
    assert set(cases) == set(ROUTES)
    initial = load(folder / "retained.json")
    observations = {name: review(name, o, initial["original"]) for name, o in cases.items()}
    files = {
        "original": check_archive(folder / "original.zip"),
        "L2": chain(initial, cases["revision-L2"], "L2", folder / "retained.zip"),
    }
    with ZipFile(folder / "original.zip") as z:
        assert json.loads(z.read("study.json")) == initial["original"]["report"]
    for name in ("web", "cpu"):
        d = folder / name
        journal = load(d / "journal.json")
        assert journal["cpu"] == (name == "cpu")
        assert journal["original"]["report"] == initial["original"]["report"]
        files[name] = chain(journal, load(d / "comparison.json"), "L4", d / "changed.zip")
    assert len({f["screw"] for f in files.values()}) == 1
    assert (
        files["original"]["jaw"] == files["L2"]["jaw"] != files["web"]["jaw"] == files["cpu"]["jaw"]
    )
    assert files["web"]["parent"] == files["cpu"]["parent"]
    return {"files": files, "studies": observations}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().folder), sort_keys=True, indent=2))
