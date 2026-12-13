"""Standard-library corner calculation for the trusted H01 B demonstration package only."""

import argparse
import csv
import hashlib
import json
from decimal import Decimal
from io import StringIO
from itertools import product
from pathlib import Path
from zipfile import BadZipFile, ZipFile

HEAD_B = "7a707b6d03fb1ed03cff307675c213324164b15be731e99a1a163df5e55b6432"


def require(ok):
    if not ok:
        raise ValueError("尺寸链与独立极限组合不符，或输入超出 H01 B 演练范围")


def corners(source):
    with ZipFile(source) as archive:
        require(sum(i.file_size for i in archive.infolist()) < 16 * 1024**2)
        require(len(archive.namelist()) == len(set(archive.namelist())))
        require(hashlib.sha256(archive.read("current/head.step")).hexdigest() == HEAD_B)
        route = json.loads(archive.read("current/route.json"), parse_float=Decimal)
        report = json.loads(archive.read("current/axial.json"), parse_float=Decimal)

    # Reconstruct the physical positions using the travel nodes and the fixture drawing.
    # No contribution signs, extrema, stationary OCCT handles or application code are reused.
    points = route["detour"]["points"]
    travel = -points[2][0]
    require(8 < travel <= 24 and points[2][0] == points[3][0] and points[2][1] < 32 < points[3][1])
    inputs = report["inputs"]
    require(inputs["direction"] == "+Y" and inputs["datum"] in ("center", "end"))
    centered = inputs["datum"] == "center"
    keys = ["edge", "travel", "locate"] + (["length"] if centered else [])
    links = {row["key"]: (row["low"], row["high"]) for row in inputs["links"]}
    require(set(keys) == set(links) and len(inputs["links"]) == len(keys))
    require(all(-2 <= low <= high <= 2 for low, high in links.values()))
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        [
            "edge_delta",
            "travel_delta",
            "locator_delta",
            "length_delta",
            "fold_y",
            "end_y",
            "clearance_mm",
        ]
    )
    gaps = []
    for edge, stroke, datum, *length in product(*(links[k] for k in keys)):
        start = (72 + length[0]) / Decimal(2) + datum if centered else 36 + datum
        position = start - (travel + stroke)
        fold = 28 + edge
        gap = fold - position
        writer.writerow([edge, stroke, datum, length[0] if centered else "", fold, position, gap])
        gaps.append(gap)
    require(travel - 8 == report["nominal"]["gap"] and report["target"] == route["clearance"])
    require(min(gaps) == report["minimum"] and max(gaps) == report["maximum"])
    require(report["ok"] is True and min(gaps) >= route["clearance"])
    return min(gaps), max(gaps), len(gaps), out.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, help="将各组合的总装位置写到新 CSV")
    args = parser.parse_args()
    try:
        lo, hi, n, body = corners(args.source)
        print(f"{n} 组极限 · 最小 {lo:f} mm · 最大 {hi:f} mm")
        if args.output:
            with args.output.open("x", encoding="ascii", newline="") as file:
                file.write(body)
    except (
        BadZipFile,
        KeyError,
        ValueError,
        TypeError,
        IndexError,
        ArithmeticError,
        OSError,
    ) as exc:
        raise SystemExit("无法复核。需要含已采用尺寸链的受信任演练包和新的输出路径。") from exc
