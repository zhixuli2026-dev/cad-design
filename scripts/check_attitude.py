"""Recheck M12 held-pose evidence against V0.23 and ray/solid distances. Standard library only."""

import argparse
import json
from math import cos, hypot, isclose, radians, sin, sqrt
from pathlib import Path

from .check_practice import DATA, TASK, require, signed

ROOT = DATA.parent / "v024"
CASES = {
    "reserve": (0.24, 0.24, "fail", ["reserve"]),
    "raw": (0.24, 0.0, "pass", []),
    "held": (0.095, 0.24, "pass", []),
    "over": (0.096, 0.24, "fail", ["reserve"]),
    "outside": (1.39, 0.24, "review", ["fit", "stack", "boundary"]),
}
CHANNELS = {"head", "seat", "base", "neighbor", "carrier"}


def near(a, b):
    require(isclose(a, b, rel_tol=0, abs_tol=1e-8), "numeric mismatch")


def hit(ray, z, u, theta):
    # Rotate the emitting point and ray as vectors. Intersect the line with the
    # finite cylinder by solving the quadratic directly, then take the near root.
    x, y, h = ray["origin"]
    c, s = cos(radians(theta)), sin(radians(theta))
    sx, sy = 34 + u + (x - 34) * c - y * s, (x - 34) * s + y * c
    a, b, q = c * c, -2 * c * sx, sx * sx + (h - z) ** 2 - 256
    d = (-b - sqrt(b * b - 4 * a * q)) / (2 * a)
    hx, hy = sx - d * c, sy - d * s
    require(d > 0 and hx > 0 and abs(hy) < 36, "finite front hit")
    return [sx, sy, h], [hx, hy, h], d


def check(label, data, old, task):
    require(signed({k: v for k, v in data.items() if k != "receipt"}) == data["receipt"], "receipt")
    require(data["format"] == "cad-design/held-sight-1" and data["origin"] == "practice", "source")
    require(
        data["parent"] == old["receipt"] and data["pitch"] == 21 and data["axis"] == 34, "layout"
    )
    yaw, budget, outcome, reasons = CASES[label]
    ctl = data["control"]
    require(ctl["datum"] == "pattern-midpoint" and ctl["confirmed"] and ctl["compare"], "control")
    require(ctl["source"] and (not budget or ctl["budget"]), "source labels")
    require(ctl["kind"] == ("declared" if label == "raw" else "trial"), "kind")
    require([float(ctl[k]) for k in ["travel", "yaw", "reserve"]] == [0.04, yaw, budget], "limits")
    require(data["limits"] == {"x": 0.04, "angle": yaw, "reserve": budget}, "effective controls")
    require((data["state"], data["reasons"]) == (outcome, reasons), "verdict")
    p = data["proof"]
    require(len(p["frames"]) == 7 and p["critical"] == 1, "critical point")
    pairs = {(f["u"], f["angle"]) for f in p["frames"]}
    require(
        {(0, 0), (-0.04, 0), (0.04, 0)} | {(u, t) for u in [-0.04, 0.04] for t in [-yaw, yaw]}
        == pairs,
        "frame coverage",
    )
    require(len(p["points"]) == 2, "point count")
    z = task["station"]["shaftZ"]
    near(z, data["shaftZ"])
    # Independently rotate both axes for each shared pose.
    largest = 0
    for f in p["frames"]:
        u, t = f["u"], radians(f["angle"])
        c, s = cos(t), sin(t)
        matrix = [c, -s, 0, 34 + u - 34 * c, s, c, 0, -34 * s, 0, 0, 1, 0]
        for v, want in zip(f["matrix"], matrix, strict=True):
            near(v, want)
        for y, offset in zip([-10.5, 10.5], f["offsets"], strict=True):
            d = hypot(u - y * s, y * c - y)
            near(offset, d)
            largest = max(largest, d)
        require(len(f["rays"]) == 2, "beam count")
    near(p["bounds"]["axisShift"], largest)
    near(p["bounds"]["fit"], 0.185 - 2 * 0.02 - largest)
    a = radians(yaw)
    travel = 0.04 + 13 * sin(a) + 5.8 * (1 - cos(a))
    near(p["bounds"]["xUse"], travel)
    near(p["bounds"]["xLeft"], 0.1 - travel)
    allowed = travel <= 0.1 and p["bounds"]["fit"] >= 0.02
    require(allowed == (outcome != "review"), "joint compatibility")
    solid_keys = {"head-base"} | {
        part + "-" + obj
        for part in ("carrier", "head")
        for obj in ("seat", "shaft", "leg-0", "neighbor")
    }
    require(set(p["clearances"]) == solid_keys, "body coverage")
    require(all(o["safe"] for o in p["clearances"].values()) == allowed, "body status")
    for j, (row, r) in enumerate(zip(p["points"], task["rays"], strict=True)):
        src = r["source"]
        require(
            row["code"] == r["code"]
            and row["origin"] == r["origin"]
            and row["source"] == src["source"],
            "ray source",
        )
        near_d, far, lo, hi = (float(src[k]) for k in ("near", "far", "yLow", "yHigh"))
        require(row["window"] == [near_d, far] and row["band"] == [lo, hi], "ray limits")
        require(
            set(row["channels"]) == CHANNELS
            and all(c["safe"] and c["lower"] > 1e-6 for c in row["channels"].values()),
            "channel coverage",
        )
        for f in p["frames"]:
            ray = f["rays"][j]
            start, end, d = hit(r, z, f["u"], f["angle"])
            for val, want in zip(ray["start"] + ray["end"], start + end, strict=True):
                near(val, want)
            near(ray["distance"], d)
            near(ray["solidDistance"], d)
            require(
                ray["code"] == r["code"]
                and {s["id"] for s in ray["channels"] if s["status"] == "clear"} == CHANNELS,
                "blocked",
            )
            near(ray["rangeLeft"], min(d - near_d, far - d))
            near(ray["bandLeft"], min(end[1] - lo, hi - end[1]))
            near(ray["margin"], min(ray["rangeLeft"] - budget, ray["bandLeft"]))
        # This grid is a regression witness, not a general interval solver.
        distances, ys = [], []
        for u in (-0.04, 0, 0.04):
            for i in range(-1000, 1001):
                _, end, d = hit(r, z, u, yaw * i / 1000)
                distances.append(d)
                ys.append(end[1])
        near(row["distances"][0], min(distances))
        near(row["distances"][1], max(distances))
        near(row["ys"][0], min(ys))
        near(row["ys"][1], max(ys))
        near(
            row["margin"],
            min(
                min(distances) - near_d - budget,
                far - max(distances) - budget,
                min(ys) - lo,
                hi - max(ys),
            ),
        )
        near(p["frames"][row["worst"]]["rays"][j]["margin"], row["margin"])
    require((p["points"][1]["margin"] > 1e-6) == (outcome == "pass"), "reserve")
    if budget:
        require(
            [(o["pitch"], o["cap"]) for o in data["options"]]
            == [(22, 0.095), (21, 0.095), (20, 0.095), (19, None)],
            "pitch screen",
        )


def verify(data, record):
    old = json.loads((DATA / "practice-cases.json").read_bytes())["cases"]["21"]
    task = json.loads((TASK / "task.json").read_bytes())
    require(set(data) == set(CASES), "case set")
    for name, r in data.items():
        check(name, r, old, task)
    require(record == data["reserve"], "browser record")
    check("reserve", record, old, task)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, nargs="?", default=ROOT / "held-sight.json")
    args = parser.parse_args()
    data = json.loads((ROOT / "attitude-cases.json").read_bytes())
    verify(data, json.loads(args.record.read_bytes()))
    print(
        "M12 verified. Five cases, 70 OCCT readings, 60030 independent grid readings and the browser receipt."
    )


if __name__ == "__main__":
    main()
