"""Reopen the two saved installations and build the removable holding hardware, in mm."""

import json
from io import BytesIO
from itertools import pairwise
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS

from . import mounting
from . import mounting_shape as upstream
from .assembly import relation
from .engine import EngineError, digest, encoded
from .incoming_check import extent
from .inspection import parts
from .mechanism_geometry import read, solid_info
from .mounting_shape import brick, cut, join, move, solid
from .projects import Conflict
from .retainer_check import cylinder, hexagon

CENTRE = 60
POST = 12
BAR = 78
BACK = 54
STEP = 6
LENGTH = 40


def require(ok):
    if not ok:
        raise EngineError("工件、安装位置或保持件的接口未通过核对")


def axis(start, dir_, radius, length):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*start), gp_Dir(*dir_)), radius, length).Shape()


def turn(part, side):
    tr = gp_Trsf()
    tr.SetRotation(gp_Ax1(gp_Pnt(), gp_Dir(1, 0, 0)), -side * pi / 2)
    return BRepBuilderAPI_Transform(part, tr, False).Shape()


def match(raw, models):
    free = list(parts(raw, TopAbs_SOLID))
    require(len(free) == len(models) == 18)
    stats = [solid_info(x) for x in free]
    available = set(range(len(free)))
    actual = {}
    for k, model in models.items():
        goal = solid_info(model)
        hits = [
            i
            for i in available
            if max(abs(a - b) for a, b in zip(stats[i], goal, strict=True)) < 0.0001
        ]
        require(len(hits) == 1)
        i = hits[0]
        available.remove(i)
        actual[k] = free[i]
    require(not available)
    return actual


def turning(body, diameter, z):
    rings = []
    for face in parts(body, TopAbs_FACE):
        surface = BRepAdaptor_Surface(TopoDS.Face(face))
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        shape = surface.Cylinder()
        x, _, h = shape.Location().Coord()
        require(
            abs(x) < 1e-5 and abs(h - z) < 1e-5 and abs(shape.Axis().Direction().Y()) > 0.999999
        )
        _, lo, _, _, hi, _ = extent(face)
        rings.append([lo, hi, round(shape.Radius(), 6)])
    rings.sort()
    require(rings and max(k[2] for k in rings) == diameter / 2)
    require(all(a[1] == b[0] for a, b in pairwise(rings)))
    require(all(b > a and radius >= diameter / 2 - 1 for a, b, radius in rings))
    return rings


def measure(nodes, row, side):
    d = row["diameter"]
    pos = row["axial"]["poses"][0]
    z = pos["z"]
    require(not pos["loading"] and abs(z - CENTRE) < 0.01 and pos["support"]["state"] == "seated")
    shaft = nodes["shaft"]
    x, lo, bottom, X, hi, top = extent(shaft)
    require(abs(x + d / 2) < 1e-5 and abs(X - d / 2) < 1e-5)
    require(abs(bottom - z + d / 2) < 1e-5 and abs(top - z - d / 2) < 1e-5)
    require(
        abs(hi - lo - 72) < 1e-5
        and max(abs(a - b) for a, b in zip(pos["outer"], [lo, hi], strict=True)) < 1e-5
    )
    stop = lo if side > 0 else hi
    free = hi if side > 0 else lo
    require(abs(pos["clipY"] - stop) < 1e-5 and 26 <= free * side <= 44)
    require(
        relation(shaft, nodes["jaw"])["status"] == "contact"
        and relation(shaft, nodes["seat"])["status"] == "contact"
    )
    rings = turning(shaft, d, z)
    require(len(pos["rays"]) == 2 and all(r["hit"] == "target" for r in pos["rays"]))
    pad = next(
        (v for v in rings if v[0] <= POST * side - 2 and v[1] >= POST * side + 2 and v[2] == d / 2),
        None,
    )
    return {
        "side": side,
        "datum": row["joint"]["datum"],
        "land": row["joint"]["land"],
        "rings": rings,
        "z": z,
        "free": free,
        "stop": stop,
        "top": z + d / 2,
        "limits": [lo, hi],
        "pad": pad,
        "rays": pos["rays"],
        "reach": row["axial"]["reach"],
        "slack": row["axial"]["slack"],
    }


def recover(raw, record, mechanism):
    if digest(raw) != record["sha256"]:
        raise Conflict("原安装归档已经变化")
    try:
        with ZipFile(BytesIO(raw)) as z:
            require(
                len(z.infolist()) <= 14 and sum(v.file_size for v in z.infolist()) < 48 * 1024**2
            )
            files = {k: z.read(k) for k in z.namelist()}
            require(len(files) == len(z.namelist()))
        lines = files.pop("sha256.txt").decode()
        require(lines == "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)))
        doc = json.loads(files["mounting.json"])
        proof = doc["proof"]
        r = proof["report"]
        require(doc["save"] == record["form"] and doc["revision"] == record["revision"])
        require(proof["fingerprint"] == doc["save"]["expected"] == digest(encoded(r)))
        require(r["spec"] == doc["save"]["spec"] and r["format"] == mounting.FORMAT)
        require(
            not r["issues"]
            and r["production"] is False
            and r["spec"]["mechanism"] == mechanism["ref"]
        )
        require(
            r["sourceSha256"] == mechanism["sha256"]
            and r["mechanical"] == mechanism["form"]["expected"]
        )
        src, world = upstream.recover(files["mechanism.zip"], mechanism)
        require(src["head"]["range"] == r["meter"] and len(r["states"]) == 2)
        q = mounting.Spec.model_validate(r["spec"])
        seated = {}
        with TemporaryDirectory(prefix="cad-hold-") as tmp:
            folder = Path(tmp)
            for row, phase in zip(src["states"], r["states"], strict=True):
                d = row["diameter"]
                side = -row["joint"]["sign"]
                require(
                    d == phase["diameter"]
                    and side == phase["path"]["sign"]
                    and phase["interface"] == world[d][1]
                )
                fixture, port = world[d]
                require(port["axis"] == [-36, 24 * side, 30] and not phase["work"]["issues"])
                expected = {k: b for k, b in fixture.items() if k not in ("table", "floor")}
                for key, pose in r["poses"].items():
                    if key in ("yoke", "reverse"):
                        continue
                    what = key[:-1]
                    part = read(folder, "hardware.step", files[what + ".step"])
                    expected[key] = upstream.transform(part, 1 if not pose[3] else -1, *pose[:3])
                expected["yoke"] = read(folder, "yoke.step", files[phase["yoke"] + ".step"])
                nodes = match(
                    read(folder, "installed.step", files[f"installed-{d}.step"]), expected
                )
                spot = measure(nodes, row, side)
                spot["diameter"] = d
                spot["seatTop"] = 36 + q.thickness
                spot["yoke"] = phase["yoke"]
                removed = []
                for i in [0, 1] if side == 1 else [2, 3]:
                    key = f"bolt{i}"
                    removed.append(key)
                    bore = nodes.pop(key)
                    x, y = upstream.AXES[i]
                    require(
                        extent(bore)
                        == [x - 4.5, y - 4.5, 14, x + 4.5, y + 4.5, spot["seatTop"] + 5]
                    )
                spot["removed"] = removed
                seated[d] = (nodes, spot)
        require(set(seated) == {20, 32})
        return r, seated
    except (
        KeyError,
        IndexError,
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        RuntimeError,
        BadZipFile,
    ) as exc:
        raise Conflict("安装版与原机械装配或轴件不一致，请核对来源") from exc


def screw(radius, base, top, head=4.5):
    shape = join(cylinder(radius, base, top - base), cylinder(head, top, 5))
    return solid(cut(shape, hexagon(4, top + 2, 4)))


def driver(diameter, top):
    return solid(join(hexagon(3.9, top + 2.5, 3), cylinder(diameter / 2, top + 5.5, 36)))


def frame(bottom, side, radius):
    def cut_y(x, y, a, b, z, t):
        return brick(x, y, side * a, side * b, z, t)

    part = cut_y(-28, 28, BACK, BACK + 10, bottom, 70)
    for x in (-23, 23):
        part = join(part, cut_y(x - 5, x + 5, 7, BACK, bottom, bottom + STEP))
        part = join(part, cut_y(x - 5, x + 5, 7, 17, bottom + STEP, BAR))
        part = cut(part, cylinder(2.75, bottom - 1, STEP + 2, x, 30 * side))
        part = cut(part, cylinder(2.5, 64, 15, x, POST * side))
    return solid(cut(part, axis((0, side * (BACK - 1), CENTRE), (0, side, 0), radius, 12)))


def rail(side):
    part = brick(-28, 28, 7 * side, 17 * side, BAR, BAR + 6)
    for x in (-23, 0, 23):
        part = cut(part, cylinder(2.75 if x else 3, BAR - 1, 8, x, POST * side))
    return solid(part)


def select_pad(q, spot):
    """Offer a reduced land only when the whole tip and its edge allowance fit."""
    if spot["diameter"] != 32:
        return spot
    y = POST * spot["side"]
    band = next(
        (
            ring
            for ring in spot["rings"]
            if ring[2] == 15 and ring[0] <= y - 2.5 and ring[1] >= y + 2.5
        ),
        None,
    )
    if not band or spot["pad"] or q.style == "end":
        if q.step32:
            raise Conflict("本批没有可用的 Ø30 上压段，请核对台阶和上压方式")
        return spot
    option = {
        "ring": band,
        "edge": round(min(y - band[0], band[1] - y) - 2, 6),
        "height": spot["z"] + band[2],
        "tipLength": 2,
    }
    return spot | {"step": option, "pad": band if q.step32 else None}


def check_shoulder(spot, pad):
    """Check the complete pad against all adjacent full-diameter cylinders."""
    limits = []
    for lo, hi, radius in spot["rings"]:
        if radius == 16:
            ring = axis((0, lo, spot["z"]), (0, 1, 0), radius, hi - lo)
            result = relation(pad, ring)
            require(result["volume"] == 0)
            limits.append(result["gap"])
    require(bool(limits))
    return min(limits)


def hardware(q, spot):
    side = spot["side"]
    radius = q.size / 2
    b = spot["seatTop"]
    nodes = {"frame": frame(b, side, radius)}
    tools = {}
    for i, x in enumerate((-23, 23)):
        nodes[f"anchor{i}"] = move(screw(2.5, 14, b + STEP), x, side * 30)
        tools[f"footTool{i}"] = move(driver(10, b + STEP), x, side * 30)
    if q.style != "top":
        nodes["end"] = move(turn(screw(radius, 0, LENGTH, 6), side), 0, spot["free"], CENTRE)
        tools["endTool"] = move(turn(driver(10, LENGTH), side), 0, spot["free"], CENTRE)
    if q.style != "end":
        nodes["bridge"] = rail(side)
        for i, x in enumerate((-23, 23)):
            nodes[f"cap{i}"] = move(screw(2.5, 66, BAR + 6), x, side * POST)
            tools[f"capTool{i}"] = move(driver(q.driver, BAR + 6), x, side * POST)
        step = spot.get("step") if q.step32 else None
        z = step["height"] if step else spot["top"]
        neck = step["tipLength"] if step else 1.25
        pad = join(cylinder(2, 0, neck), screw(3, neck, 28, 5))
        nodes["pad"] = move(solid(pad), 0, side * POST, z)
        tools["padTool"] = move(driver(10, 28), 0, side * POST, z)
    return nodes, tools
