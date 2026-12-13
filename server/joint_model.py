"""Editable station members, drilled from local XY. Only server-owned commands."""

from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .base_model import base_seed
from .carrier_model import seed_script
from .engine import encoded, invoke


def seeds(v, face, layout):
    plate, base = seed_script(), base_seed()
    sizes = {"wall": v["wall"], "toe": v["toe"], "length": round(72 + v["extra"], 6)}
    span, c = layout["span"], layout["axis"]
    for part in [plate, base]:
        items = part["commands"]
        for entry in items:
            p = entry["params"]
            if entry["command"] == "parameters.change":
                p["expression"] = f"{sizes[p['name']]:g} mm"
            if part is plate and entry["command"] == "solid.extrude" and "distance" in p:
                p["distance"] = span
            if part is plate and entry["command"] == "sketch.circle.center":
                p["center"] = [-span / 2, 37]
        for i, y in enumerate([-layout["pitch"] / 2, layout["pitch"] / 2]):
            # Project one assembly pattern through the inverse of each part frame.
            if part is plate:
                xy = [face + sizes["wall"] - c, -span / 2 - y]
                end = {"distance": 4}
            else:
                xy = [36 + c, 24 + y]
                end = {"through_all": True}
            items.extend(
                [
                    {
                        "command": "sketch.create",
                        "params": {"plane": "XY", "name": f"Joint{i + 1}"},
                    },
                    {
                        "command": "sketch.circle.center",
                        "params": {
                            "center": [round(k, 6) for k in xy],
                            "diameter": 2 if part is plate else 2.8,
                        },
                    },
                    {"command": "sketch.finish", "params": {}},
                    {
                        "command": "solid.extrude",
                        "params": {"direction": "positive", "operation": "cut", **end},
                    },
                ]
            )
    return plate, base


@lru_cache(maxsize=16)
def rebuild(source: bytes):
    with TemporaryDirectory(prefix="cad-joint-") as tmp:
        folder = Path(tmp)
        (folder / "plan.json").write_bytes(source)
        invoke(folder, "run", "plan.json", "--save", "part.sc", "--quiet")
        invoke(folder, "run", "part.sc", "--out", "out.step", "--quiet")
        return (folder / "part.sc").read_bytes(), (folder / "out.step").read_bytes()


def build(v, face, layout):
    files = {}
    for name, seed in zip(("carrier", "base"), seeds(v, face, layout), strict=True):
        raw = encoded(seed)
        files[name + "-seed.json"] = raw
        files[name + ".sc"], files[name + ".step"] = rebuild(raw)
    return files
