"""Independent numerical audit of the five V0.11 fixtures. No CAD package or service required."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from pathlib import Path

FILES = {
    "bridge.step": "7b7eddc9ef7469b0a35a2629c642d0ff662c746faee672989d7e511b70422d7a",
    "sleeve.step": "a130a107ae8b06cd17da48ec999873d0e923d8c897eb8cf8a01000e00bf2dd71",
}
CASES = [(25, 60, 0, 90), (25.5, 60, 0, 90), (27, 60, 0, 90), (22, 55, 0, 0), (0, 24, 90, 0)]
AXIS = 40.47 + 16 / math.sin(math.radians(55))
HEIGHTS = (0, 1, 16, 32, 48, 64)
FIELDS = (
    "file",
    "x_mm",
    "rx_deg",
    "rz_deg",
    "volume_mm3",
    "installed_base",
    "installed_shaft",
    "min_sample_gap_mm",
    "sweep",
    "gap_mm",
    "swept_mm3",
    "witness_lift_mm",
    "static_mm3",
)


def check(condition, label):
    if not condition:
        raise ValueError("Inconsistent " + label)


def near(value, expected, label):
    check(math.isclose(value, expected, rel_tol=0, abs_tol=0.0000006), label)


def relation(row, status, gap=0, volume=0):
    check(row["status"] == status, "classification")
    near(row["gap"], gap, "gap")
    near(row["volume"], volume, "overlap")


def gap_at(x, axis, is_bridge):
    # Y is the shaft axis. The shaft spans the entire projection of both test pieces.
    def dist(low, high):
        return max(low - axis, 0, axis - high)

    if is_bridge:
        return min(math.hypot(x - 6, dist(60, 92)), math.hypot(x - 9.5, dist(83, 85))) - 16
    if x == 22:
        return math.hypot(16, dist(55, 75)) - 16
    return axis - 6 - 24 - 16


def audit(folder):
    records = json.loads((folder / "placements.json").read_bytes())
    download = json.loads((folder / "incoming-report.json").read_bytes())
    check(len(records) == 5 and len({r["report"]["basis"] for r in records}) == 5, "case count")
    check(
        download
        == {
            "format": "cad-design/incoming-1",
            "placement": records[0]["pose"],
            **records[0]["report"],
        },
        "download",
    )
    for i, (item, (x, z, rx, rz)) in enumerate(zip(records, CASES, strict=True)):
        bridge = i < 3
        name = "bridge.step" if bridge else "sleeve.step"
        pose = {"x": x, "y": 0, "z": z, "rx": rx, "ry": 0, "rz": rz}
        check(item["file"] == name and item["pose"] == pose, "placement")
        r = item["report"]
        raw = (folder / name).read_bytes()
        check(
            sha256(raw).hexdigest() == FILES[name] == r["sha256"] and len(raw) == r["bytes"],
            "input",
        )
        check(r["base"] == 1 and r["axisChain"] == "unverified" and "mesh" not in r, "scope")
        check(
            r["solids"] == 1 and r["unit"] == "mm" and r["faces"] == (12 if bridge else 4), "part"
        )
        station = r["station"]
        check(
            station["diameter"] == 32
            and station["original"] == "A"
            and station["stop"] is None
            and not station["adopted"]
            and station["target"] is None
            and station["points"] == [[0, 0], [0, 64]],
            "station",
        )
        near(station["shaftZ"], AXIS, "axis height")
        job = {
            "station": station,
            "seat": r["seat"],
            "pose": {"base": 1, "sha256": FILES[name], **{k: float(v) for k, v in pose.items()}},
        }
        check(
            sha256(json.dumps(job, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            == r["basis"],
            "input binding",
        )
        if bridge:
            matrix = [0, -1, 0, x, 1, 0, 0, 0, 0, 0, 1, 60]
            bounds = [x - 9.5, -6, 60, x + 6, 6, 92]
            volume = 12 * 12 * 32 + 8 * 3.5 * 2 - 12 * math.pi * 2.5**2
        else:
            matrix = (
                [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 24]
                if rx
                else [1, 0, 0, 22, 0, 1, 0, 0, 0, 0, 1, 55]
            )
            bounds = [-6, -20, 18, 6, 0, 30] if rx else [16, -6, 55, 28, 6, 75]
            volume = 640 * math.pi
        size = [12, 15.5, 32] if bridge else [12, 12, 20]
        check(r["matrix"] == matrix and r["bounds"] == bounds and r["size"] == size, "transform")
        check(r["localBounds"] == [-6, -6, 0, 6, size[1] - 6, size[2]], "local bounds")
        near(r["volume"], volume, "solid volume")
        fixed = r["installed"]
        if rx:
            cap = 36 * math.acos(4 / 6) - 4 * math.sqrt(20)
            relation(fixed["base"], "interference", 0, volume - 20 * cap)
            relation(fixed["seat"], "contact")
        else:
            relation(fixed["base"], "separate", z - 30)
            check(fixed["seat"]["status"] == "separate", "seat")
        check(fixed["shaft"] == r["samples"][0], "start")
        for point, lift in zip(r["samples"], HEIGHTS, strict=True):
            g = gap_at(x, AXIS + lift, bridge)
            check(point["point"] == [0, lift], "sample point")
            relation(point, "contact" if g == 0 else "separate", g)
        (sweep,) = r["segments"]
        check([sweep["start"], sweep["end"]] == station["points"], "path")
        status = ["interference", "contact", "separate", "contact", "separate"][i]
        gap = [0, 0, 1.5, 0, AXIS - 46][i]
        relation(sweep, status, gap, 8 * 2 * 0.5 if i == 0 else 0)
        check(sweep["meets"] == (status == "separate"), "nominal clearance")
        point = sweep["witness"]
        dy, lift = point["point"]
        check(dy == 0 and 0 <= lift <= 64, "witness")
        if i == 0:
            near(AXIS + lift, 84, "reproduced axis")
            overlap = 8 * (math.sqrt(255) + 256 * math.asin(1 / 16) - 2 * 15.5)
            relation(point, status, 0, overlap)
        else:
            near(gap_at(x, AXIS + lift, bridge), gap, "reproduced position")
            relation(point, status, gap)
        yield (
            name,
            x,
            rx,
            rz,
            r["volume"],
            fixed["base"]["status"],
            fixed["shaft"]["status"],
            min(s["gap"] for s in r["samples"]),
            status,
            sweep["gap"],
            sweep["volume"],
            lift,
            point["volume"],
        )


def write(stream, rows):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "docs/evidence/data/v011",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = list(audit(args.folder))
    if args.output:
        with args.output.open("x", encoding="ascii", newline="") as out:
            write(out, rows)
    else:
        write(sys.stdout, rows)
