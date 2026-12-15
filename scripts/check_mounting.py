"""Audit the trusted M12 study files without importing server code or relying on STEP order."""

import argparse
import json
from io import BytesIO
from math import asin, pi, sqrt
from pathlib import Path
from zipfile import ZipFile

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt

from .check_changeover import DATA, sha, signed
from .check_fence import distance, overlap, volume
from .check_mechanism import almost, bounds, frame, one, place, read, solids, stamp

ROOT = DATA / "v053"
STUDIES = ("service", "cpu", "gl", "transfer")
AXES = [[-23, 30], [23, 30], [-23, -30], [23, -30]]
PENDING = [
    "edge-accuracy",
    "repeatability",
    "preload",
    "friction",
    "thread-and-tool",
    "material",
    "shaft-restraint",
    "changeover",
    "metrology",
    "release",
]


def unpack(buf, expected):
    assert sha(buf) == expected
    with ZipFile(BytesIO(buf)) as z:
        files = {k: z.read(k) for k in z.namelist()}
        assert len(files) == len(z.namelist())
    lines = files.pop("sha256.txt").decode()
    assert lines == "".join(f"{sha(files[k])}  {k}\n" for k in sorted(files))
    return files


def near(data, expected):
    assert all(abs(a - b) < 1e-4 for a, b in zip(data, expected, strict=True)), (data, expected)


def identify(raw, models, *, remaining=0):
    parts = list(solids(read(raw)))
    assert len(parts) == len(models) + remaining
    stats = [stamp(b) for b in parts]
    unused = set(range(len(parts)))
    found = {}
    for key, body in models.items():
        target = stamp(body)
        hits = [
            i
            for i in unused
            if max(abs(a - b) for a, b in zip(stats[i], target, strict=True)) < 1e-4
        ]
        assert len(hits) == 1, (key, hits)
        i = hits[0]
        unused.remove(i)
        found[key] = parts[i]
    if remaining == 1:
        found["shaft"] = parts[unused.pop()]
    assert not unused
    return found, signed(sorted([[round(v, 4) for v in a] for a in stats]))


def original(files, doc, row):
    d = row["diameter"]
    cfg = doc["configurations"][str(d)]
    hand = row["joint"]["sign"]
    assert hand in (1, -1) and cfg["seat"] == f"seat-{d}"
    assert cfg["stop"] == "stop-" + row["group"]
    xyz = [-12 * hand, 15 * hand, 11]
    rotation = 180 if hand < 0 else 0
    assert cfg["stopPlacement"] == {"rotateZ": rotation, "translate": xyz}
    assert cfg["screwPositions"] == [[-6, 19.5 * hand, 9], [6, 19.5 * hand, 9]]
    models = frame(files, doc["frame"], d)
    models["jaw"] = place(one(files[cfg["stop"] + "/jaw.step"]), *xyz, rotation)
    for key, pt in zip(("A", "B"), cfg["screwPositions"], strict=True):
        models[key] = place(one(files["screw.step"]), *pt)
    found, _ = identify(files[f"assembly-{d}.step"], models, remaining=1)
    almost(volume(found["shaft"]), volume(one(files[f"shaft-{d}.step"])))
    for part in ("seat", "jaw"):
        almost(distance(found["shaft"], found[part]), 0)
        almost(overlap(found["shaft"], found[part]), 0)
    return found


def pins(r):
    loc = r["location"]
    assert (loc["pitch"], loc["pinDiameter"], loc["flatWidth"], loc["tipGap"]) == (46, 6.54, 2, 2)
    assert loc["axialFitConfirmed"] is False
    e = r["spec"]["error"]
    for k, x in [("rounds", 3.27), ("relieved", 1)]:
        y2 = 3.27**2 - x * x
        item = loc["alternatives"][k]
        almost(item["reserve"], 3.3 - sqrt((x + e) ** 2 + y2))
        almost(item["limit"], sqrt(3.3**2 - y2) - x)


def hardware(files, r):
    q = r["spec"]
    assert q["locators"] == "relieved" and q["error"] == 0.06
    pins(r)
    t = q["thickness"]
    keys = {"yoke", "bolt", "shoe", "driver"} | {s["yoke"] for s in r["states"]}
    assert set(r["definitions"]) == keys
    defs = {k: one(files[k + ".step"]) for k in keys}
    for key, b in defs.items():
        near([*bounds(b), volume(b)], r["definitions"][key])
    # Two rails and cross link excluding shared stock, four skirts, three datum pads and two pins.
    rad = 3.27
    area = pi * rad**2 + 2 * (sqrt(rad**2 - 1) + rad**2 * asin(1 / rad))
    expect = (2 * 720 + 48 * 6) * t + 4 * 110 * 14 + 300 - 4 * pi * 2.75**2 * (14 + t) + 4 * area
    for key in keys & {"yoke", "reverse"}:
        almost(volume(defs[key]), expect)
        near(bounds(defs[key]), [-40, -36, 22, 28, 36, 36 + t])
    almost(volume(defs["shoe"]), 10 * (21 * 6 + 2 * 2) - 6 * pi * 2.5**2)
    almost(volume(defs["bolt"]), pi * (2.5**2 * (22 + t) + 4.5**2 * 5) - 3 * 8 * sqrt(3))
    h = q["handle"]
    near(bounds(defs["driver"]), [-h / 2, -h / 2, 38.5 + t, h / 2, h / 2, 112])
    assert r["axes"] == AXES
    poses = {k: [0, 0, 0, 0] for k in keys & {"yoke", "reverse"}}
    for i, (x, y) in enumerate(AXES):
        poses[f"shoe{i}"] = [x, y, 0, 180 if y < 0 else 0]
        poses[f"bolt{i}"] = [x, y, 0, 0]
    assert r["poses"] == poses
    tools = [place(defs["driver"], x, y, 0) for x, y in AXES]
    drv = r["drivers"]
    assert drv["active"] == (q["drive"] == "paired") and not drv["blocked"] and drv["gap"] == 46 - h
    for i in [0, 2]:
        almost(distance(tools[i], tools[i + 1]), max(0, 46 - h))
        almost(overlap(tools[i], tools[i + 1]), drv["volume"])
    return defs, tools


def contact(a, b):
    almost(distance(a, b), 0)
    almost(overlap(a, b), 0)


def installed(files, r, s, base, defs, tools):
    d = s["diameter"]
    hardware = {"yoke": defs[s["yoke"]]}
    for i in range(4):
        for name in ("shoe", "bolt"):
            key = name + str(i)
            hardware[key] = place(defs[name], *r["poses"][key])
    found, keysum = identify(files[f"installed-{d}.step"], base | hardware)
    table = BRepPrimAPI_MakeBox(gp_Pnt(-36, -12, -13), 72, 24, 33).Shape()
    assert not s["work"]["issues"]
    wanted = [["yoke", "base"], ["yoke", "seat"]]
    for i in range(4):
        a, b = f"shoe{i}", f"bolt{i}"
        wanted.extend([[a, "base"], [a, "yoke"], [b, "yoke"], [b, a]])
        almost(distance(tools[i], found[b]), 0.05)
        almost(overlap(tools[i], found[b]), 0)
        almost(distance(table, found[a]), 3)
    assert s["work"]["contacts"] == sorted(wanted)
    for a, b in wanted:
        contact(found[a], found[b])
    for k in ("carrier", "head", "jaw", "shaft", "table"):
        gap = distance(found["yoke"], table if k == "table" else found[k])
        assert gap >= 0.5
        almost(gap, s["work"]["gaps"][k])
    return {
        "diameter": d,
        "solids": len(found),
        "bodyAndPosition": keysum,
        "contacts": len(wanted),
        "shaftGap": s["work"]["gaps"]["shaft"],
        "yoke": s["yoke"],
    }


def track(s, q, bodies, yoke):
    p = s["path"]
    port = s["interface"]
    for key in ("base", "seat", "jaw", "carrier", "head"):
        near(bounds(bodies[key]), port[key])
    assert port["axis"] == [-36, 24 * p["sign"], 30]
    assert port["bores"] == [[-23, 0, 6.6, 30, 36], [23, 0, 6.6, 30, 36]]
    assert port["baseHoles"] == [[34, -11, 2.8, 20, 30], [34, 11, 2.8, 20, 30]]
    near(port["direct"], [90 * pi, 90 * pi])
    h = q["lift"]
    a = 22 + h - 36
    b = 60 - h - (36 + q["thickness"])
    assert p["travel"] == 74 and p["lift"] == h
    assert p["limits"] == [14.5, 23.5 - q["thickness"]]
    almost(p["lowerBound"], min(1, a, b))
    hit = "seat" if a < 0.5 else "head" if b < 0.5 else None
    assert p["first"] == hit
    assert p["contact"] == (24 if a <= 0 else 32 if b <= 0 else None)
    assert p["freeEnds"] == (hit == "seat")

    def witness(sample, part, travel):
        assert sample["travel"] == travel
        moved = place(yoke, 0, p["sign"] * (74 - travel), h)
        almost(distance(moved, bodies[part]), sample["gap"])
        almost(overlap(moved, bodies[part]), sample["volume"])

    rows = p["checks"]
    for row, (part, start, end, gap) in zip(
        rows, [("seat", 74 - 36 - 14, 74 - 25 + 14, a), ("head", 74 - 36 - 6, 74, b)], strict=True
    ):
        assert row["part"] == part and row["span"] == [start, end]
        almost(row["clearance"], gap)
        witness(row["witness"], part, start + 1)
        if gap < 0.5:
            witness(row["start"], part, 0)
            witness(row["entry"], part, start)
            witness(row["end"], part, 74)
            assert row["entry"]["volume"] == 0 and row["start"]["gap"] >= 0.5
            assert (row["witness"]["volume"] > 0) == (gap < 0)
            if part == "seat":
                assert row["end"]["gap"] >= 0.5
    return [p["first"], p["contact"], *[w["witness"]["volume"] for w in rows]]


def lineage(files, meta, j, rec):
    parent = j["parent"]
    review = j["review"]
    doc = json.loads(files["assembly.json"])
    spec = meta["save"]["spec"]
    assert spec["mechanism"] == parent["ref"]
    assert review["ref"] == parent["form"]["spec"]["review"]
    assert doc["save"] == parent["form"] and doc["revision"] == parent["revision"]
    assert doc["proof"]["fingerprint"] == signed(doc["proof"]["report"]) == doc["save"]["expected"]
    assert json.loads(files["review.json"]) == dict(
        review=review["ref"], **{k: review[k] for k in ("series", "revision", "form", "proof")}
    )
    assert meta["revision"] == rec["revision"] and meta["save"] == rec["form"]
    assert rec["ref"]["id"] == meta["save"]["operation"]
    p = meta["proof"]
    r = p["report"]
    assert signed(r) == p["fingerprint"] == rec["form"]["expected"]
    assert r["format"] == "cad-design/M12-mounting-1" and not r["issues"] and r["spec"] == spec
    assert r["review"] == review["ref"] and r["meter"] == doc["proof"]["report"]["head"]["range"]
    assert r["mechanical"] == parent["form"]["expected"] and r["sourceSha256"] == parent["sha256"]
    assert r["pending"] == PENDING and r["production"] is False and r["provisional"] is True
    return doc


def package(path, j, which):
    rec = j[which]
    files = unpack(path.read_bytes(), rec["sha256"])
    original_files = unpack(files["mechanism.zip"], j["parent"]["sha256"])
    meta = json.loads(files["mounting.json"])
    doc = lineage(original_files, meta, j, rec)
    r = meta["proof"]["report"]
    q = r["spec"]
    defs, tools = hardware(files, r)
    assert set(files) == {k + ".step" for k in defs} | {
        "readme.txt",
        "mounting.json",
        "mechanism.zip",
        "installed-20.step",
        "installed-32.step",
    }
    assert "禁止据此放行生产" in files["readme.txt"].decode()
    assert sorted(a["diameter"] for a in r["states"]) == [20, 32]
    rows = []
    samples = {}
    for i, (row, s) in enumerate(zip(doc["proof"]["report"]["states"], r["states"], strict=True)):
        assert s["diameter"] == row["diameter"] and s["datum"] == row["joint"]["datum"]
        assert s["path"]["sign"] == -row["joint"]["sign"] and s["land"] == row["joint"]["land"]
        assert s["reach"] == row["axial"]["reach"] and s["slack"] == row["axial"]["slack"]
        assert s["yoke"] == (
            "yoke" if r["states"][0]["path"]["sign"] == s["path"]["sign"] else "reverse"
        )
        bodies = original(original_files, doc, row)
        rows.append(installed(files, r, s, bodies, defs, tools))
        assert track(s, q, bodies, defs[s["yoke"]]) == [None, None, 0, 0]
        if which == "first" and "tests" in j:
            assert meta["proof"] == j["initial"]
            for key in ("low", "high", "tangent", "thin", "limit"):
                case = j["tests"][key]
                trial = case["report"]
                assert trial["spec"] == q | {"lift": trial["spec"]["lift"]}
                assert case["fingerprint"] == signed(trial)
                step = trial["states"][i]
                assert step["path"]["sign"] == s["path"]["sign"]
                samples.setdefault(key, []).append(
                    track(step, trial["spec"], bodies, defs[s["yoke"]])
                )
    return {"mounted": rows, "witnesses": samples, "drivers": r["drivers"]}


def inspect(folder):
    j = json.loads((folder / "journal.json").read_bytes())
    assert j["first"]["form"]["base"] is None
    assert j["second"]["form"]["base"] == j["first"]["ref"]
    keys = ["first", "second"]
    if "tests" in j:
        keys.append("third")
        assert j["third"]["form"]["base"] == j["second"]["ref"]
        assert j["first"]["form"]["expected"] == j["third"]["form"]["expected"]
        assert j["previous"]["latest"]["id"] == j["third"]["ref"]["id"]
        assert j["stale"] == 409 and j["replayed"]
        expected = {
            "single": ["yaw"],
            "rounds": ["redundant", "pitch"],
            "pitch": ["pitch"],
            "both": ["drivers"],
            "low": ["seat"],
            "high": ["head"],
            "limit": [],
            "thin": ["seat"],
            "tangent": ["seat"],
            "full": ["head", "work"],
            "changed": [],
        }
        assert set(j["tests"]) == set(expected)
        for key, faults in expected.items():
            p = j["tests"][key]
            assert signed(p["report"]) == p["fingerprint"]
            assert p["report"]["issues"] == faults
            pins(p["report"])
    elif "legacy" in j:
        assert j["unchanged"] == j["parent"]["sha256"] and j["legacy"] == "0.52.0"
        assert j["restarted"] and j["replayed"] and j["stale"] == 409
        assert (folder / "windows.zip").read_bytes() == (folder / "second.zip").read_bytes()
    else:
        assert j["reopened"] and j["collision"] == 24 and j["undo"] == 16 and j["adjusted"] == 44
        assert j["cpu"] == (folder.name == "cpu")
        assert all(
            (folder / (name + ".png")).is_file()
            for name in ("work", "inside", "adjusted", "width-320", "reopened", "history")
        )
    for i, k in enumerate(keys, 1):
        assert j[k]["revision"] == i and j[k]["form"]["spec"]["thickness"] == (6 if i == 2 else 5)
    results = {k: package(folder / (k + ".zip"), j, k) for k in keys}
    assert all(
        a["bodyAndPosition"] != b["bodyAndPosition"]
        for a, b in zip(results["first"]["mounted"], results["second"]["mounted"], strict=True)
    )
    if "third" in j:
        assert results["first"]["mounted"] == results["third"]["mounted"]
        assert results["first"]["witnesses"] == {
            "low": [["seat", 24, 40, 0]] * 2,
            "high": [["head", 32, 0, 6]] * 2,
            "thin": [["seat", None, 0, 0]] * 2,
            "tangent": [["seat", 24, 0, 0]] * 2,
            "limit": [[None, None, 0, 0]] * 2,
        }
    return results


def audit(root):
    checks = {k: inspect(root / k) for k in STUDIES}
    hashes = {
        p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.glob("*/*.zip"))
    }
    assert len(hashes) == 10 and len(set(hashes.values())) == 9
    assert [row["yoke"] for row in checks["gl"]["first"]["mounted"]] == ["yoke", "reverse"]
    return {"reports": checks, "archiveSha256": hashes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), indent=2, sort_keys=True))
