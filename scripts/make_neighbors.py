"""A fixed mounting tab and a cylindrical gauge for independent assembly checks."""

import argparse
from pathlib import Path

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from .make_incoming import write_samples


def build(folder):
    # Both use the H01 Rz=90° convention. The cylinder runs along assembly X.
    tab = BRepPrimAPI_MakeBox(gp_Pnt(-3, -1, 0), 6, 2, 6).Shape()
    gauge = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, -2, 0), gp_Dir(0, 1, 0)), 1.5, 4).Shape()
    write_samples(folder, [("tab", tab), ("gauge", gauge)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
