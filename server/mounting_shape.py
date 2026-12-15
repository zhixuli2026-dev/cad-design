"""M12 removable clamp. All dimensions below are nominal study inputs in assembly mm."""

import json
from io import BytesIO
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS

from . import mechanism as parent
from . import mechanism_files
from . import retainer_check as fastener
from .assembly import relation
from .chain_check import box
from .engine import EngineError, digest, encoded
from .fence_check import transform
from .incoming_check import extent, rigid
from .inspection import parts
from .mechanism_geometry import read, solid_info
from .projects import Conflict
from .retainer_check import cylinder, hexagon

AXES = [(-23, 30), (23, 30), (-23, -30), (23, -30)]
RADIUS = 3.27
WEB = 1.0
EPS = 1e-6


def require(ok):
    if not ok:
        raise EngineError("支承、基准或夹紧接口不符，不能确认本次装配")


def move(body, x=0, y=0, z=0):
    return transform(body, 1, x, y, z)


def solid(body):
    require(len(list(parts(body, TopAbs_SOLID))) == 1)
    solid_info(body)
    return body


def boolean(op):
    require(op.IsDone() and not op.Shape().IsNull())
    op.SimplifyResult(True, True)
    return op.Shape()


def join(a, b):
    return boolean(BRepAlgoAPI_Fuse(a, b))


def cut(a, b):
    return boolean(BRepAlgoAPI_Cut(a, b))


def brick(left, right, start, end, z, top):
    return box((left, min(start, end), z), (right, max(start, end), top))


def yoke(q, d):
    # Bridge links both pin axes on the free side. Lowered legs clear the table.
    top = 36 + q.thickness
    shape = brick(-40, 28, 17 * d, 23 * d, 36, top)
    for x in (-23, 23):
        shape = join(shape, brick(x - 5, x + 5, -36, 36, 36, top))
        for sign in (1, -1):
            shape = join(shape, brick(x - 5, x + 5, 25 * sign, 36 * sign, 22, 36))
            shape = cut(shape, cylinder(2.75, 21, top - 20, x, 30 * sign))
        shape = join(shape, brick(x - 2, x + 2, 24 * d, 25 * d, 24, 28))
    shape = join(shape, brick(-40, -37, 17 * d, 23 * d, 22, 36))
    shape = join(shape, brick(-37, -36, 18 * d, 22 * d, 24, 28))
    shape = join(shape, cylinder(RADIUS, 32, 4, -23, 0))
    if q.locators != "single":
        right = cylinder(RADIUS, 32, 4, 23, 0)
        if q.locators == "relieved":
            right = boolean(BRepAlgoAPI_Common(right, brick(23 - WEB, 23 + WEB, -4, 4, 31, 37)))
        shape = join(shape, right)
    return solid(shape)


def hardware(q, d):
    plate = yoke(q, d)
    top = 36 + q.thickness
    # Local origin is the thread axis at z=0. Heel reacts against the leg.
    shoe = join(brick(-5, 5, -15, 6, 14, 20), brick(-5, 5, 4, 6, 20, 22))
    shoe = solid(cut(shoe, cylinder(2.5, 13, 8)))
    bolt = join(cylinder(2.5, 14, top - 14), cylinder(4.5, top, 5))
    bolt = solid(cut(bolt, hexagon(4, top + 2, 4)))
    driver = join(hexagon(3.9, top + 2.5, 3), cylinder(5.5, top + 5.5, 100 - top - 5.5))
    driver = solid(join(driver, cylinder(q.handle / 2, 100, 12)))
    defs = {"yoke": plate, "shoe": shoe, "bolt": bolt, "driver": driver}
    placed = {"yoke": plate}
    poses = {"yoke": [0, 0, 0, 0]}
    tools = {}
    for i, (x, y) in enumerate(AXES):
        hand = 1 if y > 0 else -1
        placed[f"shoe{i}"] = transform(shoe, hand, x, y, 0)
        poses[f"shoe{i}"] = [x, y, 0, 0 if hand == 1 else 180]
        placed[f"bolt{i}"] = move(bolt, x, y)
        poses[f"bolt{i}"] = [x, y, 0, 0]
        tools[f"driver{i}"] = move(driver, x, y)
    return defs, placed, poses, tools


def holes(body):
    result = []
    for f in parts(body, TopAbs_FACE):
        s = BRepAdaptor_Surface(TopoDS.Face(f))
        if s.GetType() == GeomAbs_Cylinder:
            c = s.Cylinder()
            require(abs(c.Axis().Direction().Z()) > 1 - EPS)
            x, y, _ = c.Location().Coord()
            b = extent(f)
            result.append([round(x, 6), round(y, 6), round(c.Radius() * 2, 6), b[2], b[5]])
    return sorted(result)


def inspect(nodes, d, pitch, sign):
    seat = nodes["seat"]
    base = nodes["base"]
    require(extent(base) == [-36, -24, 20, 36.65, 24, 30])
    s = extent(seat)
    require(
        s[:5] == [-30, -14, 30, 30, 14]
        and abs(s[5] - (57.592906 if d == 20 else 50.272906)) < 0.0001
    )
    pads = holes(seat)
    baseholes = holes(base)
    require(pads == [[-23, 0, 6.6, 30, 36], [23, 0, 6.6, 30, 36]])
    require(baseholes == [[34, side * pitch / 2, 2.8, 20, 30] for side in (-1, 1)])
    require(relation(seat, base)["status"] == "contact")
    # A cylinder in each supposed continuation hits solid stock, even ignoring its head.
    obstruction = []
    for x, y, *_ in pads:
        probe = relation(cylinder(3, 20, 10, x, y), base)
        require(abs(probe["volume"] - 90 * pi) < 1e-5)
        obstruction.append(probe["volume"])
    j = extent(nodes["jaw"])
    require(j[0] == -12 and j[3] == 12 and max(sign * j[1], sign * j[4]) == -15)
    return {
        "seat": s,
        "base": extent(base),
        "bores": pads,
        "baseHoles": baseholes,
        "direct": obstruction,
        "axis": [-36, 24 * sign, 30],
        "head": extent(nodes["head"]),
        "jaw": j,
        "carrier": extent(nodes["carrier"]),
    }


def identify(root, files, payload, row):
    # Match constituents by position and volume. STEP solid order has no contract.
    d = row["diameter"]
    setup = payload["configurations"][str(d)]
    sign = -row["joint"]["sign"]
    pitch = row["axial"]["request"]["trial"]["pitch"]
    require(setup["seat"] == f"seat-{d}" and setup["stop"] == "stop-" + row["group"])
    candidates = list(parts(read(root, "working.step", files[f"assembly-{d}.step"]), TopAbs_SOLID))
    require(len(candidates) == 9)
    nodes = {}

    def take(key, expected):
        stats = solid_info(expected)
        hits = [
            item
            for item in candidates
            if all(abs(a - b) < 1e-4 for a, b in zip(stats, solid_info(item), strict=True))
        ]
        require(len(hits) == 1)
        nodes[key] = hits[0]
        candidates.remove(hits[0])

    for key, pose in payload["frame"].items():
        name = setup["seat"] if key == "seat" else key
        raw = read(root, name + ".step", files[f"frame/{name}.step"])
        loc = {"rx": 0, "ry": 0, "rz": 0, **pose}
        take(key, BRepBuilderAPI_Transform(raw, rigid(loc), False).Shape())
    jaw = read(root, "jaw.step", files[setup["stop"] + "/jaw.step"])
    require(setup["stopPlacement"] == row["checks"]["pilot"]["placement"])
    take("jaw", transform(jaw, -sign, *setup["stopPlacement"]["translate"]))
    stem = read(root, "screw.step", files["screw.step"])
    require(setup["screwPositions"] == [r["xyz"] for r in row["checks"]["installed"]["screws"]])
    for key, xyz in zip(("A", "B"), setup["screwPositions"], strict=True):
        take(key, move(stem, *xyz))
    require(len(candidates) == 1)
    nodes["shaft"] = solid(candidates[0])
    require(relation(nodes["shaft"], nodes["seat"])["status"] == "contact")
    require(relation(nodes["shaft"], nodes["jaw"])["status"] == "contact")
    measurements = inspect(nodes, d, pitch, sign)
    nodes["table"], nodes["floor"] = fastener.boundaries(
        parent.tooling(parent.Spec.model_validate(payload["save"]["spec"]))
    )
    return nodes, measurements


def recover(raw, record):
    # Only a verified, server-generated mechanical artifact may reach the STEP reader.
    if digest(raw) != record["sha256"]:
        raise Conflict("机械版交接包已变化")
    try:
        with ZipFile(BytesIO(raw)) as z:
            require(
                len(z.infolist()) < 48 and sum(n.file_size for n in z.infolist()) <= 64 * 1024**2
            )
            files = {name: z.read(name) for name in z.namelist()}
            require(len(files) == len(z.namelist()))
        require(
            files.pop("sha256.txt").decode()
            == "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files) if k != "sha256.txt")
        )
        doc = json.loads(files["assembly.json"])
        proof = doc["proof"]
        r = proof["report"]
        require(doc["revision"] == record["revision"] and doc["save"] == record["form"])
        require(doc["save"]["expected"] == proof["fingerprint"] == digest(encoded(r)))
        require(
            doc["save"]["spec"] == r["spec"]
            and r["format"] == parent.FORMAT
            and r["mechanical"] == "checked"
        )
        require(r["seeds"] == {k: digest(v) for k, v in parent.seeds().items()})
        states = r["states"]
        require(
            sorted(v["diameter"] for v in states) == [20, 32]
            and all(v["joint"]["sign"] in (-1, 1) for v in states)
        )
        pitch = states[0]["axial"]["request"]["trial"]["pitch"]
        fixed, poses = mechanism_files.interfaces(pitch)
        require(doc["frame"] == poses and all(files[k] == v for k, v in fixed.items()))
        with TemporaryDirectory(prefix="cad-mount-") as folder:
            return r, {s["diameter"]: identify(Path(folder), files, doc, s) for s in states}
    except (OSError, KeyError, IndexError, TypeError, ValueError, RuntimeError, BadZipFile) as exc:
        raise Conflict("机械版实体与安装接口不符，请重新核查原版") from exc
