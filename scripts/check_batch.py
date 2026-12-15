"""Rebuild the delivered two-batch examples from actual inputs without the app or its solvers.

For these distributed shaft profiles only. Read files from trusted study folders.
"""

import argparse
import json
from math import hypot, radians, tan
from pathlib import Path
from zipfile import ZipFile

from .check_changeover import ASSETS, DATA, cases, close, sha, signed, verify_margin
from .check_fence import envelope
from .check_shaft import inputs, physical

ROOT = DATA / "v050"
SAMPLES = {20: {"groove": 0, "revision": 3}, 32: {"revision": 1}}
TOL = (0.4, 0.1, 0.1, 0.1, 0.05, 0.2)
ROT = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]


def geometry(row, spec, material, q):
    d = row["diameter"]
    raw = material[d]
    assert spec["sha256"] == row["source"] == sha(raw) and spec["size"] == len(raw)
    key = next(n for n in SAMPLES[d] if raw == (ASSETS.parent / f"shaft-{d}-{n}.step").read_bytes())
    index = SAMPLES[d][key]
    _, _, _, lands = inputs(d, sha(raw), raw)
    low, high, diameter, face = lands[index]
    land = row["land"]
    name = "L" + str(index + 1)
    assert (low, high, diameter, face) == (land["low"], land["high"], d, land["face"])
    assert land["name"] == name and row["terms"]["land"] == name
    assert row["end"]["side"] == "left" and row["end"]["at"] == -36 and row["end"]["name"] == "F1"
    if spec["pick"]:
        choice = spec["pick"]
        assert choice["target"] == land["key"] and choice["basis"] == row["basis"]
    else:
        assert name in spec["brief"]
    assert row["axis"] == "Z" and row["rotation"] == ROT
    p = row["placement"]
    assert (
        p["localCenter"] == [7, -4, 46]
        and p["rotation"] == ROT
        and not p["freeY"]
        and p["freeSpin"]
    )
    cov = envelope(tuple(lands), index, -1, TOL)
    opt = row["option"]
    assert {c["name"]: [c["low"], c["high"]] for c in opt["conditions"]} == cov
    a = max(v[0] for v in cov.values())
    b = min(v[1] for v in cov.values())
    ok = {v for v in range(4000, 20001) if a <= (12000 - v) / 1000 <= b}
    assert [min(ok) / 1000, max(ok) / 1000] == row["limits"] == opt["limits"]
    y = row["midY"]
    close(row["slack"], min(y - a, b - y))
    close(y, 12 - row["reach"])
    close(p["datumY"], y - 36)
    h = 47.79 if d == 20 else 40.47
    z = h + d / 2 * hypot(1, tan(radians(35)))
    assert p["unit"] == "mm" and p["center"][:2] == [0, y]
    close(z, p["center"][2])
    mass, points = physical(d, sha(raw), y, z)
    assert abs(mass) < 1e-7 and row["geometry"]["ok"] and row["geometry"]["area"] > 1
    assert row["contact"]["state"] == "seated"
    for k, item in row["geometry"]["contacts"].items():
        assert item["status"] == ("contact" if k in ("stop", "seat") else "separate")
    for k, status in row["geometry"]["stop"].items():
        assert status == ("contact" if k == "base" else "separate")
    section = cases(d, q["microns"])
    heights = [v for _, v in section]
    distances = [u for u, _ in section]
    heights_margin = min(min(heights) - 59.9, 60.1 - max(heights))
    cut = row["cut"]
    assert cut["height"] == h and cut["angle"] == 110 and cut["ok"] == (heights_margin > 0)
    close(cut["zMin"], min(heights))
    close(cut["zMax"], max(heights))
    close(cut["margin"], heights_margin)
    assert row["seatStep"] == json.loads(ASSETS.read_bytes())["parts"][str(d)]["step"]
    gaps = []
    assert len(row["beams"]) == len(points) == 2
    for k, (hit, mask) in enumerate(points):
        beam = row["beams"][k]
        assert hit[1] == face
        blocked = mask is not None and q["screen"]
        length = mask[0] if blocked else hit[0]
        assert beam["hit"] == ("screen" if blocked else "target")
        assert beam["name"] == (None if blocked else name)
        close(length, beam["length"])
        close(beam["point"][0], 22 - length)
        assert beam["origin"] == [22, 2 * k, 63] and beam["point"][1:] == [2 * k, 63]
        close(beam["edgeMargin"], min(2 * k - y - low, high + y - 2 * k))
        near, far = [(3, 7), (6, 10)][k]
        assert beam["code"] == "P0" + str(k + 1) and beam["window"] == [near, far]
        assert beam["trial"] == [near, far + q["extension"]]
        lo, hi = min(distances), max(distances)
        close(beam["distance"][0], lo)
        close(beam["distance"][1], hi)
        verify_margin(beam["fixed"], lo, hi, near, far)
        verify_margin(beam["coverage"], lo, hi, near, far + q["extension"])
        gaps.append((hi - far, lo - near, d, beam["code"]))
    return ok, gaps, heights_margin


def verify(proof, material):
    r = proof["report"]
    q = r["query"]
    d = r["decision"]
    g = d["range"]
    assert signed(r) == proof["fingerprint"] and r["format"] == "cad-design/M12-batches-1"
    assert r["provisional"] and r["geometry"] == sha(ASSETS.read_bytes())
    assert r["budget"] == {
        "part": 400,
        "cut": 100,
        "mount": 100,
        "common": 200,
        "repeat": 100,
        "beam": 50,
    }
    assert (
        q["pitch"] == 22
        and not q["oneStop"]
        and all(s["requiredPitch"] is None for s in q["parts"])
    )
    assert {s["diameter"] for s in r["states"]} == {20, 32}
    assert len(r["states"]) == len(proof["confirm"]) == 2
    ranges = []
    constraints = []
    issues = []
    for s, part, token in zip(r["states"], q["parts"], proof["confirm"], strict=True):
        assert token == signed({k: s[k] for k in ("source", "axis", "basis", "land", "end")})
        reaches, bounds, h = geometry(s, part, material, q)
        ranges.append(reaches)
        constraints.extend(bounds)
        if h < 0:
            issues.append(("height", s["diameter"], None))
        if q["screen"]:
            issues.append(("screen", s["diameter"], "P02"))
        for hi, lo, diam, code in bounds:
            if min(q["extension"] - hi, lo) <= 1e-6:
                issues.append(("range", diam, code))
    common = ranges[0] & ranges[1]

    def middle(values):
        return sorted(values)[(len(values) - 1) // 2] / 1000

    shared = middle(common) if common else None
    assert d["shared"] == shared
    assert d["intersection"] == ([min(common) / 1000, max(common) / 1000] if common else None)
    assert d["stop"] == ("shared" if common else "separate")
    assert d["exchange"] == (["seat"] if common else ["seat", "stop"])
    assert d["common"] == ["base", "head", "carrier", "neighbor"] + (["stop"] if common else [])
    assert d["heightDifference"] == 7.32
    for s, choices in zip(r["states"], ranges, strict=True):
        assert s["reach"] == (shared or middle(choices))
    need, _, diam, code = max(constraints)
    other = min(e[1] for e in constraints)
    close(g["required"], need)
    close(g["shift"][0], need)
    close(g["shift"][1], other)
    assert need > other and (g["diameter"], g["ray"]) == (diam, code)
    assert (
        g["owner"] == "metrology"
        and "head-accuracy" in d["pending"]
        and "physical-test" in d["pending"]
    )
    assert g["status"] == (
        "declined" if q["declined"] else "trial" if q["extension"] else "original"
    )
    margin = min(q["extension"] - need, other)
    close(g["currentMargin"], margin)
    blocked = any(stage != "range" for stage, _, _ in issues)
    expected = None if blocked else next(t / 1000 for t in range(7001) if t / 1000 - need > 1e-6)
    assert g["suggestion"] == expected
    assert d["outcome"] == ("blocked" if blocked else "range" if issues else "conditional")

    def signature(issue):
        return issue["stage"], issue["diameter"], issue["ray"]

    assert [signature(i) for i in d["faults"]] == sorted(issues)
    assert d["first"] == (d["faults"][0] if issues else None)
    assert sorted(signature(f) for row in r["states"] for f in row["problems"]) == sorted(issues)
    return {
        "sharedCandidates": len(common),
        "reach": [s["reach"] for s in r["states"]],
        "outcome": d["outcome"],
        "limitingExtension": need,
        "shiftUpper": other,
        "currentMargin": margin,
        "suggestion": expected,
        "issues": issues,
    }


def package(path, record):
    with ZipFile(path) as z:
        assert sorted(z.namelist()) == [
            "readme.txt",
            "review.json",
            "sha256.txt",
            "shaft-20.step",
            "shaft-32.step",
        ]
        names = sorted(n for n in z.namelist() if n != "sha256.txt")
        assert z.read("sha256.txt").decode() == "".join(f"{sha(z.read(k))}  {k}\n" for k in names)
        info = json.loads(z.read("review.json"))
        assert info == {k: record[k] for k in ("series", "ref", "revision", "form", "proof")}
        form = info["form"]
        assert form["operation"] == record["ref"]["id"] and form["decision"] == "study"
        assert form["query"] == info["proof"]["report"]["query"]
        assert (
            form["expected"] == info["proof"]["fingerprint"]
            and form["confirm"] == info["proof"]["confirm"]
        )
        assert "没有设备改动或生产批准" in z.read("readme.txt").decode()
        parts = {d: z.read(f"shaft-{d}.step") for d in [20, 32]}
        return verify(info["proof"], parts), parts


def inspect(folder):
    data = json.loads((folder / "journal.json").read_bytes())
    labels = ["first", "second"] + (["third"] if folder.name == "service" else [])
    result = {}
    parent = None
    for rev, name in enumerate(labels, 1):
        record = data[name]
        assert record["revision"] == rev and record["series"] == data["first"]["ref"]["id"]
        assert record["form"]["base"] == parent
        result[name], raw = package(folder / (name + ".zip"), record)
        if rev == 1:
            initial = raw
        if rev == 2:
            assert raw[32] == initial[32]
        parent = record["ref"]
    if folder.name == "service":
        result["studies"] = {n: verify(p, initial) for n, p in data["studies"].items()}
        assert data["prior"]["latest"]["id"] == parent["id"]
        assert data["stale"] == 409 and data["replayed"]
    elif folder.name == "transfer":
        assert data["legacy"] == "0.49.0" and data["identical"] and data["restarted"]
        assert data["stale"] == 409 and data["replayed"]
        assert (folder / "second.zip").read_bytes() == (folder / "windows.zip").read_bytes()
    else:
        assert data["prior"]["proof"] == data["first"]["proof"]
        assert data["prior"]["latest"]["id"] == parent["id"]
    return result


def audit(root):
    result = {name: inspect(root / name) for name in ("service", "cpu", "gl", "transfer")}
    a = result["service"]
    for name in ("cpu", "gl"):
        assert result[name]["first"] == a["second"]
    for key in ("first", "second"):
        assert result["transfer"][key] == a[key]
    assert result["cpu"]["second"] == a["studies"]["screen"]
    assert result["gl"]["second"]["sharedCandidates"] == 0
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", default=ROOT, type=Path)
    root = parser.parse_args().folder
    result = audit(root)
    if (root / "independent.json").exists():
        assert json.loads(json.dumps(result)) == json.loads(
            (root / "independent.json").read_bytes()
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
