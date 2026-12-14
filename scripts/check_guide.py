"""Audit the five fixed V0.31 handoffs without the CAD service or a CAD kernel."""

import json
import math
import re
from itertools import product
from zipfile import ZipFile

from .check_locator import ORIGINALS, PENDING, check_receipt, fingerprint, native
from .check_practice import DATA, require, signed

ROOT = DATA.parent / "v031"
EXAMPLES = {
    "tab": "trim",
    "web-guide": "trim",
    "rotated": "remap",
    "square": "keep",
    "reverse": "relief",
}
MEMBERS = {
    *ORIGINALS,
    "block.step",
    "block.sc",
    "block-seed.json",
    "decision.json",
    "change.json",
    "setting.json",
    "guide.step",
    "guide.json",
    "reopen.json",
    "manifest.json",
}
IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
HELD = {
    "carrier",
    "driver1",
    "head",
    "leg-0",
    "neighbor",
    "seat",
    "setting0",
    "setting1",
    "shaft",
    "shank1",
}


def get(name):
    return json.loads((ROOT / (name + ".json")).read_bytes())


def read(name, *, root=ROOT):
    with ZipFile(root / (name + ".zip")) as z:
        require(
            len(z.infolist()) == len(MEMBERS)
            and set(z.namelist()) == MEMBERS
            and sum(i.file_size for i in z.infolist()) < 16 * 1024**2,
            "members",
        )
        files = {key: z.read(key) for key in MEMBERS}
    require(
        json.loads(files["manifest.json"])
        == {k: fingerprint(v) for k, v in files.items() if k != "manifest.json"},
        "manifest",
    )
    for key, h in ORIGINALS.items():
        require(
            (signed(native(files[key])) if key.endswith(".sc") else fingerprint(files[key])) == h,
            "prior " + key,
        )
    require(
        signed(native(files["block.sc"]))
        == "19e9ee6566396f7e9a52dd9009d81af1910a2edb898a8a660adab9e8ab6207f4",
        "datum blocks",
    )
    return files


# Deliberately limited to the two Part 21 encodings in these fixtures.
def geom(raw):
    data = re.sub(r"\s+", "", raw.decode("ascii")).split("DATA;")[1].split("ENDSEC;")[0]
    require(
        "SI_UNIT(.MILLI.,.METRE.)" in data and data.count("MANIFOLD_SOLID_BREP(") == 1,
        "units / solid",
    )
    items = dict(re.findall(r"(#\d+)=([^;]+);", data))

    def args(s):
        return s.split("('',", 1)[1][:-1].split(",")

    def vec(i):
        return tuple(round(float(x), 7) for x in items[i].split("('',(")[1][:-2].split(","))

    vertices = [vec(args(x)[0]) for x in items.values() if x.startswith("VERTEX_POINT(")]
    axes = []
    for s in items.values():
        if s.startswith("CYLINDRICAL_SURFACE("):
            ref, r = args(s)
            origin, axis, _ = args(items[ref])
            axes.append((vec(origin), vec(axis), round(float(r), 7)))
    return vertices, axes


def apply(m, xyz, w=1):
    return tuple(
        round(sum(a * b for a, b in zip(m[i : i + 4], (*xyz, w), strict=True)), 7)
        for i in (0, 4, 8)
    )


def edges(reach, reverse):
    return (34 - reach, 37) if reverse else (31, 34 + reach)


def points(raw, matrix, reach, reverse=False):
    vertices, axes = geom(raw)
    # The rebuilt +Z cylinder uses a +X seam even after clocking the input by 180°.
    seam = 32.7 if reverse and matrix != IDENTITY else 35.3
    expect = set(product(edges(reach, reverse), (-14, -8), (18, 20))) | {
        (seam, -11, 20),
        (seam, -11, 28),
    }
    require(
        len(vertices) == 10 and {apply(matrix, xyz) for xyz in vertices} == expect, "pin vertices"
    )
    require(
        [(apply(matrix, c), apply(matrix, n, 0), r) for c, n, r in axes]
        == [((34, -11, 20), (0, 0, 1), 1.3)],
        "pin cylinder",
    )


def seat(raw, matrix):
    vertices, axes = geom(raw)
    corners = set(product((-36, 36.65), (-24, 24), (20, 30))) | set(
        product((35.4,), (-11, 11), (20, 30))
    )
    require(
        len(vertices) == 12 and {apply(matrix, x) for x in vertices} == corners, "base vertices"
    )
    require(
        sorted((apply(matrix, c), apply(matrix, n, 0), r) for c, n, r in axes)
        == [((34, y, 20), (0, 0, 1), 1.4) for y in (-11, 11)],
        "through bores",
    )


def check_motion(i, reach, reverse):
    low, high = edges(reach, reverse)
    rail = i["rail"]
    gap = max(0, round(39 - high, 7))
    intervals = (
        [
            {
                "feature": "handle",
                "exit": [18 - 15, 20 - 14],
                "entry": [12 - (20 - 14), 12 - (18 - 15)],
            }
        ]
        if high >= 39
        else []
    )
    require(
        rail["start"]["safe"] and rail["end"]["safe"] and rail["intervals"] == intervals, "stroke"
    )
    path = rail["path"]
    require(
        path["required"] == 0.2
        and path["lower"] == path["gap"] == gap
        and path["safe"] == (gap >= 0.2)
        and i["issues"] == (["rail"] if intervals else []),
        "beam",
    )
    require(
        i["released"]["safe"]
        and i["released"]["lower"] >= 0.2
        and i["basePath"] == i["seat"] == "contact",
        "seat",
    )
    pad = (min(high, 36.65) - low) * 6 - math.pi * 1.4**2
    require(abs(i["pad"] - pad) < 1e-7 and i["length"] == min(10, 8), "contact area")
    require(
        i["reach"] == reach
        and i["bounds"] == [low, -14, 18, high, -8, 28]
        and abs(i["volume"] - ((reach + 3) * 6 * 2 + math.pi * 1.3**2 * 8)) < 1e-7,
        "material",
    )


def check_review(name, v):
    square = name == "square"
    reverse = name == "reverse"
    length = 3 if square else 8
    placed = v["plan"]["placement"]
    req = v["request"]
    original = (
        ROOT / (("tab" if name in ("web-guide", "reverse") else name) + ".step")
    ).read_bytes()
    require(
        fingerprint(original) == req["sha256"] and v["baseSha"] == ORIGINALS["base.step"],
        "source bytes",
    )
    require(
        placed["free"] == 0
        and placed["state"] == "located"
        and placed["center"] == [34, -11, 20]
        and placed["clock"] == [-1 if reverse else 1, 0, 0]
        and placed["bore"] == {"x": 34, "y": -11, "diameter": 2.8, "id": 7},
        "alignment",
    )
    require(
        req["links"]
        == {
            "bore": 7,
            "clock": 3 if reverse else 5,
            "dx": 0,
            "dy": 0,
            "flip": False,
            "pin": 7,
            "seat": 6,
            "shoulder": 3,
            "side": 6,
            "slide": 3,
            "spin": 0,
        },
        "references",
    )
    points(original, placed["matrix"], length, reverse)
    require(
        req["phase"] == "temporary"
        and req["instruction"] == "沿原孔导向，能抽出，只许缩短手柄"
        and req["manual"] is None
        and req["authority"] == "工装 T21",
        "permit",
    )
    require(
        req["beam"] == {"lo": [39, -20, 14], "hi": [43, 20, 15], "owner": "现场 R1"}
        and [req[k] for k in ("travel", "clearance", "radial", "play", "length", "area", "retain")]
        == [12, 0.2, 0.05, 0.25, 7.5, 24, 2.5 if square else 4],
        "criteria",
    )
    limits = req["limits"]
    require(
        limits
        == {"boreMin": 2.78, "boreMax": 2.82, "pinMin": 2.58, "pinMax": 2.62, "drawing": "孔销 T1"},
        "drawing",
    )
    low = round(limits["boreMin"] - limits["pinMax"], 7)
    high = round(limits["boreMax"] - limits["pinMin"], 7)
    require(
        v["plan"]["fit"]
        == {
            "nominal": 0.2,
            "nominalRadial": 0.1,
            "min": low,
            "max": high,
            "offset": 0,
            "radial": low / 2,
            "ok": low / 2 >= req["radial"] and high <= req["play"],
        },
        "fit",
    )
    require(
        v["shape"] == [2.6, 8, 2, length, 3, 3, 3]
        and v["state"] == ("keep" if square or reverse else "trim"),
        "intent",
    )
    require(
        v["neighbor"] == (None if square or reverse else {"reach": 4.9, "gap": 0.1}), "next size"
    )
    check_motion(v["before"], length, reverse)
    check_motion(
        v["after"],
        length if reverse else min(length, round(39 - 34 - req["clearance"], 7)),
        reverse,
    )


def check_proof(p, v, raw):
    require(
        fingerprint(raw) == p["step"]
        and p["bounds"] == v["after"]["bounds"]
        and p["preview"] == v["preview"],
        "export",
    )
    points(raw, IDENTITY, v["after"]["reach"], v["request"]["links"]["clock"] == 3)
    require(p["omittedDuringSetup"] == ["shank0", "driver0"], "phase")
    checks = p["checks"]
    require(
        set(checks) == {"sweep", "beam"}
        and set(checks["sweep"]) == HELD
        and set(checks["beam"]) == HELD | {"shank0", "driver0"},
        "protected parts",
    )
    for row in checks.values():
        for name, f in row.items():
            need = 1 if name in {"shaft", "leg-0", "neighbor", "seat"} else 0.2
            require(
                f["safe"]
                and f["status"] == "separate"
                and f["required"] == need
                and f["lower"] >= need
                and f["lower"] <= f["gap"] + 1e-6,
                "spacing",
            )
    require(set(p["channels"]) == {"P01", "P02"}, "channels")
    for row in p["channels"].values():
        require(
            set(row) == {"beam", "sweep"}
            and all(
                f["safe"]
                and f["id"] == k
                and f["status"] == "clear"
                and f["lower"] >= 0.2
                and abs(f["gap"] - f["movement"] - f["lower"]) < 1e-7
                for k, f in row.items()
            ),
            "channel",
        )


def audit(name, files):
    def member(n):
        return json.loads(files[n + ".json"])

    report = member("guide")
    v = report["review"]
    setting, change, ticket = member("setting"), member("change"), member("reopen")
    check_receipt(report)
    check_receipt(v, "preview")
    check_receipt(setting)
    check_receipt(ticket, "checksum")
    require(
        report["format"] == "cad-design/guide-1"
        and report["setting"] == setting["receipt"]
        and setting["confirmed"]
        and report["state"] == setting["state"] == "conditional",
        "prior setting",
    )
    require(
        report["pending"]
        == PENDING
        + [
            "emptyBeforeFastening",
            "removeBeforeFastening",
            "shaftFormAndFinish",
            "clockRetention",
            "toolForce",
            "actualSweepAndGrip",
        ],
        "open conditions",
    )
    require(
        report["confirmation"]
        == {"confirmed": True, "trial": True, "remove": True, "preview": v["preview"]},
        "acceptance",
    )
    require(
        change == get("change") == ticket["record"] and signed(change) == v["request"]["source"],
        "origin",
    )
    require(
        ticket["format"] == "cad-design/guide-input-1"
        and ticket["previous"] == report["receipt"]
        and ticket["request"] == v["request"]
        and ticket["shape"] == v["shape"],
        "handoff",
    )
    seat(files["base.step"], setting["transforms"]["base"])
    check_review(name, v)
    check_proof(report["proof"], v, files["guide.step"])
    require(v == get("failures" if name == "reverse" else "cases")[EXAMPLES[name]], "trial archive")
    return report


def controls():
    paths = get("drivers")
    require(set(paths) == {"driver0", "driver1"}, "tools")
    for name, y, z in [("driver0", -11, -6), ("driver1", 11, 14)]:
        case = paths[name]
        require(
            case["beam"] == {"lo": [33, y - 1, z], "hi": [35, y + 1, z + 1], "owner": "现场 R2"}
            and case["status"] == 422
            and name in case["detail"],
            "driver check",
        )
    cases = get("cases")
    for k, n, slide, spin in [
        ("loose", 6, True, True),
        ("axis", 2, True, True),
        ("axial", 1, False, True),
        ("clock", 1, True, False),
        ("full", 0, False, False),
    ]:
        p = cases[k]
        require((p["free"], p["slideFree"], p["spinFree"]) == (n, slide, spin), "partial " + k)
    require(cases["full"] == cases["trim"]["plan"]["placement"], "solve")
    samples = get("failures")
    require(
        samples.pop("symmetry") == {"links": None, "sides": [1, 2, 4, 6], "state": "ambiguous"},
        "square",
    )
    reasons = {
        "occupied": "phase",
        "missing": "unknown",
        "bounds": "boundary",
        "near": "rail",
        "tight": "limits",
        "rattle": "limits",
        "retain": "rail",
        "smallPad": "area",
        "offset": "limits",
        "shortStroke": "stroke",
        "noChange": "rail",
        "short": "guide",
        "oversize": "diameter",
    }
    require(set(samples) == set(reasons) | {"manual", "relief", "bore8"}, "controls")
    for k, v in samples.items():
        check_receipt(v, "preview")
        raw = (ROOT / ((k if k in {"short", "oversize"} else "tab") + ".step")).read_bytes()
        require(fingerprint(raw) == v["request"]["sha256"], k)
        a = v["after"]
        if k in reasons:
            require(v["state"] in {"check", "review"} and reasons[k] in a["issues"], k)
        else:
            require(
                not a["issues"]
                and (v["state"], a["reach"])
                == {"manual": ("manual", 4.7), "relief": ("keep", 8), "bore8": ("trim", 4.8)}[k],
                k,
            )
    require(
        samples["near"]["after"]["rail"]["path"]["lower"] == 0.1
        and samples["offset"]["plan"]["fit"]["radial"] == 0.04
        and samples["short"]["after"]["length"] == 6,
        "counterexamples",
    )


def main():
    controls()
    api = read("tab")
    for name in EXAMPLES:
        files = read(name)
        report = audit(name, files)
        if name == "web-guide":
            require(
                files["reopen.json"] == (ROOT / "reopen.json").read_bytes()
                and files["change.json"] == (ROOT / "change.json").read_bytes(),
                "loose files",
            )
            require(
                files["guide.step"].split(b"DATA;")[1] == api["guide.step"].split(b"DATA;")[1],
                "STEP payload",
            )
            other = json.loads(api["guide.json"])["proof"]
            require({**other, "step": report["proof"]["step"]} == report["proof"], "web proof")
        print(
            name,
            report["receipt"][:12],
            report["review"]["state"],
            report["review"]["after"]["reach"],
        )


if __name__ == "__main__":
    main()
