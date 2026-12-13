"""Author the two synthetic releases in the supplier frame, independently of the workbench."""

import argparse
import hashlib
import re
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer


def blank(x, y, z, w, h, t):
    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), w, h, t).Shape()


def author(rev):
    # Mounting face at local y=-6. The reach of the return lip is the sole revision.
    body = blank(-6, -6, 0, 12, 12, 36)
    bridge = blank(0, -4, 30, 48, 9, 4)
    start = {"A": 40, "B": 28}[rev]
    lip = blank(start, 5, 30, 48 - start, 8, 4)
    assembly = BRepAlgoAPI_Fuse(BRepAlgoAPI_Fuse(body, bridge).Shape(), lip).Shape()
    bore = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, -9, 7), gp_Dir(0, 1, 0)), 2.5, 18).Shape()
    cut = BRepAlgoAPI_Cut(assembly, bore)
    cut.SimplifyResult()
    return cut.Shape()


def write_pair(dest):
    dest.mkdir(exist_ok=True, parents=True)
    for rev in ("A", "B"):
        dst = dest / f"head-{rev}.step"
        if dst.exists():
            raise FileExistsError("Use an empty output directory")
        writer = STEPControl_Writer()
        if (
            writer.Transfer(author(rev), STEPControl_AsIs) != IFSelect_RetDone
            or writer.Write(str(dst)) != IFSelect_RetDone
        ):
            raise RuntimeError("STEP transfer failed")
        # Fixed creation time for these synthetic fixtures only.
        text = re.sub(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d",
            "2026-12-13T00:00:00",
            dst.read_text(encoding="ascii"),
        )
        data = "".join(s.rstrip() + "\n" for s in text.splitlines()).encode("ascii")
        dst.write_bytes(data)
        print(rev, hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    write_pair(parser.parse_args().destination)
