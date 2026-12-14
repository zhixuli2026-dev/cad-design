"""Reopen the two new neutral solids. The socket, table and lower limit are study fixtures."""

from math import pi, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID

from . import fence_check as fc
from . import retainer_plan as rp
from .assembly import relation
from .carrier_check import patch
from .chain_check import mesh
from .engine import EngineError
from .incoming_check import extent
from .inspection import parts, read_shape
from .route import volume


def check(value):
    if not value:
        raise EngineError("止挡固定件、接触或工具空间校核未通过")


def cylinder(r, z, h, x=0, y=0):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), gp_Dir(0, 0, 1)), r, h).Shape()


def hexagon(flat, z, h, turn=False):
    r = flat / sqrt(3)
    pts = [
        (r, 0),
        (r / 2, flat / 2),
        (-r / 2, flat / 2),
        (-r, 0),
        (-r / 2, -flat / 2),
        (r / 2, -flat / 2),
    ]
    face = fc.polygon([(-y, x, z) if turn else (x, y, z) for x, y in pts])
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, h)).Shape()


def screw(length, turn=False):
    return BRepAlgoAPI_Fuse(hexagon(8, -4, 4, turn), cylinder(2.5, 0, length)).Shape()


def cup(diameter, turn=False):
    return BRepAlgoAPI_Cut(
        cylinder(diameter / 2, -rp.TOOL, rp.TOOL), hexagon(8.2, -4.4, 5, turn)
    ).Shape()


def boundaries(s):
    edge = 24 - s.setback
    bottom = 20 - s.drop
    table = BRepPrimAPI_MakeBox(gp_Pnt(-36, -edge, bottom), 72, 2 * edge, s.drop).Shape()
    floor = BRepPrimAPI_MakeBox(gp_Pnt(-38, -38, bottom - 2), 76, 76, 2).Shape()
    return table, floor


def jaw(reach):
    body = fc.preview_clip(reach)
    for x in (6, 18):
        body = BRepAlgoAPI_Cut(body, cylinder(2.5, -1, 8, x, 4.5)).Shape()
    return body


def preview(report, s):
    table, floor = boundaries(s)
    clip = jaw(report["reach"]) if s.thread else fc.preview_clip(report["reach"])
    return {
        "jaw": mesh(fc.place(clip, report["sign"])),
        "table": mesh(table),
        "floor": mesh(floor),
        "screw": mesh(screw(s.length)),
        "screwTurn": mesh(screw(s.length, True)),
        "tool": mesh(cup(s.diameter)),
        "toolTurn": mesh(cup(s.diameter, True)),
    }


def verify(body, ideal, face_count, expected):
    check(BRepCheck_Analyzer(body).IsValid())
    check(len(list(parts(body, TopAbs_SOLID))) == 1)
    check(len(list(parts(body, TopAbs_FACE))) == face_count)
    check(abs(volume(body) - expected) < 1e-5)
    for a, b in ((body, ideal), (ideal, body)):
        cut = BRepAlgoAPI_Cut(a, b)
        check(cut.IsDone() and abs(volume(cut.Shape())) < 1e-5)
    return {"volume": round(volume(body), 6), "bounds": [round(x, 6) for x in extent(body)]}


def put(body, x, y, z):
    return fc.transform(body, 1, x, y, z)


def measure(a, b, target=None):
    out = relation(a, b)
    check(out["status"] != "interference")
    if target is None:
        check(out["gap"] >= rp.RESERVE - 1e-6)
    else:
        check(abs(out["gap"] - target) < 1e-5)
    return out["gap"]


def prove(study, report, lands, s, screw_step, jaw_step):
    with TemporaryDirectory(prefix="cad-retainer-check-") as tmp:
        root = Path(tmp)
        fixed = fc.station(root, study["request"]["trial"])

        def read(name, step):
            file = root / name
            file.write_bytes(step)
            return read_shape(file)

        stem = read("screw.step", screw_step)
        local = read("jaw.step", jaw_step)
    r = study["reach"]
    screw_result = verify(
        stem, screw(s.length), 10, pi * 2.5**2 * s.length + 2 * sqrt(3) * 4**2 * 4
    )
    jaw_result = verify(
        local, jaw(r), 16, 24 * (15 * 6 + 6 * 13 + (15 + r) * 5 + 6 * 27) - 12 * pi * 2.5**2
    )
    sign = report["sign"]
    base = fixed["base"]
    table, floor = boundaries(s)
    clip = fc.place(local, sign)
    for key, node in fixed.items():
        measure(clip, node, 0 if key == "base" else None)
    top = patch(clip, base, 3, 30)
    edge = patch(clip, base, 2, 24 * sign)
    check(abs(top - 216) < 1e-5 and abs(edge - 240) < 1e-5)
    option = study["options"][study["selected"]]
    original = fc.part(lands, option, study["poses"][0])
    measure(clip, original, 0)
    shelf = measure(clip, table)
    # The hold-down pair is installed before lowering the workpiece.
    active = cup(s.diameter)
    seated = [put(stem, x, y, 20 - s.length) for x, y in report["axes"]]
    check(measure(seated[0], seated[1]) > 2)
    proofs = []
    for i, (x, y) in enumerate(report["axes"]):
        point = seated[i]
        near = seated[1 - i]
        measure(point, base, 0)
        measure(point, clip, 0)
        contact = patch(point, base, 3, 20)
        check(abs(contact - pi * 2.5**2) < 1e-5)
        shell = put(active, x, y, 20 - s.length)
        target = (
            put(active, *report["axes"][1 - i], 20 - s.length) if s.drive == "together" else near
        )
        adjacent = measure(shell, target)
        deck = measure(shell, table)
        measure(shell, point, 0.1)
        measure(shell, clip)
        measure(point, table)
        measure(point, original)
        park = 17 + rp.PARK - s.length
        entry = put(active, x, y, park - rp.FREE)
        bottom = measure(entry, floor)
        measure(entry, table)
        # The nearest rim is displaced 1 axially AND 0.1 across each flat.
        lead_in = measure(entry, put(stem, x, y, park), sqrt(1 + 0.1**2))
        passage = []
        for out in (10, 5, 0):
            body = put(stem, x, y + sign * out, park)
            measure(body, fc.place(local, sign, out), 0)
            passage.append({"out": out, "base": measure(body, base), "table": measure(body, table)})
        proofs.append(
            {
                "name": "AB"[i],
                "xyz": [x, y, round(20 - s.length, 6)],
                "area": round(contact, 6),
                "toolToNeighbor": adjacent,
                "toolToDeck": deck,
                "toolToFloor": bottom,
                "rimToHead": lead_in,
                "slide": passage,
            }
        )
    return {
        "jaw": jaw_result,
        "screw": screw_result,
        "screws": proofs,
        "jawToDeck": shelf,
        "basePatches": [round(top, 6), round(edge, 6)],
        "threadRepresentation": "nominal-cylinders",
    }
