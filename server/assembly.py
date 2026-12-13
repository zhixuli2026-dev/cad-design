"""Fixed demonstration placements and a read-only withdrawal study in assembly mm."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.Bnd import Bnd_Box
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps

from .engine import EngineError, geometry_lock
from .inspection import coordinates, read_shape

# Identity rotations. Locations refer to part origins, not the display center.
PLACEMENTS = {"single": (0, 0, 0), "left": (0, 37, 0), "right": (0, -37, 0)}
# Synthetic fixed neighbor. Deliberately misses both ends of the withdrawal.
LOW = (-10, -74.5, -48)
HIGH = (20, -59.5, -42)
POSITIONS = (0, 12, 30, 48, 64)
# Alternative synthetic setup. Diameter 6 through the original diameter 8
# opening. Overlapping bounding boxes do not imply solid interference.
PIN_ORIGIN = (25, -52, -20)
PIN_RADIUS = 3
PIN_LENGTH = 25


def placed(shape, slot, travel=0):
    dx, dy, dz = PLACEMENTS[slot]
    transform = gp_Trsf()
    transform.SetTranslation(gp_Vec(dx, dy, dz - travel))
    return BRepBuilderAPI_Transform(shape, transform, False).Shape()


def bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return box


def relation(first, second, *, exact=False, locate=False):
    clearance = BRepExtrema_DistShapeShape(first, second)
    if not clearance.IsDone() or clearance.NbSolution() < 1:
        raise EngineError("距离计算未收敛，不能确认间隙")
    distance = clearance.Value()
    common = BRepAlgoAPI_Common(first, second)
    if not common.IsDone() or common.Shape().IsNull():
        raise EngineError("实体求交未完成，无法判断干涉")
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(common.Shape(), props)
    volume = abs(props.Mass())
    # For this controlled sample only. Treat unresolved distances as contact.
    status = "interference" if volume > 1e-6 else "contact" if distance <= 1e-6 else "separate"
    evidence = {}
    if locate:
        if status == "interference":
            box = bounds(common.Shape())
            if box.IsVoid() or box.IsOpen():
                raise EngineError("交叠范围不明确，无法定位")
            evidence["zone"] = coordinates(box.CornerMin()) + coordinates(box.CornerMax())
        else:
            evidence["closest"] = [
                coordinates(clearance.PointOnShape1(1)),
                coordinates(clearance.PointOnShape2(1)),
            ]
    return {
        **evidence,
        **({"exactGap": distance} if exact else {}),
        "gap": round(distance, 6),
        "volume": round(volume, 6),
        "status": status,
        "boxOverlap": not bounds(first).IsOut(bounds(second)),
    }


def inspect_path(steps: dict[str, bytes]):
    """Inspect discrete configurations using the actual geometry of both revisions."""
    with TemporaryDirectory(prefix="cad-withdraw-") as tmp, geometry_lock:
        shapes = {}
        for slot in ["left", "right"]:
            path = Path(tmp) / (slot + ".step")
            path.write_bytes(steps[slot])
            shapes[slot] = read_shape(path)
        left = placed(shapes["left"], "left")
        obstacle = BRepPrimAPI_MakeBox(gp_Pnt(*LOW), gp_Pnt(*HIGH)).Shape()
        pin = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(*PIN_ORIGIN), gp_Dir(0, 0, 1)), PIN_RADIUS, PIN_LENGTH
        ).Shape()
        samples = []
        for travel in POSITIONS:
            right = placed(shapes["right"], "right", travel)
            samples.append(
                {
                    "travel": travel,
                    "left": relation(right, left),
                    "obstacle": relation(right, obstacle),
                    "pin": relation(right, pin),
                }
            )
        box = bounds(pin)
        return {
            "low": LOW,
            "high": HIGH,
            "samples": samples,
            "pin": {"low": box.CornerMin().Coord(), "high": box.CornerMax().Coord()},
        }
