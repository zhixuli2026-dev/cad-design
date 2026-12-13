"""Closed-form extrema for a held pair on a Y-axis cylinder (mm, degrees).

The head and the mount move as one about the bore-pattern midpoint.
Both seats share one X displacement and one rotation about assembly +Z.
"""

from math import asin, cos, degrees, floor, hypot, radians, sin, sqrt

from .route import HALF, RADIUS

EPS = 1e-6


def prepare(rays, z, axis, travel):
    records = []
    for ray in rays:
        x, y, h = ray["origin"]
        r2 = RADIUS**2 - (h - z) ** 2
        if ray["direction"] != [-1, 0, 0] or r2 <= EPS:
            raise ValueError("姿态核查要求从总装正 X 侧沿 −X 测量轴外圆")
        hit = sqrt(r2)
        # D>|y| makes the hit Y monotone throughout the supported interval.
        if (
            axis - hit - travel <= abs(y) + EPS
            or x <= hit + EPS
            or abs(x - hit - ray["distance"]) > EPS
        ):
            raise ValueError("发射点与孔组基准或原交点不适用")
        s = ray["source"]
        records.append(
            {
                "code": ray["code"],
                "source": s["source"],
                "origin": [x, y, h],
                "hitX": hit,
                "window": [float(s["near"]), float(s["far"])],
                "band": [float(s["yLow"]), float(s["yHigh"])],
            }
        )
    if not 1 <= len(records) <= 4 or len({r["code"] for r in records}) != len(records):
        raise ValueError("需要已核查、编号唯一的测点")
    return records


def transform(axis, u, angle):
    t = radians(angle)
    c, s = cos(t), sin(t)
    return [c, -s, 0, axis * (1 - c) + u, s, c, 0, -axis * s, 0, 0, 1, 0]


def axes(layout, u, angle):
    t = radians(angle)
    p = layout["pitch"] / 2
    return [hypot(u - y * sin(t), y * (cos(t) - 1)) for y in (-p, p)]


def limits(layout, inputs, v, face, x, angle):
    a = radians(angle)
    half = layout["span"] / 2
    c = layout["axis"]
    lever = max(
        abs(face - v["toe"] - inputs["toe"] - c), abs(face + v["wall"] + inputs["wall"] - c)
    )
    # Both maxima cover the same fixture rectangle. No addition of joint play to the datum.
    drift = half * sin(a) + lever * (1 - cos(a))
    spread = lever * sin(a) + half * (1 - cos(a))
    delta = max(axes(layout, x, angle))
    fit = 0.185 - 2 * layout["radial"] - delta
    return {
        "fit": fit,
        "axisShift": delta,
        "xUse": x + drift,
        "ySpread": spread,
        "xLimit": inputs["mount"],
        "xLeft": inputs["mount"] - x - drift,
    }


def poses(records, axis, x, angle):
    # At fixed angle both hit coordinates are affine in u. At an endpoint
    # u, the distance derivative vanishes only at sin(t)=y/(axis+u-hitX).
    corners = [(0.0, 0.0)]
    for u in (-x, x):
        corners.extend([(u, -angle), (u, angle)])
        for row in records:
            stationary = degrees(asin(row["origin"][1] / (axis + u - row["hitX"])))
            if abs(stationary) < angle:
                corners.append((u, stationary if abs(stationary) > 1e-12 else 0.0))
    return list(dict.fromkeys(corners))


def reading(row, axis, u, angle, reserve):
    x, y, h = row["origin"]
    a = radians(angle)
    c, s = cos(a), sin(a)
    start = [axis + u + (x - axis) * c - y * s, (x - axis) * s + y * c, h]
    d = (start[0] - row["hitX"]) / c
    hy = start[1] - s * d
    near, far = row["window"]
    low, high = row["band"]
    budgets = {
        "near": d - near - reserve,
        "far": far - d - reserve,
        "low": hy - low,
        "high": high - hy,
        "end": HALF - abs(hy),
    }
    controlling = min(budgets, key=budgets.get)
    return {
        "code": row["code"],
        "start": start,
        "end": [row["hitX"], hy, h],
        "direction": [-c, -s, 0],
        "distance": d,
        "rangeLeft": min(d - near, far - d),
        "bandLeft": min(hy - low, high - hy),
        "margin": budgets[controlling],
        "control": controlling,
    }


def study(records, layout, inputs, v, face, x, angle, reserve):
    axis = layout["axis"]
    frames = []
    for u, deg in poses(records, axis, x, angle):
        frames.append(
            {
                "u": u,
                "angle": deg,
                "matrix": transform(axis, u, deg),
                "offsets": axes(layout, u, deg),
                "rays": [reading(r, axis, u, deg, reserve) for r in records],
            }
        )
    bounds = limits(layout, inputs, v, face, x, angle)
    points = []
    for j, r in enumerate(records):
        tests = [f["rays"][j] for f in frames]
        worst = min(range(len(tests)), key=lambda i: tests[i]["margin"])
        dist = [m["distance"] for m in tests]
        yy = [m["end"][1] for m in tests]
        points.append(
            {
                **r,
                "worst": worst,
                "distances": [min(dist), max(dist)],
                "ys": [min(yy), max(yy)],
                "margin": tests[worst]["margin"],
                "control": tests[worst]["control"],
            }
        )
    critical = min(range(len(points)), key=lambda i: points[i]["margin"])
    issues = []
    if bounds["fit"] < 0.02 - 1e-12:
        issues.append("fit")
    if bounds["xLeft"] < -1e-12:
        issues.append("stack")
    if angle > layout["play"] + 1e-12:
        issues.append("incompatible")
    if any(min(r["distances"]) <= 0.0001 or max(map(abs, r["ys"])) >= HALF - EPS for r in points):
        issues.append("target")
    if points[critical]["margin"] <= EPS:
        issues.append("measurement")
    return {
        "bounds": bounds,
        "points": points,
        "critical": critical,
        "frames": frames,
        "issues": issues,
    }


def compare(records, layouts, inputs, v, face, control):
    """Only scalar screening. Never claim a changed design has passed its solid checks."""
    result = []
    for layout in layouts:

        def screen(angle, current=layout):
            return study(records, current, inputs, v, face, control["x"], angle, control["reserve"])

        test = screen(control["angle"])
        # Every interval is nested. A lower feasible bound is rounded down.
        lo, hi = 0.0, min(3.0, layout["play"])
        cap = None
        reason = []
        if screen(0)["issues"]:
            reason = screen(0)["issues"]
        elif not layout["blocked"] and not layout["misses"]:
            for _ in range(34):
                mid = (hi + lo) / 2
                if screen(mid)["issues"]:
                    hi = mid
                else:
                    lo = mid
            cap = floor(lo * 1000) / 1000
            reason = screen(hi)["issues"] or ["play"]
        result.append(
            {
                "pitch": layout["pitch"],
                "span": layout["span"],
                "fit": test["bounds"]["fit"],
                "play": layout["play"],
                "cap": cap,
                "reason": reason,
                "issues": list(
                    dict.fromkeys(layout["blocked"] + layout["misses"] + test["issues"])
                ),
            }
        )
    return result
