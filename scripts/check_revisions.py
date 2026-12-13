"""Audit the synthetic STEP revision study with a circular segment integral, without CAD."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from .check_incoming import AXIS, FILES, HEIGHTS, check, near, relation
from .check_reviews import DATA, fingerprint

SOURCES = {
    "outer": "819c519f9b81aacfdd2799e9256ddad41d342eaa6fa264d00532f43ee9cdc8fe",
    "restamped": "2400a0f65f91534e8e257450e4a64f8eeffe0832d947c9c4f3af8a3692cddfa1",
    "lower": "5ecae899d4ae324b472705daae4bdc3db345b537823667a9f2ccbd0f7514b410",
    "bridge": FILES["bridge.step"],
}
INPUTS = {
    "A": ("outer", 25, 60),
    "A1": ("restamped", 25, 60),
    "A2": ("lower", 25, 60),
    "B": ("bridge", 25, 60),
    "B2": ("bridge", 27, 60),
    "B3": ("bridge", 25, 36),
}
CASES = [
    ("A", "B", "before"),
    ("B", "A", "before"),
    ("A", "A1", "before"),
    ("B", "B2", "before"),
    ("A", "A2", "before"),
    ("A", "B2", "after"),
    ("A", "B3", "after"),
]
CORE = 12 * 12 * 32 - 12 * math.pi * 2.5**2
LUG = 8 * 3.5 * 2
SIDES = ("before", "after")
FIELDS = (
    "old",
    "new",
    "reference",
    "x_mm",
    "z_mm",
    "added_mm3",
    "removed_mm3",
    "old_gap_mm",
    "new_gap_mm",
    "old_swept_mm3",
    "new_swept_mm3",
    "lift_mm",
    "old_static_mm3",
    "new_static_mm3",
)


def pose(issue):
    file, x, z = INPUTS[issue]
    return {
        "x": float(x),
        "y": 0.0,
        "z": float(z),
        "rx": 0.0,
        "ry": 0.0,
        "rz": 90.0,
        "base": 1,
        "sha256": SOURCES[file],
    }


def primitive(u):
    # Width inside the R16 cylinder above x=15.5, clipped to the two intersections.
    limit = math.sqrt(16**2 - 15.5**2)
    t = min(limit, max(-limit, u))
    return 0.5 * (t * math.sqrt(256 - t * t) + 256 * math.asin(t / 16)) - 15.5 * t


def lug(issue, x, z):
    low = z + (16 if issue == "A2" else 23)
    a = x - 9.5 if issue.startswith("B") else x + 6
    return [a, -4, low, a + 3.5, 4, low + 2]


def static(sample, x, z, box, lift):
    center = AXIS + lift
    check(sample["point"] == [0, lift] and 0 <= lift <= 64, "static pose")
    a, b = box[2] - center, box[5] - center
    gap = (
        min(
            math.hypot(x - 6, max(0, z - center, center - z - 32)),
            math.hypot(box[0], max(0, a, -b)),
        )
        - 16
    )
    if gap < 0:
        check(box[0] == 15.5, "fixture range")
        relation(sample, "interference", 0, 8 * (primitive(b) - primitive(a)))
    else:
        relation(sample, "separate", gap)


def inspect_measurement(measure, issue, x, z, position):
    box = lug(issue, x, z)
    check(
        measure["matrix"] == [0, -1, 0, x, 1, 0, 0, 0, 0, 0, 1, z]
        and measure["bounds"] == [min(box[0], x - 6), -6, z, max(box[3], x + 6), 6, z + 32],
        "common transform and bounds",
    )
    check(
        measure["unit"] == "mm"
        and measure["base"] == measure["solids"] == 1
        and measure["axisChain"] == "unverified",
        "scope",
    )
    near(measure["volume"], CORE + LUG, "total volume")
    installed = measure["installed"]
    relation(installed["base"], "separate", z - 30)
    check(installed["seat"]["status"] == ("contact" if z == 36 else "separate"), "seat")
    static(installed["shaft"], x, z, box, 0)
    for h, s in zip(HEIGHTS, measure["samples"], strict=True):
        static(s, x, z, box, h)
    (leg,) = measure["segments"]
    check(leg["start"] == [0, 0] and leg["end"] == [0, 64], "path")
    for part in (leg["witness"], position):
        static(part, x, z, box, part["point"][1])
    overlaps = {}
    if box[0] == 15.5:
        # The lower cap extends below the initial shaft center only for B3.
        full = 8 if z == 60 else 8 * (primitive(0) - primitive(59 - AXIS) + 0.5 * (61 - AXIS))
        relation(leg, "interference", volume=full)
        near(leg["witness"]["point"][1], 84 - AXIS if z == 60 else 0, "collision lift")
        overlaps["leg-0"] = round(full, 6)
        if z == 36:
            overlaps["shaft"] = round(8 * (primitive(61 - AXIS) - primitive(59 - AXIS)), 6)
    else:
        gap = min(box[0], x - 6) - 16
        relation(leg, "separate", gap)
        relation(leg["witness"], "separate", gap)
    check(leg["meets"] == (not overlaps), "segment outcome")
    return leg, {"bounds": box, "volume": LUG, "overlap": overlaps}


def check_bindings(row, case, seat, lengths):
    old, new, reference = case
    selected = pose(old if reference == "before" else new)
    config = {"base": 1, "reference": reference, "sameDatum": True}
    job = {
        "seat": seat,
        "station": {
            "adopted": False,
            "diameter": 32,
            "original": "A",
            "points": [[0, 0], [0, 64]],
            "shaftZ": AXIS,
            "stop": None,
            "target": None,
        },
    }
    result = row["result"]
    check(row["reference"] == reference, "reference choice")
    for key, issue in zip(SIDES, (old, new), strict=True):
        entry = row[key]
        report = result[key]
        check(
            entry["issue"] == issue
            and entry["placement"] == pose(issue)
            and entry["source"] == "量测组",
            "source",
        )
        check(report["seat"] == seat and report["station"] == job["station"], "station")
        digest = entry["placement"]["sha256"]
        check(report["sha256"] == digest and report["bytes"] == lengths[digest], "file")
        expected = fingerprint(dict(**job, pose={**selected, "sha256": digest}))
        check(report["basis"] == expected, "measurement basis")
        config[key] = entry["ref"]
    check(UUID(config["before"]["id"]) != UUID(config["after"]["id"]), "distinct inputs")
    job.update(
        pose={**selected, "sha256": pose(old)["sha256"]},
        comparison=config,
        after=pose(new)["sha256"],
    )
    check(result["basis"] == fingerprint(job), "comparison basis")
    return selected["x"], selected["z"]


def audit(folder=DATA / "v013"):
    lengths = {}
    for name, digest in SOURCES.items():
        path = (DATA / "v011" if name == "bridge" else DATA / "v013") / (name + ".step")
        data = path.read_bytes()
        check(sha256(data).hexdigest() == digest, "STEP digest")
        lengths[digest] = len(data)
    rows = json.loads((folder / "revision-cases.json").read_bytes())
    download = json.loads((folder / "revision-export.json").read_bytes())
    check(len(rows) == len({r["result"]["basis"] for r in rows}) == len(CASES), "case list")
    seat = rows[0]["result"]["before"]["seat"]
    receipts = {}
    proofs = {}
    for row, case in zip(rows, CASES, strict=True):
        old, new, reference = case
        x, z = check_bindings(row, case, seat, lengths)
        r = row["result"]
        (joint,) = r["positions"]
        legs = []
        changed = lug(old, x, z) != lug(new, x, z)
        near(r["shared"], CORE if changed else CORE + LUG, "shared volume")
        for key, issue, diff, total in zip(
            SIDES, (old, new), ("minus", "plus"), ("removed", "added"), strict=True
        ):
            check(receipts.setdefault(issue, row[key]) == row[key], "original record")
            if row[key]["placement"]["x"] == x and row[key]["placement"]["z"] == z:
                proofs[issue] = fingerprint(r[key])
                check(proofs[issue] == row[key]["proof"], "original measurements")
            leg, region = inspect_measurement(r[key], issue, x, z, joint[key])
            legs.append(leg)
            check(
                r[diff] == ([region] if changed else []) and r[total] == (LUG if changed else 0),
                "material change",
            )
        a, b = legs
        critical = min([b, a], key=lambda v: (v["meets"], v["gap"]))
        check(
            joint["before"]["point"]
            == joint["after"]["point"]
            == joint["point"]
            == critical["witness"]["point"],
            "paired witness",
        )
        yield (
            old,
            new,
            reference,
            x,
            z,
            r["added"],
            r["removed"],
            a["gap"],
            b["gap"],
            a["volume"],
            b["volume"],
            joint["point"][1],
            joint["before"]["volume"],
            joint["after"]["volume"],
        )
    check(
        len({UUID(i["ref"]["id"]) for i in receipts.values()}) == len(proofs) == len(INPUTS),
        "receipt set",
    )
    check(
        download["format"] == "cad-design/revision-1" and download["sameDatum"] is True,
        "download scope",
    )
    check_bindings(download, CASES[0], seat, lengths)
    for key in SIDES:
        expected = {
            **rows[0][key],
            "ref": download[key]["ref"],
            "created": download[key]["created"],
        }
        check(download[key] == expected, "download sources")
    check(
        download["result"] == {**rows[0]["result"], "basis": download["result"]["basis"]},
        "download results",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DATA / "v013")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = [FIELDS, *audit(args.folder)]
    if args.output:
        with args.output.open("x", encoding="ascii", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    else:
        csv.writer(sys.stdout, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    main()
