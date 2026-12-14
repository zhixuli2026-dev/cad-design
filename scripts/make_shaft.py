"""Create millimetre, single-solid stepped shaft exercises. No uploaded files."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from server.engine import digest

ROOT = Path(__file__).resolve().parents[1] / "server/studies"
# At the centred pose the first specimen puts P02 over a relief.
PROFILES = {
    "groove": [(-36, 1, 0), (1, 2.5, -2), (2.5, 36, 0)],
    "revision": [(-36, -15, -2), (-15, -0.5, 0), (-0.5, 1, -2), (1, 36, 0)],
    "shoulder": [(-36, -15, 2), (-15, 10, 0), (10, 36, -2)],
    "narrow": [(-36, -1.25, -2), (-1.25, 1.25, 0), (1.25, 36, -2)],
}


def generate(diameter, profile, offset=(7, -4, 46)):
    x, y, z = offset
    line = gp_Ax1(gp_Pnt(x, y, z), gp_Dir(0, 0, 1))
    outline = BRepBuilderAPI_MakePolygon()
    outline.Add(gp_Pnt(x, y, z + profile[0][0]))
    for start, end, extra in profile:
        for a in (start, end):
            outline.Add(gp_Pnt(x + (diameter + extra) / 2, y, z + a))
    outline.Add(gp_Pnt(x, y, z + profile[-1][1]))
    outline.Close()
    face = BRepBuilderAPI_MakeFace(outline.Wire()).Face()
    solid = BRepPrimAPI_MakeRevol(face, line).Shape()
    assert BRepCheck_Analyzer(solid).IsValid()
    with TemporaryDirectory(prefix="cad-turn-") as tmp:
        path = Path(tmp) / "sample.step"
        writer = STEPControl_Writer()
        assert writer.Transfer(solid, STEPControl_AsIs) == IFSelect_RetDone
        assert writer.Write(str(path)) == IFSelect_RetDone
        raw = path.read_bytes().replace(b"\r\n", b"\n")
    # The OCCT writer appends a process-global serial to the product name.
    raw = re.sub(rb"Open CASCADE STEP translator [0-9.]+ [0-9]+", b"Synthetic turned shaft", raw)
    return re.sub(
        rb"FILE_NAME\(.*?\);",
        b"FILE_NAME('turned.step','2026-12-14T00:00:00',('CAD Design'),('Synthetic'),'OCCT','CAD Design','');",
        raw,
        count=1,
        flags=re.DOTALL,
    )


def main():
    for d in (20, 32):
        for label, profile in PROFILES.items():
            raw = generate(d, profile)
            path = ROOT / f"shaft-{d}-{label}.step"
            path.write_bytes(raw)
            print(path.name, digest(raw))


if __name__ == "__main__":
    main()
