"""Two mutually exclusive support inserts. Assembly in mm. Local z=0 is the seating face."""

from __future__ import annotations

import math
from pathlib import Path
from tempfile import TemporaryDirectory

from .engine import VERSION, InspectionError, Part, digest, encoded, geometry_lock, invoke
from .inspection import display_mesh, read_shape
from .seat_check import ORIGIN, measure_seat, seat_role
from .section import ANGLES, DIAMETERS


def seat_script(angle: int, height: float):
    if angle not in ANGLES or not 36 <= height <= 50 or round(height, 2) != height:
        raise ValueError("请核对夹角与交线高度，步距为 0.01 mm")
    # The XZ sketch uses the negative local z axis as its second coordinate.
    root = height - ORIGIN[2]
    slope = 1 / math.tan(math.radians(angle / 2))
    lip = root + 14 * slope
    tip = root + 2 * slope
    points = [
        [-30, 0],
        [30, 0],
        [30, -6],
        [17, -6],
        [17, -lip],
        [14, -lip],
        [2, -tip],
        [2, 2 - root],
        [-2, 2 - root],
        [-2, -tip],
        [-14, -lip],
        [-17, -lip],
        [-17, -6],
        [-30, -6],
    ]
    commands = []

    def add(command, **params):
        commands.append({"command": command, "params": params})

    add("parameters.change", name="seat_depth", expression="28 mm")
    add("sketch.create", plane="XZ", name="V_section")
    add("sketch.line", points=points, closed=True)
    add("sketch.finish")
    add("solid.extrude", distance="seat_depth", direction="negative", body_name="Insert")
    add("sketch.create", plane="XY", name="Interface")
    for x in (-23, 23):
        add("sketch.circle.center", center=[x, -14], diameter=6.6)
    add("sketch.finish")
    add("solid.extrude", direction="positive", operation="cut", through_all=True)
    return {"commands": commands}


def build_seat(d: int, angle: int, height: float) -> Part:
    if d not in DIAMETERS:
        raise ValueError("无此轴件")
    script = encoded(seat_script(angle, height))
    with TemporaryDirectory(prefix="cad-seat-") as tmp:
        root = Path(tmp)
        (root / "profile.json").write_bytes(script)
        invoke(root, "run", "profile.json", "--save", "part.sc", "--quiet")
        invoke(root, "run", "part.sc", "--out", "part.step", "--quiet")
        native = (root / "part.sc").read_bytes()
        step = (root / "part.step").read_bytes()
        with geometry_lock:
            shape = read_shape(root / "part.step")
            report = measure_seat(shape, d, angle, height)
            if not report["ok"]:
                raise InspectionError(report)
            mesh = display_mesh(shape, classify=seat_role)
        report.update(
            engine=VERSION,
            nativeSha256=digest(native),
            stepSha256=digest(step),
            scriptSha256=digest(script),
        )
        return Part(native, step, mesh, report)
