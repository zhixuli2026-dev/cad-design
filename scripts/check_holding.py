"""Reopen trusted holding handovers and remeasure them without the service or STEP order."""

import argparse
import json
from math import pi, sqrt
from pathlib import Path

from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from . import check_mechanism as ref
from . import check_mounting as m
from .check_mounting import (
    bounds,
    contact,
    distance,
    identify,
    near,
    one,
    overlap,
    place,
    sha,
    signed,
    unpack,
    volume,
)

ROOT = m.DATA / "v054"
PENDING = [
    "forces",
    "tip-pressure",
    "free-spin",
    "thread",
    "preload",
    "handoff",
    "repeatability",
    "manual-access",
    "metrology",
    "production",
]
TOOLS = {
    "endTool": "end",
    "padTool": "pad",
    "footTool0": "anchor0",
    "footTool1": "anchor1",
    "capTool0": "cap0",
    "capTool1": "cap1",
}
FIXED = {"frame", "end", "anchor0", "anchor1"}
ADDED = FIXED | {"pad", "bridge", "cap0", "cap1"}


def cylinder(xyz, direction, r, h):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*xyz), gp_Dir(*direction)), r, h).Shape()


def lineage(files, meta, j, rec):
    parent = j["parent"]
    mount = unpack(files["mounting.zip"], parent["sha256"])
    upstream = unpack(mount["mechanism.zip"], j["mechanical"]["sha256"])
    base = json.loads(mount["mounting.json"])
    doc = m.lineage(upstream, base, {"parent": j["mechanical"], "review": j["review"]}, parent)
    assert meta["revision"] == rec["revision"] and meta["save"] == rec["form"]
    assert rec["ref"]["id"] == meta["save"]["operation"]
    p = meta["proof"]
    r = p["report"]
    assert p["fingerprint"] == signed(r) == rec["form"]["expected"]
    assert r["format"] == "cad-design/M12-holding-1" and r["pending"] == PENDING
    assert not r["issues"] and r["provisional"] is True and r["production"] is False
    assert r["spec"] == meta["save"]["spec"] and r["spec"]["mount"] == parent["ref"]
    assert r["mounting"] == parent["form"]["expected"] and r["sourceSha256"] == parent["sha256"]
    assert r["mechanism"] == j["mechanical"]["ref"] and r["review"] == j["review"]["ref"]
    assert r["meter"] == base["proof"]["report"]["meter"]
    return mount, base["proof"]["report"], upstream, doc


def right_source(upstream, doc, row):
    """The pitch-21 example uses a different base, carrier and carrier position."""
    d = row["diameter"]
    assert row["joint"]["sign"] == 1
    pins = ref.PINS | {
        "base": "5b5326dfc394c4b0a8a08e87f51f897154e19b43d2d40c0a3db7a94208e67182",
        "carrier": "8b43b96eb6e4083b330e12746ef513490a3efcf078bb27ac4198f6d0041dccbc",
    }
    poses = ref.FRAME | {"carrier": (39.75, -13, 30, 180)}
    parts = {}
    assert set(doc["frame"]) == set(poses)
    for key, at in poses.items():
        t = doc["frame"][key]
        assert (t["x"], t["y"], t["z"], t.get("rz", 0)) == at
        assert not t.get("rx") and not t.get("ry")
        name = f"seat-{d}" if key == "seat" else key
        data = upstream["frame/" + name + ".step"]
        assert sha(data) == pins[name]
        parts[key] = place(one(data), *at)
    cfg = doc["configurations"][str(d)]
    assert cfg["stop"] == "stop-common" and cfg["seat"] == f"seat-{d}"
    assert cfg["stopPlacement"] == {"rotateZ": 0, "translate": [-12, 15, 11]}
    assert cfg["screwPositions"] == [[-6, 19.5, 9], [6, 19.5, 9]]
    parts["jaw"] = place(one(upstream["stop-common/jaw.step"]), -12, 15, 11)
    for key, at in zip(("A", "B"), cfg["screwPositions"], strict=True):
        parts[key] = place(one(upstream["screw.step"]), *at)
    result, _ = identify(upstream[f"assembly-{d}.step"], parts, remaining=1)
    for k in ("seat", "jaw"):
        contact(result[k], result["shaft"])
    near([volume(result["shaft"])], [volume(one(upstream[f"shaft-{d}.step"]))])
    return result


def measure_pad(found, s):
    opt = s["interface"]["step"]
    assert s["interface"]["pad"] == opt["ring"] == [-30.325, -9.325, 15]
    assert opt["tipLength"] == 2 and opt["edge"] == 0.675
    pad = found["pad"]
    z = s["interface"]["z"]
    near([volume(pad), opt["height"]], [367 * pi - 24 * sqrt(3), z + 15])
    # Read actual cylindrical STEP faces and reconstruct the adjacent shoulder independently.
    rings = []
    for face in ref.faces(found["shaft"]):
        surface = ref.BRepAdaptor_Surface(face)
        if surface.GetType() == ref.GeomAbs_Cylinder:
            limits = bounds(face)
            rings.append((limits[1], limits[4], surface.Cylinder().Radius()))
    rings.sort()
    near(rings[0], opt["ring"])
    near(rings[1], [-9.325, 5.175, 16])
    shoulder = cylinder((0, rings[1][0], z), (0, 1, 0), 16, rings[1][1] - rings[1][0])
    near([distance(shoulder, pad), s["work"]["shoulderGap"]], [0.675, 0.675])
    # At the former centre height the end face has one millimetre of radial clearance.
    old_tip = cylinder((0, -12, z + 16), (0, 0, 1), 2, 1.25)
    inner = cylinder((0, -30.325, z), (0, 1, 0), 15, 21)
    near([distance(inner, old_tip)], [1])
    contact(found["shaft"], pad)
    return opt["height"]


def installed(mount, mr, upstream, doc, i, s):
    row = doc["proof"]["report"]["states"][i]
    state = mr["states"][i]
    d = s["diameter"]
    f = s["interface"]
    side = f["side"]
    assert d == state["diameter"] == row["diameter"] == f["diameter"]
    assert -row["joint"]["sign"] == state["path"]["sign"] == side
    for k in ("datum", "land", "yoke", "reach", "slack"):
        assert f[k] == state[k]
    models = (
        right_source(upstream, doc, row)
        if mr["states"][0]["interface"]["baseHoles"][1][1] == 10.5
        else m.original(upstream, doc, row)
    )
    models["yoke"] = one(mount[state["yoke"] + ".step"])
    for k in ("bolt", "shoe"):
        piece = one(mount[k + ".step"])
        for n in range(4):
            key = k + str(n)
            models[key] = place(piece, *mr["poses"][key])
    bodies, _ = identify(mount[f"installed-{d}.step"], models)
    removed = ["bolt0", "bolt1"] if side == 1 else ["bolt2", "bolt3"]
    assert f["removed"] == removed
    for name in removed:
        bodies.pop(name)
    x, y, z, X, Y, Z = bounds(bodies["shaft"])
    near([x, X, y, Y, Z, z], [-d / 2, d / 2, *f["limits"], f["top"], f["z"] - d / 2])
    near([Y, y] if side == 1 else [y, Y], [f["free"], f["stop"]])
    return bodies


def check_work(s, q, found, tools):
    f = s["interface"]
    w = s["work"]
    assert not w["issues"] and not s["issues"]
    links = [
        ["frame", "yoke"],
        ["pad", "shaft"],
        ["pad", "bridge"],
        ["end", "shaft"],
        ["end", "frame"],
        ["bridge", "frame"],
    ]
    for i, bolt in enumerate(f["removed"]):
        links.extend(
            [
                [f"anchor{i}", "shoe" + bolt[-1]],
                [f"anchor{i}", "frame"],
                [f"cap{i}", "bridge"],
                [f"cap{i}", "frame"],
            ]
        )
    assert sorted(links) == w["contacts"]
    for a, b in links:
        contact(found[a], found[b])
    shaft = found["shaft"]
    near([distance(found[k], shaft) for k in ("frame", "bridge")], [w["frameGap"], w["topGap"]])
    side = f["side"]
    free = f["free"]
    start, stop = sorted([free, free + 45 * side])
    near(bounds(found["end"]), [-6, start, 54, 6, stop, 66])
    h = measure_pad(found, s) if q.get("step32") and s["diameter"] == 32 else f["top"]
    near(bounds(found["pad"]), [-5, side * 12 - 5, h, 5, side * 12 + 5, h + 33])
    r = q["size"] / 2
    near([volume(found["end"])], [pi * (40 * r**2 + 6**2 * 5) - 24 * sqrt(3)])
    for tool, part in TOOLS.items():
        near([distance(tools[tool], found[part]), overlap(tools[tool], found[part])], [0.05, 0])
    check_sample(tools["capTool1"], found["head"], w["tool"])
    assert w["tool"] == {"gap": 1, "volume": 0}
    beams = []
    for i, (b, ray) in enumerate(zip(w["beams"], f["rays"], strict=True)):
        assert b["code"] == ray["code"] == f"P0{i + 1}"
        assert b["origin"] == ray["origin"] == [22, 2 * i, 63]
        x = sqrt((s["diameter"] / 2) ** 2 - (63 - f["z"]) ** 2)
        near(b["point"], [x, 2 * i, 63])
        near(b["point"], ray["point"])
        beam = cylinder(b["point"], (1, 0, 0), 0.25, 22 - x)
        gap, part = min((distance(beam, found[k]), k) for k in ADDED)
        assert part == b["nearest"] == "frame"
        near([gap, b["gap"], distance(beam, shaft)], [6.75 - 2 * i * side, gap, 0])
        beams.append(b["gap"])
    assert len(beams) == 2
    return beams


def check_sample(a, b, v):
    near([distance(a, b), overlap(a, b)], [v["gap"], v["volume"]])


def verify_path(s, q, found):
    p = s["path"]
    side = s["interface"]["side"]
    shaft = found["shaft"]
    slip = q["release" + str(s["diameter"])]
    draw = q["draw"]
    assert [p[k] for k in ("release", "draw", "raise", "out")] == [slip, draw, 2, 50]
    if q["bar"] == "loosen":
        assert p["first"] == 1 and p["at"] == 2 and p["part"] == "pad" and not p["freeEnds"]
        pad = place(found["pad"], 0, 0, 1)
        for key, h in [("start", 0), ("entry", 1), ("witness", 2)]:
            check_sample(place(shaft, 0, 0, h), pad, p[key])
        assert p["witness"]["volume"] > 0 and p["entry"] == {"gap": 0, "volume": 0}
        return ["pad", 1, p["witness"]["volume"]]
    tip = place(found["end"], 0, side * slip, 0)
    assert p["part"] == "end" and p["freeEnds"]
    assert p["first"] == (slip if slip <= draw else None) and p["at"] == min(draw, slip + 1)
    near([p["gap"]], [slip - draw])
    for key, y, h in [("start", 1, 2), ("end", draw, 50), ("witness", p["at"], 2)]:
        check_sample(place(shaft, 0, side * y, h), tip, p[key])
    assert p["start"]["gap"] >= 0.5 and p["end"]["gap"] >= 0.5
    if slip <= draw:
        contact(place(shaft, 0, side * slip, 2), tip)
        assert p["entry"] == {"gap": 0, "volume": 0}
    amount = pi * (q["size"] / 2) ** 2 * max(0, p["at"] - slip)
    near([p["witness"]["volume"]], [amount])
    # Independently test the end poses of the two sweeps at their limiting fixtures.
    a, b = p["sweep"]
    assert a["part"] == "jaw" and b["part"] == "seat"
    near(
        [
            distance(place(shaft, 0, side, 2), found["jaw"]),
            distance(place(shaft, 0, side * draw, 2), found["seat"]),
        ],
        [a["gap"], b["gap"]],
    )
    return [p["first"], p["gap"], p["witness"]["volume"]]


def cases(j, i, q, held, s):
    result = {}
    for name in ("short", "secondOnly", "tangent", "margin", "limit", "upper", "tool"):
        trial = j["tests"][name]["report"]
        spec = trial["spec"]
        row = trial["states"][i]
        assert row["interface"] == s["interface"]
        assert spec == q | {k: spec[k] for k in ("release20", "release32", "bar", "driver")}
        if name == "tool":
            side = s["interface"]["side"]
            handle = cylinder((23, 12 * side, 89.5), (0, 0, 1), 7, 36)
            test = row["work"]["tool"]
            check_sample(handle, held["head"], test)
            assert test["volume"] > 0
            result[name] = test["volume"]
        else:
            result[name] = verify_path(row, spec, held)
    return result


def package(path, j, which):
    rec = j[which]
    files = unpack(path.read_bytes(), rec["sha256"])
    meta = json.loads(files["holding.json"])
    mount, mr, upstream, doc = lineage(files, meta, j, rec)
    r = meta["proof"]["report"]
    q = r["spec"]
    assert sorted(a["diameter"] for a in r["states"]) == [20, 32]
    expected = {"mounting.zip", "holding.json", "readme.txt"}
    assert "禁止据此放行生产" in files["readme.txt"].decode()
    rows = []
    for i, s in enumerate(r["states"]):
        d = s["diameter"]
        side = s["interface"]["side"]
        parent = installed(mount, mr, upstream, doc, i, s)
        assert len(parent) == 16
        pieces = {}
        assert set(s["geometry"]) == ADDED | set(TOOLS)
        for key, stats in s["geometry"].items():
            k = f"d{d}/{key}.step"
            expected.add(k)
            part = pieces[key] = one(files[k])
            near([*bounds(part), volume(part)], stats)
        a, b = f"held-{d}.step", f"clear-{d}.step"
        expected.update([a, b])
        held, hkey = identify(files[a], parent | {k: pieces[k] for k in ADDED})
        rays = check_work(s, q, held, pieces)
        moved = parent | {k: pieces[k] for k in FIXED}
        moved["shaft"] = place(parent["shaft"], 0, side * q["draw"], 50)
        moved["end"] = place(held["end"], 0, side * q["release" + str(d)], 0)
        clear, ckey = identify(files[b], moved)
        assert len(held) == 24 and len(clear) == 20
        path_check = verify_path(s, q, held)
        assert path_check[0] is None and path_check[1] >= 0.5 and path_check[2] == 0
        trial = {}
        if which == "first" and "tests" in j:
            assert meta["proof"] == j["initial"]
            trial = cases(j, i, q, held, s)
        rows.append(
            {
                "diameter": d,
                "freeSide": side,
                "work": hkey,
                "out": ckey,
                "bodies": [len(held), len(clear)],
                "contacts": 14,
                "beams": rays,
                "gap": s["path"]["gap"],
                "witnesses": trial,
            }
        )
    assert set(files) == expected
    return rows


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
            "short": ["end"],
            "tangent": ["margin"],
            "margin": ["margin"],
            "limit": [],
            "secondOnly": ["end"],
            "upper": ["bridge"],
            "top": ["axial"],
            "end": ["lift"],
            "tool": ["driver"],
            "changed": [],
        }
        assert set(j["tests"]) == set(expected)
        for key, faults in expected.items():
            p = j["tests"][key]
            assert signed(p["report"]) == p["fingerprint"]
            assert p["report"]["issues"] == faults and p["report"]["production"] is False
        assert (
            j["reuse"]["short"] == [32]
            and j["reuse"]["secondOnly"] == [20]
            and j["reuse"]["back"] == [20, 32]
        )
    elif "legacy" in j:
        assert j["unchanged"] == j["parent"]["sha256"] and j["legacy"] == "0.53.0"
        assert j["restarted"] and j["replayed"] and j["stale"] == 409
        assert (folder / "windows.zip").read_bytes() == (folder / "second.zip").read_bytes()
    else:
        assert j["reopened"] and [
            j[k] for k in ("firstContact", "witness", "restore", "withdraw")
        ] == [3, 4, 8, 7]
        assert j["cpu"] == (folder.name == "cpu")
        assert all(
            (folder / (name + ".png")).is_file()
            for name in ("work", "inside", "local", "adjusted", "width-320", "reopened", "history")
        )
    for i, k in enumerate(keys, 1):
        q = j[k]["form"]["spec"]
        assert j[k]["revision"] == i and q["style"] == "both" and q["bar"] == "off"
        assert [q[t] for t in ("size", "draw", "release20", "release32", "driver")] == (
            [6, 7, 9, 8, 10] if i == 2 else [8, 6, 8, 8, 10]
        )
    results = {k: package(folder / (k + ".zip"), j, k) for k in keys}
    for a, b in zip(results["first"], results["second"], strict=True):
        assert a["work"] != b["work"] and a["out"] != b["out"]
    if "third" in j:
        for a, c in zip(results["first"], results["third"], strict=True):
            assert a | {"witnesses": {}} == c
            trial = a["witnesses"]
            k = "short" if a["diameter"] == 20 else "secondOnly"
            assert trial[k] == [3, -3, 50.265482]
            if a["diameter"] == 20:
                assert (
                    trial["tangent"] == [6, 0, 0]
                    and trial["margin"] == [None, 0.4, 0]
                    and trial["limit"] == [None, 0.5, 0]
                )
    return results


def audit(root):
    checks = {k: inspect(root / k) for k in m.STUDIES}
    hashes = {
        p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.glob("*/*.zip"))
    }
    assert len(hashes) == 10 and len(set(hashes.values())) == 9
    assert {row["freeSide"] for row in checks["gl"]["first"]} == {-1, 1}
    return {"reports": checks, "archiveSha256": hashes}


def pressure(root):
    root = root / "step"
    results = {}
    for name in ("web", "transfer"):
        folder = root / name
        j = json.loads((folder / "journal.json").read_bytes())
        blocked = j["blocked"]
        r = blocked["report"]
        assert blocked["fingerprint"] == signed(r)
        assert r["issues"] == ["land", "fit"] and r["states"][0]["issues"] == []
        assert r["states"][1]["interface"]["pad"] is None
        assert r["states"][1]["work"]["issues"] == [["pad", "shaft", 0]]
        assert j["first"]["form"]["spec"] == r["spec"] | {"step32": True}
        assert j["first"]["form"]["base"] is None and j["first"]["revision"] == 1
        checked = {"first": package(folder / "first.zip", j, "first")}
        if name == "web":
            assert j["reopened"] and not j["cpu"]
            assert j["second"]["form"]["base"] == j["first"]["ref"] and j["second"]["revision"] == 2
            assert j["second"]["form"]["spec"] == j["first"]["form"]["spec"] | {
                "size": 6,
                "draw": 7,
                "release20": 9,
            }
            checked["second"] = package(folder / "second.zip", j, "second")
            for key in ("gap", "touch", "missing", "reduced", "history"):
                assert (folder / (key + ".png")).is_file()
        else:
            assert j["legacy"] == "0.53.0" and j["rejected"] == 409
            assert (folder / "first.zip").read_bytes() == (folder / "linux.zip").read_bytes()
        results[name] = checked
    hashes = {
        p.relative_to(root.parent).as_posix(): sha(p.read_bytes())
        for p in sorted(root.glob("*/*.zip"))
    }
    assert len(hashes) == 4 and len(set(hashes.values())) == 3
    assert results["web"]["first"] == results["transfer"]["first"]
    return {"reports": results, "archiveSha256": hashes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--pressure", action="store_true")
    args = parser.parse_args()
    print(json.dumps((pressure if args.pressure else audit)(args.root), indent=2, sort_keys=True))
