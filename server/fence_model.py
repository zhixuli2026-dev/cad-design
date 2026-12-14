"""Native side clip. Local +Y points outward and Z=0 is the underside of its lower jaw."""

import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .engine import VERSION, EngineError, encoded, invoke
from .locator_model import template


def outline(reach):
    return [
        [0, 0],
        [15, 0],
        [15, 19],
        [15 + reach, 19],
        [15 + reach, 51],
        [9 + reach, 51],
        [9 + reach, 24],
        [0, 24],
        [0, 19],
        [9, 19],
        [9, 6],
        [0, 6],
    ]


def seed():
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="reach", expression="8 mm")
    add("sketch.create", plane="YZ", name="EdgeClip")
    edges = "abcdefghijkl"
    add("sketch.line", points=outline(8), closed=True, ids=list(edges))
    for i, e in enumerate(edges):
        add("sketch.constraint." + ("vertical" if i % 2 else "horizontal"), line=e)
    for e, n in zip(edges, [15, 19, "reach", 32, 6, None, None, 5, 9, 13, 9, 6], strict=True):
        if n is not None:
            add("sketch.dimension", entities=[e], value=n, scale_sketch=False)
    add("sketch.finish")
    add("solid.extrude", distance=24, direction="positive", body_name="EndFence")
    for i, x in enumerate((6, 18), 1):
        add("sketch.create", plane="XY", name=f"ClampPilot{i}")
        add("sketch.circle.center", center=[x, 4.5], diameter=4.2)
        add("sketch.finish")
        add("solid.extrude", distance=6, direction="positive", operation="cut")
    return encoded({"commands": commands})


def edit(parent, reach):
    if not 4 <= reach <= 20:
        raise ValueError("外伸量超出合成止挡范围")
    with TemporaryDirectory(prefix="cad-fence-") as tmp:
        root = Path(tmp)
        (root / "source.sc").write_bytes(parent)
        invoke(
            root,
            "run",
            "source.sc",
            "--param",
            f"reach={reach:.6f} mm",
            "--quiet",
            "--save",
            "fence.sc",
        )
        invoke(root, "run", "fence.sc", "--quiet", "--out", "fence.step")
        invoke(root, "script", "fence.sc", "--out", "history.json")
        log = json.loads((root / "history.json").read_bytes())["commands"]
        if not any(
            p.get("expression") == "reach"
            for item in log
            if item["command"] == "timeline.add"
            for p in item["params"].get("params", [])
            if isinstance(p, dict)
        ):
            raise EngineError("外伸量已与原生草图断开")
        return (root / "fence.sc").read_bytes(), (root / "fence.step").read_bytes()


@lru_cache(maxsize=12)
def build(reach):
    return edit(template(seed(), VERSION), reach)
