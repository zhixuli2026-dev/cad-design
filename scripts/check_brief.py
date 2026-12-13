"""Standalone arithmetic audit of the V0.7 handoff exercise. Standard library only."""

import argparse
import csv
import json
from decimal import Decimal
from io import StringIO
from itertools import product
from math import radians, sin
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scripts.check_stop import check as check_stop


def require(ok):
    if not ok:
        raise ValueError("联合决策与独立演练依据不符")


def compare(source):
    check_stop(source)
    with ZipFile(source) as z:

        def load(name):
            return json.loads(z.read(f"current/{name}.json"), parse_float=Decimal)

        record = load("brief")
        seat = load("32/report")
        accepted = load("route")
        axial = load("axial")
        stop = load("stop")
    ctx = record["context"]
    q = ctx["requirements"]
    # This is an independent worked example for the pinned geometry, not a general solver.
    require(seat["angle"] == 120 and seat["height"] == Decimal("41.53"))
    require(q["clearance"] == 1 and q["maximum"] == 85 and q["preference"] == "short")
    require(q["stroke"] is None and q["offset"] is None and q["sample"] is True)
    require(ctx["inputs"] == axial["inputs"] and ctx["source"] == "sample")
    require(ctx["diameter"] == 10 and ctx["foot"] == 15 and ctx["previous"] is None)
    limits = {r["key"]: (r["low"], r["high"]) for r in ctx["inputs"]["links"]}
    require(set(limits) == {"edge", "travel", "locate"})
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "option",
            "retreat_mm",
            "pin_mm",
            "single_mm",
            "route_min_mm",
            "axial_min_mm",
            "stop_min_mm",
            "extra_mm",
            "admissible",
            "preferred",
            "chosen",
        ]
    )
    valid = []
    chosen = None
    require(len(record["rows"]) == 3)
    for row, (name, retreat, pin) in zip(
        record["rows"],
        [("nominal", "9", 1), ("short", "9.8", 1), ("margin", "10.3", 2)],
        strict=True,
    ):
        move = Decimal(retreat)
        require(
            row["id"] == name
            and row["route"]["lift"] == 2
            and row["route"]["offset"] == move
            and row["stroke"] == pin
        )
        # At 2 mm lift the leg closest to the V faces is the first turn.
        path = min(Decimal(3), move - 8, Decimal(str(round(2 * sin(radians(60)), 6))))
        extreme = min(
            28 + e - (36 + loc - (move + t))
            for e, t, loc in product(limits["edge"], limits["travel"], limits["locate"])
        )
        length = 64 + 2 * move
        ok = length <= 85 and min(path, extreme, pin) >= 1
        gaps = {"path": path, "axial": extreme}
        if extreme >= 1:
            gaps["stop"] = pin
        extra = min(gaps.values()) - 1 if extreme >= 1 else None
        require(
            row["travel"] == length
            and row["ok"] == ok
            and row["gaps"] == gaps
            and row["reserve"] == extra
        )
        if ok:
            valid.append((length, pin, name))
        if record["choice"] == name:
            require(ok and accepted["offset"] == move and stop["spec"]["stroke"] == pin)
            require(axial["minimum"] == extreme and accepted["detour"]["length"] == length)
            chosen = name
        writer.writerow(
            [
                name,
                move,
                pin,
                length,
                path,
                extreme,
                gaps.get("stop"),
                extra,
                ok,
                record["best"] == name,
                record["choice"] == name,
            ]
        )
    require(valid and chosen and record["best"] == min(valid)[2])
    return stream.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, help="另存至新 CSV")
    args = parser.parse_args()
    try:
        body = compare(args.source)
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
        raise SystemExit("本工具仅接受可信 V0.7 手改座演练包及新输出路径。") from exc
