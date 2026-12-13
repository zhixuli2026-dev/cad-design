"""Independent S01 nominal clearance check. Uses only the Python standard library."""

import argparse
import csv
import json
from io import StringIO
from math import hypot, isclose, pi
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scripts.check_axial import corners


def require(ok):
    if not ok:
        raise ValueError("S01 接口、动作或记录与独立几何复算不符")


def check(source):
    low, _, count, _ = corners(source)
    require(count == 8)
    with ZipFile(source) as z:

        def entry(name):
            return json.loads(z.read(f"current/{name}.json"))

        design = entry("stop")
        route = entry("route")
        axial = entry("axial")
        seat = entry("32/report")
    require(design["rule"] == "S01-end-1" and axial["inputs"]["datum"] == "end")
    locate = next(row for row in axial["inputs"]["links"] if row["key"] == "locate")
    require(locate == design["locator"] and isclose(float(low), design["axialMinimum"]))
    z = seat["study"]["shaftZ"]
    s = design["spec"]
    d, foot, stroke = s["diameter"], s["foot"], s["stroke"]
    target = route["clearance"]
    require(design["target"] == target and target <= stroke <= 7 and 8 <= d <= 16)
    require(foot - 14 >= 1 and 24 - (foot + 4.5) - 2.25 >= 2)
    require(design["parts"]["guide"]["translation"] == [0, foot, 30])
    require(design["parts"]["pin"]["translation"] == [0, 36, z])
    require(design["seated"]["status"] == "contact" and design["ok"] is True)
    require(isclose(design["parts"]["pin"]["volume"], pi * (d / 2) ** 2 * 22, abs_tol=1e-6))
    guide = 24 * ((54 - foot) * 6 + 10 * 36) - pi * (12 * 2.25**2 + 10 * (d / 2 + 0.1) ** 2)
    require(isclose(guide, design["parts"]["guide"]["volume"], abs_tol=1e-6))
    h = route["lift"]
    offset = route["offset"]
    require(0 < h < 64 and 8 < offset <= 24)
    points = [[0, 0], [0, h], [-offset, h], [-offset, 64], [0, 64]]
    require(points == route["detour"]["points"])
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "variant",
            "outbound",
            "return_order",
            "pin_mm",
            "foot_mm",
            "wall_mm",
            "minimum_mm",
            "passes_gap",
        ]
    )
    # Every obstacle lies on the +Y side or below the starting shaft. Distance is
    # nondecreasing with lift and with -Y displacement. Only the last leg approaches.
    for mode, position in (("fixed", 0), ("legs", stroke)):
        for i, (dy, lift) in enumerate((points[0], points[1], points[2], points[4])):
            pin = hypot(position - dy, max(0, lift - 16 - d / 2))
            wall = hypot(8 - dy, max(0, z + lift - 16 - 72))
            sole = hypot(max(0, foot - 36 - dy), z + lift - 16 - 36)
            gaps = [round(v, 6) for v in (pin, sole, wall)]
            limit = min(gaps)
            leg = design[mode][i]
            require(leg["pin"]["gap"] == gaps[0] and leg["guide"]["gap"] == min(gaps[1:]))
            require(leg["gap"] == limit and leg["ok"] == (limit >= target))
            require(mode == "fixed" or limit >= target)
            writer.writerow([mode, i + 1, 4 - i, *gaps, limit, limit >= target])
    return stream.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, help="写入新 CSV")
    args = parser.parse_args()
    try:
        body = check(args.source)
        if args.output:
            with args.output.open("x", encoding="ascii", newline="") as f:
                f.write(body)
        print(body, end="")
    except (
        BadZipFile,
        KeyError,
        ValueError,
        TypeError,
        IndexError,
        ArithmeticError,
        OSError,
        StopIteration,
    ) as exc:
        raise SystemExit("未能复核。仅支持受信任的 S01 演练包，输出须为新路径。") from exc
