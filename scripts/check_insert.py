"""Remeasure the bundled, trusted pilot files offline. No running app or database required."""

import argparse
import json
from io import BytesIO
from itertools import product
from math import hypot, radians, sqrt, tan
from pathlib import Path
from zipfile import ZipFile

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt

from . import check_mounting as m
from .check_shaft import faces, first

ROOT = m.DATA / "v058"
SERIES = ["first", "manual", "return"]
CHANGES = {"pad", "seat", "shaft"}


def near(a, b, eps=1e-6):
    assert abs(a - b) < eps, (a, b)


def extent(values):
    return min(values), max(values)


def grid(g):
    # Use a flank slope in assembly XZ and a three-level grid, not the service's corner solver.
    heights, contacts, readings = [], [], []
    for d, a, h, t in product((-1, 0, 1), repeat=4):
        radius = 16 + d * 0.05
        slope = tan(radians(30 + a * 0.02))
        scale = hypot(1, slope)
        z = g["height"] + h * 0.032 + radius * scale
        x = radius * slope / scale
        hit = sqrt((radius - 63 + z) * (radius + 63 - z))
        heights.append(z)
        contacts.append(x)
        readings.append(22 - hit + t * 0.1)
    c = g["chain"]
    assert c["axisOk"] and c["rootUm"] == 32 and c["corners"] == 16
    for key, values in (("heights", heights), ("contacts", contacts), ("interval", readings)):
        for a, b in zip(c[key], extent(values), strict=True):
            near(a, b)
    near(c["seatMargin"], min(min(contacts) - 5.5, 12 - max(contacts)))
    near(c["axisMargin"], min(min(heights) - 59.9, 60.1 - max(heights)))
    assert c["seatMargin"] > 0 and c["axisMargin"] > 0
    return heights[40]


def support(local, g):
    assert g["origin"] == [0, 14, 30] and g["angle"] == 120
    seat = m.place(local, 0, 14, 30)
    holes, flanks = [], []
    for face in faces(seat):
        a = BRepAdaptor_Surface(face)
        x, y, z, X, Y, Z = m.bounds(face)
        if a.GetType() == GeomAbs_Cylinder:
            b = a.Cylinder()
            near(abs(b.Axis().Direction().Z()), 1)
            holes.append([*b.Location().Coord()[:2], 2 * b.Radius(), z, Z])
        if a.GetType() == GeomAbs_Plane:
            normal = a.Plane().Axis().Direction()
            if 0.01 < abs(normal.Z()) < 0.99:
                slope = -normal.X() / normal.Z()
                near(normal.Y(), 0)
                near(abs(slope), 1 / sqrt(3))
                near(z - slope * (x if slope > 0 else X), g["height"])
                near(Y - y, 28)
                flanks.append(sorted([abs(x), abs(X)]))
    assert len(flanks) == 2 and len(holes) == 2
    for flank in flanks:
        m.near(flank, [2, 14])
    for i, x in enumerate([-23, 23]):
        m.near(sorted(holes)[i], [x, 0, 6.6, 30, 36])
        m.near(sorted(holes)[i], g["bores"][i])
    return seat


def bodies(raw, stats):
    parts = list(m.solids(m.read(raw)))
    assert len(parts) == len(stats) == 24
    found = {}
    for body in parts:
        v = m.stamp(body)
        dims = (*v[:6], v[-2])
        matches = [
            key
            for key, row in stats.items()
            if max(abs(a - b) for a, b in zip(dims, row, strict=True)) < 1e-4
        ]
        assert len(matches) == 1 and matches[0] not in found
        found[matches[0]] = body
    return found


def witness(shaft, obstacle, z):
    assert obstacle["box"] == [-2, 5.75, 86, 2, 6.25, 88]
    box = BRepPrimAPI_MakeBox(gp_Pnt(-2, 5.75, 86), gp_Pnt(2, 6.25, 88)).Shape()
    entry = 86 - z - 16
    near(obstacle["first"], entry)
    for key, lift in (("start", 2), ("entry", entry), ("mid", entry + 1), ("end", 50)):
        part = m.place(shaft, 0, 6, lift)
        row = obstacle[key]
        gap, vol = m.distance(part, box), m.overlap(part, box)
        near(row["gap"], gap, 1e-5)
        near(row["volume"], vol, 1e-5)
        if key == "mid":
            assert vol > 1.9
        elif key != "entry":
            assert gap > 0.5 and vol == 0
        else:
            near(gap, 0)
            near(vol, 0)


def assembly(files, holding, g, obstacle):
    assert g["issues"] == [] and g["obstacle"] is None
    assert g["trail"]["first"] is None and g["mount"]["first"] is None
    assert not g["work"]["issues"] and not g["locators"]["axialFitConfirmed"]
    assert (g["datum"], g["land"], g["side"]) == ("F1", "L2", 1)
    assert g["changed"] == sorted(CHANGES)
    for k in ("held-20.step", "clear-20.step"):
        assert files[k] == holding[k]
    assert g["small"] == m.sha(holding["held-20.step"])
    assert g["station"] == m.sha(holding["held-32.step"])
    old = bodies(holding["held-32.step"], g["prior"])
    placed = bodies(files["held-32.step"], g["bodies"])
    assert old.keys() == placed.keys()
    measured = {
        k
        for k, v in placed.items()
        if max(abs(a - b) for a, b in zip(m.stamp(v), m.stamp(old[k]), strict=True)) > 1e-4
    }
    assert measured == CHANGES
    seat = support(m.one(files["seat-32.step"]), g)
    m.near(m.stamp(placed["seat"]), m.stamp(seat))
    assert abs(m.volume(seat) - m.volume(old["seat"])) > 1
    z = grid(g)
    shaft = placed["shaft"]
    near((m.bounds(shaft)[2] + m.bounds(shaft)[5]) / 2, z)
    near(g["oldZ"], 40.47 + 16 * hypot(1, tan(radians(35))))
    near(g["shiftZ"], z - g["oldZ"])
    for key in ("shaft", "pad"):
        m.near(m.stamp(placed[key]), m.stamp(m.place(old[key], 0, 0, z - g["oldZ"])))
    for a, b in (
        ("seat", "shaft"),
        ("seat", "base"),
        ("seat", "yoke"),
        ("pad", "shaft"),
        ("end", "shaft"),
    ):
        near(m.distance(placed[a], placed[b]), 0)
        near(m.overlap(placed[a], placed[b]), 0)
    near(m.distance(seat, placed["jaw"]), 1)
    for i, row in enumerate(g["lines"]):
        ray = gp_Lin(gp_Pnt(22, 2 * i, 63), gp_Dir(-1, 0, 0))
        length, _ = first(shaft, ray)
        near(length, 22 - sqrt(16**2 - (63 - z) ** 2))
        m.near(row["point"], [22 - length, 2 * i, 63])
        near(
            row["original"],
            min(
                g["chain"]["interval"][0] - (3 if i == 0 else 6),
                (7 if i == 0 else 10) - g["chain"]["interval"][1],
            ),
        )
    assert [x["code"] for x in g["lines"]] == ["P01", "P02"]
    out = {k: v for k, v in placed.items() if k not in ("bridge", "pad", "cap0", "cap1")}
    out.update(end=m.place(out["end"], 0, 8, 0), shaft=m.place(shaft, 0, 6, 50))
    _, digest = m.identify(files["clear-32.step"], out)
    if obstacle:
        witness(shaft, obstacle, z)
    return {
        "axisZ": round(z, 7),
        "marginUm": round(g["chain"]["axisMargin"] * 1000, 4),
        "protected": len(placed) - len(measured),
        "exit": digest,
    }


def lineage(files, doc):
    proof = doc["proof"]
    r = proof["report"]
    trial = r["trial"]
    save = doc["save"]
    commission = doc["commission"]
    assert commission["form"]["choice"] == "exchange"
    assert commission["review"]["id"] == r["series"] == doc["project"]["series"]
    assert r["format"] == "cad-design/M12-rebuild-1"
    assert r["production"] is r["quantityApproved"] is False
    assert proof["fingerprint"] == m.signed(r) == save["expected"]
    assert trial == save["trial"] and save["note"].strip() and save["confirm"]
    assert trial["authorization"] == "allow-split" and not trial["obstacle"]
    policy = r["policy"]
    assert not policy["common"] and policy["concept"] and not policy["approvedForProduction"]
    assert trial["notice"] == policy["notice"] and trial["height"] == r["geometry"]["height"]
    assert policy["grid"] == [41.52, 41.53] and trial["height"] in policy["grid"]
    near(policy["fixedMargin"], -5.644013937)
    assert policy["original"]["axisMargin"] < 0
    assert m.sha(files["impact.zip"]) == r["source"]
    chain = {}
    nested = files
    for key, name in (
        ("impact", "impact"),
        ("source", "metrology"),
        ("holding", "holding"),
        ("mounting", "mounting"),
        ("mechanism", "review"),
    ):
        raw = nested[key + ".zip"]
        nested = m.unpack(raw, m.sha(raw))
        info = json.loads(nested[name + ".json"])
        p = info.get("proof") or info["analysis"]
        assert (
            (info.get("save") or info["form"])["expected"]
            == p["fingerprint"]
            == m.signed(p["report"])
        )
        chain[key] = info
        if key == "holding":
            holding = nested
    impact = chain["impact"]
    analysis = impact["analysis"]["report"]
    assert impact["record"]["ref"] == policy["reference"] == impact["form"]["query"]["meter"]
    assert impact["form"]["operation"] == trial["notice"]["id"] and analysis["kind"] == "root"
    assert analysis["hardpoints"] == {"common": False, "fixed": True}
    assert not analysis["modifiedBodies"] and not analysis["production"]
    original = chain["source"]["save"]["spec"]
    assert original["root20"] == original["root32"] == 30
    assert analysis["after"]["report"]["spec"] == original | {"root32": 32}
    assert chain["mechanism"]["review"] == commission["review"]
    with ZipFile(BytesIO(files["seat-32.sc"])) as z:
        native = json.loads(z.read("document.json"))
        assert native["features"][0]["name"] == "V_section"
    profile = json.loads(files["profile.json"])["commands"][2]["params"]
    assert profile["closed"]
    x, z = profile["points"][6]
    near(30 - z - x / sqrt(3), trial["height"])
    return holding


def inspect(folder):
    journal = json.loads((folder / "journal.json").read_bytes())
    assert journal["priorUnchanged"]
    obstacle = None
    if folder.name == "service":
        assert journal["replay"] and journal["stale"] == 409
        b = journal["blocked"]
        assert b["fingerprint"] == m.signed(b["report"])
        blocked = b["report"]["geometry"]
        assert blocked["issues"] == ["exit"] and b["report"]["trial"]["obstacle"]
        obstacle = blocked["obstacle"]
        ids = [item["ref"]["id"] for item in journal["records"]]
        series = journal["context"]["series"]
    else:
        ids = journal["ids"]
        series = journal["series"]
        if folder.name == "transfer":
            assert all(journal[k] for k in ("restarted", "sameBytes", "replay", "sharedStorage"))
            assert journal["stale"] == 409
        else:
            assert journal["cpu"] == (folder.name == "cpu")
    assert len(set(ids)) == len(ids) == 3
    results = {}
    snapshots = []
    sources = set()
    for i, name in enumerate(SERIES):
        raw = (folder / (name + ".zip")).read_bytes()
        sha = m.sha(raw)
        files = m.unpack(raw, sha)
        doc = json.loads(files["rebuild.json"])
        form = doc["save"]
        assert form["operation"] == ids[i] and doc["revision"] == i + 1
        base = form["trial"]["base"]
        assert base["id"] == ids[i - 1] if i else base is None
        if folder.name == "service":
            row = journal["records"][i]
            assert row["sha256"] == sha and row["form"] == form
            assert base == (journal["records"][i - 1]["ref"] if i else None)
        held = lineage(files, doc)
        report = doc["proof"]["report"]
        assert report["series"] == series
        sources.add(report["source"])
        geometry = report["geometry"]
        assert geometry["height"] == (41.53 if i == 1 else 41.52)
        check = assembly(files, held, geometry, obstacle if not i else None)
        results[name] = dict(check, sha256=sha)
        snapshots.append(geometry)
    assert len(sources) == 1 and snapshots[0] == snapshots[2] != snapshots[1]
    near(results["manual"]["axisZ"] - results["first"]["axisZ"], 0.01)
    return results


def audit(root):
    return {name: inspect(root / name) for name in m.STUDIES}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=ROOT)
    args = parser.parse_args()
    print(json.dumps(audit(args.root), indent=2))
