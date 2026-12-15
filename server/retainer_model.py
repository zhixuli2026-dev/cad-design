"""Editable copies only. A synthetic equal-diameter thread envelope, never an actual thread."""

import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from . import fence_model
from .engine import VERSION, EngineError, encoded, invoke
from .locator_model import template


def jaw_seed():
    seed = json.loads(fence_model.seed())
    circles = [v["params"] for v in seed["commands"] if v["command"] == "sketch.circle.center"]
    if circles != [{"center": [x, 4.5], "diameter": 4.2} for x in (6, 18)]:
        raise EngineError("底孔定义变化，停止派生接口")
    for c in circles:
        c["diameter"] = 5
    return encoded(seed)


def screw_seed():
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="stem", expression="11 mm")
    add("sketch.create", name="Drive", plane="XY")
    # Flats along X. Head bearing plane is the native XY plane.
    r = 8 / (3**0.5)
    add(
        "sketch.line",
        points=[[r, 0], [r / 2, 4], [-r / 2, 4], [-r, 0], [-r / 2, -4], [r / 2, -4]],
        closed=True,
        ids=list("abcdef"),
    )
    add("sketch.finish")
    add("solid.extrude", direction="negative", distance=4, body_name="PressureScrew")
    add("sketch.create", name="NominalThread", plane="XY")
    add("sketch.circle.center", center=[0, 0], diameter=5)
    add("sketch.finish")
    add("solid.extrude", direction="positive", distance="stem", operation="join")
    return encoded({"commands": commands})


def edit(native, length):
    if not 8 <= length <= 16:
        raise ValueError("杆长超出研究范围")
    with TemporaryDirectory(prefix="cad-retainer-") as tmp:
        folder = Path(tmp)
        (folder / "parent.sc").write_bytes(native)
        invoke(
            folder,
            "run",
            "parent.sc",
            "--param",
            f"stem={length:.6f} mm",
            "--quiet",
            "--save",
            "screw.sc",
        )
        invoke(folder, "run", "screw.sc", "--quiet", "--out", "screw.step")
        invoke(folder, "script", "screw.sc", "--out", "source.json")
        commands = json.loads((folder / "source.json").read_bytes())["commands"]
        if not any(
            v["command"] == "timeline.add"
            and v["params"].get("feature", {}).get("extent", {}).get("distance") == "stem"
            for v in commands
        ):
            raise EngineError("杆长与压紧螺钉特征脱开")
        return (folder / "screw.sc").read_bytes(), (folder / "screw.step").read_bytes()


@lru_cache(maxsize=12)
def screw(length):
    return edit(template(screw_seed(), VERSION), length)


@lru_cache(maxsize=12)
def jaw(reach):
    return fence_model.edit(template(jaw_seed(), VERSION), reach)
