"""Repeat the Ø32 sensitivity study on the fixed local V0.3 handoff. No running services."""

import argparse
import csv
import json
from io import StringIO
from math import radians, sin, sqrt
from pathlib import Path
from zipfile import ZipFile

from server.engine import digest
from server.route import plan

ROOT = Path(__file__).resolve().parents[1] / "docs/evidence/data"
FIXTURE = ROOT / "v03/boundary-v03.zip"
SHA = "9afb1c59774b272b1bf1f627ec1f38ac1ab101f329a218d4cd44d1fdfccb4857"
OFFSETS = (0.1, 7.9, 8.0, 8.1, 9.0, 9.1, 11, 24)
LIFTS = (0.1, 1.1, 1.2, 2, 8, 15, 17.9, 18, 19.4, 19.5, 21, 30, 44.5, 44.6, 63.9)
EXAMPLES = (
    (1,),
    (0.5, 2, 8.3),
    (1, 2, 7),
    (1, 2, 8),
    (1, 2, 8.9),
    (1, 2, 9),
    (1, 1, 10),
    (1, 60, 12),
    (2.4,),
    (3.1,),
)


def independent(lift, offset):
    """Closed-form clearance >=1 mm for this fixture only, with Z derived from the drawing."""
    half = radians(120 / 2)
    center = 41.53 + 16 / sin(half)
    first_limit = 90 - center - sqrt((16 + 1) ** 2 - 12**2)
    return lift * sin(half) >= 1 and offset >= 36 - 28 + 1 and lift <= first_limit


def run():
    if digest(FIXTURE.read_bytes()) != SHA:
        raise ValueError("V0.3 样本与登记原件不符")
    with ZipFile(FIXTURE) as f:
        head = json.loads(f.read("current/boundary.json"))
        item = {
            "step": f.read("current/32/design.step"),
            "shaftZ": json.loads(f.read("current/32/report.json"))["study"]["shaftZ"],
        }
    scope = (head, item, 120, 0.032, False)
    out = StringIO()
    table = csv.writer(out, lineterminator="\n")
    table.writerow(
        [
            "mode",
            "required_mm",
            "lift_mm",
            "offset_minus_y_mm",
            "path",
            "single_mm",
            "segment",
            "test_object",
            "status",
            "min_mm",
            "swept_common_mm3",
            "witness_y_mm",
            "witness_z_lift_mm",
            "witness_common_mm3",
            "shortfall_mm",
            "all_ok",
        ]
    )
    for args in EXAMPLES:
        report = plan(*scope, *args)
        for path in ("straight", "detour") if args == (1,) else ("detour",):
            route = report[path]
            stage = route["limiting"]
            seg = route["segments"][stage]
            body = seg["critical"]
            r = seg["checks"][body]
            direct = path == "straight"
            table.writerow(
                [
                    "direct" if direct else "auto" if len(args) == 1 else "manual",
                    args[0],
                    "" if direct else report["lift"],
                    "" if direct else report["offset"],
                    path,
                    route["length"],
                    stage + 1,
                    body,
                    r["status"],
                    r["gap"],
                    r["volume"],
                    *seg["focus"]["point"],
                    seg["focus"]["volume"],
                    round(max(0, args[0] - r["gap"]), 6) if r["status"] == "separate" else "",
                    route["ok"],
                ]
            )
    passed = 0
    for offset in OFFSETS:
        for lift in LIFTS:
            actual = plan(*scope, 1, lift, offset)["detour"]["ok"]
            if independent(lift, offset) != actual:
                raise ValueError(f"解析预期与扫掠不符，首抬 {lift} mm，让位 {offset} mm")
            passed += actual
    print(f"解析判断与实体结果一致 {len(OFFSETS) * len(LIFTS)} 组，其中满足净空 {passed} 组")
    return out.getvalue().encode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="写入新的 CSV。默认与已存留样逐字节比较。")
    dest = parser.parse_args().output
    data = run()
    if dest:
        with dest.open("xb") as file:
            file.write(data)
    elif data != (ROOT / "v04/compare.csv").read_bytes():
        raise SystemExit("与预存比较表不一致，请核对不同平台读数。")
    else:
        print("比较表与留样一致")
