"""Recalculate all sixteen signed X combinations for both V0.21 samples, without a CAD engine."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from io import BytesIO
from itertools import product
from pathlib import Path
from zipfile import ZipFile

from .check_incoming import check, near
from .check_reviews import DATA, fingerprint

ROOT = DATA / "v021"
ARCHIVES = {
    "chain-v021.zip": "c27857c92cf3a33ad1b9e23ac73a2cefab2053abea3f1d2812d50190bd72a219",
    "chain-web.zip": "3c26fb45384e429f4a3404d12e996eb2ae795619a81b916fa27b267549d523d3",
}
# w, t, extra material, common installation shift, machining error, expected result.
EXAMPLES = {
    "locked": (6, 3, 0, 0.1, 0.1, "fail"),
    "hit": (6, 3, 0, 0.1, 1.2, "fail"),
    "proposal": (5.75, 2.7, 0.65, 0.1, 0.1, "pass"),
    "manual": (5.7, 2.65, 0.8, 0.1, 0.1, "pass"),
    "reserve": (5.8, 2.75, 0.65, 0.1, 0.1, "fail"),
    "short": (5.5, 2.45, 1.15, 0.35, 0.1, "fail"),
    "web": (5.75, 2.7, 0.65, 0.1, 0.1, "pass"),
}
FIELDS = (
    "case",
    "corner",
    "common_mm",
    "machined_toe_mm",
    "machined_wall_mm",
    "base_edge_mm",
    "foot_left_mm",
    "signed_seat_mm",
    "contact_width_mm",
    "outer_x_mm",
    "P01_mm",
    "P02_mm",
    "result",
)


def same(seq, expected, label):
    for x, y in zip(seq, expected, strict=True):
        near(x, y, label)


def sample(name, data):
    w, t, p, e, h, state = EXAMPLES[name]
    check(data["engine"] == "0.62.0" and data["format"] == "cad-design/mount-chain-1", "version")
    check(
        data["receipt"]
        == fingerprint({k: v for k, v in data.items() if k not in {"head", "receipt"}}),
        "receipt",
    )
    req = data["request"]
    b = req["basis"]
    a = data["plan"]
    plan = a[req["choice"]]
    check(
        req["confirmed"] is True
        and req["preview"]
        == a["digest"]
        == fingerprint({"basis": b, "result": {k: v for k, v in a.items() if k != "digest"}}),
        "preview",
    )
    check(b["datum"] == "base-left-x", "datum")
    same(
        [float(b[k]) for k in ("mount", "toeTol", "wallTol", "baseTol", "reserve")],
        [e, h, 0.05, 0.05, 0.1],
        "limits",
    )
    check(
        [b[k] for k in ("process", "assembly", "edge", "authority")]
        == ["机加公差 K1", "装配 K2", "接口 K3", "改型纪要 M1"],
        "sources",
    )
    check(a["locked"] == ["head", "neighbor", "bearing", "outside", "tasks"], "locks")
    cap = 0 if name == "locked" else 1.5 if name == "short" else 1
    check(a["permission"] == {"extend": cap, "thin": 0.5 if cap else 0}, "permission")
    orig = b["parent"]["request"]
    check(
        (orig["bearing"], orig["outside"], orig["station"], orig["wall"], orig["toe"])
        == ("5", "40", "A", "6", "3"),
        "original",
    )
    check(
        a["face"] == 34
        and data["source"]["pose"]["x"] == 28
        and data["source"]["pose"]["base"] == 1,
        "frame",
    )
    check(
        data["source"]["pose"]["sha256"]
        == sha256((DATA / "v011/bridge.step").read_bytes()).hexdigest(),
        "head STEP",
    )
    check(
        data["source"]["prior"]["neighbors"][0]["pose"]["sha256"]
        == sha256((DATA / "v015/tab.step").read_bytes()).hexdigest(),
        "fixed STEP",
    )
    check(plan["wall"] == w and plan["toe"] == t and plan["extra"] == p, "sizes")
    check(plan["baseVolumeAdded"] == round(p * 480, 6), "cost")
    check(data["state"] == state and not data["unproven"], "result")
    check(
        data["pending"]
        == [
            "fastening",
            "fabrication",
            "stiffness",
            "metrology",
            "installation",
            "travel",
            "otherAxes",
            "baseInterfaces",
        ],
        "scope",
    )
    failed = {
        "locked": ["seat", "bearing", "outside"],
        "hit": ["seat", "bearing", "outside"],
        "reserve": ["reserve-seat", "reserve-outside"],
        "short": ["ray-P02"],
    }.get(name, [])
    check(data["failed"] == failed, "blockers")
    g = data["proof"]
    same(g["mountMatrix"], [-1, 0, 0, 34 + w, 0, -1, 0, -8, 0, 0, 1, 30], "plate frame")
    same(g["baseMatrix"], [1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20], "base frame")
    cyl = math.sqrt(16**2 - (63 - 60.002393420183296) ** 2)

    def measure(signs):
        a0, a1, a2, a3 = signs
        u = round(e * a0, 4)
        face = 34 + u
        toe = t + a1 * h
        wall = w + a2 * 0.05
        edge = 36 + p + a3 * 0.05
        lo = face - toe
        hi = face + wall
        distance = 22 + u - cyl
        return [
            u,
            toe,
            wall,
            edge,
            lo,
            lo - 30,
            min(hi, edge) - lo,
            max(hi, edge),
            distance,
            distance,
        ]

    rows = []
    for i, signs in enumerate(product((-1, 1), repeat=4)):
        row = measure(signs)
        rows.append(row)
        yield (name, i + 1, *(round(n, 7) for n in row), state)
    gap, width, right = min(r[5] for r in rows), min(r[6] for r in rows), max(r[7] for r in rows)
    same([plan["gap"], plan["width"], plan["outside"]], [gap, width, right], "worst cases")
    same(
        [plan["margins"][k] for k in ("seat", "bearing", "outside")],
        [gap - 1, width - 5, 40 - right],
        "actual reserves",
    )
    ok = (
        gap >= 1.1 - 1e-8
        and width >= 5.1 - 1e-8
        and right <= 39.9 + 1e-8
        and all(6 < r[8] < 7 for r in rows)
    )
    check(ok == (state == "pass"), "independent conclusion")
    lower = 34 + e + h + 0.05 + 5.1 - (36 + p)
    near(plan["interval"][0], lower, "lower bound")
    near(plan["interval"][1], 2.9 - e - h, "upper bound")
    guard = g["certificates"]
    for key, n in [
        ("carrier-seat", max(0, gap)),
        ("carrier-leg-0", 18 - e),
        ("head-leg-0", 2.5 - e),
        ("base-leg-0", 14.002393420183296),
        ("carrier-neighbor", math.hypot(44 - (34 + w + e + 0.05), 12)),
    ]:
        near(guard[key]["lower"], n, key)
        check(guard[key]["safe"] == (n >= 1), key + " verdict")
    corners = {
        "nominal": (0, 0, 0, 0),
        "seat": (-1, 1, 1, 1),
        "bearing": (1, -1, -1, -1),
        "outside": (1, 1, 1, 1),
    }
    for case, key in zip(g["cases"], corners, strict=True):
        check(case["name"] == key, "position")
        u, toe, wall, edge, lo, gap, width, _, distance, _ = measure(corners[key])
        f = 34 + u
        same(case["bounds"], [lo, -8, 30, f + wall, 8, 76], "carrier extent")
        same(case["base"], [-36, -24, 20, edge, 24, 30], "base edge")
        same(case["bore"], [f, -2.5, 64.5, f + wall, 2.5, 69.5], "hole")
        same(case["sourceBore"], [f - 12, -2.5, 64.5, f, 2.5, 69.5], "head axis")
        near(case["volume"], 16 * wall * (46 + toe) - math.pi * 6.25 * wall, "part volume")
        near(case["contact"], 192 - math.pi * 6.25, "head interface")
        near(case["width"], width, "base contact")
        near(case["seat"]["gap"], max(0, gap), "gap")
        near(case["seat"]["volume"], max(0, -gap) * 16 * min(wall, 6), "overlap")
        for ray, (code, y, low, high) in zip(
            case["rays"], [("P01", 0, 3, 7), ("P02", 2, 6, 10)], strict=True
        ):
            check(
                ray["code"] == code
                and ray["status"] == ("pass" if low < distance < high else "fail"),
                "task",
            )
            same(ray["origin"], [22 + u, y, 63], "port")
            same(ray["end"], [cyl, y, 63], "target")
            near(ray["distance"], distance, "distance")
            check(
                {c["id"] for c in ray["channels"] if c["status"] == "clear"}
                == {"seat", "base", "head", "neighbor", "carrier"},
                "path",
            )


def package(path):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == ARCHIVES[path.name], "original design ZIP")
    with ZipFile(BytesIO(raw)) as z:
        names = [
            "review.json",
            "carrier.sc",
            "carrier.step",
            "carrier-seed.json",
            "base.sc",
            "base.step",
            "base-seed.json",
        ]
        check(sorted(z.namelist()) == sorted([*names, "manifest.json"]), "members")
        check(
            json.loads(z.read("manifest.json"))
            == {
                "format": "cad-design/mount-chain-1",
                "units": "mm",
                "files": {n: sha256(z.read(n)).hexdigest() for n in names},
            },
            "manifest",
        )
        for part, expressions, n in [
            ("base", ["72.65 mm", "length", "48"], 6),
            ("carrier", ["5.75 mm", "2.7 mm", "toe", "wall", "wall", "46"], 9),
        ]:
            with ZipFile(BytesIO(z.read(part + ".sc"))) as native:
                doc = json.loads(native.read("document.json"))
                check(
                    doc["units"] == "mm" and [p["expr"] for p in doc["params"]] == expressions,
                    "live dimensions",
                )
            check(z.read(part + ".step").count(b"ADVANCED_FACE(") == n, "face count")
        return json.loads(z.read("review.json"))


def audit(folder=ROOT):
    cases = json.loads((folder / "chain-cases.json").read_bytes())
    check(set(cases) == set(EXAMPLES) - {"web"}, "inventory")
    check(
        package(folder / "chain-v021.zip")
        == {k: v for k, v in cases["proposal"].items() if k != "head"},
        "API",
    )
    cases["web"] = package(folder / "chain-web.zip")
    check(cases["web"]["proof"] == cases["proposal"]["proof"], "browser evidence")
    for name in EXAMPLES:
        yield from sample(name, cases[name])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = [FIELDS, *audit(args.folder)]
    if args.output:
        with args.output.open("x", encoding="ascii", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    else:
        csv.writer(sys.stdout, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    main()
