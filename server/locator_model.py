"""A removable side-setting block. Two placements share one editable native part."""

import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .engine import VERSION, EngineError, encoded, invoke


def outline(step, land):
    return [
        [0, 0],
        [step + 6, 0],
        [step + 6, 20],
        [step, 20],
        [step, 12],
        [step + 2, 12],
        [step + 2, land],
        [0, land],
    ]


def seed(step):
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="land", expression="6 mm")
    add("sketch.create", plane="XZ", name="DatumSection")
    add(
        "sketch.line",
        points=[[round(x, 6), -z] for x, z in outline(step, 6)],
        closed=True,
        ids=list("abcdefgh"),
    )
    for e in "abcdefgh":
        add("sketch.constraint." + ("horizontal" if e in "aceg" else "vertical"), line=e)
    for e, n in [("a", round(step + 6, 6)), ("b", 20), ("c", 6), ("d", 8), ("e", 2), ("h", "land")]:
        add("sketch.dimension", entities=[e], value=n, scale_sketch=False)
    add("sketch.finish")
    add("solid.extrude", distance=4, direction="negative", body_name="SettingBlock")
    return encoded({"commands": commands})


@lru_cache(maxsize=12)
def template(script, engine):
    if engine != VERSION:
        raise EngineError("定位件内核版本不匹配")
    with TemporaryDirectory(prefix="cad-datum-") as folder:
        root = Path(folder)
        (root / "seed.json").write_bytes(script)
        invoke(root, "run", "seed.json", "--quiet", "--save", "source.sc")
        return (root / "source.sc").read_bytes()


def change(native, land):
    with TemporaryDirectory(prefix="cad-datum-edit-") as folder:
        root = Path(folder)
        (root / "source.sc").write_bytes(native)
        invoke(
            root,
            "run",
            "source.sc",
            "--param",
            f"land={land:g} mm",
            "--quiet",
            "--save",
            "block.sc",
        )
        invoke(root, "run", "block.sc", "--out", "block.step", "--quiet")
        invoke(root, "script", "block.sc", "--out", "history.json")
        history = json.loads((root / "history.json").read_bytes())["commands"]
        if not any(
            p.get("expression") == "land"
            for c in history
            if c["command"] == "timeline.add"
            for p in c["params"].get("params", [])
            if isinstance(p, dict)
        ):
            raise EngineError("台肩高度参数依赖丢失")
        return (root / "block.sc").read_bytes(), (root / "block.step").read_bytes()


def build(step, land):
    script = seed(step)
    native, part = change(template(script, VERSION), land)
    return {"block.sc": native, "block.step": part, "block-seed.json": script}
