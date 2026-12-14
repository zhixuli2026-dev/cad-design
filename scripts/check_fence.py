"""Cross-check only the distributed M12 examples. Never load the CAD service or execute a native file."""

import argparse
import json
from functools import lru_cache
from io import BytesIO
from itertools import product
from math import asin, ceil, floor, pi, sqrt
from pathlib import Path
from zipfile import ZipFile

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.GProp import GProp_GProps

from .check_changeover import ASSETS, DATA, cases, close, sha, signed
from .check_shaft import bounds, faces, inputs, interval, move, read


def near(x, y):
    assert abs(x - y) < 1e-6, (x, y)


def fact(limits, name, low, high):
    a, b = limits.get(name, (-float("inf"), float("inf")))
    limits[name] = (max(low, a), min(high, b))


@lru_cache(maxsize=128)
def envelope(lands, idx, sign, values):
    # Enumerate physical extremes in a fixed shop frame, including station translation.
    part, mount, cut, gap, beam, frame = values
    limits = {}
    for x, m, k, g, b1, b2, w in product((-1, 1), repeat=7):
        zero = frame * w
        face = zero + sign * (36 + m * mount + k * cut - (g + 1) * gap / 2)
        far = face - sign * (72 + x * part)

        def y(u, face=face, far=far):
            return face if u == sign * 36 else far + u + sign * 36

        a, h = lands[idx][:2]
        for code, p in (("P01", zero + b1 * beam), ("P02", zero + 2 + b2 * beam)):
            fact(limits, code, p - y(h) + 0.5, p - y(a) - 0.5)
        for label, step in (("stroke", 0), ("entry", -0.5 * sign)):
            middle = (face + far) / 2 + step
            fact(limits, label, zero - 8 - middle, zero + 8 - middle)
            for i, (lo, hi, dia, _) in enumerate(lands):
                name = f"shoulder-L{i + 1}"
                if dia <= lands[idx][2]:
                    continue
                if i < idx:
                    fact(limits, name, -8, zero - 14.5 - y(hi) - step)
                else:
                    fact(limits, name, zero + 14.5 - y(lo) - step, 8)
        lo, hi = sorted(sign * (e - 12 - m * mount - k * cut) for e in (4, 20))
        fact(limits, "clip", lo, hi)
    return {key: [round(v, 8) for v in row] for key, row in limits.items()}


def variant(o, c, lands, idx, sign, why):
    side = "left" if sign < 0 else "right"
    end = o["end"]
    assert o["sign"] == sign and end["side"] == side and end["at"] == sign * 36
    assert (
        end["face"] == (0 if sign < 0 else len(lands) * 2)
        and end["name"] == f"F{end['face'] // 2 + 1}"
    )
    values = tuple(
        c["budget"][k] / 1000 for k in ("part", "mount", "cut", "repeat", "beam", "common")
    )
    rows = envelope(tuple(lands), idx, sign, values)
    assert len(rows) == len(o["conditions"])
    assert rows == {r["name"]: [r["low"], r["high"]] for r in o["conditions"]}
    a = max(v[0] for v in rows.values())
    b = min(v[1] for v in rows.values())
    assert o["lower"] in o["conditions"] and o["lower"]["low"] == a
    assert o["upper"] in o["conditions"] and o["upper"]["high"] == b
    active = c["access"] in ("both", side)
    assert o["installed"] is active and o["current"] == 12 + sign * c["trial"]["offset"]
    reason = (
        "access" if not active else why if why != "possible" else "budget" if b <= a else "possible"
    )
    assert reason == o["reason"]
    if reason != "possible":
        assert o["window"] is o["limits"] is o["suggested"] is None
        return
    assert o["window"] == [a, b]
    lo, hi = sorted(round(12 + sign * v, 8) for v in (a, b))
    assert o["limits"] == [lo, hi]
    close(o["suggested"], (ceil(lo * 1000 - 1e-6) + floor(hi * 1000 + 1e-6)) // 2 / 1000)


def volume(body):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(body, props)
    return props.Mass()


def overlap(a, b):
    op = BRepAlgoAPI_Common(a, b)
    assert op.IsDone()
    return volume(op.Shape())


def distance(a, b):
    gap = BRepExtrema_DistShapeShape(a, b)
    assert gap.IsDone()
    return gap.Value()


@lru_cache(maxsize=32)
def foul(d, key, lo, hi, diam, z):
    seat = inputs(d, key)[2]
    axis = gp_Ax2(gp_Pnt(0, lo, z), gp_Dir(0, 1, 0))
    body = BRepPrimAPI_MakeCylinder(axis, diam / 2, hi - lo).Shape()
    v = overlap(body, seat)
    assert v > 1e-5
    return v


def witness(p, c, lands, idx, sign, e, k, load):
    b = c["budget"]
    t = c["trial"]
    d = t["diameter"]
    assert p["direction"] == k and p["loading"] is load
    axis = k * sign
    stop = sign * (24 + e) + k * (b["mount"] + b["cut"]) / 1000
    gap = b["repeat"] / 1000 if axis < 0 else 0
    front = stop - sign * (gap + (0.5 if load else 0))
    far = front - sign * (72 - axis * b["part"] / 1000)
    close(p["faceY"], front)
    close(p["clipY"], stop)
    close(p["midY"], (front + far) / 2)
    offset = sign * (e - 12) - (0.5 * sign if load else 0)
    close(p["offset"], offset)
    for u, v in zip(p["outer"], sorted((front, far)), strict=True):
        close(u, v)
    err = p["errors"]
    for name, v in {
        "mount": axis * b["mount"] / 1000,
        "cut": axis * b["cut"] / 1000,
        "gap": gap,
        "part": -axis * b["part"] / 1000,
        "beam": -k * b["beam"] / 1000,
        "common": b["common"] / 1000,
        "commonEffect": 0,
        "clip": stop - sign * (24 + e),
        "datum": front - offset - sign * 36,
        "edge": far - offset + sign * 36,
        "mid": (front + far) / 2 - offset,
    }.items():
        close(err[name], v)

    def y(u):
        return round(front if u == sign * 36 else far + u + 36 * sign, 8)

    a, h = lands[idx][:2]
    z = cases(d, t["microns"])
    z = z[len(z) // 2][1]
    close(z, p["z"])
    for j, ray in enumerate(p["rays"]):
        spot = 2 * j - k * b["beam"] / 1000
        assert ray["code"] == f"P0{j + 1}" and ray["origin"] == [22, spot, 63]
        material = [
            (dia, f, num) for num, (lo, hi, dia, f) in enumerate(lands) if y(lo) <= spot <= y(hi)
        ]
        dia, face, num = max(material)
        margin = min(spot - y(a), y(h) - spot)
        close(margin, ray["edgeMargin"])
        x = sqrt((dia / 2) ** 2 - (63 - z) ** 2)
        close(ray["length"], 22 - x)
        close(ray["point"][0], x)
        assert ray["point"][1:] == [spot, 63]
        if len(material) > 1:
            assert ray["hit"] == "edge" and ray["face"] is None
        else:
            assert (ray["face"], ray["diameter"], ray["name"]) == (face, dia, f"L{num + 1}")
            assert ray["hit"] == (
                "other" if num != idx else "reserve" if margin < 0.5 - 1e-6 else "target"
            )
    assert len(p["rays"]) == 2
    volumes = []
    contacts = []
    intrusions = []
    touches = []
    for i, (lo, hi, dia, _) in enumerate(lands):
        x = max(-14, y(lo))
        w = min(14, y(hi))
        if x > w or dia < d or (dia == d and x == w):
            continue
        rows = contacts if dia == d else touches if x == w else intrusions
        rows.append({"name": f"L{i + 1}", "span": [x, w]})
        if rows is intrusions:
            volumes.append(foul(d, t["sha256"], y(lo), y(hi), dia, z))
    state = (
        "interference"
        if intrusions
        else "edge"
        if touches
        else "seated"
        if any(i["span"][0] < 0 < i["span"][1] for i in contacts)
        else "unsupported"
    )
    actual = p["support"]
    assert actual["state"] == state
    for name, items in (
        ("contacts", contacts),
        ("touches", touches),
        ("intersections", intrusions),
    ):
        for u, v in zip(actual[name], items, strict=True):
            assert u["name"] == v["name"]
            for item, expected in zip(u["span"], v["span"], strict=True):
                close(item, expected)
    return sum(volumes)


def verify(t, *, supplied=None):
    c = t["request"]
    trial = c["trial"]
    d = trial["diameter"]
    assert (
        t["station"] == sha(ASSETS.read_bytes())
        and trial["source"] == json.loads(ASSETS.read_bytes())["source"]
    )
    assert t["provisional"] is True and t["format"] == "cad-design/M12-fence-1"
    assert t["approach"] == 0.5 and not trial["screen"] and trial["mode"] == "extend"
    name, _, _, lands = inputs(d, trial["sha256"], supplied)
    g = t["target"]
    idx = int(g["name"][1:]) - 1
    assert (
        g["key"] == trial["target"]
        and tuple(g[k] for k in ("low", "high", "diameter", "face")) == lands[idx]
    )
    nom, why = interval(lands[idx], lands, d)
    assert nom == t["nominal"]
    for opt, side in zip(t["options"], (-1, 1), strict=True):
        variant(opt, c, lands, idx, side, why)
    valid = [(i, o["suggested"]) for i, o in enumerate(t["options"]) if o["suggested"] is not None]
    assert t["preferred"] == (min(valid, key=lambda x: x[1])[0] if valid else None)
    o = t["options"][t["selected"]]
    assert o["end"]["key"] == (c["end"] or trial["datumKey"])
    e = t["reach"]
    sign = o["sign"]
    supplied = trial["offset"]
    wanted = (
        o["current"]
        if (nom and nom[0] <= supplied <= nom[1]) or o["suggested"] is None
        else o["suggested"]
    )
    close(e, c["reach"] if c["reach"] is not None else wanted)
    if not o["installed"]:
        assert t["issues"] == ["access"] and t["position"] is t["slack"] is None and not t["poses"]
        return name, []
    s = sign * (e - 12)
    close(s, t["position"])
    close(min(s - o["lower"]["low"], o["upper"]["high"] - s), t["slack"])
    expected = (
        [o["reason"]]
        if not o["window"]
        else []
        if o["limits"][0] <= e <= o["limits"][1]
        else ["outside"]
    )
    assert t["issues"] == expected
    vols = []
    for i, (p, k) in enumerate(zip(t["poses"], (0, -1, 1, -sign), strict=True)):
        v = witness(p, c, lands, idx, sign, e, k, i == 3)
        if v:
            vols.append(round(v, 6))
    return name, vols


def end_area(r, z):
    # Disk cropped by the stop rectangle. Lower edge z=35 is below the shaft.
    a = min(12, r)
    cap = 62 - z
    b = min(a, sqrt(r * r - cap * cap))

    def integ(x):
        return (x * sqrt(r * r - x * x) + r * r * asin(x / r)) / 2

    return 2 * (2 * integ(a) - integ(b) + b * cap)


def package(path):
    with ZipFile(path) as f:
        m = json.loads(f.read("manifest.json"))
        assert m["format"] == "cad-design/M12-fence-candidate-1" and m["provisional"] is True
        assert len(f.namelist()) == 6 and set(m["sha256"]) == {
            "fence.sc",
            "fence.step",
            "seed.json",
            "study.json",
            "checks.json",
        }
        assert all(sha(f.read(k)) == v for k, v in m["sha256"].items())
        t = json.loads(f.read("study.json"))
        chk = json.loads(f.read("checks.json"))
        assert not t["issues"] and m["sha256"]["study.json"] == signed(t)
        verify(t)
        local = read(f.read("fence.step"))
        with ZipFile(BytesIO(f.read("fence.sc"))) as native:
            doc = json.loads(native.read("document.json"))
    r = m["mm"]
    assert doc["units"] == "mm" and [
        v["expr"] for v in doc["params"] if not v["model"] and v["name"] == "reach"
    ] == [f"{r:.6f} mm"]
    assert t["reach"] == r and m["parameter"] == "reach"
    lower = 15 * 19 - 9 * 13
    expected = 24 * (lower + 5 * (15 + r) + 6 * 27) - 12 * pi * 2.1**2
    near(volume(local), expected)
    near(chk["volume"], expected)
    for v, w in zip(bounds(local), [0, 0, 0, 24, 15 + r, 51], strict=True):
        near(v, w)
    holes = []
    for face in faces(local):
        surface = BRepAdaptor_Surface(face)
        if surface.GetType() == GeomAbs_Cylinder:
            cyl = surface.Cylinder()
            near(cyl.Radius(), 2.1)
            near(abs(cyl.Axis().Direction().Z()), 1)
            assert bounds(face)[2::3] == (0, 6)
            holes.append([cyl.Location().X(), cyl.Location().Y()])
    assert chk["pilotXY"] == [[6, 4.5], [18, 4.5]]
    for (x, y), (a, b) in zip(sorted(holes), chk["pilotXY"], strict=True):
        close(x, a)
        close(y, b)
    c = t["request"]["trial"]
    d = c["diameter"]
    pitch = c["pitch"]
    _, blank, seat, _ = inputs(d, c["sha256"])
    with ZipFile(DATA / f"v033/M12-{pitch}.zip") as z:
        base = move(read(z.read("base.step")), 1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20)
    side = t["options"][t["selected"]]["sign"]
    assert chk["placement"] == {
        "rotateZ": 180 if side < 0 else 0,
        "translate": [-12 * side, 15 * side, 11],
    }
    for row, dist in zip(chk["insertion"], (10, 5, 0), strict=True):
        clip = move(local, side, 0, 0, -12 * side, 0, side, 0, side * (15 + dist), 0, 0, 1, 11)
        assert row["outward"] == dist
        for key, shape in (("base", base), ("seat", seat)):
            near(overlap(shape, clip), 0)
            near(distance(shape, clip), row[key]["gap"])
    near(distance(clip, seat), 1)
    near(distance(clip, base), 0)
    z = t["poses"][0]["z"]
    stock = move(blank, 1, 0, 0, -7, 0, 0, 1, t["position"] - 46, 0, -1, 0, z - 4)
    near(distance(clip, stock), 0)
    near(overlap(clip, stock), 0)
    near(chk["endArea"], end_area(d / 2, z))
    near(chk["topArea"], 24 * 9)
    near(chk["edgeArea"], 24 * 10)
    return {
        "step": m["sha256"]["fence.step"],
        "volume": chk["volume"],
        "contact": chk["endArea"],
        "mm": r,
        "sha256": sha(path.read_bytes()),
    }


def audit(root):
    data = json.loads((root / "cases.json").read_bytes())
    samples = set()
    fouls = []
    poses = 0
    for t in data:
        name, vols = verify(t)
        samples.add(name)
        fouls.extend(vols)
        poses += len(t["poses"])
    assert len(samples) == 8 and len(data) == 76 and fouls
    files = {
        name: package(root / (name + ".zip"))
        for name in ["browser-fence"]
        + [f"fence-{d}-{s}" for d in (20, 32) for s in ("left", "right")]
    }
    assert files["browser-fence"]["step"] == files["fence-32-left"]["step"]
    trips = json.loads((root / "round-trip.json").read_bytes())
    assert set(trips) == {"fence-32-left", "fence-32-right"}
    for name, (a, b, c) in trips.items():
        assert a["step"] == files[name]["step"] == c["step"] != b["step"]
        assert a["reach"] == files[name]["mm"] == c["reach"] == b["reach"] - 0.25
        assert a["normalized"] == c["normalized"]
        assert a["normalized"]["document.json"] != b["normalized"]["document.json"]
    return {
        "cases": len(data),
        "clear": sum(not t["issues"] for t in data),
        "samples": sorted(samples),
        "poses": poses,
        "cornersPerEnd": 128,
        "shoulderVolumes": fouls,
        "archives": files,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=DATA / "v036")
    report = audit(parser.parse_args().directory)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
