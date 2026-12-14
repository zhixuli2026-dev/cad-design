"""Two synthetic shop boundaries. No dependency on a particular station pose or file name."""

import argparse
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_SOLID

from server.inspection import parts

from .make_incoming import write_samples


def build(folder):
    ledge = BRepPrimAPI_MakeBox(1.2, 10, 2).Shape()
    bracket = BRepPrimAPI_MakeBox(16, 1.2, 17).Shape()
    notch = BRepPrimAPI_MakeBox(gp_Pnt(-1, -1, -1), 9, 4, 15).Shape()
    (arm,) = parts(BRepAlgoAPI_Cut(bracket, notch).Shape(), TopAbs_SOLID)
    write_samples(folder, [("ledge", ledge), ("elbow", arm)])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    build(cli.parse_args().destination)
