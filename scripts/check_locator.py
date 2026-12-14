"""Independently read the fixed M12 evidence. Standard library, no archive extraction or model execution."""

import json
import math
import re
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from .check_practice import DATA, SOURCE, require, signed

ROOT = DATA.parent / "v026"
NAMES = {
    "valid": ("conditional", [], 20, 6),
    "revised": ("conditional", [], 18, 5),
    "unproven": ("review", ["preload", "unknown"], 20, 6),
    "tight": ("review", ["capacity"], 20, 6),
    "stock": ("review", ["capacity"], 20, 6),
    "clash": ("fail", ["collision", "contact", "land"], 20, 9),
}
ORIGINALS = {
    "base.sc": "d3cec82434bf00c87cd28c7cc62a2ee1d8eb292e213533dd559bcb72ae6ac373",
    "carrier.sc": "a8e78aadf7fd2e1e0520063bcca0841a3d13f9b4c5007db74263454f9c27cd4b",
    "base.step": "1d40c536cea307c8355e2d8c32ef705d3d8d27264a8d86369343eaeeb8ae79d7",
    "carrier.step": "21ba0ddf6715ba95640527d015e008c5308b9fe133e17893b44e7db6f83fb397",
}
MEMBERS = set(ORIGINALS) | {
    "block-seed.json",
    "block.step",
    "block.sc",
    "setting.json",
    "decision.json",
    "manifest.json",
}
PAIRS = {
    "setting.zip": "valid",
    "setting-web.zip": "valid",
    "setting-revised.zip": "revised",
    "setting-cpu.zip": "revised",
}
PENDING = [
    "support",
    "preloadForce",
    "slip",
    "repeatability",
    "deformation",
    "calibration",
    "manufacturing",
]


def fingerprint(raw):
    return sha256(raw).hexdigest()


def check_receipt(d, field="receipt", extra=()):
    content = {k: v for k, v in d.items() if k not in (field, *extra)}
    require(signed(content) == d[field], field)


def near(actual, expected):
    require(math.isclose(actual, expected, abs_tol=1e-9, rel_tol=0), "numeric mismatch")


def budget(name, p, d):
    b = p["basis"]
    given = p["setup"]
    tight = name == "tight"
    raw = name == "stock"
    x, a = (0.04, 0.0664) if tight else (0.034, 0.24)
    require((b["x"], b["yaw"]) == (x, a), "control")
    require(
        (b["skin"], b["base"], b["axis"], b["stock"], b["span"]) == (39.75, 36.65, 34, 0.1, 28),
        "datums",
    )
    require(
        b["decision"]
        == (
            "d3936925509f1f75a144e2dc7e0b0def282a5c5965e337a89e57d0346f50c1af"
            if tight
            else "000cfed782604e4e04c4fcb3ce1a6eb62d2297138404adf264014e65fe7960e0"
        ),
        "decision",
    )
    require(
        given["permission"] == "removable"
        and given["authority"] == "装配 T12"
        and given["source"] == "配作 Q18"
        and given["space"] == "55"
        and not p["blocks"],
        "access",
    )
    require(
        (p["width"], p["yTol"], p["zTol"], p["edge"], p["release"], p["space"])
        == (4, 0.1, 0.1, 0.5, 8, 54.05),
        "layout",
    )
    require(
        (given["method"], given["grind"], given["seat"], given["shift"])
        == ("stock" if raw else "matched", "0.005", "0.004", "0.003"),
        "process",
    )
    require(given["transfer"] == ("" if raw or name == "unproven" else "0.006"), "transfer")

    # The residual across the shortest baseline is bounded by 2e. Use the
    # right triangle directly, rather than the online angle implementation.
    def pair(s, e):
        slope = 2 * e / (s - 4.2)
        return e + 5.75 * (math.hypot(1, slope) - 1), math.degrees(math.atan2(2 * e, s - 4.2))

    def ok(s, e):
        u, t = pair(s, e)
        return u <= x and t <= a

    def compare(result, e):
        u, t = pair(d, e)
        near(result["x"], u)
        near(result["yaw"], t)
        near(result["effective"], d - 4.2)
        require(result["ok"] is ok(d, e), "limits")

    compare(p["rawBound"], 0.1)
    cap = p["capacity"]
    require(ok(d, cap) and not ok(d, cap + 0.0001), "capacity grid")
    maximum = max(i / 10 for i in range(80, 321) if i / 20 + 2 + 0.1 + 0.5 + b["ySpread"] <= 14)
    require(p["maxSpacing"] == maximum and d <= maximum, "edge")
    if name == "unproven":
        require(
            p["missing"] == ["transfer"] and p["bound"] is p["budget"] is p["minSpacing"] is None,
            "missing evidence",
        )
        return
    e = (0.05 + 0.05 if raw else 0.006) + 0.005 + 0.004 + 0.003
    near(p["budget"], e)
    compare(p["bound"], e)
    require(
        p["minSpacing"] == next((i / 10 for i in range(80, 321) if ok(i / 10, e)), None),
        "minimum grid",
    )


def verify_case(name, r):
    check_receipt(r)
    p = r["plan"]
    check_receipt(p, "preview")
    outcome, issues, d, h = NAMES[name]
    require((r["state"], r["issues"]) == (outcome, issues), "outcome")
    require(
        r["pending"] == PENDING
        and r["confirmed"] is r["trial"] is True
        and r["preload"] is (name != "unproven"),
        "reservations",
    )
    require(
        (p["spacing"], p["land"], p["step"]) == (d, h, 3.1)
        and (p["setup"]["spacing"], p["setup"]["land"]) == (str(d), str(h)),
        "geometry",
    )
    budget(name, p, d)
    q = r["proof"]
    require(q["bounds"] == [0, -4, 0, 9.1, 0, 20], "extents")
    near(q["volume"], 4 * (9.1 * h + 4 * (12 - h) + 6 * 8))
    require(q["count"] == len(q["placements"]) == 2 and q["between"]["safe"] is True, "pair")
    near(q["between"]["lower"], d - 4.2)
    require(set(q["channels"]) == {"P01", "P02"} == set(p["basis"]["codes"]), "channel coverage")
    for sight in q["channels"].values():
        require(set(sight) == {"setting0", "setting1"}, "channel pair")
        for k, v in sight.items():
            require(
                v["id"] == k and v["safe"] is True and v["status"] == "clear" and v["lower"] > 1e-6,
                "sight",
            )
            near(v["lower"], v["gap"] - v["movement"])
    t = r["transforms"]
    require(
        t["base"] == [1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20]
        and t["carrier"] == [-1, 0, 0, 39.75, 0, -1, 0, -14, 0, 0, 1, 30],
        "assembly",
    )
    for i, row in enumerate(q["placements"]):
        y = (2 * i - 1) * d / 2
        require(row["origin"] == p["origins"][i] == [36.65, y + 2, 22], "placement")
        require(t[f"setting{i}"] == [1, 0, 0, 36.65, 0, 1, 0, y + 2, 0, 0, 1, 22], "transform")
        require(row["envelope"] == [36.35, y - 2.1, 21.9, 54.05, y + 2.1, 42.1], "envelope")
        need = {"seat", "neighbor", "leg-0", "shaft"}
        require(
            set(row["checks"]) == need | {"driver0", "driver1", "shank0", "shank1", "head"},
            "obstacles",
        )
        for k, item in row["checks"].items():
            require(
                item["safe"] is True
                and item["status"] == "separate"
                and item["lower"] > 1e-6
                and item["lower"] >= item["required"] == int(k in need),
                "obstacle gap",
            )
        for member in ("base", "carrier"):
            c = row["contacts"][member]
            base = member == "base"
            near(c["area"], 4 * min(h, 8) if base else 32)
            overlap = 0 if base else max(h - 8, 0) * 4 * 3.1
            near(c["seat"]["volume"], overlap)
            require(c["seat"]["status"] == ("interference" if overlap else "contact"), "seating")
            if overlap:
                require(
                    c["seat"]["zone"] == [36.65, y - 2, 30, 39.75, y + 2, 22 + h],
                    "interference location",
                )
            near(c["released"]["exactGap"], 8 if base else math.hypot(4.9, max(8 - h, 0)))
            require(c["released"]["status"] == "separate", "withdrawal")
            path = (
                ["contact", "separate", "separate"]
                if base
                else ["interference" if overlap else "separate", "separate", "contact"]
            )
            require([row["status"] for row in c["path"]] == path, "sweep")
            near(sum(seg["volume"] for seg in c["path"]), overlap)


def native(data):
    with ZipFile(BytesIO(data)) as f:
        require(f.namelist().count("document.json") == 1, "native member")
        return json.loads(f.read("document.json"))


def check_step(step, h):
    text = step.decode("ascii")
    require(
        text.count("=ADVANCED_FACE(") == 10
        and text.count("=MANIFOLD_SOLID_BREP(") == 1
        and "SI_UNIT(.MILLI.,.METRE.)" in text,
        "faces and units",
    )
    pts = {
        k: tuple(round(float(axis), 9) for axis in v.split(","))
        for k, v in re.findall(r"#(\d+)=CARTESIAN_POINT\('',\(([^)]+)\)\);", text)
    }
    ids = re.findall(r"=VERTEX_POINT\('',#(\d+)\);", text)
    contour = [(0, 0), (9.1, 0), (9.1, 20), (3.1, 20), (3.1, 12), (5.1, 12), (5.1, h), (0, h)]
    require(
        len(ids) == 16
        and {pts[k] for k in ids} == {(x, y, z) for x, z in contour for y in (0, -4)},
        "STEP vertices",
    )


def inspect_package(stream, r):
    with ZipFile(stream) as f:
        require(len(f.namelist()) == len(MEMBERS) and set(f.namelist()) == MEMBERS, "members")
        files = {k: f.read(k) for k in MEMBERS}
    manifest = json.loads(files.pop("manifest.json"))
    require(manifest == {k: fingerprint(v) for k, v in files.items()}, "manifest")
    for key, sha in ORIGINALS.items():
        actual = signed(native(files[key])) if key.endswith(".sc") else fingerprint(files[key])
        require(actual == sha, "original " + key)
    require(fingerprint(files["setting.json"]) == signed(r), "setting bytes")
    b = r["plan"]["basis"]
    j = json.loads(files["decision.json"])
    require(
        fingerprint(files["decision.json"]) == b["decision"] and j["reference"] == SOURCE,
        "decision link",
    )
    check_receipt(j, "preview", ("choice", "held", "trial"))
    check_receipt(j["held"])
    hr = j["held"]
    require(
        j["choice"] == b["selection"] == "x"
        and hr["state"] == "pass"
        and hr["receipt"] == b["held"]
        and hr["parent"] == b["parent"],
        "performance receipt",
    )
    require(
        (hr["limits"]["x"], hr["limits"]["angle"]) == (b["x"], b["yaw"])
        and hr["proof"]["bounds"]["ySpread"] == b["ySpread"],
        "pose bound",
    )
    h = int(r["plan"]["land"])
    block = native(files["block.sc"])
    params = {v["name"]: v["expr"] for v in block["params"]}
    require(
        params["land"] == f"{h} mm" and params["d6"] == "land" and params["d1"] == "9.1",
        "native driver",
    )
    seed = json.loads(files["block-seed.json"])["commands"]
    require(
        seed[0]["params"] == {"expression": "6 mm", "name": "land"}
        and seed[1]["params"]["plane"] == "XZ",
        "seed",
    )
    check_step(files["block.step"], h)


def main():
    cases = json.loads((ROOT / "locator-cases.json").read_bytes())
    require(set(cases) == set(NAMES), "case coverage")
    for name, r in cases.items():
        verify_case(name, r)
    for path, name in PAIRS.items():
        inspect_package(ROOT / path, cases[name])
    print("M12: six cases, four delivered packages, two native settings, no manufacturing claim")


if __name__ == "__main__":
    main()
