"""Independent checks of distributed screw, socket and assembly examples without the service or native execution."""

import argparse
import json
from functools import lru_cache
from io import BytesIO
from itertools import product
from math import acos, ceil, floor, pi, sqrt
from pathlib import Path
from zipfile import ZipFile

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from .check_changeover import DATA, sha, signed
from .check_fence import distance, near, overlap, volume
from .check_fence import verify as verify_fence
from .check_shaft import bounds, faces, move, read

ROOT = DATA / "v037"
R = 8 / sqrt(3)


def verify_path(t):
    s = t["request"]["setup"]
    d = t["sign"]
    groups = [[0], [1]] if s["drive"] == "separate" else [[0, 1]]
    path = t["path"]
    assert len(path) == 4 + 8 * len(groups)
    stages = (
        ["outside", "sliding", "seated"]
        + ["approach", "ready", "socket", "turn", "touch", "withdraw", "away", "parked"]
        * len(groups)
        + ["work"]
    )
    assert [row["stage"] for row in path] == stages
    for i, f in enumerate(path):
        gap = max(0, 10 - i * 5)
        assert f["out"] == gap and f["slide"] == d * gap
        assert f["toolSlide"] == (d * 30 if f["stage"] in ("approach", "away") else 0)
        assert f["withdraw"] == (
            5 if f["stage"] in ("approach", "ready", "withdraw", "away") else 0
        )
        k = (i - 3) // 8
        assert f["drivers"] == (
            groups[k] if 0 <= k < len(groups) and f["stage"] != "parked" else []
        )
        for side in (0, 1):
            # Each advance occupies two frames of 1.25 turns at the chosen pitch.
            first = 6 + (8 if len(groups) == 2 and side else 0)
            assert f["advance"][side] == min(2.5, max(0, (i - first + 1) * 1.25))


def envelope(s):
    # Measure from Z=0 at the bottom of the base, including a different tolerance
    # corner for each physical minimum. Restrict the rod by scanning the µm grid.
    free = s["drop"]
    edge = 24 - s["setback"]
    limits = {}

    def minimum(key, n):
        limits[key] = min(n, limits.get(key, float("inf")))

    for a, b, c in product([-1, 1], repeat=3):
        top = -(3 + a * s["spread"] / 1000)
        bottom = top - (6 + b * 0.1)
        tip = top + 0.5
        length = s["length"] + 0.1 * c
        start = tip - length
        final = -length
        minimum("bodyFloor", start - 4 + free)
        minimum("floor", start - 5 - 12 + free)
        minimum("entry", -tip)
        minimum("neck", bottom - final)
        minimum("travel", s["advance"] + tip)
        minimum("engagement", top - max(bottom, final) - 2 * s["relief"])
    d = s["diameter"]
    minimum("lip", 15 - edge)
    minimum("head", 19.5 - edge - R)
    minimum("wall", 19.5 - edge - d / 2)
    minimum("adjacent", 12 - d / 2 - (d / 2 if s["drive"] == "together" else R))
    lo, hi = lengths(s["spread"], free, s["relief"])
    band = [lo / 1000, hi / 1000] if lo <= hi else None
    if band:
        a, b = ceil(band[0] - 1e-9), floor(band[1] + 1e-9)
        suggestion = (a + b) // 2 if a <= b else (lo + hi) // 2 / 1000
    else:
        suggestion = None
    cap = diameters(s["setback"], s["drive"])
    return limits, band, suggestion, cap


@lru_cache(maxsize=128)
def lengths(spread, depth, end):
    # Test every possible input length (mm * 1000) at limiting material conditions.
    ok = []
    for u in range(8000, 16001):
        space = 3000 + spread
        tip = 500 - space
        short, long = u - 100, u + 100
        overlap = min(5900, short - space) - round(2000 * end)
        if overlap < 4000 or short - space - 6100 < 500:
            continue
        if round(1000 * depth) + tip - long - 17000 >= 500:
            ok.append(u)
    if not ok:
        return 1, 0
    assert len(ok) == ok[-1] - ok[0] + 1
    return ok[0], ok[-1]


@lru_cache(maxsize=128)
def diameters(setback, drive):
    for n in range(18000, 10999, -1):
        r = n / 2000
        if r + 4.5 + 0.5 > setback + 1e-8:
            continue
        if r + (r if drive == "together" else R) + 0.5 <= 12 + 1e-8:
            return n / 1000
    return None


def verify(t, *, replacement=None, local=None):
    assert t["provisional"] is True and t["format"] == "cad-design/M12-retainer-1"
    assert (t["pitch"], t["lead"], t["reserve"], t["park"]) == (12, 1, 0.5, 0.5)
    parent = t["request"]["parent"]
    assert len(parent["expected"]) == 64
    if local is not None:
        raw, label, reach = local
        assert replacement is None and t["land"] == label and t["datum"] == "F1"
        assert sha(raw) == parent["request"]["trial"]["sha256"]
        assert t["reach"] == reach
    elif replacement is None:
        assert t["land"] == "L1" and t["datum"] in ("F1", "F4")
    else:
        # A separate V0.39 fixture. Preserve the historical L1 / F1 or F4 test above.
        assert replacement in ("L2", "L4") and t["land"] == replacement and t["datum"] == "F1"
        revised = DATA.parents[2] / "server/studies/shaft-32-revision.step"
        assert parent["request"]["trial"]["sha256"] == sha(revised.read_bytes())
    d = -1 if t["datum"] == "F1" else 1
    assert t["sign"] == d and t["axes"] == [[-6, d * 19.5], [6, d * 19.5]]
    if local is None:
        assert t["reach"] == (7.425 if d < 0 and replacement != "L4" else 16.925)
    assert t["witness"] == [["seated", "target", "target"]] * 4
    verify_path(t)
    s = t["request"]["setup"]
    actual, band, suggestion, cap = envelope(s)
    items = t["checks"]
    assert len(items) == len(actual) == 10 and {i["id"] for i in items} == set(actual)
    issues = [] if s["thread"] else ["thread"]
    for row in items:
        k = row["id"]
        needed = 4 if k == "engagement" else 2.5 + s["spread"] / 1000 if k == "travel" else 0.5
        got = s["advance"] if k == "travel" else actual[k]
        near(row["required"], needed)
        near(row["actual"], got)
        near(row["slack"], got - needed)
        if got < needed - 1e-8:
            issues.append(k)
    assert t["issues"] == issues and t["critical"] == min(items, key=lambda r: r["slack"])["id"]
    l = t["limits"]
    assert l["length"] == band and l["suggested"] == suggestion and l["maxDiameter"] == cap
    near(l["minDrop"], s["drop"] + 0.5 - actual["floor"])
    near(l["minSetback"], s["setback"] + 0.5 - min(actual["wall"], actual["lip"]))
    for j, f in enumerate((-1, 1)):
        near(l["advance"][j], 2.5 + f * s["spread"] / 1000)
        near(l["gap"][j], 3 + f * s["spread"] / 1000)


def cylinder(x, y, z, r, h):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), gp_Dir(0, 0, 1)), r, h).Shape()


def collisions():
    # Both intersections lie outside the socket bore throughout its height.
    r = 6.5
    a = cylinder(-6, -19.5, -3, r, 12)
    b = cylinder(6, -19.5, -3, r, 12)
    shelf = BRepPrimAPI_MakeBox(gp_Pnt(-36, -14, -13), 72, 28, 33).Shape()
    pair = overlap(a, b)
    table = overlap(a, shelf)
    near(pair, 24 * (r**2 * acos(6 / r) - 6 * sqrt(r**2 - 36)))
    near(table, 12 * (r**2 * acos(5.5 / r) - 5.5 * sqrt(r**2 - 5.5**2)))
    return {"twoSockets": round(pair, 6), "table": round(table, 6)}


def native(blob, k, value):
    with ZipFile(BytesIO(blob)) as f:
        doc = json.loads(f.read("document.json"))
    assert doc["units"] == "mm"
    assert [v["expr"] for v in doc["params"] if v["name"] == k and not v["model"]] == [
        f"{value:.6f} mm"
    ]


def check_archive(path, *, replacement=None, local=None):
    with ZipFile(path) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert (
            manifest["provisional"] is True
            and manifest["format"] == "cad-design/M12-retainer-candidate-1"
        )
        assert len(z.namelist()) == 10 and set(manifest["sha256"]) == {
            "original.zip",
            "jaw.sc",
            "jaw.step",
            "screw.sc",
            "screw.step",
            "jaw-seed.json",
            "screw-seed.json",
            "study.json",
            "checks.json",
        }
        assert all(sha(z.read(n)) == h for n, h in manifest["sha256"].items())
        t = json.loads(z.read("study.json"))
        verify(t, replacement=replacement, local=local)
        assert not t["issues"]
        q = t["request"]
        s = q["setup"]
        length = s["length"]
        d = t["sign"]
        assert manifest["screwCount"] == 2 and manifest["stem"] == length
        assert manifest["jaw"] == {
            "rotateZ": 180 if d < 0 else 0,
            "translate": [-12 * d, 15 * d, 11],
        }
        assert manifest["sha256"]["study.json"] == signed(t)
        for item, k, n in (("screw.sc", "stem", length), ("jaw.sc", "reach", t["reach"])):
            native(z.read(item), k, n)
        pin = read(z.read("screw.step"))
        jaw = read(z.read("jaw.step"))
        checks = json.loads(z.read("checks.json"))
        with ZipFile(BytesIO(z.read("original.zip"))) as parent:
            src = json.loads(parent.read("study.json"))
            assert (
                signed(src) == q["parent"]["expected"] and src["request"] == q["parent"]["request"]
            )
            verify_fence(src, supplied=local[0] if local is not None else None)
            assert not src["issues"] and src["reach"] == t["reach"]
            assert src["options"][src["selected"]]["sign"] == d
            old = read(parent.read("fence.step"))
            assert (
                sha(parent.read("fence.step"))
                == json.loads(parent.read("manifest.json"))["sha256"]["fence.step"]
            )
    assert checks["threadRepresentation"] == "nominal-cylinders"
    near(volume(pin), pi * 6.25 * length + 128 * sqrt(3))
    near(volume(old) - volume(jaw), 12 * pi * (6.25 - 4.41))
    near(overlap(old, jaw), volume(jaw))
    for key, body in (("screw", pin), ("jaw", jaw)):
        near(checks[key]["volume"], volume(body))
        for u, v in zip(checks[key]["bounds"], bounds(body), strict=True):
            near(u, v)
    for u, v in zip(bounds(pin), [-R, -4, -4, R, 4, length], strict=True):
        near(u, v)
    assert len(list(faces(pin))) == 10 and len(list(faces(jaw))) == 16
    holes = []
    for f in faces(jaw):
        surf = BRepAdaptor_Surface(f)
        if surf.GetType() == GeomAbs_Cylinder:
            c = surf.Cylinder()
            near(c.Radius(), 2.5)
            near(abs(c.Axis().Direction().Z()), 1)
            assert bounds(f)[2::3] == (0, 6)
            holes.append(
                (round((c.Location().X() - 12) * d, 6), round((c.Location().Y() + 15) * d, 6))
            )
    assert sorted(holes) == [tuple(x) for x in t["axes"]]
    placed = move(jaw, d, 0, 0, -12 * d, 0, d, 0, 15 * d, 0, 0, 1, 11)
    pitch = q["parent"]["request"]["trial"]["pitch"]
    with ZipFile(DATA / f"v033/M12-{pitch}.zip") as z:
        base = move(read(z.read("base.step")), 1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20)
    near(distance(base, placed), 0)
    near(overlap(base, placed), 0)
    assert checks["basePatches"] == [216, 240]
    near(checks["jawToDeck"], s["setback"] - 9)
    for i, ((x, y), r) in enumerate(zip(sorted(holes), checks["screws"], strict=True)):
        assert r["name"] == "AB"[i] and r["xyz"] == [x, y, round(20 - length, 6)]
        installed = move(pin, 1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, 20 - length)
        near(overlap(installed, base), 0)
        near(distance(installed, base), 0)
        near(overlap(installed, placed), 0)
        near(distance(installed, placed), 0)
        near(r["area"], 6.25 * pi)
        near(r["rimToHead"], sqrt(1.01))
        near(
            r["toolToNeighbor"],
            12 - s["diameter"] / 2 - (R if s["drive"] == "separate" else s["diameter"] / 2),
        )
        near(r["toolToDeck"], s["setback"] - 4.5 - s["diameter"] / 2)
        near(r["toolToFloor"], s["drop"] - 2.5 - length - 17)
        for a, n in zip(r["slide"], [10, 5, 0], strict=True):
            assert a["out"] == n
            near(a["base"], sqrt(2.5**2 + max(0, n - 7) ** 2))
            near(a["table"], s["setback"] - 8.5 + n)
    return {
        "sha256": sha(path.read_bytes()),
        "screw": manifest["sha256"]["screw.step"],
        "jaw": manifest["sha256"]["jaw.step"],
        "parent": signed(src),
        "neighborGap": checks["screws"][0]["toolToNeighbor"],
    }


def audit(folder):
    studies = json.loads((folder / "cases.json").read_bytes())
    assert len(studies) == 96
    records = {}
    for name in [
        "browser-retainer",
        *[
            f"{d}-{side}-{m}"
            for d in (20, 32)
            for side in ("left", "right")
            for m in ("separate", "together")
        ],
    ]:
        records[name] = check_archive(folder / (name + ".zip"))
    for study in studies:
        verify(study)
        parent = study["request"]["parent"]
        d = parent["request"]["trial"]["diameter"]
        side = "right" if study["sign"] > 0 else "left"
        assert records[f"{d}-{side}-separate"]["parent"] == parent["expected"]
    trip = json.loads((folder / "round-trip.json").read_bytes())
    a, b, c = trip
    assert [i["length"] for i in trip] == [11, 11.5, 11]
    assert a["step"] == c["step"] != b["step"] and a["members"] == c["members"]
    assert b["members"]["document.json"] != a["members"]["document.json"]
    assert {v["screw"] for v in records.values()} == {a["step"]}
    assert records["browser-retainer"]["jaw"] == records["32-left-separate"]["jaw"]
    # A separate example with only two legal input ticks must change the pin, not the jaw.
    limited = folder / "micron-9.9.zip"
    narrow = check_archive(limited)
    baseline = records["32-left-separate"]
    for key in ("parent", "jaw"):
        assert narrow[key] == baseline[key]
    assert narrow["screw"] != baseline["screw"]
    with ZipFile(limited) as z:
        t = json.loads(z.read("study.json"))
        assert t["limits"]["length"] == [9.9, 9.901]
        assert t["limits"]["suggested"] == t["request"]["setup"]["length"] == 9.9
        assert t["request"]["setup"]["drop"] == 30.201
    records["micron-9.9"] = narrow
    return {
        "cases": len(studies),
        "clear": sum(not t["issues"] for t in studies),
        "frames": sum(len(t["path"]) for t in studies),
        "volumes": collisions(),
        "files": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().directory), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
