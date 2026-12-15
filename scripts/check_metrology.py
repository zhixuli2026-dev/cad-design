"""Audit trusted metrology archives offline using the issued hardware and an independent grid."""

import argparse
import csv
import json
from io import StringIO
from itertools import pairwise, product
from math import ceil, floor, hypot, radians, sqrt, tan
from pathlib import Path
from tempfile import TemporaryDirectory

from . import check_holding as h

ROOT = h.ROOT.parent / "v055"
PENDING = [
    "measurand",
    "calibration",
    "uncertainty",
    "method",
    "repeatability",
    "compliance",
    "surface",
    "limits",
    "release",
]
CODES = ["P01", "P02"]


def near(a, b):
    assert abs(a - b) < 1e-9, (a, b)


def compare(left, right):
    for a, b in zip(left, right, strict=True):
        near(a, b)


def case(d, delta, shift):
    # Lay out the tangent using the slope dz/dx of the supporting flank.
    dd, angle, height, bias = shift
    r = d / 2 + 0.05 * dd
    a = 55 + angle * 0.02
    root = (47.79 if d == 20 else 40.47) + delta * height / 1000
    slope = 1 / tan(radians(a))
    z = root + r * hypot(1, slope)
    x = r * slope / hypot(1, slope)
    y = 63 - z
    assert 0 < y < r
    hit = sqrt((r + y) * (r - y))
    near(hypot(x, z - (root + x * slope)), r)
    move = 0.1 * bias
    return (2 * r, a, root, z, x, hit, move, 22 - hit, 22 - hit + move)


def grid(bounds, d, um):
    trials = {a: case(d, um, a) for a in product((-1, 0, 1), repeat=4)}
    assert len(trials) == 81 and bounds["corners"] == 16 and bounds["rootUm"] == um
    values = list(trials.values())

    def edges(i):
        row = [t[i] for t in values]
        return [min(row), max(row)]

    lo, hi = edges(3)
    left, right = edges(4)
    lower = lo - 59.9
    upper = 60.1 - hi
    seat = min(left - 5.5, 12 - right)
    near(bounds["axisMargin"], min(lower, upper))
    near(bounds["seatMargin"], seat)
    compare(bounds["heights"], [lo, hi])
    compare(bounds["contacts"], [left, right])
    compare(bounds["interval"], edges(-1))
    assert bounds["critical"] == ("far" if lower <= upper else "near")
    assert bounds["axisOk"] == (min(lower, upper, seat) > 1e-11)
    assert bounds["limitUm"] == max(
        i for i in range(61) if min(lower, upper) + (um - i) / 1000 > 1e-11
    )
    nom = (0, 0, 0, 0)
    keys = {
        "nominal": nom,
        "near": min(trials, key=lambda x: trials[x][-1]),
        "far": max(trials, key=lambda x: trials[x][-1]),
    }
    assert set(bounds["poses"]) == set(keys)
    for label, flags in keys.items():
        pose = bounds["poses"][label]
        compare(
            [
                pose[k]
                for k in ("d", "beta", "root", "z", "x", "hitX", "offset", "physical", "reading")
            ],
            trials[flags],
        )
        if label != "nominal":
            readings = [trials[flags[:i] + nom[i:]][-1] for i in range(5)]
            compare(pose["contributions"], [b - a for a, b in pairwise(readings)])
    return {k: trials[v] for k, v in keys.items()}


def classification(value):
    if abs(value) <= 0.000001:
        return "edge"
    return "outside" if value < 0 else "inside"


def margins(entry, points, span, extra):
    a, b = span
    centre = points["nominal"][-1]
    for name in ("full", "net", "nominal"):
        padding = extra if name == "net" else 0
        lo = centre if name == "nominal" else min(v[-1] for v in points.values())
        hi = centre if name == "nominal" else max(v[-1] for v in points.values())
        offsets = [lo - a - padding, b - hi - padding]
        result = entry[name]
        near(result["margin"], min(offsets))
        assert result["side"] == ("near" if offsets[0] < offsets[1] else "far")
        assert result["state"] == classification(min(offsets))
        if name == "net":
            compare(entry["sides"], offsets)
    return entry["net"]["margin"]


def check_line(line, held, base, original, current, window, pad):
    assert line["code"] == held["code"] == base["code"]
    assert (
        line["origin"]
        == held["origin"]
        == base["origin"]
        == [22, 2 * CODES.index(line["code"]), 63]
    )
    assert (
        line["point"] == base["point"]
        and line["window"] == base["window"]
        and line["trial"] == base["trial"]
    )
    assert line["gap"] == held["gap"] >= 0.5 and line["nearest"] == held["nearest"]
    assert line["edgeMargin"] == base["edgeMargin"] > 0
    compare(line["point"], [current["nominal"][5], line["origin"][1], 63])
    compare(line["point"], held["point"])
    near(line["length"], current["nominal"][-1])
    compare(line["distance"], [original["near"][-1], original["far"][-1]])
    assert line["test"] == [window["near"], window["far"]]
    margins(line["fixed"], original, line["window"], 0)
    margins(line["upstream"], original, line["trial"], 0)
    margins(line["originalTolerance"], original, line["test"], pad)
    return margins(line["candidate"], current, line["test"], pad)


def check_proof(p, j, held):
    r = p["report"]
    assert h.signed(r) == p["fingerprint"] and r["format"] == "cad-design/M12-metrology-1"
    assert r["pending"] == PENDING and r["qualified"] is False and r["production"] is False
    reference = j["review"]["proof"]["report"]
    assert (
        h.signed(reference)
        == j["review"]["proof"]["fingerprint"]
        == j["review"]["form"]["expected"]
    )
    source, query, q = r["source"], reference["query"], r["spec"]
    master = json.loads(held["holding.json"])["proof"]["report"]
    assert source["meter"] == reference["decision"]["range"] == master["meter"]
    assert (
        source["revision"] == j["parent"]["revision"] and source["sha256"] == j["parent"]["sha256"]
    )
    assert (
        source["hold"] == q["hold"] == j["parent"]["ref"] and source["mount"] == j["mount"]["ref"]
    )
    assert source["mechanism"] == j["mechanical"]["ref"] and source["review"] == j["review"]["ref"]
    root = source["root"]
    assert root == query["microns"] and source["pitch"] == query["pitch"]
    assert [s["diameter"] for s in r["states"]] == [20, 32]
    pad = q["reserve"]
    rows = []
    cells = []
    offsets = []
    original_ok = True
    changed = []
    for s in r["states"]:
        d = s["diameter"]
        step = held[f"held-{d}.step"]
        assert s["heldSha256"] == h.sha(step)
        part = next(x for x in master["states"] if x["diameter"] == d)
        first = next(x for x in reference["states"] if x["diameter"] == d)
        assert s["land"] == first["land"]["name"] and s["datum"] == first["end"]["name"]
        for k in ("land", "side", "pad", "datum"):
            assert s[k] == part["interface"][k]
        assert (
            s["angle"] == 110 and s["height"] == (47.79 if d == 20 else 40.47) and s["mount"] == 0.1
        )
        delta = q["root" + str(d)]
        if delta != root:
            changed.append(d)
        original = grid(s["original"], d, root)
        current = grid(s["chain"], d, delta)
        assert [v["code"] for v in s["lines"]] == CODES
        for i, line in enumerate(s["lines"]):
            key = line["code"]
            margin = check_line(
                line,
                part["work"]["beams"][i],
                first["beams"][i],
                original,
                current,
                q[key.lower()],
                pad,
            )
            cells.append((margin, d, key, line["candidate"]["net"]["side"]))
            original_ok &= line["originalTolerance"]["net"]["state"] == "inside"
            lo, hi = line["window"]
            assert [lo, hi] == ([3, 7] if i == 0 else [6, 10])
            offsets.append((current["far"][-1] + pad - hi, current["near"][-1] - pad - lo))
            a, b = line["test"]
            for pose, values in current.items():
                diameter, angle, height, z, _, x, bias, _, reading = values
                rows.append(
                    [
                        str(d),
                        key,
                        pose,
                        diameter,
                        angle,
                        height,
                        z,
                        x,
                        2 * i,
                        bias,
                        reading,
                        a,
                        b,
                        pad,
                        min(reading - a, b - reading) - pad,
                    ]
                )
    limits = [max(a for a, _ in offsets), min(b for _, b in offsets)]
    compare(r["shift"], limits)
    assert r["shiftFits"] == (limits[0] + 2e-6 < limits[1])
    assert r["modified"] == changed and original_ok == r["originalFits"]
    best, d, k, pose = min(cells, key=lambda x: x[0])
    near(best, r["margin"])
    assert classification(best) == r["coverage"]
    ok = all(v["chain"]["axisOk"] for v in r["states"])
    assert ok == r["axisOk"] and r["distanceOnly"] == (ok and best > 1e-6)
    if not ok:
        b = min(r["states"], key=lambda s: s["chain"]["axisMargin"])
        d, k, pose = b["diameter"], "P01", b["chain"]["critical"]
    assert r["selected"] == {
        "diameter": d,
        "code": k,
        "pose": pose,
        "kind": "distance" if ok else "height",
    }
    for i, offer in enumerate(r["recommend"]):
        assert offer["code"] == CODES[i]
        for key, name in [("chain", "span"), ("original", "unchanged")]:
            distances = [n for s in r["states"] for n in s[key]["interval"]]
            near_end, far_end = r["states"][0]["lines"][i]["window"]
            assert offer[name] == [
                min(near_end, floor(1000 * (min(distances) - pad) - 0.002) / 1000),
                max(far_end, ceil(1000 * (max(distances) + pad) + 0.002) / 1000),
            ]
    assert len(r["recommend"]) == 2
    return rows


def check_csv(raw, expected):
    lines = list(csv.reader(StringIO(raw.decode())))
    assert len(lines) == 13
    assert lines[0] == [
        "diameter",
        "ray",
        "pose",
        "diameter_mm",
        "half_angle_deg",
        "root_mm",
        "centre_z",
        "hit_x",
        "ray_y",
        "head_allowance",
        "reading",
        "near",
        "far",
        "reserve",
        "net_margin",
    ]
    for a, b in zip(lines[1:], expected, strict=True):
        assert a[:3] == b[:3]
        compare(map(float, a[3:]), b[3:])


def basis(j, raw):
    # Re-open real placed bodies and check work contacts, free ends, ray clearance and identity.
    stamp = {
        "parent": j["mount"],
        "mechanical": j["mechanical"],
        "review": j["review"],
        "first": j["parent"],
    }
    with TemporaryDirectory(prefix="range-basis-") as d:
        path = Path(d) / "holding.zip"
        path.write_bytes(raw)
        return h.package(path, stamp, "first")


def edition(raw, j, k, original):
    rec = j[k]
    files = h.unpack(raw, rec["sha256"])
    assert set(files) == {"holding.zip", "metrology.json", "readme.txt", "limits.csv"}
    assert files["holding.zip"] == original
    text = files["readme.txt"].decode()
    assert "量测组未签认" in text and "禁止据此放行生产" in text
    doc = json.loads(files["metrology.json"])
    assert doc["revision"] == rec["revision"] and doc["save"] == rec["form"]
    assert rec["ref"]["id"] == doc["save"]["operation"] and doc["save"]["note"] in text
    p = doc["proof"]
    assert (
        doc["save"]["spec"] == p["report"]["spec"] and p["fingerprint"] == doc["save"]["expected"]
    )
    held = h.unpack(original, j["parent"]["sha256"])
    rows = check_proof(p, j, held)
    check_csv(files["limits.csv"], rows)
    return p


def inspect(folder):
    j = json.loads((folder / "journal.json").read_bytes())
    keys = ["first", "second"] + (["third"] if "third" in j else [])
    original = h.unpack((folder / "first.zip").read_bytes(), j["first"]["sha256"])["holding.zip"]
    held = h.unpack(original, j["parent"]["sha256"])
    reports = {}
    for i, k in enumerate(keys):
        assert j[k]["revision"] == i + 1
        assert j[k]["form"]["base"] == (j[keys[i - 1]]["ref"] if i else None)
        p = edition((folder / (k + ".zip")).read_bytes(), j, k, original)
        r = p["report"]
        if i == 0:
            initial = p
        if i == 1:
            assert r["distanceOnly"] and r["spec"]["reserve"] == 0.2
            assert [v["test"] for v in r["states"][0]["lines"]] == [[3, 12.845], [5.914, 12.845]]
        else:
            assert r["spec"]["reserve"] == 0 and p == initial
            assert all(l["trial"] == l["test"] for s in r["states"] for l in s["lines"])
        reports[k] = {
            "rows": 12,
            "coverage": r["coverage"],
            "margin": round(r["margin"], 9),
            "focus": r["selected"],
            "axis": r["axisOk"],
        }
    if "legacy" in j:
        assert j["legacy"] == "0.54.0" and j["unchanged"] == h.sha(original)
        assert j["stale"] == 409 and j["restarted"] and j["replayed"]
        assert j["previous"]["latest"]["id"] == j["second"]["ref"]["id"]
        assert (folder / "windows.zip").read_bytes() == (folder / "second.zip").read_bytes()
    else:
        trials = j["tests"]
        for t in trials.values():
            check_proof(t["proof"], j, held)

        def outcome(k):
            return trials[k]["proof"]["report"]

        assert outcome("nominal")["margin"] < -0.144 and all(
            l["candidate"]["nominal"]["state"] == "inside"
            for s in outcome("nominal")["states"]
            for l in s["lines"]
        )
        assert outcome("shift")["selected"] == {
            "diameter": 32,
            "code": "P02",
            "pose": "near",
            "kind": "distance",
        }
        assert not outcome("height")["axisOk"] and outcome("height")["modified"] == [32]
        assert trials["one"]["advice"]["affected"] == ["20-P01", "32-P01"]
        assert trials["height"]["advice"]["affected"] == ["32-P01", "32-P02"]
        assert outcome("edge")["coverage"] == "edge" and not outcome("edge")["distanceOnly"]
        assert (
            outcome("range")["distanceOnly"]
            and trials["reserve"]["proof"]["fingerprint"] == j["second"]["form"]["expected"]
        )
        assert trials["move"]["advice"]["kind"] == trials["sign"]["advice"]["kind"] == "guard"
        if "third" in j:
            assert j["initial"] == initial and j["stale"] == 409 and j["replayed"]
            assert j["previous"]["latest"]["id"] == j["third"]["ref"]["id"]
            assert (
                outcome("outside")["coverage"] == "outside"
                and outcome("clear")["coverage"] == "inside"
            )
            assert all(trials[k]["proof"] == initial for k in ("move", "missing", "sign"))
        else:
            assert j["reopened"] and j["cpu"] == (folder.name == "cpu")
            assert trials["restore"]["proof"] == initial
            assert all(outcome(k) == outcome("one") for k in ("move", "ambiguous", "sign"))
            assert all(
                (folder / (name + ".png")).stat().st_size > 1000
                for name in (
                    "far",
                    "near",
                    "width-320",
                    "panel-390",
                    "installed",
                    "height",
                    "history",
                    "reopened",
                )
            )
    return {"editions": reports, "extra": len(j.get("tests", {})), "mechanical": basis(j, original)}


def audit(root):
    reports = {name: inspect(root / name) for name in ("service", "cpu", "gl", "transfer")}
    hashes = {
        p.relative_to(root).as_posix(): h.sha(p.read_bytes()) for p in sorted(root.glob("*/*.zip"))
    }
    assert len(hashes) == 10 and len(set(hashes.values())) == 9
    return {"reports": reports, "archiveSha256": hashes, "gridPerBatch": 81}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    print(json.dumps(audit(args.root), indent=2, sort_keys=True))
