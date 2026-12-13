"""Independent corner enumeration for the specific symmetric support in RULE-0006."""

import math
from itertools import product

ANGLES = (90, 100, 110, 120)
DIAMETERS = (20, 32)
BASE = {"20": {"angle": 110, "height": 47.79}, "32": {"angle": 110, "height": 40.47}}


def limits(d, angle, height, dev):
    if d not in DIAMETERS or angle not in ANGLES or not 0 <= dev <= 0.1:
        raise ValueError("直径、夹角或偏差超出试算范围")
    if not 36 <= height <= 50 or round(height, 2) != height:
        raise ValueError("交线高需在 36 至 50 mm 之间，步距 0.01 mm")
    cases = []
    for diameter, beta, z in product(
        (d - 0.1, d + 0.1), (angle / 2 - 0.02, angle / 2 + 0.02), (height - dev, height + dev)
    ):
        # Solve the line normal offset with the shaft constrained to x=0.
        slope = math.tan(math.radians(90 - beta))
        length = math.hypot(1, slope)
        cases.append(
            {
                "diameter": diameter,
                "beta": beta,
                "root": z,
                "z": z + diameter * length / 2,
                "x": diameter * slope / (2 * length),
            }
        )
    low = min(cases, key=lambda p: p["z"])
    high = max(cases, key=lambda p: p["z"])
    xmin = min(c["x"] for c in cases)
    xmax = max(c["x"] for c in cases)
    margin = min(low["z"] - 59.9, 60.1 - high["z"])
    contact = min(xmin - 5.5, 12 - xmax)
    critical = abs(min(margin, contact)) <= 1e-11
    return {
        "d": d,
        "angle": angle,
        "height": height,
        "xMin": xmin,
        "xMax": xmax,
        "zMin": low["z"],
        "zMax": high["z"],
        "margin": margin,
        "ok": min(margin, contact) > 1e-11,
        "reason": "临界待核"
        if critical
        else "接触越界"
        if contact < 0
        else "轴高超限"
        if margin < 0
        else "截面满足",
        "lowCase": low,
        "highCase": high,
    }


def option(d, angle, dev):
    # Every allowable grid point lies within ±0.1 of the nominal centre solution.
    ideal = 60 - d / (2 * math.sin(math.radians(angle / 2)))
    centre = round(ideal * 100)
    rows = [
        limits(d, angle, i / 100, dev) for i in range(centre - 11, centre + 12) if 3600 <= i <= 5000
    ]
    return max(rows, key=lambda c: c["margin"])


def analyze(spec, dev, locked):
    current = {k: limits(int(k), p["angle"], p["height"], dev) for k, p in spec.items()}
    choices = {str(a): {str(d): option(d, a, dev) for d in DIAMETERS} for a in ANGLES}
    common = [a for a, pair in choices.items() if all(c["ok"] for c in pair.values())]
    # A manual value remains protected while it still fits.
    proposals = []
    for a, b in product(ANGLES, repeat=2):
        if locked and a != b:
            continue
        pair = {}
        for k, angle in zip(("20", "32"), (a, b), strict=True):
            old = current[k]
            pair[k] = old if old["angle"] == angle and old["ok"] else choices[str(angle)][k]
        if all(c["ok"] for c in pair.values()):
            cost = (
                sum(pair[k] != current[k] for k in pair),
                a != b,
                -min(c["margin"] for c in pair.values()),
            )
            proposals.append((cost, pair))
    proposal = min(proposals, key=lambda c: c[0])[1] if proposals else None
    return {
        "dev": dev,
        "locked": locked,
        "current": current,
        "choices": choices,
        "common": common,
        "proposal": proposal,
        "affected": [k for k, row in current.items() if not row["ok"]],
    }


def drivers(rows):
    return {k: {"angle": v["angle"], "height": v["height"]} for k, v in rows.items()}
