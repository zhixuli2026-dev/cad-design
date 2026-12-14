"""Authored millimetre STEP fixtures for the temporary pin exercise."""

import argparse
from math import pi
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopAbs import TopAbs_SOLID

from server.inspection import parts

from .make_incoming import write_samples


def tab(reach=8, r=1.3, depth=8):
    handle = BRepPrimAPI_MakeBox(gp_Pnt(-3, -3, -2), reach + 3, 6, 2).Shape()
    spindle = BRepPrimAPI_MakeCylinder(r, depth).Shape()
    (body,) = parts(BRepAlgoAPI_Fuse(handle, spindle).Shape(), TopAbs_SOLID)
    return body


def build(folder):
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(), gp_Dir(1, 1, 1)), 2 * pi / 3)
    t.SetTranslationPart(gp_Vec(5, 12, -7))
    alias = BRepBuilderAPI_Transform(tab(), t, True).Shape()
    write_samples(
        folder,
        [
            ("tab", tab()),
            ("rotated", alias),
            ("square", tab(3)),
            ("oversize", tab(r=1.45)),
            ("short", tab(depth=6)),
        ],
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    build(cli.parse_args().destination)
