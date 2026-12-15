"""Straight-line approach of the M12 yoke. Analytic intervals and actual BRep witnesses."""

from math import asin, degrees, sqrt

from .assembly import relation
from .incoming_check import extent
from .mounting_shape import AXES, RADIUS, WEB, move, require

CLEARANCE = 0.5
EPS = 1e-5
TRAVEL = 74


def rounded(value):
    return round(value, 6)


def locate(q, interface):
    left, right = interface["bores"]
    pitch = right[0] - left[0]
    require(pitch == 46 and left[1] == right[1] == 0)
    bore = right[2] / 2
    slack = bore - RADIUS
    # Hold the round pin centered. The corner farthest from the displaced bore
    # has x=w and y²=r²-w². Only the X spacing error is exercised here.
    alternatives = {}
    for name, w in (("rounds", RADIUS), ("relieved", WEB)):
        limit = sqrt(w * w + bore * bore - RADIUS * RADIUS) - w
        remain = bore - sqrt(RADIUS * RADIUS + 2 * w * q.error + q.error * q.error)
        alternatives[name] = {"limit": rounded(limit), "reserve": rounded(remain)}
    return {
        "primary": "base-top",
        "secondary": "y-edge",
        "tertiary": "left-edge",
        "pitch": pitch,
        "pinDiameter": 2 * RADIUS,
        "pinLength": 4,
        "tipGap": left[4] - left[3] - 4,
        "radial": rounded(slack),
        "flatWidth": 2 * WEB,
        "alternatives": alternatives,
        "nominalYawDegrees": rounded(degrees(asin(2 * slack / pitch))),
        "freedom": "yaw" if q.locators == "single" else "play",
        "redundant": q.locators == "rounds",
        "axialFitConfirmed": False,
    }


def gap_boxes(a, b):
    return sqrt(sum(max(0, a[k] - b[k + 3], b[k] - a[k + 3]) ** 2 for k in range(3)))


def check_work(nodes, placed, tools):
    # Check each new instance against existing bodies and all prior additions.
    stock = nodes.copy()
    bounds = {k: extent(v) for k, v in stock.items()}
    contact = []
    issues = []
    for name, shape in placed.items():
        spot = extent(shape)
        for key, other in stock.items():
            if gap_boxes(spot, bounds[key]) > 0.5:
                continue
            row = relation(shape, other)
            if row["status"] == "contact":
                contact.append([name, key])
            elif row["status"] == "interference":
                issues.append([name, key, row["volume"]])
        stock[name] = shape
        bounds[name] = spot
    expected = [["yoke", "base"], ["yoke", "seat"]]
    for i in range(4):
        expected.extend(
            [
                [f"shoe{i}", "base"],
                [f"shoe{i}", "yoke"],
                [f"bolt{i}", "yoke"],
                [f"bolt{i}", f"shoe{i}"],
            ]
        )
    require(all(pair in contact for pair in expected))
    issues.extend([*pair, 0] for pair in contact if pair not in expected)
    # Envelope of a straight driver at each head. Tip fit is checked against its
    # own socket separately, outside the .5 mm neighboring clearance criterion.
    for i, (name, driver) in enumerate(tools.items()):
        spot = extent(driver)
        for key, other in stock.items():
            if gap_boxes(spot, bounds[key]) > 0.5:
                continue
            row = relation(driver, other)
            if key == f"bolt{i}":
                require(row["status"] == "separate" and 0 < row["gap"] < 0.5)
            elif row["gap"] < 0.5:
                issues.append([name, key, row["volume"]])
    fixed = {}
    for name in ("carrier", "head", "jaw", "shaft", "table"):
        fixed[name] = relation(placed["yoke"], nodes[name])["gap"]
        if fixed[name] < CLEARANCE and not any(row[:2] == ["yoke", name] for row in issues):
            issues.append(["yoke", name, 0])
    return {"contacts": sorted(contact), "issues": issues, "gaps": fixed}


def drives(q, tools):
    require(len(AXES) == 4 and AXES[1][0] - AXES[0][0] == 46)
    checks = [relation(tools[f"driver{i}"], tools[f"driver{i + 1}"]) for i in [0, 2]]
    gap = 46 - q.handle
    require(
        all(abs(r["gap"] - max(gap, 0)) < 1e-5 and (r["volume"] > 0) == (gap < 0) for r in checks)
    )
    return {
        "gap": gap,
        "volume": checks[0]["volume"],
        "pitch": 46,
        "clearance": CLEARANCE,
        "active": q.drive == "paired",
        "blocked": q.drive == "paired" and gap < CLEARANCE,
    }


def passage(q, sign, plate, nodes):
    # The link stays on the free side of the seat. Each long rail runs outside
    # the V block and inside the carrier. Only a leading leg crossing a flat wing
    # and the right rail crossing the sensor can close the vertical interval.
    sx, sy, sz, ex, ey, _ = extent(nodes["seat"])
    _, hy, hz, _, he, _ = extent(nodes["head"])
    low = extent(plate)[2]
    high = extent(plate)[5]
    require((sx, sy, sz, ex, ey) == (-30, -14, 30, 30, 14) and (hy, hz, he) == (-6, 60, 6))
    require(low == 22 and high == 36 + q.thickness)
    lower = 36 - low
    upper = hz - high
    limits = [lower + CLEARANCE, upper - CLEARANCE]
    lead = 36
    rows = []
    for part, slack, edge, back in [
        ("seat", q.lift - lower, ey, 25),
        ("head", upper - q.lift, he, 36),
    ]:
        # Travel measured from the remote position toward the installed Y.
        enter = TRAVEL - lead - edge
        leave = min(TRAVEL, TRAVEL - back + edge) if part == "seat" else TRAVEL

        def at(k, target=part):
            moved = move(plate, 0, sign * (TRAVEL - k), q.lift)
            pair = relation(moved, nodes[target], locate=True)
            return {
                "travel": k,
                "gap": pair["gap"],
                "volume": pair["volume"],
                **({"zone": pair["zone"]} if "zone" in pair else {}),
            }

        witness = at(enter + 1)
        # At greater lift, the side of the V can become closer than the wing.
        require(max(0, min(1, slack)) - EPS <= witness["gap"] <= max(0, slack) + EPS)
        require((slack < 0) == (witness["volume"] > 0))
        row = {
            "part": part,
            "span": [enter, leave],
            "clearance": rounded(slack),
            "witness": witness,
        }
        if slack < CLEARANCE:
            row.update(start=at(0), end=at(TRAVEL), entry=at(enter))
            require(row["start"]["gap"] >= CLEARANCE)
            require(abs(row["entry"]["gap"] - max(0, slack)) < 1e-5 and row["entry"]["volume"] == 0)
        rows.append(row)
    bad = next((r for r in rows if r["clearance"] < CLEARANCE), None)
    target = round((limits[0] + limits[1]) / 2, 1) if limits[0] <= limits[1] else None
    return {
        "sign": sign,
        "travel": TRAVEL,
        "lift": q.lift,
        "limits": limits if target is not None else None,
        "suggested": target,
        "checks": rows,
        "first": bad["part"] if bad else None,
        "lowerBound": min(1, *(r["clearance"] for r in rows)),
        "contact": bad["span"][0] if bad and bad["clearance"] <= 0 else None,
        "freeEnds": bool(
            bad and bad["start"]["gap"] >= CLEARANCE and bad["end"]["gap"] >= CLEARANCE
        ),
    }
