"""Recheck the V0.9 two-session exercise using only the standard library."""

import argparse
import csv
import json
from decimal import ROUND_CEILING, Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from scripts.check_allowances import positions
from scripts.check_stop import check as stop_check


def require(ok):
    if not ok:
        raise ValueError("演练任务、依据或采用结果与复核不一致")


def hash_json(value):
    data = json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    )
    return sha256(data.encode()).hexdigest()


def compare(source):
    stop_check(source)
    with ZipFile(source) as z:
        manifest = json.loads(z.read("manifest.json"))
        raw = z.read("current/brief.json")
        record = json.loads(raw)
        route = json.loads(z.read("current/route.json"), parse_float=Decimal)
        chain = json.loads(z.read("current/axial.json"))
        spec = json.loads(z.read("current/stop.json"))["spec"]
    require(manifest["format"] == "cad-design/0.9-support" and manifest["revision"] == 4)
    current = manifest["versions"]["current"]
    require(current["boundary"]["revision"] == "B")
    require(current["spec"]["32"] == {"angle": 120, "height": 41.53})
    require(record.pop("digest") == current["brief"] == hash_json(record))
    task = record.pop("task")
    require(task == current["task"] and str(UUID(task["id"])) == task["id"])
    fields = {key: task[key] for key in ("id", "version", "base", "title")}
    require(task["title"] == "主线取轴" and task["version"] == 2 and task["base"] == 3)
    require(record.pop("choice") == record["best"] == "short")
    ctx = record["context"]
    req = ctx["requirements"]
    require(ctx["base"] == task["base"] and ctx["inputs"] == chain["inputs"])
    require(
        req
        == {
            "clearance": 1,
            "maximum": 85,
            "offset": None,
            "preference": "short",
            "sample": False,
            "stroke": 2,
        }
    )
    changes = ctx["amendment"]["changes"]
    require(ctx["amendment"]["from"] == "unknown" and not ctx["amendment"]["initial"]["links"])
    expected = {
        "datum": "end",
        "direction": "+Y",
        "links": [
            {
                "key": "edge",
                "owner": "量测组",
                "reference": "H01-B",
                "gain": 1,
                "low": -0.2,
                "high": 0.1,
            },
            {
                "key": "travel",
                "owner": "控制组",
                "reference": "CTRL-B",
                "gain": 1,
                "low": -0.95,
                "high": 0.15,
            },
            {
                "key": "locate",
                "owner": "机械组",
                "reference": "MT-02",
                "gain": -1,
                "low": -0.1,
                "high": 0.2,
            },
        ],
    }
    require(changes == expected)
    require(
        ctx["inputs"]
        == {**expected, "links": [{**t, "source": "project"} for t in expected["links"]]}
    )
    data = {
        "conditions": req,
        "changes": changes,
        "inputs": ctx["inputs"],
        "missing": [],
        "best": "short",
        "calculation": hash_json(record),
    }
    require(task["stamp"] == hash_json([fields, data]))
    # Use the three signed ranges in physical coordinates, independent of server ranking.
    exact = json.loads(raw, parse_float=Decimal)
    terms = {t["key"]: t for t in exact["context"]["inputs"]["links"]}
    target = exact["context"]["requirements"]["clearance"]
    minimum = (target - positions(0, terms)[0]).quantize(Decimal("0.1"), rounding=ROUND_CEILING)
    require(
        minimum == route["offset"] == exact["minimumOffset"] and spec["stroke"] == req["stroke"]
    )
    require(route["clearance"] == target and route["detour"]["length"] == 64 + 2 * minimum)
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "candidate",
            "offset_mm",
            "gap_mm",
            "stroke_mm",
            "path_mm",
            "eligible_85",
            "eligible_if_84_7",
        ]
    )
    offsets = {"nominal": 8 + target, "short": minimum, "margin": minimum + Decimal("0.5")}
    require([row["id"] for row in exact["rows"]] == list(offsets))
    for row in exact["rows"]:
        offset = offsets[row["id"]]
        gap = positions(offset, terms)[0]
        length = 64 + 2 * offset
        eligible = gap >= target and length <= req["maximum"]
        require(row["stroke"] == 2 and row["route"]["offset"] == offset)
        require(row["travel"] == length and row["gaps"]["axial"] == gap and row["ok"] is eligible)
        require(eligible == (row["id"] == "short"))
        # The second cap is a counterfactual. No other task is needed in the adopted package.
        tighter = gap >= target and length <= Decimal("84.7")
        require(not tighter)
        writer.writerow([row["id"], offset, gap, row["stroke"], length, eligible, tighter])
    return stream.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        text = compare(args.source)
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
        raise SystemExit("请核对可信的 V0.9 演练包，输出文件必须是新路径。") from exc
