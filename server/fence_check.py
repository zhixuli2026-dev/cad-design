"""Build exact preview sections from validated dimensions, then check the actual native export."""

from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_Transform,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS

from . import fence_model, fence_plan, practice, shaft
from .assembly import relation
from .carrier_check import patch
from .chain_check import mesh
from .engine import EngineError, digest
from .incoming_check import extent, rigid
from .inspection import parts, read_shape
from .route import volume

PINS = {
    "fence-20-seat.step": "1ed1c701366d09d5f087912159c506bbb170f7989e3d2d1e895698272afb5eb8",
    "fence-21-base.step": "5b5326dfc394c4b0a8a08e87f51f897154e19b43d2d40c0a3db7a94208e67182",
    "fence-21-carrier.step": "8b43b96eb6e4083b330e12746ef513490a3efcf078bb27ac4198f6d0041dccbc",
    "fence-22-base.step": "1d40c536cea307c8355e2d8c32ef705d3d8d27264a8d86369343eaeeb8ae79d7",
    "fence-22-carrier.step": "21ba0ddf6715ba95640527d015e008c5308b9fe133e17893b44e7db6f83fb397",
}


def check(test):
    if not test:
        raise EngineError("止挡实体、接触或装入复核未通过，未导出")


def polygon(coords):
    wire = BRepBuilderAPI_MakePolygon()
    for p in coords:
        wire.Add(gp_Pnt(*p))
    wire.Close()
    return BRepBuilderAPI_MakeFace(wire.Wire()).Face()


def preview_clip(reach):
    face = polygon([(0, y, z) for y, z in fence_model.outline(reach)])
    body = BRepPrimAPI_MakePrism(face, gp_Vec(24, 0, 0)).Shape()
    for x in (6, 18):
        tool = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, 4.5, -1), gp_Dir(0, 0, 1)), 2.1, 8).Shape()
        body = BRepAlgoAPI_Cut(body, tool).Shape()
    return body


def part(lands, option, pose):
    # Keep all untrusted STEP parsing in the existing limited process.
    # Reconstruct the recognized axisymmetric material, including the moved end.
    profile = fence_plan.moved(lands, option["end"], pose["errors"])
    z = pose["z"]
    s = pose["offset"]
    pts = [(0, s + profile[0]["low"], z)]
    for l in profile:
        pts.extend((l["diameter"] / 2, s + l[k], z) for k in ("low", "high"))
    pts.append((0, s + profile[-1]["high"], z))
    return BRepPrimAPI_MakeRevol(polygon(pts), gp_Ax1(gp_Pnt(0, 0, z), gp_Dir(0, 1, 0))).Shape()


def transform(body, sign, x, y, z):
    tr = gp_Trsf()
    tr.SetValues(sign, 0, 0, x, 0, sign, 0, y, 0, 0, 1, z)
    return BRepBuilderAPI_Transform(body, tr, False).Shape()


def place(body, d, travel=0):
    return transform(body, d, -12 * d, (15 + travel) * d, 11)


def meshes(report, lands):
    option = report["options"][report["selected"]]
    d = option["sign"]
    result = []
    for pose in report["poses"]:
        reach = fence_plan.mm(abs(pose["clipY"]) - 24)
        clip = place(preview_clip(reach), d)
        shaft_body = part(lands, option, pose)
        result.append({"clip": mesh(clip), "shaft": mesh(shaft_body)})
    return result


def station(root, trial):
    task, files = practice.load(trial["source"])

    def archived(name):
        path = shaft.ROOT / name
        if not path.is_file() or digest(path.read_bytes()) != PINS[name]:
            raise EngineError("止挡的装配依据已变，请核对工位版本")
        return read_shape(path)

    def lesson(name):
        p = root / name
        p.write_bytes(files[name])
        return read_shape(p)

    pitch = trial["pitch"]
    seat = lesson("seat.step") if trial["diameter"] == 32 else archived("fence-20-seat.step")
    items = {
        "seat": transform(seat, 1, 0, 14, 30),
        "base": transform(archived(f"fence-{pitch}-base.step"), 1, -36, -24, 20),
        "carrier": transform(
            archived(f"fence-{pitch}-carrier.step"), -1, 39.75, -(13 if pitch == 21 else 14), 30
        ),
    }
    for key, pose in (("head", task["pose"]), ("neighbor", task["neighbors"][0]["pose"])):
        items[key] = BRepBuilderAPI_Transform(lesson(key + ".step"), rigid(pose), False).Shape()
    return items


def verify_body(body, r):
    check(BRepCheck_Analyzer(body).IsValid() and len(list(parts(body, TopAbs_SOLID))) == 1)
    check(len(list(parts(body, TopAbs_FACE))) == 16)
    pilots = []
    for face in parts(body, TopAbs_FACE):
        s = BRepAdaptor_Surface(TopoDS.Face(face))
        if s.GetType() == GeomAbs_Cylinder:
            c = s.Cylinder()
            check(abs(c.Radius() - 2.1) < 1e-7 and abs(abs(c.Axis().Direction().Z()) - 1) < 1e-7)
            check(extent(face)[2::3] == [0, 6])
            pilots.append([round(c.Location().X(), 6), round(c.Location().Y(), 6)])
    check(sorted(pilots) == [[6, 4.5], [18, 4.5]])
    ideal = preview_clip(r)
    # Two directed cuts detect an equal-volume replacement at the wrong face.
    for a, b in [(ideal, body), (body, ideal)]:
        cut = BRepAlgoAPI_Cut(a, b)
        check(cut.IsDone() and abs(volume(cut.Shape())) < 1e-5)
    expected = 24 * (15 * 6 + 6 * 13 + (15 + r) * 5 + 6 * 27) - 2 * pi * 2.1**2 * 6
    check(abs(volume(body) - expected) < 1e-5)
    return {"volume": round(volume(body), 6), "bounds": extent(body), "pilotXY": sorted(pilots)}


def prove(step, report, lands):
    with TemporaryDirectory(prefix="cad-fence-proof-") as tmp:
        root = Path(tmp)
        fixed = station(root, report["request"]["trial"])
        p = root / "fence.step"
        p.write_bytes(step)
        local = read_shape(p)
        result = verify_body(local, report["reach"])
        option = report["options"][report["selected"]]
        d = option["sign"]
        nominal = place(local, d)
        base = fixed["base"]
        contacts = {k: relation(nominal, v) for k, v in fixed.items()}
        for k, v in contacts.items():
            check(v["status"] == ("contact" if k == "base" else "separate"))
        top = patch(nominal, base, 3, 30)
        edge = patch(nominal, base, 2, 24 * d)
        check(abs(top - 216) < 1e-5 and abs(edge - 240) < 1e-5)
        # Clip enters from outboard, before the workpiece and pressure screws.
        slide = []
        for distance in (10, 5, 0):
            node = place(local, d, distance)
            base_rel = relation(node, base)
            seat_rel = relation(node, fixed["seat"])
            check(base_rel["status"] == ("separate" if distance == 10 else "contact"))
            check(seat_rel["gap"] >= 1)
            slide.append({"outward": distance, "base": base_rel, "seat": seat_rel})
        rows = []
        for i, pose in enumerate(report["poses"]):
            r = abs(pose["clipY"]) - 24
            clip = nominal if i == 0 else place(preview_clip(r), d)
            body = part(lands, option, pose)
            side = relation(clip, body)
            gap = abs(pose["clipY"] - pose["faceY"])
            check(abs(side["gap"] - gap) < 1e-5 and side["status"] != "interference")
            seat = relation(body, fixed["seat"])
            check(seat["status"] == "contact")
            if i == 0:
                area = patch(clip, body, 2, pose["faceY"])
                check(side["status"] == "contact" and area > 1)
            rows.append({"contact": side, "support": seat})
        # On descent the workpiece is inward of the stop. A radial envelope
        # of 17 fits to the left of the head and above the horizontal foot.
        check(min(extent(fixed[k])[0] for k in ("head", "neighbor", "carrier")) > 17)
        return {
            **result,
            "fixed": contacts,
            "topArea": round(top, 6),
            "edgeArea": round(edge, 6),
            "endArea": round(area, 6),
            "insertion": slide,
            "poses": rows,
            "placement": {"rotateZ": 180 if d < 0 else 0, "translate": [-12 * d, 15 * d, 11]},
        }
