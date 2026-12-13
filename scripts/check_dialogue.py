"""Verify the V0.10 synthetic dialogue and approved V0.9-format package using stdlib."""

import argparse
import csv
import json
from decimal import ROUND_FLOOR, Decimal
from io import StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scripts.check_allowances import positions
from scripts.check_task import compare as check_adopted


def require(condition):
    if not condition:
        raise ValueError("追问、工位交接或行程反例与本次演练不符")


def compare(source, trace):
    check_adopted(source)
    with ZipFile(source) as z:
        decision = json.loads(z.read("current/brief.json"), parse_float=Decimal)
    ctx = decision["context"]
    terms = {r["key"]: r for r in ctx["inputs"]["links"]}
    goal = ctx["requirements"]
    turns = json.loads(trace.read_text(encoding="utf-8"), parse_float=Decimal)
    require(
        [t["kind"] for t in turns]
        == [
            "answer",
            "clarify",
            "trial",
            "trial",
            "trial",
            "answer",
            "trial",
            "clarify",
            "answer",
            "answer",
            "trial",
        ]
    )
    require("CTRL-B" in str(turns[0]["details"]) and "依据" in turns[1]["message"])
    require("尚未采用" in turns[8]["message"] and "84.9 mm" in turns[9]["message"])
    require(all(terms[k]["reference"] in str(turns[9]["details"]) for k in terms))
    require(all("rows" not in t and "links" not in t for t in turns if t["kind"] != "trial"))
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        [
            "turn",
            "condition_count",
            "limit_mm",
            "focus",
            "offset_mm",
            "travel_mm",
            "minimum_mm",
            "passes",
        ]
    )
    target = goal["clearance"]
    for index in (2, 3, 4, 6, 10):
        result = turns[index]
        limit = Decimal("84.7") if index == 4 else goal["maximum"]
        require(result["conditions"] == {**goal, "maximum": limit})
        expected = [terms["edge"], terms["travel"]]
        if index != 2:
            expected.append(terms["locate"])
        require(result["links"] == expected)
        if index == 2:
            require(
                result["best"] is None
                and all(not r["ok"] and r["gap"] is None for r in result["rows"])
            )
            writer.writerow([index + 1, 2, limit, "incomplete", "", "", "", False])
            continue
        require([r["id"] for r in result["rows"]] == ["nominal", "short", "margin"])
        require(result["focus"] == "short")
        best = None
        for r, actual in zip(result["rows"], decision["rows"], strict=True):
            offset = actual["route"]["offset"]
            travel = 64 + 2 * offset
            gap = positions(offset, terms)[0]
            require(r["offset"] == offset and r["stroke"] == goal["stroke"])
            require(r["gap"] == gap and r["single"] == travel)
            require(r["ok"] is (travel <= limit and gap >= target))
            if r["ok"]:
                best = r["id"]
            if r["id"] == result["focus"]:
                writer.writerow([index + 1, 3, limit, r["id"], offset, travel, gap, r["ok"]])
        require(result["best"] == best)
    require(turns[3]["rows"] == turns[6]["rows"] == turns[10]["rows"])
    probe = turns[4]["probe"]
    require(probe == turns[5]["probe"] and "超出 0.1 mm" in turns[5]["message"])
    limit = turns[4]["conditions"]["maximum"]
    bound = (limit - 64) / 2
    offset = bound.quantize(Decimal("0.1"), rounding=ROUND_FLOOR)
    travel = 64 + 2 * offset
    gap, fold, end = positions(offset, terms)
    deficit = target - gap
    require(probe["offset"] == offset and probe["bound"] == bound)
    require(probe["travel"] == travel <= limit and probe["deficit"] == deficit > 0)
    require(probe["pose"] == {"gap": gap, "foldY": fold, "endY": end, "length": 72})
    # Tighten only the positive locator deviation to the equality boundary.
    locate = terms["locate"]
    high = locate["high"] - deficit
    changed = {**terms, "locate": {**locate, "high": high}}
    require(high >= locate["low"] and positions(offset, changed)[0] == target)
    require(locate["reference"] in probe["advice"] and f"{high:+f} mm" in probe["advice"])
    require(locate["high"] == Decimal("0.2") and goal["maximum"] == 85)
    writer.writerow([5, 3, limit, "counterexample", offset, travel, gap, False])
    return out.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        text = compare(args.source, args.trace or args.source.with_name("turns.json"))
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
        raise SystemExit("请核对可信的演练包及同轮 turns.json。另存时请给一个新路径。") from exc
