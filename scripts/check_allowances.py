"""Independent cross-version audit of the V0.7 and V0.8 exercises using only stdlib."""

import argparse
import csv
import json
from decimal import ROUND_CEILING, Decimal
from io import StringIO
from itertools import product
from math import radians, sin
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scripts.check_brief import compare as baseline_check
from scripts.check_stop import check as stop_check


def require(ok):
    if not ok:
        raise ValueError("两份演练包的已采用动作、偏差依据或极限结果不一致")


def positions(offset, terms):
    # Physical coordinates at the fold. Locate increases the end coordinate.
    bounds = [(terms[key]["low"], terms[key]["high"]) for key in ("edge", "travel", "locate")]
    return min(
        (28 + e - (36 + p - (offset + t)), 28 + e, 36 + p - (offset + t))
        for e, t, p in product(*bounds)
    )


def compare(base, source):
    baseline_check(base)
    stop_check(source)
    with ZipFile(base) as old, ZipFile(source) as new:

        def read(z, member):
            return json.loads(z.read("current/" + member + ".json"), parse_float=Decimal)

        for name in (
            "head.step",
            "20/design.step",
            "32/design.step",
            "20/profile.json",
            "32/profile.json",
            "limits.json",
        ):
            require(old.read("current/" + name) == new.read("current/" + name))
        before = read(old, "axial")
        after = read(new, "axial")
        original = read(old, "route")
        adopted = read(new, "route")
        record = read(new, "brief")
        specs = [read(z, "stop")["spec"] for z in (old, new)]
    ctx = record["context"]
    amendment = ctx["amendment"]
    settings = ctx["requirements"]
    target = settings["clearance"]
    limit = settings["maximum"]
    require(record["choice"] == "repair" and record["best"] == "short")
    require(target == 1 and limit == 85 and specs[0] == specs[1] and specs[0]["stroke"] == 2)
    require(before["inputs"] == amendment["initial"] and after["inputs"] == ctx["inputs"])
    require(
        amendment["from"] == "adopted"
        and amendment["oldTarget"] == target
        and ctx["source"] == "revised"
    )
    old_terms, new_terms = (
        {t["key"]: t for t in report["inputs"]["links"]} for report in (before, after)
    )
    require(all(old_terms[k] == new_terms[k] for k in ("edge", "locate")))
    patch = amendment["changes"]
    require(patch["direction"] == "+Y" and patch["datum"] == "end" and len(patch["links"]) == 1)
    require(new_terms["travel"] == {**patch["links"][0], "source": "project"})
    term = new_terms["travel"]
    require(term["owner"] == "控制组" and term["reference"] == "CTRL-B" and term["gain"] == 1)
    require(term["low"] == Decimal("-0.95") and term["high"] == old_terms["travel"]["high"])
    old_move = -original["detour"]["points"][2][0]
    new_move = -adopted["detour"]["points"][2][0]
    require(ctx["previous"] == {"lift": 2, "offset": old_move, "stroke": 2})
    impact = record["impact"]["original"]
    require(impact["offset"] == old_move and impact["status"] == "short")

    def pose(move, terms):
        gap, edge, end = positions(move, terms)
        return {"gap": gap, "endY": end, "foldY": edge, "length": 72}

    original_pose = pose(old_move, old_terms)
    changed_pose = pose(old_move, new_terms)
    final_pose = pose(new_move, new_terms)
    require(
        impact["before"] == original_pose == before["worst"] and impact["after"] == changed_pose
    )
    require(final_pose == after["worst"] and impact["remaining"] == changed_pose["gap"] - target)
    require(impact["difference"] == changed_pose["gap"] - original_pose["gap"])
    need = old_move + target - changed_pose["gap"]
    require(new_move == need.quantize(Decimal("0.1"), rounding=ROUND_CEILING))
    require(
        64 + 2 * new_move <= limit and old_move == Decimal("10.3") and new_move == Decimal("10.4")
    )
    stream = StringIO()
    w = csv.writer(stream, lineterminator="\n")
    w.writerow(
        [
            "case",
            "actual_travel_low_mm",
            "offset_mm",
            "stroke_mm",
            "single_mm",
            "fold_y_mm",
            "end_y_mm",
            "gap_mm",
            "fold_vs_target_mm",
            "combined_extra_mm",
            "within_length",
        ]
    )

    def gaps(d, s, minimum):
        # First lift of 2 in the 120° V, lip at y=28, head at 3 nominal clearance.
        path = min(Decimal(3), d - 8, Decimal(str(round(2 * sin(radians(60)), 6))))
        values = {"path": path, "axial": minimum}
        if min(minimum, path) >= target:
            values["stop"] = s
        return values

    def row(name, terms, d, s):
        gap, edge, end = positions(d, terms)
        checks = gaps(d, s, gap)
        w.writerow(
            [
                name,
                terms["travel"]["low"],
                d,
                s,
                64 + 2 * d,
                edge,
                end,
                gap,
                gap - target,
                min(checks.values()) - target if len(checks) == 3 else None,
                64 + 2 * d <= limit,
            ]
        )

    row("initial", old_terms, old_move, 2)
    at_limit = {**old_terms, "travel": {**term, "low": Decimal("-0.90")}}
    require(positions(old_move, at_limit)[0] == target)
    row("limit", at_limit, old_move, 2)
    expected = []
    require(settings["preference"] == "short" and not settings["sample"])
    samples = {
        "short": (new_move, 1),
        "nominal": (Decimal(9), 1),
        "repair": (new_move, 2),
        "margin": (new_move + Decimal("0.5"), 2),
        "previous": (old_move, 2),
    }
    for item in record["rows"]:
        d = item["route"]["offset"]
        s = item["stroke"]
        require(samples[item["id"]] == (d, s))
        length = 64 + 2 * d
        minimum = positions(d, new_terms)[0]
        checks = gaps(d, s, minimum)
        require(item["gaps"] == checks)
        require(item["reserve"] == (min(checks.values()) - target if len(checks) == 3 else None))
        ok = length <= limit and len(checks) == 3 and min(checks.values()) >= target
        require(item["travel"] == length and item["gaps"]["axial"] == minimum and item["ok"] == ok)
        require(item["route"]["lift"] == 2)
        if item["id"] == "repair":
            require(d == new_move and s == 2 and item["reserve"] == final_pose["gap"] - target)
        if ok:
            expected.append((length, s, item["id"]))
        row(item["id"], new_terms, d, s)
    require(
        {r["id"] for r in record["rows"]} == {"nominal", "short", "previous", "repair", "margin"}
        and len(record["rows"]) == 5
    )
    require(min(expected)[2] == record["best"])
    return stream.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument(
        "--base",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "docs/evidence/data/v07/brief-v07.zip",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        text = compare(args.base, args.source)
        if args.output:
            with args.output.open("x", encoding="ascii", newline="") as f:
                f.write(text)
        print(text, end="")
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
        raise SystemExit("请核对两份可信演练包，输出文件必须是新路径。") from exc
