"""Contacts, optical segments and two swept solids for the prescribed M12 removal."""

from .assembly import relation
from .holding_shape import axis, brick, move, require
from .incoming_check import extent
from .mounting_motion import gap_boxes

CLEAR = 0.5
RAISE = 2
OUT = 50


def proof(a, b):
    r = relation(a, b, locate=True)
    return {k: r[k] for k in ("gap", "volume", "zone") if k in r}


def work(nodes, added, tools, spot):
    stock = nodes.copy()
    bounds = {k: extent(v) for k, v in stock.items()}
    contacts = []
    issues = []
    for k, item in added.items():
        bound = extent(item)
        for name, part in stock.items():
            if gap_boxes(bound, bounds[name]) > 0.5:
                continue
            row = relation(part, item)
            if row["status"] == "contact":
                contacts.append([k, name])
            elif row["status"] == "interference":
                issues.append([k, name, row["volume"]])
        stock[k] = item
        bounds[k] = bound
    expected = [["frame", "yoke"]]
    for i, old in enumerate(spot["removed"]):
        expected.extend([[f"anchor{i}", "frame"], [f"anchor{i}", "shoe" + old[-1]]])
    if "pad" in added:
        expected.extend([["bridge", "frame"], ["pad", "bridge"], ["pad", "shaft"]])
        for i in range(2):
            expected.extend([[f"cap{i}", "frame"], [f"cap{i}", "bridge"]])
    if "end" in added:
        expected.extend([["end", "frame"], ["end", "shaft"]])
    for pair in expected:
        if pair not in contacts:
            issues.append([*pair, 0])
    for pair in contacts:
        if pair not in expected:
            issues.append([*pair, 0])
    # Nominal tools are applied sequentially. Own socket engagement is intentional.
    sockets = {
        "endTool": "end",
        "padTool": "pad",
        "footTool0": "anchor0",
        "footTool1": "anchor1",
        "capTool0": "cap0",
        "capTool1": "cap1",
    }
    near = None
    for key, item in tools.items():
        bound = extent(item)
        for name, part in stock.items():
            if gap_boxes(bound, bounds[name]) > 0.5 and (key, name) != ("capTool1", "head"):
                continue
            row = proof(item, part)
            if name == sockets[key]:
                require(abs(row["gap"] - 0.05) < 0.00001 and row["volume"] == 0)
            elif (key, name) == ("capTool1", "head"):
                near = row
            elif row["gap"] < 0.5:
                issues.append([key, name, row["volume"]])
    beams = []
    for i, ray in enumerate(spot["rays"]):
        a, b = ray["origin"], ray["point"]
        require(a == [22, 2 * i, 63] and a[1:] == b[1:] and a[0] > b[0] > 0)
        segment = axis(b, (1, 0, 0), 0.25, a[0] - b[0])
        require(relation(segment, nodes["shaft"])["gap"] < 1e-5)
        nearest = min((relation(segment, part)["gap"], k) for k, part in added.items())
        beams.append(
            {"code": ray["code"], "origin": a, "point": b, "gap": nearest[0], "nearest": nearest[1]}
        )
    return {
        "contacts": sorted(contacts),
        "issues": issues,
        "tool": near,
        "beams": beams,
        "frameGap": relation(added["frame"], nodes["shaft"])["gap"],
        "topGap": relation(added["bridge"], nodes["shaft"])["gap"] if "bridge" in added else None,
    }


def distance_to_stock(envelopes, stock):
    shortest = None
    limits = {name: extent(body) for name, body in stock.items()}
    for sweep in envelopes:
        bounds = extent(sweep)
        for key, body in stock.items():
            if shortest and gap_boxes(bounds, limits[key]) > shortest[0] + 1e-5:
                continue
            pair = relation(sweep, body)
            candidate = pair["gap"], key
            if not shortest or candidate < shortest:
                shortest = candidate
    return {"part": shortest[1], "gap": shortest[0]}


def swept(spot, draw, stock):
    # Bound every shoulder by a single full-radius cylinder. In the vertical
    # sweep its cross-section is a capsule, i.e. two disks and a rectangle.
    low, high = spot["limits"]
    side = spot["side"]
    radius = spot["diameter"] / 2
    z = spot["z"] + RAISE
    lo, hi = sorted((low + side, low + side * draw))
    across = axis((0, lo, z), (0, 1, 0), radius, high - low + hi - lo)
    a, b = low + side * draw, high + side * draw
    top = spot["z"] + OUT
    raising = [axis((0, a, h), (0, 1, 0), radius, b - a) for h in (z, top)]
    raising.append(brick(-radius, radius, a, b, z, top))
    return [distance_to_stock([across], stock), distance_to_stock(raising, stock)]


def released(added, side, release):
    opened = {k: v for k, v in added.items() if k in ("anchor0", "anchor1", "frame")}
    if "end" in added:
        opened["end"] = move(added["end"], 0, side * release)
    return opened


def sequence(q, nodes, added, spot):
    shaft = nodes["shaft"]
    side = spot["side"]
    slip = q.release20 if spot["diameter"] == 20 else q.release32
    draw = q.draw
    plunger = "end" in added
    keep = "pad" in added and q.bar == "loosen"
    stroke = released(added, side, slip)
    static = {**nodes, **stroke}
    static.pop("shaft")
    static.pop("end", None)
    limits = swept(spot, draw, static)
    result = {
        "release": slip,
        "draw": draw,
        "first": None,
        "part": None,
        "gap": None,
        "freeEnds": False,
        "sweep": limits,
        "raise": RAISE,
        "out": OUT,
        "suggested": draw + 2,
    }
    if keep:
        pad = move(added["pad"], 0, 0, 1)

        def height(h):
            return proof(move(shaft, 0, 0, h), pad)

        result.update(
            first=1, part="pad", entry=height(1), start=height(0), witness=height(RAISE), at=RAISE
        )
        return result
    if not plunger:
        return result
    tip = stroke["end"]

    def at(y, z):
        return proof(move(shaft, 0, y * side, z), tip)

    reserve = round(slip - draw, 6)
    start, end = at(1, RAISE), at(draw, OUT)
    onset = slip if reserve <= 0 else None
    mid = min(draw, slip + 1)
    witness = at(mid, RAISE)
    require(abs(start["gap"] - (slip - 1)) < 1e-5 and end["gap"] > 0.5)
    require(abs(witness["gap"] - max(reserve, 0)) < 1e-5)
    require((reserve < 0) == (witness["volume"] > 0))
    result.update(
        part="end",
        first=onset,
        gap=reserve,
        start=start,
        end=end,
        witness=witness,
        at=mid,
        freeEnds=min(start["gap"], end["gap"], *(v["gap"] for v in limits)) >= CLEAR,
    )
    if onset is not None:
        entry = at(slip, RAISE)
        require(entry["gap"] == 0 and entry["volume"] == 0)
        result["entry"] = entry
    return result


def verdict(q, spot, position, trail):
    failed = []
    if q.style == "top":
        failed.append("axial")
    if q.style == "end":
        failed.append("lift")
    if q.style != "end" and not spot["pad"]:
        failed.append("land")
    if (
        position["issues"]
        or position["frameGap"] < CLEAR
        or position.get("shoulderGap", CLEAR) < CLEAR
    ):
        failed.append("fit")
    if any(b["gap"] < CLEAR for b in position["beams"]):
        failed.append("beam")
    if position["tool"] and position["tool"]["gap"] < CLEAR:
        failed.append("driver")
    if trail["part"] == "pad":
        failed.append("bridge")
    if trail["gap"] is not None and trail["gap"] < CLEAR:
        failed.append("end" if trail["gap"] < 0 else "margin")
    if any(item["gap"] < CLEAR for item in trail["sweep"]):
        failed.append("sweep")
    return failed
