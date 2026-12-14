"""Independent readback of the synthetic M12 station, incoming solids and motion examples.

No service, native kernel or rendered mesh. This audits the archived demonstrations only.
"""

import json
import math
import re
from itertools import product
from zipfile import ZipFile

from . import check_saddle as parent
from .check_locator import check_receipt, fingerprint, near
from .check_practice import require, signed

ROOT = parent.ROOT.parent / "v029"
MEMBERS = parent.NAMES | {"passage.json", "reopen.json"}


def read(path):
    with ZipFile(path) as z:
        require(set(z.namelist()) == MEMBERS and len(z.infolist()) == len(MEMBERS), "members")
        require(all(0 < i.file_size < 2_000_000 for i in z.infolist()), "size")
        data = {key: z.read(key) for key in MEMBERS}
    manifest = json.loads(data.pop("manifest.json"))
    require(manifest == {k: fingerprint(v) for k, v in data.items()}, "manifest")
    return data


def boundary(q, info, elbow):
    raw = (ROOT / ("elbow.step" if elbow else "ledge.step")).read_bytes()
    pose = q["pose"]
    require(
        pose["sha256"] == info["sha256"] == fingerprint(raw) and info["bytes"] == len(raw), "source"
    )
    text = re.sub(r"\s+", "", raw.decode("ascii"))
    points = {
        k: tuple(map(float, values.split(",")))
        for k, values in re.findall(r"#(\d+)=CARTESIAN_POINT\('',\(([^)]+)\)\);", text)
    }
    ids = re.findall(r"=VERTEX_POINT\('',#(\d+)\);", text)
    local = {points[i] for i in ids}
    shape = (
        {
            (x, y, z)
            for x, z in [(8, 0), (16, 0), (16, 17), (0, 17), (0, 14), (8, 14)]
            for y in (0, 1.2)
        }
        if elbow
        else set(product((0, 1.2), (0, 10), (0, 2)))
    )
    require(local == shape and len(local) == len(ids), "local vertices")
    require(
        text.count("=MANIFOLD_SOLID_BREP(") == 1
        and "SI_UNIT(.MILLI.,.METRE.)" in text
        and info["unit"] == "mm"
        and info["faces"] == text.count("=ADVANCED_FACE(") == (8 if elbow else 6),
        "solid",
    )
    require(
        info["volume"] == ((16 * 17 - 8 * 14) * 1.2 if elbow else 1.2 * 10 * 2), "incoming volume"
    )
    require(
        (pose["base"], pose["rx"], pose["ry"], pose["rz"]) == (1, 0, 0, 90 if elbow else 0), "scope"
    )
    x, y, z = pose["x"], pose["y"], pose["z"]
    # Reconstruct the right-handed quarter turn and transform each vertex, including the notch.
    m = [0, -1, 0, x, 1, 0, 0, y, 0, 0, 1, z] if elbow else [1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z]
    require(info["matrix"] == m, "placement")
    world = {(x - v, y + u, z + w) if elbow else (x + u, y + v, z + w) for u, v, w in local}
    for pts, field in [(world, "bounds"), (local, "local")]:
        faces = [op(row[i] for row in pts) for op in (min, max) for i in range(3)]
        for actual, expected in zip(info[field], faces, strict=True):
            near(actual, expected)
    return x, y, z


def event(hit, name, phase, expected):
    a, b = hit["progress"]
    require(
        0 <= a <= expected <= b
        and b - a <= 0.001
        and hit["name"] == name
        and hit["phase"] == phase
        and hit["ties"] == [name],
        "first obstruction",
    )


def sweep(row, width, raw, lower):
    require(
        row["width"] == width
        and row["state"] == "clear"
        and row["fails"] == []
        and not row["exit"]
        and not row["entry"],
        "sweep",
    )
    near(row["minimum"], lower)
    near(row["nominal"], raw)
    expected = {"wing", "stem", "jaw0", "jaw1", "stop"} | {
        f"setting{i}.{part}" for i in (0, 1) for part in ("land", "neck", "upper")
    }
    require(set(row["rows"]) == expected, "motion coverage")
    for key, r in row["rows"].items():
        require(r["clear"] is True, "motion")
        pairs = [("sweep", "protected")]
        if key.startswith("jaw"):
            pairs.append(("open", "openProtected"))
        for s, t in pairs:
            require(
                r[s]["status"] == r[t]["status"] == "separate"
                and r[s]["gap"] >= r[t]["gap"] >= 0.1
                and r[s]["volume"] == r[t]["volume"] == 0,
                "motion evidence",
            )


def comparable(files):
    return {key: parent.native(raw) if key.endswith(".sc") else raw for key, raw in files.items()}


def verify(files, width):
    old = parent.read(parent.ROOT / "web-saddle.zip")
    new_data, old_data = comparable(files), comparable(old)
    for key in old:
        if not key.startswith("saddle"):
            require(new_data[key] == old_data[key], "prior " + key)
    original = json.loads(old["saddle.json"])
    prior = original["plan"]
    saddle = json.loads(files["saddle.json"])
    proof = json.loads(files["passage.json"])
    ticket = json.loads(files["reopen.json"])
    review = proof["review"]
    req = review["request"]
    elbow = width == 27
    x, y, z = boundary(req, review["boundary"], elbow)
    require((x, y, z) == ((48.2, 7, 30) if elbow else (47, 13.35, 19)), "datum")
    require(
        (req["owner"], req["edition"], req["locked"], req["manual"])
        == ("总装", "R2" if elbow else "R1", False, "26.2" if width == 26.2 else ""),
        "scope",
    )
    require(
        req["design"] == parent.INPUTS
        and req["parent"] == prior["preview"]
        and req["source"] == fingerprint(files["change.json"]),
        "inputs",
    )
    require(req["clearance"] == "0.1" and review["gap"] == 0.1 and review["mode"] == "auto", "gap")
    p = saddle["plan"]
    for item, key in (
        (review, "preview"),
        (saddle, "receipt"),
        (p, "preview"),
        (proof, "receipt"),
        (ticket, "checksum"),
    ):
        check_receipt(item, key)
    require(
        review["candidate"] == p
        and proof["saddle"] == saddle["receipt"]
        and proof["format"] == "cad-design/passage-1"
        and proof["state"] == "conditional"
        and proof["pending"] == saddle["pending"] + ["boundarySurvey", "removalAfterHandoff"],
        "trial",
    )
    require(
        ticket["format"] == "cad-design/passage-input-1"
        and ticket["previous"] == proof["receipt"]
        and ticket["record"] == json.loads(files["change.json"])
        and ticket["request"]
        == {
            **req,
            "design": p["inputs"],
            "parent": p["preview"],
            "manual": "",
            "locked": width == 26.2,
        },
        "reopen",
    )
    require(
        saddle["setting"] == signed(json.loads(files["setting.json"]))
        and saddle["step"] == fingerprint(files["saddle.step"])
        and saddle["upstream"] == original["upstream"]
        and saddle["sequence"] == original["sequence"]
        and saddle["confirmation"] == {**original["confirmation"], "preview": p["preview"]},
        "upstream",
    )
    require(
        saddle["transforms"]
        == {**original["transforms"], "saddle": [1, 0, 0, 41.25, 0, 1, 0, -width / 2, 0, 0, 1, 18]},
        "placement",
    )
    for k in prior.keys() - {"origin", "side", "volume", "edge", "width", "inputs", "preview"}:
        require(p[k] == prior[k], "hardpoint " + k)
    require(
        p["inputs"] == {**parent.INPUTS, "width": "" if elbow else str(width)}
        and p["width"] == width
        and p["origin"] == [41.25, -width / 2, 18],
        "width",
    )
    near(p["edge"], (width - 21 - 4) / 2 - 0.1)
    near(p["volume"], (width * 4 + 168) * 4.5)
    near(p["side"], width / 2 + 0.1)
    parent.check_body(files, width)
    parent.proofs(saddle["proof"], width, 21)
    before, after = review["before"], review["after"]
    require(before["width"] == 27 and before["hull"]["status"] == "interference", "rough hull")
    if elbow:
        require(before == after and review["advice"] == "keep" and review["search"] == [], "notch")
        sweep(after, 27, y - 6, y - 6 - 0.1)
    else:
        require(
            before["state"] == "interference"
            and before["fails"] == ["wing"]
            and review["advice"] == "resize",
            "clash",
        )
        # X at first touch follows from opposing faces of the transverse web and rib.
        seat = x - 45.75
        end = 41.25 + 8 - (x + 1.2)
        event(before["exit"], "wing", "withdraw", seat)
        event(before["entry"], "wing", "seat", end)
        for key, gap in (("seat", seat), ("pulled", end), ("handoff", end)):
            near(before["endpoints"][key]["gap"], gap)
            require(not before["endpoints"][key]["hits"], "static clearance")
        v = before["exit"]["pose"]
        require(
            v["status"] == "interference"
            and v["x"] == 1.26
            and v["zone"] == [47, 13.35, 19, 47.01, 13.5, 21],
            "static pose",
        )
        near(v["volume"], (v["x"] - seat) * (13.5 - y) * 2)
        near(review["proposed"], math.floor(20 * (y - 0.1 - 0.1) + 1e-7) / 10)
        require(
            any(t["width"] == 26.4 and t["gap"] == 0.05 for t in review["search"]), "next increment"
        )
        sweep(after, width, y - width / 2, y - width / 2 - 0.1)
    require(
        set(proof["checks"]) == set(saddle["proof"]["checks"])
        and set(proof["channels"]) == {"P01", "P02"},
        "station coverage",
    )
    for r in proof["checks"].values():
        require(
            r["safe"]
            and r["status"] == "separate"
            and r["gap"] + 5.01e-7
            >= r["lower"]
            >= r["required"]
            >= 0.1,  # gap is printed to six decimals
            "obstacles",
        )
    for r in proof["channels"].values():
        require(
            r["safe"] and r["status"] == "clear" and r["id"] == "boundary" and r["lower"] >= 0.1,
            "probe",
        )
        near(r["lower"], r["gap"] - r["movement"])


def examples(data):
    for k, r in data.items():
        if k == "upstream":
            continue
        check_receipt(r, "preview")
        boundary(r["request"], r["boundary"], k in {"release", "blocked"})
        require("archive" not in r and "receipt" not in r, "unsigned")
    require(
        data["fixed"]["after"]["state"] == "clear" and "base" in data["upstream"]["detail"],
        "upstream block",
    )
    handoff = data["handoff"]["before"]
    event(handoff["entry"], "wing", "grip", 0)
    start = handoff["entry"]["pose"]
    require(
        handoff["endpoints"]["handoff"]["hits"] == ["wing"]
        and start["x"] == 8
        and start["open"] == 3,
        "already obstructed",
    )
    near(start["volume"], 1.2 * (13.5 - 13.35) * 2)
    locked = data["locked"]
    require(
        locked["negotiate"]["shift"] == 0.35 and locked["negotiate"]["previous"] == 0.34, "locked"
    )
    for k in ("check", "locked"):
        require(
            not data[k]["search"] and data[k]["proposed"] is None and data[k]["advice"] == "review",
            "authority",
        )
    require(data["check"]["negotiate"] is None, "no advice")
    for key, state in (("touch", "contact"), ("short", "margin"), ("limit", "clear")):
        require(data[key]["before"]["state"] == state, "threshold")
    require(
        data["margin"]["after"]["minimum"] == 0.05 and data["margin"]["advice"] == "review",
        "manual",
    )
    for key, phase, distance, shift in [
        ("blocked", "withdraw", 3, 1.2),
        ("release", "release", 1, 2.2),
    ]:
        r = data[key]
        event(r["before"]["exit"], "jaw1", phase, distance)
        n = r["negotiate"]
        require(
            n["atWidth"] == 26.2
            and n["blockedBy"] == "jaw1"
            and n["shift"] == shift
            and r["advice"] == "blocked",
            "scope",
        )
        near(n["previous"], shift - 0.01)


def main():
    for key, width in [("resize", 26.3), ("manual", 26.2), ("keep", 27), ("web-passage", 26.3)]:
        files = read(ROOT / (key + ".zip"))
        verify(files, width)
        if key == "web-passage":
            require(comparable(files) == comparable(read(ROOT / "resize.zip")), "browser vs API")
    require(
        read(ROOT / "keep.zip")["reopen.json"] == (ROOT / "reopen.json").read_bytes(), "quickstart"
    )
    examples(json.loads((ROOT / "examples.json").read_bytes()))
    print("4 packages, 2 source solids and transforms, 11 previews, 1 upstream refusal verified")


if __name__ == "__main__":
    main()
