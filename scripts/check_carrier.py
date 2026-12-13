"""Independently reconstruct the released V0.20 example dimensions, contacts and rays."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from .check_incoming import check, near
from .check_reviews import DATA, fingerprint

ROOT = DATA / "v020"
HEAD = "7b7eddc9ef7469b0a35a2629c642d0ff662c746faee672989d7e511b70422d7a"
GUARD = "933294329ea26563bb7f6c71a102ba2183527c4a75811958337f6de9ddd29749"
PACKS = {
    "carrier-v020.zip": "64e507bb0d659d29b6c61e283276c351dc762879a94f04923c0d0ffae3573d4d",
    "carrier-edit.zip": "b9e78a651633ba87ed87997efd4929fe5aa80f1e541574f5fe40c86f29cc191d",
}
CASES = {
    "base": (28, 6, 3),
    "collision": (28, 6, 6),
    "bearing": (28, 6, 2),
    "outside": (28, 7, 3),
    "touch": (28, 6, 4),
    "tight": (28, 6, 3.01),
    "gap": (28, 6, 3.1),
    "slim": (28, 5, 3),
    "fractional": (28, 4.1, 2.8),
    "signed": (28, 6, 3),
    "split_a": (27, 6, 2),
    "split_b": (29, 5, 4),
}
FIELDS = (
    "case",
    "station",
    "x_mm",
    "wall_mm",
    "toe_mm",
    "volume_mm3",
    "head_mm2",
    "base_mm2",
    "seat_gap_mm",
    "seat_overlap_mm3",
    "neighbor_gap_mm",
    "lift_mm",
    "tasks",
    "distance_mm",
    "issues",
)
PENDING = [
    "fastening",
    "fabrication",
    "stiffness",
    "metrology",
    "installation",
    "travel",
    "deviation",
]


def vector(seq, target, label):
    for x, y in zip(seq, target, strict=True):
        near(x, y, label)


def study(name, record):
    x, w, t = CASES[name]
    f = x + 6
    low = f - t
    high = f + w
    a = 4.8 if name == "fractional" else 5
    expected = {"split_a": ["P01"], "split_b": ["P02"], "signed": ["单点"]}.get(
        name, ["P01", "P02"]
    )
    site = {"signed": "single", "split_b": "B"}.get(name, "A")
    check(
        record["head"] == 1
        and record["format"] == "cad-design/carrier-1"
        and record["engine"] == "0.62.0",
        "version",
    )
    check(
        record["receipt"]
        == fingerprint({k: v for k, v in record.items() if k not in {"receipt", "head"}}),
        "receipt",
    )
    check(
        record["pose"]
        == {"base": 1, "sha256": HEAD, "x": x, "y": 0, "z": 60, "rx": 0, "ry": 0, "rz": 90},
        "pose",
    )
    check(record["pending"] == PENDING, "pending scope")
    r, src, g = record["request"], record["source"], record["geometry"]
    check(r["station"] == site and r["confirmed"] is True, "site")
    check(
        (r["interface"], r["pad"], r["joint"]) == ("rear-x-5", "base-top-30", "face-pad"),
        "interface",
    )
    check((r["headSource"], r["baseSource"]) == ("检测头接口 H12", "支架布置 F03"), "basis")
    check(
        tuple(float(r[k]) for k in ("wall", "toe", "outside", "bearing")) == (w, t, 40, a),
        "decision",
    )
    check(src["target"] == 1, "target")
    guard = src["request"]["neighbors"][0]
    check(
        src["neighbors"]
        == [
            {
                "id": guard["ref"]["id"],
                "clearance": 1,
                "pose": {**record["pose"], "sha256": GUARD, "x": 45, "z": 88},
            }
        ],
        "fixed guard",
    )
    check(guard["confirmed"] is True and guard["clearance"] == "1", "guard spec")
    check(g["faces"] == 9 and g["station"]["points"] == [[0, 0], [0, 64]], "station and faces")
    vector(g["matrix"], [-1, 0, 0, high, 0, -1, 0, -8, 0, 0, 1, 30], "transform")
    vector(g["bounds"], [low, -8, 30, high, 8, 76], "extent")
    vector(g["bore"], [f, -2.5, 64.5, high, 2.5, 69.5], "mount bore")
    vector(g["sourceBore"], [f - 12, -2.5, 64.5, f, 2.5, 69.5], "head bore")
    near(g["volume"], 16 * w * (46 + t) - math.pi * 6.25 * w, "volume")
    near(g["areas"]["head"], 192 - math.pi * 6.25, "face")
    width = min(high, 36) - low
    near(g["areas"]["base"], 16 * width, "base")
    c = g["contacts"]
    check(set(c) == {"head", "base", "seat", "shaft", "neighbor"}, "inventory")
    for key in ("head", "base"):
        check(
            c[key]["passed"] is True and c[key]["status"] == "contact" and c[key]["volume"] == 0,
            "design contact",
        )
    overlap = 16 * min(w, 6) * max(0, 30 - low)
    gap = max(low - 30, 0)
    state = "interference" if overlap else "separate" if gap else "contact"
    check(c["seat"]["status"] == state and c["seat"]["passed"] == (gap >= 1), "seat")
    near(c["seat"]["volume"], overlap, "overlap")
    near(c["seat"]["gap"], gap, "gap")
    if overlap:
        vector(c["seat"]["zone"], [low, -8, 30, 30, 8, 30 + min(w, 6)], "zone")
    for key, dist in (("neighbor", math.hypot(44 - high, 12)), ("shaft", f - 16)):
        check(c[key]["passed"] and c[key]["required"] == 1 and c[key]["status"] == "separate", key)
        near(c[key]["gap"], dist, key)
    (leg,) = g["segments"]
    check(leg["meets"] and leg["start"] == [0, 0] and leg["end"] == [0, 64], "lift")
    near(leg["gap"], f - 16, "sweep")
    # The shaft centre can move vertically past the plate. The foot stays lower
    # than its lowest tangent. The upper part of the plate governs this fixture.
    z0 = 60.002393420183296
    near(g["station"]["shaftZ"], z0, "centre")
    hit = math.sqrt(16**2 - (63 - z0) ** 2)
    check([q["code"] for q in g["rays"]] == expected, "assignment")
    if name == "signed":
        specs = {"单点": src["request"]["sight"]}
    else:
        group = src["request"]["inspection"]
        check(group["mode"] == ("split" if name.startswith("split") else "same"), "mode")
        specs = {p["code"]: p["sight"] for p in group["tasks"]}
    for ray in g["rays"]:
        y = 2 if ray["code"] == "P02" else 0
        spec = specs[ray["code"]]
        check(
            ray["source"] == spec and spec["confirmed"] is True and spec["axis"] == "+Y", "source"
        )
        check(
            float(spec["near"]) <= x - 6 - hit <= float(spec["far"])
            and float(spec["yLow"]) <= y <= float(spec["yHigh"]),
            "range",
        )
        vector(ray["origin"], [x - 6, y, 63], "origin")
        vector(ray["direction"], [-1, 0, 0], "direction")
        vector(ray["end"], [hit, y, 63], "ray end")
        near(ray["distance"], x - 6 - hit, "distance")
        check(ray["channel"]["id"] == "carrier" and ray["channel"]["status"] == "clear", "channel")
        near(ray["channel"]["gap"], 12, "line clearance")
    problems = [
        k
        for k, bad in (("bearing", width + 1e-10 < a), ("outside", high > 40), ("seat", gap < 1))
        if bad
    ]
    check(g["issues"] == problems and record["nominal"] is (not problems), "result")
    check(record["suggestion"] == {"wall": min(6, 40 - f), "toe": f - 31}, "proposal")
    return (
        name,
        site,
        x,
        w,
        t,
        g["volume"],
        g["areas"]["head"],
        g["areas"]["base"],
        round(gap, 6),
        overlap,
        c["neighbor"]["gap"],
        leg["gap"],
        "single" if name == "signed" else "+".join(expected),
        round(x - 6 - hit, 7),
        "+".join(problems) or "nominal",
    )


def package(path):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == PACKS[path.name], "original example ZIP")
    with ZipFile(BytesIO(raw)) as z:
        check(
            sorted(z.namelist())
            == ["carrier.sc", "carrier.step", "manifest.json", "review.json", "seed.json"],
            "members",
        )
        doc = json.loads(z.read("manifest.json"))
        check(
            doc
            == {
                "format": "cad-design/carrier-1",
                "units": "mm",
                "files": {
                    name: sha256(z.read(name)).hexdigest()
                    for name in z.namelist()
                    if name != "manifest.json"
                },
            },
            "manifest",
        )
        report = json.loads(z.read("review.json"))
        with ZipFile(BytesIO(z.read("carrier.sc"))) as model:
            native = json.loads(model.read("document.json"))
            check(native["units"] == "mm", "native units")
            params = {p["name"]: p["expr"] for p in native["params"]}
            req = report["request"]
            check(
                params
                == {
                    "wall": req["wall"] + " mm",
                    "toe": req["toe"] + " mm",
                    "d1": "toe",
                    "d2": "wall",
                    "d3": "wall",
                    "d4": "46",
                },
                "editable history",
            )
        step = z.read("carrier.step")
        check(step.startswith(b"ISO-10303-21;") and step.count(b"ADVANCED_FACE(") == 9, "exchange")
        return {**report, "head": 1}


def audit(folder=ROOT):
    for path, expected in ((DATA / "v011/bridge.step", HEAD), (DATA / "v015/tab.step", GUARD)):
        check(sha256(path.read_bytes()).hexdigest() == expected, "fixture")
    cases = json.loads((folder / "carrier-cases.json").read_bytes())
    check(cases.keys() == CASES.keys(), "inventory")
    for key in CASES:
        yield study(key, cases[key])
    check(package(folder / "carrier-v020.zip") == cases["base"], "service export")
    other = package(folder / "carrier-edit.zip")
    check(other["geometry"] == cases["slim"]["geometry"], "web export")
    yield ("web_edit", *study("slim", other)[1:])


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
