"""Create synthetic coordinate, symmetry and small-change cases for datum verification."""

import argparse
from math import pi
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopAbs import TopAbs_SOLID

from server.inspection import parts

from .make_incoming import write_samples


def relocate(body):
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), pi / 2)
    t.SetTranslationPart(gp_Vec(12, -5, 2))
    return BRepBuilderAPI_Transform(body, t, True).Shape()


def build(folder):
    def profile(depth):
        outer = BRepPrimAPI_MakeBox(16, 1.2, 17).Shape()
        notch = BRepPrimAPI_MakeBox(gp_Pnt(-1, -1, -1), 9, 4, depth + 1).Shape()
        (part,) = parts(BRepAlgoAPI_Cut(outer, notch).Shape(), TopAbs_SOLID)
        return part

    ledge = BRepPrimAPI_MakeBox(1.2, 10, 2).Shape()
    write_samples(
        folder,
        [
            ("frame", relocate(profile(14))),
            ("delta", relocate(profile(14.01))),
            ("symmetric", relocate(ledge)),
            ("plain", relocate(BRepPrimAPI_MakeBox(16, 1.2, 17).Shape())),
        ],
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    build(cli.parse_args().destination)
