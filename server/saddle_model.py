"""Parametric transverse foot and raised grip, in part-local YZ. No client code."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .engine import VERSION, EngineError, encoded, invoke
from .locator_model import template


def seed():
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="wing", expression="10 mm")
    add("parameters.change", name="depth", expression="4.5 mm")
    add("sketch.create", plane="YZ", name="SaddleSection")
    add(
        "sketch.line",
        points=[[0, 0], [26, 0], [26, 4], [16, 4], [16, 32], [10, 32], [10, 4], [0, 4]],
        closed=True,
        ids=list("abcdefgh"),
    )
    for e in "abcdefgh":
        add("sketch.constraint." + ("horizontal" if e in "aceg" else "vertical"), line=e)
    for e, n in [("b", 4), ("c", "wing"), ("d", 28), ("e", 6), ("g", "wing"), ("h", 4)]:
        add("sketch.dimension", entities=[e], value=n, scale_sketch=False)
    add("sketch.finish")
    add("solid.extrude", distance="depth", direction="positive", body_name="Saddle")
    return encoded({"commands": commands})


def resize(parent, width, depth):
    with TemporaryDirectory(prefix="cad-saddle-") as folder:
        root = Path(folder)
        (root / "parent.sc").write_bytes(parent)
        invoke(
            root,
            "run",
            "parent.sc",
            "--param",
            f"wing={(width - 6) / 2:g} mm",
            "--param",
            f"depth={depth:g} mm",
            "--quiet",
            "--save",
            "saddle.sc",
        )
        invoke(root, "run", "saddle.sc", "--out", "saddle.step", "--quiet")
        invoke(root, "script", "saddle.sc", "--out", "history.json")
        commands = json.loads((root / "history.json").read_bytes())["commands"]
        expr = [
            p.get("expression")
            for c in commands
            if c["command"] == "timeline.add"
            for p in c["params"].get("params", [])
            if isinstance(p, dict)
        ]
        if (
            expr.count("wing") != 2
            or commands[-1]["params"]["feature"]["extent"]["distance"] != "depth"
        ):
            raise EngineError("对称翼宽或厚度的原生依赖已断开")
        return (root / "saddle.sc").read_bytes(), (root / "saddle.step").read_bytes()


def build(width, depth):
    script = seed()
    native, step = resize(template(script, VERSION), width, depth)
    return {"saddle.sc": native, "saddle.step": step, "saddle-seed.json": script}
