"""Read the regenerated stop, place nine solids and check both handed-off working states."""

from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BRep import BRep_Builder
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopoDS import TopoDS_Compound

from . import fence_check as fc
from . import fence_model
from . import retainer_check as rc
from . import retainer_model as rm
from .assembly import relation
from .chain_check import mesh
from .engine import EngineError
from .incoming_check import extent
from .inspection import parts, read_shape
from .route import volume


def require(value):
    if not value:
        raise EngineError("总装、零件或工具空间与设计依据不一致")


def read(root, name, data):
    path = root / name
    path.write_bytes(data)
    return read_shape(path)


def solid_info(s):
    require(BRepCheck_Analyzer(s).IsValid())
    return [round(v, 5) for v in [*extent(s), volume(s)]]


def assembly(path, nodes, *, count=9):
    # These are simultaneous instances. Neither the other batch nor the pilot blank is installed.
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    for node in nodes.values():
        require(len(list(parts(node, TopAbs_SOLID))) == 1)
        builder.Add(compound, node)
    writer = STEPControl_Writer()
    require(writer.Transfer(compound, STEPControl_AsIs) == IFSelect_RetDone)
    require(writer.Write(str(path)) == IFSelect_RetDone)
    again = read_shape(path)
    expected = sorted(solid_info(n) for n in nodes.values())
    actual = sorted(solid_info(n) for n in parts(again, TopAbs_SOLID))
    require(len(expected) == len(actual) == count)
    for a, b in zip(expected, actual, strict=True):
        require(all(abs(x - y) < 0.0001 for x, y in zip(a, b, strict=True)))
    return path.read_bytes()


def tools(joint, setup):
    # At the turning step, both tool axes are in the same plane. Check the actual cups as well
    # as the larger conservative all-angle envelope of the neighboring hexagon.
    (x, y), (u, v) = joint["axes"]
    z = 17 + joint["park"] + 1.25 - setup.length
    socket = rc.cup(setup.diameter, True)
    both = setup.drive == "together"
    other = socket if both else rc.screw(setup.length)
    return relation(rc.put(socket, x, y, z), rc.put(other, u, v, z if both else z - 1.25))


def build(study, lands, joint, setup, group, files, display, export):
    reach = study["reach"]
    blank, blank_step = fence_model.build(reach)
    jaw, jaw_step = rm.jaw(reach)
    pin, pin_step = rm.screw(setup.length)
    pilot = fc.prove(blank_step, study, lands)
    actual = tools(joint, setup)
    fixed = None
    if not joint["issues"]:
        require(actual["status"] == "separate" and actual["gap"] >= 0.5 - 1e-6)
        fixed = rc.prove(study, joint, lands, setup, pin_step, jaw_step)
    option = study["options"][study["selected"]]
    part = fc.part(lands, option, study["poses"][0])
    diameter = study["request"]["trial"]["diameter"]
    with TemporaryDirectory(prefix="cad-mechanical-") as tmp:
        root = Path(tmp)
        stop = fc.place(read(root, "jaw.step", jaw_step), joint["sign"])
        stem = read(root, "pin.step", pin_step)
        seat = fc.station(root, study["request"]["trial"])
        contact = relation(part, stop)
        require(contact["status"] == "contact")
        require(relation(part, seat["seat"])["status"] == "contact")
        for k, n in seat.items():
            if k != "seat":
                require(relation(part, n)["status"] == "separate")
        vis = None
        if display:
            shapes = rc.preview(joint, setup)
            shapes.update(jaw=mesh(stop), screw=mesh(stem))
            vis = {"shaft": mesh(part), "meshes": shapes}
        if export:
            require(fixed is not None)
            nodes = {**seat, "jaw": stop, "shaft": part}
            for fastener in fixed["screws"]:
                nodes[fastener["name"]] = rc.put(stem, *fastener["xyz"])
            files[f"assembly-{diameter}.step"] = assembly(root / "working.step", nodes)
            for name, body in (
                ("blank.sc", blank),
                ("blank.step", blank_step),
                ("jaw.sc", jaw),
                ("jaw.step", jaw_step),
            ):
                key = f"stop-{group}/{name}"
                require(files.setdefault(key, body) == body)
            files["screw.sc"] = pin
            files["screw.step"] = pin_step
    return {"pilot": pilot, "installed": fixed, "tools": actual, "endContact": contact}, vis
