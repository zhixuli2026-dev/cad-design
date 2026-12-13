"""Approved SolidCraft section. All distances in mm. Never execute a client file."""

import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .engine import EngineError, encoded, invoke


def seed_script():
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="wall", expression="6 mm")
    add("parameters.change", name="toe", expression="3 mm")
    add("sketch.create", plane="XZ", name="Section")
    add(
        "sketch.line",
        points=[[0, 0], [9, 0], [9, -6], [6, -6], [6, -46], [0, -46]],
        closed=True,
        ids=list("abcdef"),
    )
    for e in "abcdef":
        add("sketch.constraint." + ("horizontal" if e in "ace" else "vertical"), line=e)
    for e, n in [("c", "toe"), ("b", "wall"), ("e", "wall"), ("f", 46)]:
        add("sketch.dimension", entities=[e], value=n, scale_sketch=False)
    add("sketch.finish")
    add("solid.extrude", distance=16, direction="negative", body_name="Carrier")
    add("sketch.create", plane="YZ", name="HeadInterface")
    add("sketch.circle.center", center=[-8, 37], diameter=5)
    add("sketch.finish")
    add("solid.extrude", direction="positive", operation="cut", through_all=True)
    return {"commands": commands}


@lru_cache(maxsize=1)
def template():
    with TemporaryDirectory(prefix="cad-carrier-seed-") as tmp:
        root = Path(tmp)
        (root / "seed.json").write_bytes(encoded(seed_script()))
        invoke(root, "run", "seed.json", "--save", "seed.sc", "--quiet")
        return (root / "seed.sc").read_bytes()


def change(parent, wall, toe):
    with TemporaryDirectory(prefix="cad-carrier-") as tmp:
        root = Path(tmp)
        (root / "parent.sc").write_bytes(parent)
        invoke(
            root,
            "run",
            "parent.sc",
            "--param",
            f"wall={wall:g} mm",
            "--param",
            f"toe={toe:g} mm",
            "--save",
            "carrier.sc",
            "--quiet",
        )
        invoke(root, "run", "carrier.sc", "--out", "carrier.step", "--quiet")
        invoke(root, "script", "carrier.sc", "--out", "history.json")
        commands = json.loads((root / "history.json").read_bytes())["commands"]
        dimensions = [
            p.get("expression")
            for cmd in commands
            for p in cmd["params"].get("params", [])
            if isinstance(p, dict)
        ]
        if dimensions.count("wall") < 2 or "toe" not in dimensions:
            raise EngineError("安装件参数依赖丢失，不能交接")
        return (root / "carrier.sc").read_bytes(), (root / "carrier.step").read_bytes()


@lru_cache(maxsize=16)
def build(wall, toe):
    return change(template(), wall, toe)
