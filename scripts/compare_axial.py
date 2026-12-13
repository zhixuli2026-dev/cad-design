"""Compare travel, center and end location against the frozen V0.5 handoff, offline."""

import argparse
import csv
import json
from decimal import Decimal
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

from server.axial import evaluate, example
from server.engine import digest
from server.route import plan

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data/v05"
FIXTURE = DATA / "axial-v05.zip"
SHA = "3bc8180d36ceed63cd9d40dff43a226106f7a4a2a882eaef6d095e88c83f6b46"


def compare():
    if digest(FIXTURE.read_bytes()) != SHA:
        raise ValueError("V0.5 样本与登记原件不符")
    with ZipFile(FIXTURE) as z:
        state = json.loads(z.read("manifest.json"))["versions"]["current"]
        head = json.loads(z.read("current/boundary.json"))
        seat = json.loads(z.read("current/32/report.json"))
        item = {"step": z.read("current/32/design.step"), "shaftZ": seat["study"]["shaftZ"]}
        chosen = json.loads(z.read("current/axial.json"))
    spec = state["route"]
    # For each datum, fix the extreme tip coordinates before subtracting the commanded stroke.
    # These include the short / long stroke errors from AXIAL.md.
    cases = (
        ("center", example("center"), "36.95", "35.50"),
        ("center_tight", chosen["inputs"], "36.80", "35.50"),
        ("end", example("end"), "36.55", "35.75"),
    )
    out = StringIO()
    table = csv.writer(out, lineterminator="\n")
    table.writerow(
        [
            "offset_mm",
            "single_mm",
            "locating_case",
            "nominal_mm",
            "minimum_mm",
            "maximum_mm",
            "margin_mm",
            "local_solid",
            "axial_status",
        ]
    )
    for offset in (9, 10, 10.1, 10.2):
        route = plan(
            head,
            item,
            seat["angle"],
            state["dev"],
            state["locked"],
            spec["clearance"],
            spec["lift"],
            offset,
        )
        if not route["detour"]["ok"]:
            raise ValueError("原工位公称绕让不通过，停止比较")
        move = Decimal(str(offset))
        for name, inputs, high_end, low_end in cases:
            r = evaluate(route, inputs)
            minimum = Decimal("27.80") - (Decimal(high_end) - move)
            maximum = Decimal("28.10") - (Decimal(low_end) - move)
            if (r["minimum"], r["maximum"]) != (float(minimum), float(maximum)):
                raise ValueError(f"{name} 让位 {offset} mm 时与极限坐标不符")
            table.writerow(
                [
                    offset,
                    route["detour"]["length"],
                    name,
                    r["nominal"]["gap"],
                    r["minimum"],
                    r["maximum"],
                    r["remaining"],
                    r["solid"]["status"],
                    r["status"],
                ]
            )
    return out.getvalue().encode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="另存比较表，仅限新文件")
    args = parser.parse_args()
    rows = compare()
    if args.output:
        with args.output.open("xb") as f:
            f.write(rows)
    elif rows != (DATA / "compare.csv").read_bytes().replace(b"\r\n", b"\n"):
        raise SystemExit("比较结果有变化，请核对试验依据")
    print("4 条公称路径、12 个定位条件与独立极限坐标一致")
