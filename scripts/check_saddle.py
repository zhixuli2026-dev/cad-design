"""Independent read-only audit of the two M12 saddle examples. No CAD process or server."""

import json
import math
import re
from zipfile import ZipFile

from . import check_changes as previous
from .check_locator import MEMBERS, PENDING, check_receipt, fingerprint, native, near
from .check_practice import require, signed

ROOT = previous.ROOT.parent / "v028"
NAMES = MEMBERS | {"change.json", "saddle.json", "saddle-seed.json", "saddle.sc", "saddle.step"}
INPUTS = {"width": "", "depth": "4.5", "side": "18", "top": "53", "owner": "工装 T21"}
SEED = "790f28fa94edc16df152e508e8c56408cd6aabd7f65241148be188ce4e54c440"


def read(path):
    with ZipFile(path) as z:
        require(
            z.namelist() and len(z.namelist()) == len(NAMES) and set(z.namelist()) == NAMES,
            "contents",
        )
        require(all(0 < i.file_size <= 2_000_000 for i in z.infolist()), "size")
        data = {n: z.read(n) for n in NAMES}
    manifest = json.loads(data.pop("manifest.json"))
    require(manifest == {k: fingerprint(v) for k, v in data.items()}, "manifest")
    return data


def check_body(data, width):
    doc = native(data["saddle.sc"])
    values = {v["name"]: v["expr"] for v in doc["params"]}
    require(
        doc["units"] == "mm"
        and values
        == {
            "d1": "4",
            "d2": "wing",
            "d3": "28",
            "d4": "6",
            "d5": "wing",
            "d6": "4",
            "wing": f"{(width - 6) / 2:g} mm",
            "depth": "4.5 mm",
        },
        "native sketch",
    )
    require(
        doc["features"][-1]["extent"]
        == {"direction": "positive", "distance": "depth", "convention": "total_distance"},
        "extrusion",
    )
    require(fingerprint(data["saddle-seed.json"]) == SEED, "generator")
    text = data["saddle.step"].decode("ascii")
    require(
        text.count("=ADVANCED_FACE(") == 10
        and text.count("=MANIFOLD_SOLID_BREP(") == 1
        and "SI_UNIT(.MILLI.,.METRE.)" in text,
        "solid",
    )
    points = {
        k: tuple(round(float(x), 8) for x in a.split(","))
        for k, a in re.findall(r"#(\d+)=CARTESIAN_POINT\('',\(([^)]+)\)\);", text)
    }
    ids = re.findall(r"=VERTEX_POINT\('',#(\d+)\);", text)
    w = width / 2
    world = {(41.25 + x, round(y - w, 8), 18 + z) for x, y, z in [points[q] for q in ids]}
    require(
        len(ids) == 16
        and world
        == {
            (x, y, z)
            for x in (41.25, 45.75)
            for y, z in ((-w, 18), (w, 18), (w, 22), (3, 22), (3, 50), (-3, 50), (-3, 22), (-w, 22))
        },
        "world vertices",
    )


def fit(current, area, axis, level):
    require(
        current["axis"] == axis and current["at"] == level and current["area"] == area,
        "contact patch",
    )
    seat = current["seat"]
    require(seat["status"] == "contact" and seat["volume"] == 0, "flush")
    near(seat["exactGap"], 0)


def separate(row, gap=None, required=0):
    require(
        row["status"] == "separate"
        and row["safe"] is True
        and row["required"] == required
        and row["lower"] > 1e-6
        and row["lower"] >= required
        and row["lower"] <= row["gap"] + 1e-6,
        "obstruction",
    )
    if gap is not None:
        near(row["lower"], gap)


def proofs(q, width, pitch):
    w = width / 2
    require(
        q["bounds"] == [41.25, -w, 18, 45.75, w, 50]
        and q["envelope"] == [40.95, -w - 0.1, 17.9, 54.05, w + 0.1, 52.1],
        "full stroke",
    )
    near(q["volume"], (width * 4 + 6 * 28) * 4.5)
    stop = q["stop"]
    fit(stop, 2.5 * 4, 3, 50)
    require(
        set(q["grip"]) == {"jaw0", "jaw1"}
        and set(q["joints"]) == set(stop["blocks"]) == {"setting0", "setting1"},
        "pairs",
    )
    for i, sign in enumerate((-1, 1)):
        fit(q["joints"][f"setting{i}"], 4 * 4.5, 3, 22)
        separate(stop["blocks"][f"setting{i}"])
        g = q["grip"][f"jaw{i}"]
        fit(g, 2.5 * 6, 2, sign * 3)
        require(
            g["sweep"]["status"] == "contact"
            and g["sweep"]["volume"] == 0
            and g["opened"]["status"] == "separate",
            "jaw motion",
        )
        near(g["opened"]["exactGap"], 3)
        clear = g["clear"]
        require(set(clear) == {"setting0", "setting1", "opposite", "stop"}, "jaw coverage")
        separate(clear["stop"], math.sqrt(2))
        separate(clear["opposite"], 6)
        separate(clear[f"setting{i}"], 1)
        separate(clear[f"setting{1 - i}"], math.hypot(pitch / 2 + 1, 1))
    checks = q["checks"]
    keys = {
        "driver0": 4.33,
        "driver1": 4.33,
        "shank0": 5.63,
        "shank1": 5.63,
        "base": 4.3,
        "seat": 10.95,
        "head": 10.418379892,
        "carrier": 1.102603499,
        "neighbor": 35.9,
        "shaft": 25.70551908,
        "leg-0": 25.70551908,
    }
    require(set(checks) == set(keys), "station coverage")
    for k, d in keys.items():
        separate(checks[k], d, int(k in {"leg-0", "shaft", "seat", "neighbor"}))
    require(set(q["channels"]) == {"P01", "P02"}, "channels")
    for k, v in q["channels"].items():
        require(
            v["id"] == "saddle" and v["status"] == "clear" and v["safe"] is True,
            "measuring channel",
        )
        near(v["movement"], 0.08426544570926497 if k == "P01" else 0.08495879495484274)
        near(v["gap"], 21.861209939067876)
        near(v["gap"] - v["movement"], v["lower"])


def verify(files, revised):
    origin = previous.read(previous.BASE / "setting-web.zip", True)
    prior = previous.read(previous.ROOT / "web-next.zip") if revised else origin
    ticket = previous.first(origin) if not revised else json.loads(prior["change.json"])
    report = json.loads(files["saddle.json"])
    setting = json.loads(files["setting.json"])
    check_receipt(report)
    check_receipt(setting)
    require(
        report["state"] == "conditional"
        and report["pending"]
        == PENDING + ["bond", "jawForce", "stopAccuracy", "gripperBody", "handoff"],
        "scope",
    )
    require(
        previous.profile(files) == previous.profile(prior) == report["upstream"], "original part"
    )
    for key in ("setting.json", "decision.json", "block-seed.json"):
        require(files[key] == prior[key], "source")
    p = report["plan"]
    require(
        signed(ticket) == fingerprint(files["change.json"]) == p["source"]
        and report["setting"] == signed(setting)
        and p["parent"] == setting["receipt"],
        "chain",
    )
    require(
        p["format"] == "cad-design/saddle-1" and p["issues"] == [] and p["inputs"] == INPUTS,
        "inputs",
    )
    check_receipt(p, "preview")
    require(
        report["confirmation"]
        == {"preview": p["preview"], "trial": True, "grip": True, "confirmed": True},
        "permission",
    )
    require(
        p["control"] == {"gap": 2.5 if revised else 0, "lockSpacing": revised, "lockLand": False},
        "manual decisions",
    )
    pitch = 21 if revised else 20
    floor = pitch + 4 + 2 * (0.5 + 0.1)
    width = math.ceil(floor)
    require(
        p["initial"]
        == {"land": 6, "spacing": 20, "nominalWidth": 26, "remaining": 0.4 if revised else 0.9},
        "previous design",
    )
    require(
        (p["spacing"], p["land"], p["width"], p["depth"], p["suggested"], p["edge"])
        == (pitch, 5.4 if revised else 6, width, 4.5, width, 0.9),
        "design",
    )
    near(p["minWidth"], floor)
    near(p["stem"], pitch / 2 - 5.1)
    near(p["volume"], (width * 4 + 168) * 4.5)
    require(
        p["origin"] == [41.25, -width / 2, 18]
        and p["bearing"] == 18
        and p["codes"] == ["P01", "P02"],
        "datums",
    )
    require(
        p["tools"]
        == {
            "jaw0": [41.5, -6, 43, 44, -3, 49],
            "jaw1": [41.5, 3, 43, 44, 6, 49],
            "stop": [41.5, -2, 50, 44, 2, 52],
        },
        "grip positions",
    )
    require(
        (
            p["seat"],
            p["withdrawn"],
            p["reserve"],
            p["rear"],
            p["guard"],
            p["limit"],
            p["open"],
            p["release"],
            p["side"],
            p["bottom"],
            p["top"],
        )
        == (46.05, 54.05, 0.95, 57.05, 0.3, 55, 3, 8, width / 2 + 0.1, 17.9, 52.1),
        "access",
    )
    require(
        report["transforms"]
        == {**setting["transforms"], "saddle": [1, 0, 0, 41.25, 0, 1, 0, -width / 2, 0, 0, 1, 18]},
        "placement",
    )
    require(report["step"] == fingerprint(files["saddle.step"]), "exchange part")
    check_body(files, width)
    sequence = [
        ("offer", 8, 3),
        ("hold", 8, 0),
        ("seat", 0, 0),
        ("fasten", 0, 0),
        ("unload", 0, 0),
        ("withdraw", 8, 0),
        ("handoff", 8, 3),
    ]
    require(
        report["sequence"] == [{"stage": title, "x": x, "open": y} for title, x, y in sequence],
        "handoff motion",
    )
    proofs(report["proof"], width, pitch)


def refusals(rows, first, second):
    require(len(rows) == 5, "missing refusal")
    conditions = [
        ("top", "top", "52"),
        ("side", "side", "13"),
        ("authority", "owner", ""),
        ("travel", "depth", "6"),
        ("wing", "width", "26"),
    ]
    for r, (code, field, value) in zip(rows, conditions, strict=True):
        check_receipt(r, "preview")
        require(
            r["issues"] == [code]
            and r["inputs"] == {**INPUTS, field: value}
            and r["source"] == (second if code == "wing" else first)
            and "archive" not in r,
            "blocked",
        )
    require(
        rows[0]["top"] > 52 and rows[1]["side"] > 13 and rows[2]["inputs"]["owner"] == "",
        "external scope",
    )
    require(
        rows[3]["seat"] == 47.55 and rows[3]["limit"] == 55 and rows[3]["withdrawn"] == 55.55,
        "withdrawal",
    )
    require(
        rows[4]["width"] == 26 and rows[4]["minWidth"] == 26.2 and rows[4]["edge"] == 0.4, "rework"
    )


def main():
    initial = read(ROOT / "initial.zip")
    revised = read(ROOT / "revised.zip")
    browser = read(ROOT / "web-saddle.zip")
    verify(initial, False)
    verify(revised, True)
    verify(browser, True)
    for key in ("change.json", "setting.json", "saddle.json", "saddle.step"):
        require(revised[key] == browser[key], "same geometry and settings")
    refusals(
        json.loads((ROOT / "blocked.json").read_bytes()),
        fingerprint(initial["change.json"]),
        fingerprint(revised["change.json"]),
    )
    print("3 trials, 2 settings, 5 refusals, 7 stages, original and revised STEP verified")


if __name__ == "__main__":
    main()
