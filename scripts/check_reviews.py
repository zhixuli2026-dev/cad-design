"""Recompute the four retained V0.12 trials from independent geometry and compare browser export."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from .check_incoming import FILES, HEIGHTS, check, gap_at, near, relation

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data"
CASES = [
    ("initial", None, 1, 25, "bridge.step", "H01-A"),
    ("move", 0, 1, 27, "bridge.step", "H01-A"),
    ("replace", 1, 1, 27, "sleeve.step", "H01-B"),
    ("rebase", 0, 2, 25, "bridge.step", "H01-A"),
]
FIELDS = (
    "step",
    "parent",
    "base",
    "source_file",
    "x_mm",
    "new_file",
    "new_pose",
    "new_base",
    "shaft_z_mm",
    "min_sample_gap_mm",
    "sweep",
    "gap_mm",
    "overlap_mm3",
    "witness_z_mm",
    "static_overlap_mm3",
)


def fingerprint(record):
    raw = json.dumps(
        record, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False
    )
    return sha256(raw.encode()).hexdigest()


def recheck(r, axis, x, sleeve):
    check(r["axisChain"] == "unverified" and r["unit"] == "mm" and r["solids"] == 1, "scope")
    check(r["matrix"] == [0, -1, 0, x, 1, 0, 0, 0, 0, 0, 1, 60], "transform")
    check(
        r["bounds"] == [x - (6 if sleeve else 9.5), -6, 60, x + 6, 6, 80 if sleeve else 92],
        "bounds",
    )
    volume = 640 * math.pi if sleeve else 12 * 12 * 32 + 8 * 3.5 * 2 - 12 * math.pi * 2.5**2
    near(r["volume"], volume, "part volume")
    st = r["station"]
    near(st["shaftZ"], axis, "shaft center")
    check(
        st["points"] == [[0, 0], [0, 64]]
        and st["diameter"] == 32
        and not st["adopted"]
        and st["original"] == "A"
        and st["target"] is None
        and st["stop"] is None,
        "station",
    )
    relation(r["installed"]["base"], "separate", 30)
    relation(r["installed"]["shaft"], "separate", x - 22)
    check(r["installed"]["seat"]["status"] == "separate", "seat")
    for h, sample in zip(HEIGHTS, r["samples"], strict=True):
        gap = math.hypot(x - 6, max(0, axis + h - 80)) - 16 if sleeve else gap_at(x, axis + h, True)
        check(sample["point"] == [0, h], "lift")
        relation(sample, "separate", gap)
    (leg,) = r["segments"]
    check([leg["start"], leg["end"]] == st["points"] and leg["meets"] == (x == 27), "leg")
    dy, lift = leg["witness"]["point"]
    check(dy == 0 and 0 <= lift <= 64, "witness")
    if x == 25:
        relation(leg, "interference", 0, 8)
        near(axis + lift, 84, "interference location")
        relation(
            leg["witness"], "interference", 0, 8 * (math.sqrt(255) + 256 * math.asin(1 / 16) - 31)
        )
    else:
        target = 5 if sleeve else 1.5
        relation(leg, "separate", target)
        relation(leg["witness"], "separate", target)
        calculated = (
            math.hypot(x - 6, max(0, axis + lift - 80)) - 16
            if sleeve
            else gap_at(x, axis + lift, True)
        )
        near(calculated, target, "separation location")
    return leg


def audit(folder):
    entries = json.loads((folder / "review-history.json").read_bytes())
    check(
        len(entries) == 4 and len({UUID(a["item"]["ref"]["id"]) for a in entries}) == 4,
        "record set",
    )
    for data, (case, prior, base, x, filename, issue) in zip(entries, CASES, strict=True):
        item, r = data["item"], data["report"]
        prev = entries[prior]["item"] if prior is not None else None
        check(item["parent"] == (prev["ref"] if prev else None), "parent")
        check(
            item["source"] == "量测组" and item["issue"] == issue and item["title"] == "检测头试放",
            "source",
        )
        check(item["verdict"] == ("取轴干涉" if x == 25 else "公称分离"), "outcome")
        raw = (DATA / "v011" / filename).read_bytes()
        check(
            sha256(raw).hexdigest() == FILES[filename] == r["sha256"] and len(raw) == r["bytes"],
            "file",
        )
        check(item["proof"] == fingerprint(r) and "mesh" not in r, "measurement hash")
        p = item["placement"]
        check(
            p
            == {
                "x": x,
                "y": 0,
                "z": 60,
                "rx": 0,
                "ry": 0,
                "rz": 90,
                "base": base,
                "sha256": r["sha256"],
            }
            and r["base"] == base,
            "pose or base",
        )
        check(
            fingerprint({"pose": p, "station": r["station"], "seat": r["seat"]}) == r["basis"],
            "input binding",
        )
        check((r["seat"] == entries[0]["report"]["seat"]) == (base == 1), "seat source")
        angle, height = (110, 40.47) if base == 1 else (120, 41.53)
        axis = height + 16 / math.sin(math.radians(angle / 2))
        leg = recheck(r, axis, x, filename == "sleeve.step")
        start = prev["placement"] if prev else p
        yield (
            case,
            CASES[prior][0] if prev else "",
            base,
            filename,
            x,
            p["sha256"] != start["sha256"],
            any(p[k] != start[k] for k in ("x", "y", "z", "rx", "ry", "rz")),
            p["base"] != start["base"],
            round(axis, 6),
            min(s["gap"] for s in r["samples"]),
            leg["status"],
            leg["gap"],
            leg["volume"],
            leg["witness"]["point"][1],
            leg["witness"]["volume"],
        )
    # The browser and API use different disposable project databases. Compare
    # geometry and source bindings, never cross-link their receipt IDs.
    export = json.loads((folder / "review-export.json").read_bytes())
    check(export.pop("format") == "cad-design/review-1", "receipt format")
    child, parent = export.pop("review"), export.pop("start")
    check(
        child["parent"] == parent["ref"] and child["ref"] != parent["ref"] and not parent["parent"],
        "browser lineage",
    )
    for card, record in zip([parent, child], entries[:2], strict=True):
        for key in ("source", "issue", "placement", "proof", "verdict"):
            check(card[key] == record["item"][key], "browser " + key)
    check(
        export.pop("placement") == {"x": 27, "y": 0, "z": 60, "rx": 0, "ry": 0, "rz": 90},
        "exported pose",
    )
    check(export == entries[1]["report"], "browser report")


def write(stream, rows):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DATA / "v012")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = list(audit(args.folder))
    if args.output:
        with args.output.open("x", encoding="ascii", newline="") as stream:
            write(stream, rows)
    else:
        write(sys.stdout, rows)
