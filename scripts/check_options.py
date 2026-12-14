"""Independently recompute the fixed V0.32 Part 21 and direction evidence. Standard library only."""

import json
from itertools import product
from math import pi

from . import check_guide as previous
from .check_locator import check_receipt, fingerprint
from .check_practice import require, signed

ROOT = previous.ROOT.parent / "v032"
AXES = {"+X": (1, 0, 5), "-X": (-1, 0, 3), "+Y": (0, 1, 2), "-Y": (0, -1, 4)}
OUTPUTS = {"kept": "-X", "alternate": "+X", "web-options": "-X"}
LAYERS = {"grip", "sweep", "beam"}


def get(name):
    return json.loads((ROOT / (name + ".json")).read_bytes())


def solids(raw, matrix, axis):
    # World-coordinate witnesses for the raw handle corners, cylinder seam and axis.
    a, b, _ = AXES[axis]
    corners = {
        (34 + a * u - b * v, -11 + b * u + a * v, 20 + w)
        for u, v, w in product((-3, 8), (-3, 3), (-2, 0))
    }
    seam = {(round(34 + a * 1.3, 7), round(-11 + b * 1.3, 7), z) for z in (20, 28)}
    points, cylinders = previous.geom(raw)
    require(
        len(points) == 10 and {previous.apply(matrix, p) for p in points} == corners | seam,
        "input transform",
    )
    require(
        [(previous.apply(matrix, c), previous.apply(matrix, n, 0), r) for c, n, r in cylinders]
        == [((34, -11, 20), (0, 0, 1), 1.3)],
        "input axis",
    )


def envelope(axis, reach):
    # Explicit coordinates avoid relying on the design service's frame construction.
    bounds = {
        "+X": (31, -14, 34 + reach, -8, 32 + reach, -13, 34.4 + reach, -9),
        "-X": (34 - reach, -14, 37, -8, 33.6 - reach, -13, 36 - reach, -9),
        "+Y": (31, -14, 37, -11 + reach, 32, -13 + reach, 36, -10.6 + reach),
        "-Y": (31, -11 - reach, 37, -8, 32, -11.4 - reach, 36, -9 - reach),
    }
    x, y, u, v, left, bottom, right, top = (round(n, 7) for n in bounds[axis])
    # The beam intersects the Z swept ranges on both bodies for this fixed case.
    gaps = {
        "tool": round(max(0, 39 - right), 7),
        "handle": round(max(0, 39 - u), 7),
        "window": round(min(left - 23, 45 - right, bottom + 16, -6 - top), 7),
    }
    return (x, y, u, v), [left, bottom, 16.5, right, top, 18], gaps


def row_check(row, request, raw):
    axis = row["axis"]
    r = row["review"]
    p = r["plan"]["placement"]
    a, b, code = AXES[axis]
    require(
        p["clock"] == [a, b, 0]
        and p["free"] == 0
        and p["center"] == [34, -11, 20]
        and p["state"] == "located",
        "position",
    )
    solids(raw, p["matrix"], axis)
    fixed = {
        k: v
        for k, v in request.items()
        if k not in ("axial", "grip", "directions", "instruction", "links")
    }
    require(
        r["request"]
        == {
            **fixed,
            "instruction": "沿原孔导向，能抽出，只许缩短手柄",
            "links": {**request["links"], "clock": code},
        },
        "only clock changed",
    )
    require(
        r["plan"]["fit"]
        == {
            "min": 0.16,
            "max": 0.24,
            "nominal": 0.2,
            "nominalRadial": 0.1,
            "radial": 0.08,
            "offset": 0,
            "ok": True,
        },
        "diameters",
    )
    require(
        row["axial"] == {"length": 7.9, "release": 3.4, "recess": 1.7, "margins": [0.4, 3.2, 0.2]},
        "axial bounds",
    )
    possible = [n / 10 for n in range(40, 81) if min(envelope(axis, n / 10)[2].values()) >= 0.2]
    reach = max(possible)
    _, grip, gaps = envelope(axis, reach)
    expected = (
        None if reach == 8 else {"reach": reach + 0.1, "gaps": envelope(axis, reach + 0.1)[2]}
    )
    require(
        row["adjacent"] == expected and row["beforeGaps"] == envelope(axis, 8)[2],
        "limiting witness",
    )
    require(
        row["state"] == "ready"
        and not row["issues"]
        and r["state"] == ("keep" if reach == 8 else "trim"),
        "candidate ready",
    )
    for stage, length in ((r["before"], 8), (r["after"], reach)):
        x, y, u, v = envelope(axis, length)[0]
        require(
            stage["reach"] == length
            and stage["bounds"] == [x, y, 18, u, v, 28]
            and stage["length"] == 8,
            "end cut",
        )
        require(abs(stage["volume"] - ((length + 3) * 12 + pi * 1.3**2 * 8)) < 1e-7, "volume")
        require(
            abs(stage["pad"] - ((min(36.65, u) - x) * (v - y) - pi * 1.4**2)) < 1e-7, "contact area"
        )
    require(
        not r["after"]["issues"]
        and r["after"]["rail"]["path"]["lower"] == gaps["handle"]
        and row["sweep"]["lower"] == gaps["handle"]
        and row["sweep"]["safe"],
        "handle path",
    )
    tool = row["grip"]
    require(tool["bounds"] == grip and tool["sweep"] == [*grip[:2], 4, *grip[3:]], "tool path")
    require(
        tool["window"] == gaps["window"]
        and tool["beam"]["lower"] == gaps["tool"]
        and tool["beam"]["safe"]
        and tool["base"]["safe"],
        "tool access",
    )
    require(
        row["margin"] == round(min(gaps.values()) - 0.2, 7)
        and row["removed"] == round((8 - reach) * 12, 7),
        "material and reserve",
    )
    check_receipt(r, "preview")
    check_receipt(row, "witness")


def check_study(study, moved=False):
    q = study["request"]
    raw = (previous.ROOT / ("rotated.step" if moved else "tab.step")).read_bytes()
    require(
        q["sha256"] == fingerprint(raw)
        and q["source"] == signed(previous.get("change"))
        and q["edition"] == ("T02" if moved else "T01"),
        "source",
    )
    require(
        q["directions"] == list(AXES)
        and q["instruction"] == "沿用原孔，优先不改料，方向可选，必要时只许缩短手柄"
        and q["phase"] == "temporary"
        and q["authority"] == "工装 T21",
        "permission",
    )
    require(
        q["links"]
        == {
            "pin": 7,
            "bore": 7,
            "seat": 6,
            "shoulder": 3,
            "side": 6,
            "clock": 5,
            "dx": 0,
            "dy": 0,
            "spin": 0,
            "slide": 3,
            "flip": False,
        },
        "reference",
    )
    require(
        q["limits"]
        == {"boreMin": 2.78, "boreMax": 2.82, "pinMin": 2.58, "pinMax": 2.62, "drawing": "孔销 T1"}
        and [
            q[k]
            for k in ("radial", "play", "clearance", "length", "area", "retain", "travel", "manual")
        ]
        == [0.05, 0.25, 0.2, 7.5, 24, 4, 12, None],
        "requirements",
    )
    require(
        q["axial"]
        == {
            "pinMin": 7.9,
            "pinMax": 8.1,
            "plateMin": 9.8,
            "plateMax": 10.2,
            "travelMin": 11.5,
            "travelMax": 12.5,
            "recess": 1.5,
            "drawing": "轴向 T1",
            "stroke": "行程 S3",
        },
        "axial sources",
    )
    require(
        q["grip"]
        == {
            "owner": "工具 G1",
            "bite": 2,
            "width": 4,
            "drop": 1.5,
            "overhang": 0.4,
            "window": [23, -16, 45, -6],
        }
        and q["beam"] == {"owner": "现场 R1", "lo": [39, -20, 14], "hi": [43, 20, 15]},
        "window sources",
    )
    require(
        study["rules"] == {"reference": "+X", "policy": "open", "cut": True}
        and study["discuss"] is None,
        "scope",
    )
    require([v["axis"] for v in study["rows"]] == list(AXES), "directions")
    for row in study["rows"]:
        row_check(row, q, raw)
    require(study["recommended"] == "-X" and study["order"] == ["-X", "+X", "+Y", "-Y"], "ranking")
    check_receipt(study, "preview")


def evidence(proof, row, raw):
    require(proof["choice"] == row["witness"], "choice witness")
    require(
        set(proof["checks"]) == LAYERS and set(proof["checks"]["grip"]) == previous.HELD,
        "tool protection",
    )
    for name, f in proof["checks"]["grip"].items():
        need = 1 if name in {"shaft", "leg-0", "neighbor", "seat"} else 0.2
        require(
            f["safe"]
            and f["required"] == need
            and need <= f["lower"] <= f["gap"] + 1e-6
            and f["status"] == "separate",
            "tool spacing",
        )
    for checks in proof["channels"].values():
        require(set(checks) == LAYERS, "tool channels")
        f = checks["grip"]
        require(
            f["safe"]
            and f["id"] == "grip"
            and f["status"] == "clear"
            and f["lower"] >= 0.2
            and abs(f["gap"] - f["movement"] - f["lower"]) < 1e-7,
            "tool channel margin",
        )
    # Check the underlying unchanged guide contract, including actual STEP axes and vertices.
    rest = {
        **proof,
        "checks": {k: s for k, s in proof["checks"].items() if k != "grip"},
        "channels": {
            n: {k: s for k, s in checks.items() if k != "grip"}
            for n, checks in proof["channels"].items()
        },
    }
    previous.check_proof(rest, row["review"], raw)


def audit(name, files):
    def read(k):
        return json.loads(files[k + ".json"])

    r = read("guide")
    study = r["comparison"]
    check_study(study)
    axis = OUTPUTS[name]
    row = next(v for v in study["rows"] if v["axis"] == axis)
    approval = r["confirmation"]
    require(
        approval
        == {
            "pick": axis,
            "confirmed": True,
            "trial": True,
            "remove": True,
            "witness": row["witness"],
            "preview": study["preview"],
            "veto": ["-X"] if axis == "+X" else [],
        },
        "choice",
    )
    setting = read("setting")
    check_receipt(setting)
    require(
        r["format"] == "cad-design/guide-2"
        and r["setting"] == setting["receipt"]
        and r["state"] == setting["state"] == "conditional"
        and r["review"] == row["review"],
        "selected review",
    )
    require(
        r["pending"]
        == previous.PENDING
        + [
            "emptyBeforeFastening",
            "removeBeforeFastening",
            "shaftFormAndFinish",
            "clockRetention",
            "toolForce",
            "actualSweepAndGrip",
        ],
        "limits retained",
    )
    previous.seat(files["base.step"], setting["transforms"]["base"])
    evidence(r["proof"], row, files["guide.step"])
    check_receipt(r)
    ticket = read("reopen")
    require(
        ticket["format"] == "cad-design/guide-input-2"
        and ticket["last"] == axis
        and ticket["request"] == study["request"]
        and ticket["shape"] == [2.6, 8, 2, 8, 3, 3, 3]
        and ticket["record"] == previous.get("change") == read("change")
        and ticket["previous"] == r["receipt"],
        "handoff",
    )
    check_receipt(ticket, "checksum")
    require(study == get("first"), "preview regenerated")
    return r


def controls():
    cases = get("cases")

    def row(k, axis):
        return next(r for r in cases[k]["rows"] if r["axis"] == axis)

    expect = {
        "shortGuide": "shortGuide",
        "shortRelease": "shortStroke",
        "recess": "tip",
        "noPermit": "phase",
        "missingAxis": "noAxial",
        "missingGrip": "noGrip",
        "missingBeam": "boundary",
    }
    require(len(cases) == 14, "control count")
    for name, c in cases.items():
        check_receipt(c, "preview")
        for v in c["rows"]:
            check_receipt(v, "witness")
            if name in expect:
                require(
                    expect[name] in v["issues"]
                    and v["state"] == "blocked"
                    and c["recommended"] is None
                    and not c["order"],
                    name,
                )
    require(
        cases["ask"]["order"] == ["+X"]
        and cases["ask"]["discuss"] == "-X"
        and row("ask", "-X")["state"] == "ask",
        "ask",
    )
    require(
        cases["original"]["discuss"] == "-X"
        and not cases["original"]["order"]
        and all(v["removed"] == 0 for v in cases["original"]["rows"]),
        "material locked",
    )
    require(cases["fixed"]["order"] == ["+X"] and len(cases["fixed"]["rows"]) == 1, "fixed")
    require(
        cases["open"]["order"] == ["-X", "+X"] and cases["free"]["order"] == ["+X", "-X"],
        "tie break",
    )
    require(
        row("window", "-X")["issues"] == ["window"]
        and row("window", "-X")["grip"]["window"] == -5.4
        and cases["window"]["recommended"] == "+X",
        "blocked by limit",
    )
    far = row("far", "-X")
    require(
        far["review"]["after"]["reach"] == 5.4
        and far["grip"]["beam"]["lower"] == 0.2
        and far["adjacent"]["gaps"]["tool"] == 0.1,
        "longest stroke",
    )
    require(
        row("shortRelease", "-X")["axial"]["release"] == 0.19
        and row("shortGuide", "-X")["axial"]["length"] == 7.49
        and row("recess", "-X")["axial"]["recess"] == 1.49,
        "thresholds",
    )
    station = get("station")
    local = station["comparison"]
    check_receipt(local, "preview")
    require(
        local["recommended"] == "+X"
        and station["status"] == 422
        and "driver1" in station["detail"]
        and "grip" in station["detail"],
        "station",
    )
    x, y, z, u, v, w = local["rows"][0]["grip"]["sweep"]
    require(x <= 34 < u and y < 11 < v and z < 18 <= w, "second driver within tool sweep")


def main():
    controls()
    check_study(get("remap"), True)
    for name in OUTPUTS:
        files = previous.read(name, root=ROOT)
        r = audit(name, files)
        if name == "kept":
            native = files["guide.step"]
            proof = r["proof"]
        if name == "web-options":
            require((ROOT / "reopen.json").read_bytes() == files["reopen.json"], "web input")
            require(
                native.split(b"DATA;")[1] == files["guide.step"].split(b"DATA;")[1]
                and {**proof, "step": r["proof"]["step"]} == r["proof"],
                "web and API",
            )
        print(name, r["receipt"][:12], r["confirmation"]["pick"], r["review"]["after"]["reach"])


if __name__ == "__main__":
    main()
