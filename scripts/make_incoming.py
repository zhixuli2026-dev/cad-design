"""Build two independent synthetic incoming parts without a registration in the workbench."""

import argparse
import re
from hashlib import sha256
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer


def bridge(*, outer=False, level=23):
    # At the H01 placement, the thin tip reaches x = 15.5 mm between the lift checks.
    body = BRepPrimAPI_MakeBox(gp_Pnt(-6, -6, 0), 12, 12, 32).Shape()
    tip = BRepPrimAPI_MakeBox(gp_Pnt(-4, -9.5 if outer else 5, level), 8, 4.5, 2).Shape()
    bore = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, -9, 7), gp_Dir(0, 1, 0)), 2.5, 18).Shape()
    return BRepAlgoAPI_Cut(BRepAlgoAPI_Fuse(body, tip).Shape(), bore).Shape()


def sleeve():
    outside = BRepPrimAPI_MakeCylinder(6, 20).Shape()
    inside = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -1), gp_Dir(0, 0, 1)), 2, 22).Shape()
    return BRepAlgoAPI_Cut(outside, inside).Shape()


def build(destination):
    write_samples(destination, (("bridge", bridge()), ("sleeve", sleeve())))


def write_samples(destination, samples):
    destination.mkdir(parents=True, exist_ok=True)
    for name, geometry in samples:
        path = destination / f"{name}.step"
        if path.exists():
            raise FileExistsError(path)
        writer = STEPControl_Writer()
        if (
            writer.Transfer(geometry, STEPControl_AsIs) != IFSelect_RetDone
            or writer.Write(str(path)) != IFSelect_RetDone
        ):
            raise ValueError("STEP transfer failed")
        body = re.sub(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d",
            "2026-12-13T00:00:00",
            path.read_text(encoding="ascii"),
        )
        data = "".join(line.rstrip() + "\n" for line in body.splitlines()).encode("ascii")
        path.write_bytes(data)
        print(path.name, sha256(data).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
