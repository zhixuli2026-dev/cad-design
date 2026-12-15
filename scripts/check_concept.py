"""Offline check of the supplied M12 exercise, including both STEP and all section extremes.

Run only on the trusted example directory, with Python assertions enabled. No running service,
network, private object store, CAD project or original chat is used.
"""

import argparse
import json
from io import BytesIO
from itertools import product
from math import hypot, radians, tan
from pathlib import Path
from zipfile import ZipFile

from . import check_batch as batch

ROOT = batch.DATA / "v057"


def independent(row, f, target):
    """Distance to z = k*x is r. Intersect all eight constraints on nominal height."""
    d = row["diameter"]
    dz = []
    xx = []
    for diameter, angle, offset in product((-1, 1), repeat=3):
        k = tan(radians(90 - row["angle"] / 2 + angle * 0.020))
        normal = hypot(1, k)
        radius = (d + diameter * f["diameterTolerance"]) / 2
        dz.append(
            radius * normal + offset * f["microns"] / 1000 + (radius if target == "top" else 0)
        )
        xx.append(radius * k / normal)
    lo = max(f["height"] - f["tolerance"] - z for z in dz)
    hi = min(f["height"] + f["tolerance"] - z for z in dz)

    def close(vals, expected):
        assert all(abs(a - b) < 1e-9 for a, b in zip(vals, expected, strict=True))

    close(row["contact"], [min(xx), max(xx)])
    close(row["interval"], [lo, hi])
    # Exhaustive enumeration for these exercises rather than algebraic rounding.
    grid = [n / 100 for n in range(6001) if lo <= n / 100 <= hi]
    flank = all(5.5 <= x <= 12 for x in xx)
    assert row["grid"] == len(grid) and row["flank"] == flank
    assert row["possible"] == (bool(grid) and flank)
    if grid:
        h = grid[(len(grid) - 1) // 2]
        assert row["height"] == h
        close(row["extremes"], [h + min(dz), h + max(dz)])
        close([row["margin"]], [min(h - lo, hi - h)])
    else:
        assert row["height"] is row["extremes"] is row["margin"] is None


def check(value):
    rec = value["record"]
    assert rec["format"] == "cad-design/M12-concept-1" and batch.signed(rec) == value["seal"]
    assert rec["model"] == "local-rules" and len(rec["functions"]) == 6
    assert {v["diameter"] for v in rec["inputs"]} == {20, 32}
    assert all(
        v["sha256"] == p["sha256"] and v["length"] == 72
        for v, p in zip(rec["inputs"], rec["request"]["parts"], strict=True)
    )
    study = rec["study"]
    f = rec["request"]["facts"]
    target = rec["intent"]["target"]
    assert {p["id"] for p in study["plans"]} == {"fixed", "exchange", "feedback"}
    assert study["bound"] == (6 if target == "axis" else 12) and study["excluded"]
    rows = study["options"]
    if f["diameterTolerance"] is None:
        assert not rows and rec["issues"] and not rec["ready"] and rec["review"] is None
        return
    assert len(rows) == 8
    assert {(r["diameter"], r["angle"]) for r in rows} == set(
        product((20, 32), (90, 100, 110, 120))
    )
    for row in rows:
        independent(row, f, target)
    common = set.intersection(
        *({r["angle"] for r in rows if r["diameter"] == d and r["possible"]} for d in (20, 32))
    )
    assert sorted(common) == study["common"]
    if rec["ready"]:
        assert not rec["issues"] and target == "axis" and study["angle"] == 110 and common == {110}
        assert (
            rec["intent"]["cycle"] == "batch"
            and f["protected"]
            and study["recommendation"] == "exchange"
        )
    else:
        assert rec["issues"] and rec["review"] is None


def examine(folder):
    info = json.loads((folder / "journal.json").read_bytes())
    first, second = info["first"], info["second"]
    with ZipFile(folder / "concept.zip") as z:
        assert sorted(z.namelist()) == ["concept.json", "readme.txt", "review.zip", "sha256.txt"]
        assert z.read("sha256.txt").decode() == "".join(
            f"{batch.sha(z.read(n))}  {n}\n" for n in sorted(z.namelist())[:-1]
        )
        data = json.loads(z.read("concept.json"))
        check(data)
        rec = data["record"]
        assert rec["ready"] and data["choice"] == "exchange" and data["review"] == first["ref"]
        assert rec["review"] == first["proof"]["fingerprint"]
        assert rec["request"]["parts"] == first["form"]["query"]["parts"]
        assert first["form"]["query"]["extension"] == 0
        a, files = batch.package(BytesIO(z.read("review.zip")), first)
    b, revised = batch.package(folder / "second.zip", second)
    assert files == revised and first["revision"] == 1 and second["revision"] == 2
    assert second["series"] == first["series"] == first["ref"]["id"]
    assert second["form"]["base"] == first["ref"]
    assert second["form"]["query"] == first["form"]["query"] | {"extension": 5.645}
    assert a["outcome"] == "range" and b["outcome"] == "conditional"
    if "cases" in info:
        cases = info["cases"]
        assert set(cases) == {"original", "top", "unknown", "continuous", "move", "locked", "split"}
        assert cases["original"]["record"] == rec
        for key, item in cases.items():
            check(item)
            assert item["record"]["ready"] == (key == "original")
        assert cases["top"]["record"]["study"]["bound"] == 12
        assert cases["continuous"]["record"]["study"]["recommendation"] == "investigate"
        assert cases["split"]["record"]["study"]["split"]
    elif "cpu" in info:
        assert rec["intent"]["corrected"] != info["cpu"]
        assert info["seconds"]["assembly"] < info["seconds"]["revised"]
    else:
        assert all(
            info[k] for k in ("sharedStorage", "sameArchive", "sameSecond", "restarted", "replayed")
        )
    return {
        "first": a,
        "second": b,
        "corrected": rec["intent"]["corrected"],
        "order": [i["diameter"] for i in rec["inputs"]],
    }


def audit(root):
    return {k: examine(root / k) for k in ("service", "cpu", "gl", "transfer")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT)
    root = parser.parse_args().folder
    result = audit(root)
    if (root / "independent.json").exists():
        assert json.loads(json.dumps(result)) == json.loads(
            (root / "independent.json").read_bytes()
        )
    print(json.dumps(result, indent=2))
