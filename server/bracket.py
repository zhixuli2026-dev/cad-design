"""Parametric bracket for the V0.1 fixture. All lengths are in mm.

Based on the dimensions in SolidCraft v0.62.0 examples/bracket.json.
The datum is the original Z=0 face. The lower edge moves in negative Z.
"""

from __future__ import annotations

import math


def normalized_thickness(value: float) -> float:
    if isinstance(value, bool) or not math.isfinite(value) or not 4 <= value <= 12:
        raise ValueError("样件板厚范围为 4 至 12 mm")
    if abs(round(value, 2) - value) > 1e-9:
        raise ValueError("样件尺寸最多保留两位小数")
    return round(float(value), 2)


def seed_script(*, legacy: bool = False) -> dict:
    """The legacy mode reproduces the negative control in EV-0037 for tests."""
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="width", expression="60 mm")
    add("parameters.change", name="thickness" if legacy else "base_thickness", expression="6 mm")
    add("sketch.create", plane="XZ", name="Profile")
    add(
        "sketch.line",
        points=[[0, 0], [40, 0], [40, 6], [6, 6], [6, 30], [0, 30]],
        closed=True,
        ids=list("abcdef"),
    )
    if not legacy:
        # Keep the upright, foot length, total height, and origin independent of thickness.
        for line in "abcdef":
            axis = "horizontal" if line in "ace" else "vertical"
            add("sketch.constraint." + axis, line=line)
        for line, length in [("a", 40), ("e", 6), ("f", 30), ("b", "base_thickness")]:
            add("sketch.dimension", entities=[line], value=length, scale_sketch=False)
    add("sketch.finish")
    add("solid.extrude", distance="width", direction="negative", body_name="Bracket")
    add("solid.fillet", edges=[[40, -30, -6]], radius=2)
    add("sketch.create", plane="XY", name="Holes")
    for y in (-15, -45):
        add("sketch.circle.center", center=[25, y], diameter=8)
    add("sketch.finish")
    cut = {"distance": "thickness"} if legacy else {"through_all": True}
    add("solid.extrude", direction="negative", operation="cut", **cut)
    return {"commands": commands}
