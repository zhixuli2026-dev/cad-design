"""Audit the six retained two-hole layouts with Python's standard library."""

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

from .check_chain import same
from .check_chain import sample as upstream
from .check_incoming import check, near
from .check_reviews import DATA, fingerprint

ROOT = DATA / "v022"
ARCHIVES = {
    "joint-v022.zip": "5fcc60b93c55fb042ba9fd9d542574f4ef307c650f60df4f2016e2c3d7d4475b",
    "joint-web.zip": "e5800e80831fb330b6762a53f5c27be241a82b59886f30b1033c21300b1876c0",
}
# pitch, axis, radial error, turn limit, access depth, state, failure and unproven lists
EXAMPLES = {
    "blocked": (22, 34, 0.02, 1.5, 30, "fail", ["depth"], []),
    "pass": (22, 34, 0.02, 1.5, 36, "pass", [], []),
    "loose": (22, 34, 0.05, 1.5, 36, "fail", ["fit"], ["turn"]),
    "angle": (22, 34, 0.02, 1.2, 36, "review", [], ["turn"]),
    "edit": (20, 33.8, 0.02, 1.5, 36, "pass", [], []),
    "web": (22, 34, 0.02, 1.5, 36, "pass", [], []),
}
FIELDS = (
    "case",
    "side_y_mm",
    "feed_mm",
    "screw_tip_z_mm",
    "driver_end_z_mm",
    "free_z_mm",
    "base_web_mm",
    "shoulder_radial_mm",
    "play_limit_deg",
    "nominal_contact_mm2",
    "design",
)


def sample(name, d):
    pitch, x, q, limit, depth, state, failed, missing = EXAMPLES[name]
    check(d["format"] == "cad-design/mount-joint-1" and d["engine"] == "0.62.0", "format")
    check(
        fingerprint({k: v for k, v in d.items() if k not in {"receipt", "head"}}) == d["receipt"],
        "receipt",
    )
    req = d["request"]
    b = req["basis"]
    p = d["layout"]
    s = d["source"]
    a = d["proof"]
    check(
        req["confirmed"]
        and req["preview"]
        == p["digest"]
        == fingerprint({"basis": b, "result": {k: v for k, v in p.items() if k != "digest"}}),
        "preview",
    )
    check(b["parent"] == {"request": s["request"], "receipt": s["receipt"]}, "source")
    check(len(list(upstream("proposal", s))) == 16, "original X witnesses")
    check(
        b["instruction"] == "允许下装，两件可开孔，安装件可加宽至 28 mm"
        and [b[k] for k in ("hardware", "process", "access", "authority")]
        == ["配套 F2", "孔组 P6", "装配 A6", "设计纪要 S2"],
        "authority",
    )
    check(b["axis"] == ("33.8" if name == "edit" else None), "explicit or selected")
    same(
        [float(b[k]) for k in ["pitch", "radial", "turn", "depth"]],
        [pitch, q, limit, depth],
        "inputs",
    )
    check(
        p["maxWidth"] == 28
        and not p["blocked"]
        and p["spec"] == "F2-1"
        and p["locked"] == ["land16", "head", "neighbor", "station", "tasks", "stack"],
        "permissions",
    )
    check(p["top"] == {"required": 4.9, "available": 2.7, "deficit": 2.2}, "top")
    span = pitch + 6
    same([p["span"], p["pitch"], p["axis"]], [span, pitch, x], "layout")
    same(p["range"], [33.40 + q, 34.19 - q], "limits")
    # Construct both axes at all signed collinear extremes. A radial disk
    # reaches its full displacement along the common error direction.
    stack = []
    for u, du, dv, diam, shank, k, h in product((-1, 1), repeat=7):
        pilot = x + u * 0.10 + q * du
        through = x + q * dv
        r = (2.8 + diam * 0.02) / 2
        shoulder = (2.4 + shank * 0.01) / 2
        edge = 36.65 + k * 0.05
        left = 31.30 + u * 0.10 - h * 0.10
        stack.append(
            (
                r - shoulder - abs(pilot - through),
                edge - through - r,
                pilot - left - 1,
                edge - pilot - 2.2,
                2.2 - r - abs(pilot - through),
            )
        )
    fit, web, foot, head, ring = [min(vals) for vals in zip(*stack, strict=True)]
    same([p["fit"], p["offset"], p["room"]], [fit, 0.1 + 2 * q, depth - 32], "spare")
    same(
        [p["web"][k] for k in ["foot", "base", "head", "ring", "roof", "side", "band", "seat"]],
        [foot, web, head, ring, 1.7, 2 - q, pitch / 2 - 8 - 1.41 - q, x - 31.41 - q],
        "metal",
    )
    # Law of cosines on either half of the hole pattern.
    angle = math.degrees(math.acos(1 - 2 * ((0.215 + 2 * q) / pitch) ** 2))
    near(p["play"], angle, "rotation")
    check(
        d["state"] == state
        and d["failed"] == failed
        and d["unproven"] == missing
        and p["misses"] == failed + missing,
        "outcome",
    )
    check(
        (fit >= 0.02 and depth >= 32.5 and angle <= limit) == (state == "pass"),
        "independent result",
    )
    check(
        d["pending"]
        == [
            "fixture",
            "threads",
            "preload",
            "strength",
            "machining",
            "otherAxes",
            "headJoint",
            "fullBase",
            "installation",
            "metrology",
            "travel",
        ],
        "limits",
    )
    same(a["plate"], [-1, 0, 0, 39.75, 0, -1, 0, -span / 2, 0, 0, 1, 30], "plate datum")
    same(a["base"], [1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20], "base datum")
    same(a["blindAndHead"][0], [34, -2.5, 64.5, 39.75, 2.5, 69.5], "head")
    near(a["plateVolume"], span * 5.75 * (46 + 2.7) - math.pi * (6.25 * 5.75 + 8), "plate")
    near(a["baseVolume"], 72.65 * 480 - math.pi * 1.4**2 * 20, "base")
    contact = 5.35 * span - 2 * math.pi * 1.4**2
    near(a["contact"], contact, "contact")
    near(a["protected"], 5.35 * 16, "protected")
    check([r["code"] for r in a["rays"]] == ["P01", "P02"], "duties")
    for y, r in zip((0, 2), a["rays"], strict=True):
        check(r["status"] == "clear" and r["id"] == "carrier", "visibility")
        same(r["origin"], [22.1, y, 63], "long ray")
        same(r["end"], [15.7166903257, y, 63], "target")
    guards = a["certificates"]
    check(
        set(guards)
        == {f"carrier-{obj}" for obj in ("seat", "shaft", "neighbor", "leg-0")}
        | {
            f"driver{i}-{obj}"
            for i in range(2)
            for obj in ("seat", "shaft", "head", "neighbor", "leg-0")
        },
        "station coverage",
    )
    for entry in guards.values():
        check(
            entry["safe"] and entry["status"] == "separate" and entry["lower"] >= entry["required"],
            "sweep",
        )
    near(guards["carrier-seat"]["lower"], 1.1, "seat")
    near(guards["carrier-leg-0"]["lower"], 17.9, "pickup")
    check(len(a["positions"]) == len(a["through"]) == len(a["blindAndHead"]) - 1 == 2, "pair")
    for i, y in enumerate([-pitch / 2, pitch / 2]):
        bolt = a["positions"][i]
        same(bolt["origin"], [x, y, 20], "F2 origins")
        same(a["through"][i], [x - 1.4, y - 1.4, 20, x + 1.4, y + 1.4, 30], "bores")
        same(a["blindAndHead"][i + 1], [x - 1, y - 1, 30, x + 1, y + 1, 34], "taps")
        near(bolt["annulus"], math.pi * (2.2**2 - 1.4**2), "underside")
        floor = bolt["floor"]
        check(floor["status"] == ("interference" if depth < 32 else "separate"), "barrier")
        near(floor["exactGap"], max(0, depth - 32), "approach")
        near(
            floor["volume"], math.pi * (2.5 + 0.1 + q) ** 2 if depth == 30 else 0, "envelope volume"
        )
        for i2 in range(29):
            feed = i2 / 2
            tip = 19 + feed
            end = tip - 13 - 2 - 16
            yield (
                name,
                y,
                feed,
                tip,
                end,
                end - (20 - depth),
                round(web, 6),
                round(fit, 6),
                round(angle, 7),
                round(contact, 6),
                state,
            )


def package(path):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == ARCHIVES[path.name], "archive")
    with ZipFile(BytesIO(raw)) as z:
        entries = [
            "base.sc",
            "base.step",
            "base-seed.json",
            "carrier.sc",
            "carrier.step",
            "carrier-seed.json",
            "F2.step",
            "review.json",
        ]
        check(sorted(z.namelist()) == sorted([*entries, "manifest.json"]), "files")
        check(
            json.loads(z.read("manifest.json"))
            == {
                "format": "cad-design/mount-joint-1",
                "units": "mm",
                "files": {n: sha256(z.read(n)).hexdigest() for n in entries},
            },
            "manifest",
        )
        for key, n in [("F2", 7), ("carrier", 13), ("base", 8)]:
            check(z.read(key + ".step").count(b"ADVANCED_FACE(") == n, "faces")
        for key, params in [
            ("base", ["72.65 mm", "length", "48"]),
            ("carrier", ["5.75 mm", "2.7 mm", "toe", "wall", "wall", "46"]),
        ]:
            with ZipFile(BytesIO(z.read(key + ".sc"))) as part:
                check(
                    [x["expr"] for x in json.loads(part.read("document.json"))["params"]] == params,
                    "live dimensions",
                )
        return json.loads(z.read("review.json"))


def audit(folder=ROOT):
    cases = json.loads((folder / "joint-cases.json").read_bytes())
    check(set(cases) == set(EXAMPLES) - {"web"}, "inventory")
    check(
        package(folder / "joint-v022.zip")
        == {k: v for k, v in cases["pass"].items() if k != "head"},
        "service evidence",
    )
    cases["web"] = package(folder / "joint-web.zip")
    check(cases["web"]["proof"] == cases["pass"]["proof"], "browser")
    for name in EXAMPLES:
        yield from sample(name, cases[name])


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("folder", type=Path, nargs="?", default=ROOT)
    options.add_argument("--output", type=Path)
    args = options.parse_args()
    rows = [FIELDS, *audit(args.folder)]
    if args.output:
        with args.output.open("x", encoding="ascii", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows(rows)
    else:
        csv.writer(sys.stdout, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    main()
