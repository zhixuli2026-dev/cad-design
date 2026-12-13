"""Editable rectangular replacement blank. Its left datum and top face never move."""

import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .engine import EngineError, encoded, invoke


def base_seed():
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="length", expression="72 mm")
    add("sketch.create", plane="XY", name="Footprint")
    add("sketch.line", points=[[0, 0], [72, 0], [72, 48], [0, 48]], closed=True, ids=list("abcd"))
    for e in "abcd":
        add("sketch.constraint." + ("horizontal" if e in "ac" else "vertical"), line=e)
    for e, n in [("a", "length"), ("b", 48)]:
        add("sketch.dimension", entities=[e], value=n, scale_sketch=False)
    add("sketch.finish")
    add("solid.extrude", distance=10, direction="positive", body_name="Base")
    return {"commands": commands}


@lru_cache(maxsize=1)
def blank():
    with TemporaryDirectory(prefix="cad-base-seed-") as tmp:
        folder = Path(tmp)
        (folder / "base.json").write_bytes(encoded(base_seed()))
        invoke(folder, "run", "base.json", "--save", "base.sc", "--quiet")
        return (folder / "base.sc").read_bytes()


def resize(parent, length):
    with TemporaryDirectory(prefix="cad-base-change-") as tmp:
        folder = Path(tmp)
        (folder / "parent.sc").write_bytes(parent)
        invoke(
            folder,
            "run",
            "parent.sc",
            "--param",
            f"length={length:g} mm",
            "--save",
            "base.sc",
            "--quiet",
        )
        invoke(folder, "run", "base.sc", "--out", "base.step", "--quiet")
        invoke(folder, "script", "base.sc", "--out", "history.json")
        items = json.loads((folder / "history.json").read_bytes())["commands"]
        if not any(
            p.get("expression") == "length"
            for cmd in items
            for p in cmd["params"].get("params", [])
            if isinstance(p, dict)
        ):
            raise EngineError("基座长度与草图尺寸的关联已丢失")
        return (folder / "base.sc").read_bytes(), (folder / "base.step").read_bytes()


@lru_cache(maxsize=12)
def build_base(extra):
    return resize(blank(), 72 + extra)
