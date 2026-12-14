"""A transverse setting saddle, tied to the existing setting report, in mm."""

from math import ceil

from pydantic import Field

from . import chain_plan, changes, locator_plan, reviews


class Design(chain_plan.Input):
    width: str = Field(default="", max_length=8)
    depth: str = Field(default="4.5", max_length=8)
    side: str = Field(default="18", max_length=8)
    top: str = Field(default="53", max_length=8)
    owner: str = Field(default="", max_length=64)


class Run(chain_plan.Input):
    preview: str = Field(pattern=reviews.HEX)
    confirmed: bool = Field(strict=True)
    trial: bool = Field(strict=True)
    grip: bool = Field(strict=True)


class Request(chain_plan.Input):
    source: str = Field(pattern=reviews.HEX)
    design: Design
    run: Run | None = None


def minimum(spacing):
    return round(spacing + locator_plan.WIDTH + 2 * (locator_plan.Y_TOL + locator_plan.EDGE), 6)


def margin(width, spacing):
    return round((width - spacing - locator_plan.WIDTH) / 2 - locator_plan.Y_TOL, 6)


def plan(source, previous, first, control, design):
    p = previous["plan"]
    b = p["basis"]
    origin = first["spacing"]
    pitch = p["spacing"]
    changes.require(
        p["setup"]["permission"] == "removable"
        and p["setup"]["authority"]
        and not p["blocks"]
        and not p["issues"]
        and p["bound"]["ok"],
        "原版缺少试算依据",
    )
    if design.owner:
        reviews.Save.label(design.owner)
    floor = minimum(pitch)
    standard = ceil(floor)
    old = ceil(minimum(origin))
    width = locator_plan.number(design.width, 16, 40, 1) if design.width else standard
    depth = locator_plan.number(design.depth, 3, 8, 1)
    side = locator_plan.number(design.side, 1, 99, 1)
    top = locator_plan.number(design.top, 1, 99, 1)
    limit = float(p["setup"]["space"])
    x = round(b["skin"] + 1.5, 6)
    guard = round(b["stock"] + 0.2, 6)
    seat = round(max(b["skin"] + 6, x + depth) + guard, 6)
    withdrawn = round(seat + p["release"], 6)
    y = round(max(width / 2, 9, pitch / 2 + 2) + p["yTol"], 6)
    ceiling = round(52 + p["zTol"], 6)
    between = round((pitch - 4 - 6) / 2 - p["yTol"], 6)
    issues = []
    for reason, invalid in (
        ("authority", not design.owner),
        ("wing", width < floor),
        ("stem", between < 0.5),
        ("side", y > side),
        ("top", ceiling > top),
        ("seat", seat > limit),
        ("travel", seat <= limit < withdrawn),
    ):
        if invalid:
            issues.append(reason)
    # One motion in X, followed by jaw opening at the handoff station.
    # The two y intervals are signed. The stop sets the top datum of the stem.
    tools = {}
    for i, s in enumerate((-1, 1)):
        tools[f"jaw{i}"] = [
            round(x + 0.25, 6),
            min(s * 3, s * 6),
            43,
            round(x + 2.75, 6),
            max(s * 3, s * 6),
            49,
        ]
    tools["stop"] = [round(x + 0.25, 6), -2, 50, round(x + 2.75, 6), 2, 52]
    overlap = max(0, min(width / 2, pitch / 2 + 2) - max(3, pitch / 2 - 2))
    data = {
        "format": "cad-design/saddle-1",
        "source": source,
        "parent": previous["receipt"],
        "inputs": design.model_dump(),
        "control": control,
        "initial": {**first, "nominalWidth": old, "remaining": margin(old, pitch)},
        "spacing": pitch,
        "land": p["land"],
        "width": width,
        "depth": depth,
        "minWidth": floor,
        "suggested": standard,
        "origin": [x, -width / 2, 18],
        "tools": tools,
        "open": 3,
        "release": p["release"],
        "bearing": round(overlap * min(depth, 4.5), 6),
        "volume": round((width * 4 + 168) * depth, 6),
        "edge": margin(width, pitch),
        "stem": between,
        "limit": limit,
        "seat": seat,
        "withdrawn": withdrawn,
        "reserve": round(limit - withdrawn, 6),
        "rear": round(p["space"] + 3, 6),
        "side": y,
        "top": ceiling,
        "bottom": round(18 - p["zTol"], 6),
        "guard": guard,
        "codes": b["codes"],
        "issues": issues,
    }
    return {**data, "preview": changes.identity(data)}
