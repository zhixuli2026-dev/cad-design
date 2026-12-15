"""Recompute only the trusted M12 evidence shipped here, independently of the running app."""

import argparse
import json
from functools import lru_cache
from io import BytesIO
from math import pi, radians, sin, sqrt
from pathlib import Path
from zipfile import ZipFile

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer

from . import check_batch as upstream
from . import check_fence as fence
from . import check_retainer as tools
from .check_changeover import DATA, close, sha, signed
from .check_shaft import bounds, faces, inputs, move, read

ROOT = DATA / "v051"
FRAME = {
    "base": (-36, -24, 20, 0),
    "seat": (0, 14, 30, 0),
    "carrier": (39.75, -14, 30, 180),
    "head": (28, 0, 60, 90),
    "neighbor": (45, 0, 88, 90),
}
PINS = {
    "base": "1d40c536cea307c8355e2d8c32ef705d3d8d27264a8d86369343eaeeb8ae79d7",
    "carrier": "21ba0ddf6715ba95640527d015e008c5308b9fe133e17893b44e7db6f83fb397",
    "head": "7b7eddc9ef7469b0a35a2629c642d0ff662c746faee672989d7e511b70422d7a",
    "neighbor": "933294329ea26563bb7f6c71a102ba2183527c4a75811958337f6de9ddd29749",
    "seat-20": "1ed1c701366d09d5f087912159c506bbb170f7989e3d2d1e895698272afb5eb8",
    "seat-32": "58dee269c13725aeb972f39e21910337a2c0f95df2fc38385bc915e5b245ad54",
}
SEEDS = {
    "blank-seed.json": "d19c4a41a3d830e2c24f315642b6830e40f64856b0c81b9cb3347e5fe0745b47",
    "jaw-seed.json": "aff590782f277aa2e8ff3c39da355af97c60d26c46fcdee245bca151f95c973e",
    "screw-seed.json": "0db210c2cc8a719bdd665e95dc72aa36e813afcecf5a704756c1cef7f05de67e",
}


def almost(u, v):
    assert abs(u - v) < 0.00001, (u, v)


def solids(part):
    explorer = TopExp_Explorer(part, TopAbs_SOLID)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def stamp(body):
    assert BRepCheck_Analyzer(body).IsValid()
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(body, props)
    mass = props.Mass()
    center = props.CentreOfMass().Coord()
    BRepGProp.SurfaceProperties_s(body, props)
    return (*bounds(body), *center, mass, props.Mass())


@lru_cache(maxsize=40)
def one(data):
    part = read(data)
    assert len(list(solids(part))) == 1
    return part


def place(body, x, y, z, r=0):
    a, b = {0: (1, 0), 90: (0, 1), 180: (-1, 0)}[r]
    return move(body, a, -b, 0, x, b, a, 0, y, 0, 0, 1, z)


def native(data, param, v):
    tools.native(data, param, v)
    with ZipFile(BytesIO(data)) as f:
        doc = json.loads(f.read("document.json"))
    assert len([x for x in doc["params"] if not x["model"]]) == 1
    if param == "reach":
        assert any(x["model"] and x["expr"] == "reach" and x["name"] == "d3" for x in doc["params"])
    else:
        assert any(f.get("extent", {}).get("distance") == "stem" for f in doc["features"])
    return sha(json.dumps(doc, sort_keys=True).encode())


def driver(data, reach, radius):
    body = one(data)
    expected = 24 * (405 + 5 * reach) - 12 * pi * radius**2
    almost(fence.volume(body), expected)
    holes = []
    for f in faces(body):
        surface = BRepAdaptor_Surface(f)
        if surface.GetType() == GeomAbs_Cylinder:
            cyl = surface.Cylinder()
            almost(cyl.Radius(), radius)
            almost(abs(cyl.Axis().Direction().Z()), 1)
            almost(cyl.Location().Y(), 4.5)
            almost(bounds(f)[2], 0)
            almost(bounds(f)[5], 6)
            holes.append(round(cyl.Location().X(), 6))
    assert sorted(holes) == [6, 18]
    return body, expected


def frame(parts, pose, d):
    result = {}
    assert set(pose) == set(FRAME)
    for k, xyz in FRAME.items():
        s = pose[k]
        assert not s.get("rx") and not s.get("ry")
        assert (s["x"], s["y"], s["z"], s.get("rz", 0)) == xyz
        name = f"seat-{d}" if k == "seat" else k
        data = parts[f"frame/{name}.step"]
        assert sha(data) == PINS[name]
        result[k] = place(one(data), *xyz)
    return result


def assembled(files, payload, row):
    d = row["diameter"]
    setup = payload["configurations"][str(d)]
    r = row["axial"]["reach"]
    y = 12 - r
    z = (47.79 if d == 20 else 40.47) + d / (2 * sin(radians(55)))
    assert setup["seat"] == f"seat-{d}" and setup["stop"] == "stop-" + row["group"]
    assert setup["stopPlacement"] == {"rotateZ": 180, "translate": [12, -15, 11]}
    assert setup["screwPositions"] == [[-6, -19.5, 9], [6, -19.5, 9]]
    for a, b in zip(setup["nominalCenter"], [0, y, z], strict=True):
        close(a, b)
    folder = setup["stop"] + "/"
    jaw, net = driver(files[folder + "jaw.step"], r, 2.5)
    blank, gross = driver(files[folder + "blank.step"], r, 2.1)
    almost(gross - net, 12 * pi * (2.5**2 - 2.1**2))
    almost(bounds(blank)[4], 15 + r)
    doc = [native(files[folder + k + ".sc"], "reach", r) for k in ("blank", "jaw")]
    stem = one(files["screw.step"])
    almost(fence.volume(stem), 11 * pi * 2.5**2 + 128 * sqrt(3))
    bodies = frame(files, payload["frame"], d)
    bodies.update(
        jaw=place(jaw, 12, -15, 11, 180), A=place(stem, -6, -19.5, 9), B=place(stem, 6, -19.5, 9)
    )
    # Known study files have local centre (7,-4,46). Transform the original STEP itself.
    bodies["shaft"] = move(
        one(files[f"shaft-{d}.step"]), 1, 0, 0, -7, 0, 0, 1, y - 46, 0, -1, 0, z - 4
    )
    parts = list(solids(read(files[f"assembly-{d}.step"])))
    assert len(parts) == 9
    actual = [stamp(n) for n in parts]
    installed = {}
    for name, node in bodies.items():
        target = stamp(node)
        matches = [
            k
            for k, s in enumerate(actual)
            if all(abs(a - b) < 1e-4 for a, b in zip(target, s, strict=True))
        ]
        assert len(matches) == 1, (d, name, matches)
        installed[name] = parts[matches[0]]
    tests = [
        ("shaft", "jaw"),
        ("seat", "shaft"),
        ("jaw", "base"),
        ("A", "jaw"),
        ("B", "jaw"),
        ("A", "base"),
        ("B", "base"),
    ]
    for a, b in tests:
        almost(fence.distance(installed[a], installed[b]), 0)
        almost(fence.overlap(installed[a], installed[b]), 0)
    check = row["checks"]
    almost(net, check["installed"]["jaw"]["volume"])
    almost(gross, check["pilot"]["volume"])
    assert check["installed"]["basePatches"] == [216, 240]
    assert [s["xyz"] for s in check["installed"]["screws"]] == setup["screwPositions"]
    for s in check["installed"]["screws"]:
        almost(s["area"], pi * 2.5**2)
    return {
        "solids": len(parts),
        "bodyAndPosition": signed(sorted([[round(v, 4) for v in a] for a in actual])),
        "native": doc,
        "stopVolume": round(net, 6),
        "contactPairs": len(tests),
    }


PENDING = [
    "workpiece-restraint",
    "socket-spec",
    "thread-strength",
    "full-change-path",
    "seat-fastening",
    "material",
    "calibration",
    "metrology-release",
    "production-release",
]


def inspect_state(s, row, group, q, review, raw):
    d = row["diameter"]
    assert s["seatStep"] == row["seatStep"] == PINS[f"seat-{d}"]
    assert (s["startY"], s["startSlack"]) == (row["midY"], row["slack"])
    a = s["axial"]
    reach = group["value"]
    req = a["request"]
    spec = review["query"]
    assert req["access"] == "both" and req["budget"] == review["budget"]
    assert req["reach"] == a["reach"] == reach and a["target"] == row["land"]
    assert req["trial"] == {
        "source": review["source"],
        "sha256": sha(raw),
        "basis": row["basis"],
        "diameter": d,
        "target": row["land"]["key"],
        "datumKey": row["end"]["key"],
        "offset": 0,
        "pitch": 22,
        "microns": spec["microns"],
        "screen": False,
        "mode": "extend",
        "delta": spec["extension"],
    }
    assert a["issues"] == (["range"] if d == 20 and spec["extension"] == 0 else [])
    assert a["provisional"] is True and a["selected"] == 0
    end = a["options"][0]
    assert req["end"] == row["end"]["key"] and end["end"] == row["end"]
    _, _, _, lands = inputs(d, sha(raw), raw)
    name = row["land"]["name"]
    idx = int(name[1:]) - 1
    bounds = fence.envelope(tuple(lands), idx, -1, upstream.TOL)
    lo = max(v[0] for v in bounds.values())
    hi = min(v[1] for v in bounds.values())
    assert end["window"] == [lo, hi] and end["limits"] == row["limits"]
    y = 12 - reach
    close(a["position"], y)
    close(a["slack"], min(y - lo, hi - y))
    assert a["slack"] >= 0
    for i, (p, k) in enumerate(zip(a["poses"], [0, -1, 1, 1], strict=True)):
        assert fence.witness(p, req, lands, idx, -1, reach, k, i == 3) == 0
        assert all(ray["hit"] == "target" for ray in p["rays"])
    w = s["joint"]
    assert w["request"]["parent"] == {"expected": signed(a), "request": req}
    assert w["request"]["setup"] == {
        "advance": 3,
        "diameter": q["tool"],
        "drive": q["mode"],
        "drop": 33,
        "length": 11,
        "relief": 0.6,
        "setback": 12,
        "spread": 200,
        "thread": True,
    }
    tools.verify(w, local=(raw, name, reach))
    c = s["checks"]
    almost(c["pilot"]["endArea"], fence.end_area(lands[0][2] / 2, a["poses"][0]["z"]))
    assert c["endContact"] == {"boxOverlap": True, "gap": 0, "status": "contact", "volume": 0}
    blocked = q["mode"] == "together" and q["tool"] == 13
    assert w["issues"] == (["adjacent"] if blocked else [])
    if blocked:
        assert c["tools"] == {
            "gap": 0,
            "status": "interference",
            "volume": tools.collisions()["twoSockets"],
            "boxOverlap": True,
        }
        assert c["installed"] is None
    else:
        gap = 12 - q["tool"] / 2 - (q["tool"] / 2 if q["mode"] == "together" else 8 / sqrt(3))
        assert gap >= 0.5 and c["tools"] == {
            "gap": round(gap, 6),
            "status": "separate",
            "volume": 0,
            "boxOverlap": False,
        }
        assert c["installed"]["threadRepresentation"] == "nominal-cylinders"
        for item in c["installed"]["screws"]:
            almost(item["toolToNeighbor"], gap)
    return {
        "reach": reach,
        "y": round(y, 6),
        "slack": round(a["slack"], 6),
        "land": name,
        "issues": a["issues"],
    }


def check(proof, review, material):
    r = proof["report"]
    q = r["spec"]
    assert signed(r) == proof["fingerprint"]
    assert r["format"] == "cad-design/M12-assembly-1" and r["engine"] == "0.62.0"
    assert r["seeds"] == SEEDS
    assert r["provisional"] is True and r["production"] is False and r["pending"] == PENDING
    assert (
        q["review"] == review["ref"]
        and q["mode"] in ("separate", "together")
        and q["tool"] in (11.5, 13)
    )
    assert r["origin"] == review["proof"]["fingerprint"]
    base = review["proof"]["report"]
    d = base["decision"]
    assert r["head"] == d and d["outcome"] in ("range", "conditional")
    blocked = q["mode"] == "together" and q["tool"] == 13
    assert r["mechanical"] == ("blocked" if blocked else "checked")
    common = d["stop"] == "shared"
    assert common or d["stop"] == "separate"
    assert r["inventory"] == {
        "common": ["base", "carrier", "head", "neighbor"] + (["stop-common"] if common else []),
        "exchange": ["seat-20", "seat-32"] + ([] if common else ["stop-20", "stop-32"]),
        "perStop": {"jaw": 1, "screw": 2},
        "screwCount": 2 if common else 4,
        "inactive": ["blank", "tool"],
        "external": ["head", "neighbor", "shaft"],
    }
    groups = r["groups"]
    assert set(groups) == ({"common"} if common else {"20", "32"})
    assert not q["drives"] or q["drives"].keys() == groups.keys()
    rows = {}
    for s, row in zip(r["states"], base["states"], strict=True):
        size = row["diameter"]
        key = "common" if common else str(size)
        limits = d["intersection"] if common else row["limits"]
        assert s["group"] == key and s["diameter"] == size
        g = groups[key]
        v = q["drives"].get(key, row["reach"])
        assert limits[0] <= v <= limits[1]
        assert g == {
            "limits": limits,
            "start": row["reach"],
            "uses": [20, 32] if common else [size],
            "value": v,
            "frozen": False,
        }
        rows[str(size)] = inspect_state(s, row, g, q, base, material[size])
    assert set(rows) == {"20", "32"}
    return rows


def package(path, record, source):
    buf = path.read_bytes()
    assert sha(buf) == record["sha256"]
    with ZipFile(BytesIO(buf)) as z:
        files = {k: z.read(k) for k in z.namelist()}
        assert len(files) == len(z.namelist())
    assert files.pop("sha256.txt").decode() == "".join(
        f"{sha(files[k])}  {k}\n" for k in sorted(files) if k != "sha256.txt"
    )
    p = json.loads(files["assembly.json"])
    review = json.loads(files["review.json"])
    assert review == dict(
        review=source["ref"], **{k: source[k] for k in ("series", "revision", "form", "proof")}
    )
    assert (
        review["form"]["operation"] == source["ref"]["id"] and review["form"]["decision"] == "study"
    )
    assert review["form"]["expected"] == source["proof"]["fingerprint"]
    assert review["form"]["confirm"] == source["proof"]["confirm"]
    assert review["form"]["query"] == source["proof"]["report"]["query"]
    parts = {d: files[f"shaft-{d}.step"] for d in (20, 32)}
    upstream.verify(source["proof"], parts)
    form = p["save"]
    proof = p["proof"]
    assert p["revision"] == record["revision"] and form == record["form"]
    assert form["expected"] == proof["fingerprint"] and form["operation"] == record["ref"]["id"]
    r = proof["report"]
    assert r["spec"] == form["spec"] and r["mechanical"] == "checked"
    assert "禁止据此放行生产" in files["readme.txt"].decode()
    names = {
        "assembly-20.step",
        "assembly-32.step",
        "assembly.json",
        "readme.txt",
        "review.json",
        "shaft-20.step",
        "shaft-32.step",
        "screw.sc",
        "screw.step",
        *SEEDS,
    }
    names.update(f"frame/{f}.step" for f in PINS)
    names.update(
        f"stop-{key}/{k}.{ext}"
        for key in r["groups"]
        for k in ("blank", "jaw")
        for ext in ("sc", "step")
    )
    assert files.keys() == names and set(p["configurations"]) == {"20", "32"}
    for k, pin in SEEDS.items():
        assert sha(files[k]) == pin
    native(files["screw.sc"], "stem", 11)
    result = check(proof, source, parts)
    for s in r["states"]:
        result[str(s["diameter"])].update(assembled(files, p, s))
    return result, parts


def inspect(folder):
    label = folder.name
    j = json.loads((folder / "journal.json").read_bytes())
    first, second = j["first"], j["second"]
    assert first["revision"] == 1 and first["form"]["base"] is None
    assert second["revision"] == 2 and second["form"]["base"] == first["ref"]
    assert first["ref"] != second["ref"] and first["sha256"] != second["sha256"]
    edition, parts = package(folder / "first.zip", first, j["original"])
    changed, parts2 = package(folder / "second.zip", second, j["original"])
    assert parts == parts2
    row = {"first": edition, "second": changed}
    if label == "gl":
        assert edition["32"] == changed["32"]
        assert (edition["20"]["reach"], changed["20"]["reach"]) == (16.925, 16.75)
    else:
        for d in ("20", "32"):
            assert (edition[d]["reach"], changed[d]["reach"]) == (6.675, 7)
            almost(changed[d]["stopVolume"] - edition[d]["stopVolume"], 39)
            assert changed[d]["bodyAndPosition"] != edition[d]["bodyAndPosition"]
    if label in ("service", "transfer"):
        assert j["stale"] == 409 and j["replayed"] and j["identical"]
        assert j["previous"] == {**first, "latest": {**second["ref"], "revision": 2}}
    else:
        assert j["reopened"] and j["cpu"] == (label == "cpu") and j["clicks"]["assembly"] == 1
    if label == "transfer":
        assert j["legacy"] == "0.50.0" and j["restarted"] and len(j["reviewSha256"]) == 64
        assert (folder / "windows.zip").read_bytes() == (folder / "second.zip").read_bytes()
    if label == "service":
        last = j["third"]
        assert last["form"]["base"] == second["ref"] and last["revision"] == 3
        assert first["form"]["expected"] == last["form"]["expected"]
        row["third"], again = package(folder / "third.zip", last, j["original"])
        assert again == parts and row["third"] == edition
        for k in ("blocked", "limit"):
            assert check(j[k], j["original"], parts) == {
                d: {a: v for a, v in s.items() if a in {"reach", "y", "slack", "land", "issues"}}
                for d, s in edition.items()
            }
            row[k] = j[k]["report"]["states"][0]["checks"]["tools"]
        assert row["blocked"]["volume"] > 40 and row["limit"]["gap"] == 0.5
        new = j["replacement"]
        assert j["split"]["revision"] == 1 and new["revision"] == 2
        assert j["original"]["ref"] == new["form"]["base"]
        row["split"], swapped = package(folder / "split.zip", j["split"], new)
        before = check(j["separate"], new, swapped)
        assert before["20"]["reach"] == 16.925 and row["split"]["20"]["reach"] == 16.75
        assert swapped[20] != parts[20] and swapped[32] == parts[32]
        assert row["split"]["32"] == edition["32"]
    return row


def audit(root):
    results = {label: inspect(root / label) for label in ("service", "cpu", "gl", "transfer")}
    s = results["service"]
    for k in ("first", "second"):
        assert results["cpu"][k] == results["transfer"][k] == s[k]
    assert results["gl"]["second"] == s["split"]
    archives = {
        p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.glob("*/*.zip"))
    }
    assert len(archives) == 11 and len(set(archives.values())) == 10
    return {
        "versions": results,
        "archiveSha256": archives,
        "distinctPackages": 10,
        "workingAssemblies": 20,
        "nominalSolids": 180,
        "contactPairs": 140,
    }


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("folder", type=Path, nargs="?", default=ROOT)
    data = audit(arg.parse_args().folder)
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
