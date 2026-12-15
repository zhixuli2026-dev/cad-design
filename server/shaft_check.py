"""STEP topology recognition in the existing bounded native process only."""

from math import isclose, pi, tau
from pathlib import Path

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Trsf
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopoDS import TopoDS

from .chain_check import mesh
from .engine import digest, encoded
from .incoming_check import extent, read_part, require
from .inspection import parts
from .route import volume

EPS = 1e-6
# Positive local coordinate axis to assembly +Y. Always a proper rotation.
ROTATIONS = (
    [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
    [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
    [[1, 0, 0], [0, 0, 1], [0, -1, 0]],
)


def place(body):
    limits = extent(body)
    require(max(map(abs, limits)) <= 2000, "轴件离原点过远")
    direction = None
    for raw in parts(body, TopAbs_FACE):
        surface = BRepAdaptor_Surface(TopoDS.Face(raw))
        if surface.GetType() == GeomAbs_Cylinder:
            direction = surface.Cylinder().Axis().Direction().Coord()
            break
    require(direction is not None, "未找到完整外圆柱面")
    axis = max(range(3), key=lambda j: abs(direction[j]))
    rotation = ROTATIONS[axis]
    center = [(limits[i] + limits[i + 3]) / 2 for i in range(3)]
    tr = gp_Trsf()
    tr.SetValues(
        *(
            v
            for row in rotation
            for v in (*row, -sum(a * b for a, b in zip(row, center, strict=True)))
        )
    )
    return BRepBuilderAPI_Transform(body, tr, False).Shape(), {
        "axis": "XYZ"[axis],
        "center": center,
        "rotation": rotation,
    }


def area(face):
    result = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, result)
    return result.Mass()


def profile(body, d):
    lands = []
    ends = []
    message = "只接受同轴整周实心阶梯轴，轴线须平行局部 X、Y 或 Z"
    for i, raw in enumerate(parts(body, TopAbs_FACE)):
        f = TopoDS.Face(raw)
        surf = BRepAdaptor_Surface(f)
        b = extent(f)
        if surf.GetType() == GeomAbs_Plane:
            require(abs(b[4] - b[1]) <= EPS, message)
            ends.append({"face": i, "at": b[1], "area": area(f)})
            continue
        require(surf.GetType() == GeomAbs_Cylinder and f.Orientation() != TopAbs_REVERSED, message)
        cyl = surf.Cylinder()
        x, _, z = cyl.Location().Coord()
        dx, _, dz = cyl.Axis().Direction().Coord()
        r = cyl.Radius()
        h = b[4] - b[1]
        require(
            max(abs(dx), abs(dz)) <= 1e-9
            and max(abs(x), abs(z)) <= EPS
            and abs(surf.LastUParameter() - surf.FirstUParameter() - tau) <= 1e-7
            and isclose(area(f), tau * r * h, rel_tol=1e-8, abs_tol=1e-5),
            message,
        )
        require(
            h >= 0.1 and 5 <= r <= d / 2 + 1, "仅限半径 5 mm 至工位半径加 1 mm、段长至少 0.1 mm"
        )
        lands.append({"face": i, "low": b[1], "high": b[4], "diameter": round(2 * r, 8)})
    lands.sort(key=lambda r: r["low"])
    ends.sort(key=lambda r: r["at"])
    require(
        2 <= len(lands) <= 12 and len(ends) == len(lands) + 1, "需要 2 至 12 段连续外圆，含两端面"
    )
    require(any(abs(l["diameter"] - d) <= EPS for l in lands), "没有与当前支承规格相符的外圆")
    length = lands[-1]["high"] - lands[0]["low"]
    require(4 <= length <= 120, "本工位只试 4 至 120 mm 长度")
    for i, end in enumerate(ends):
        a = lands[i - 1] if i else None
        b = lands[i] if i < len(lands) else None
        require(
            (not a or abs(a["high"] - end["at"]) <= EPS)
            and (not b or abs(b["low"] - end["at"]) <= EPS),
            message,
        )
        disk = pi * abs((a["diameter"] ** 2 if a else 0) - (b["diameter"] ** 2 if b else 0)) / 4
        require(disk > EPS and isclose(disk, end.pop("area"), rel_tol=1e-8, abs_tol=1e-5), message)
        end["side"] = "left" if not a else "right" if not b else "shoulder"
    expected = sum(pi * l["diameter"] ** 2 * (l["high"] - l["low"]) / 4 for l in lands)
    require(isclose(expected, volume(body), rel_tol=1e-8, abs_tol=1e-5), message)
    return {"length": length, "lands": lands, "planes": ends, "volume": expected}


def inspect(job):
    key = job["shaft"]
    path = Path("boundary.step")
    raw = path.read_bytes()
    require(digest(raw) == key["sha256"], "来件与摘要不符")
    original, count = read_part(path, raw)
    require(count <= 25, "轴件面数超过 25")
    body, transform = place(original)
    d = key["diameter"]
    if d is None:
        # Each family allows up to 1 mm extra radius. They cannot both fit:
        # the required Ø32 land alone disqualifies the smaller seat.
        width = extent(body)
        d = 20 if width[3] - width[0] <= 22 + EPS else 32
    section = profile(body, d)
    return {
        "basis": digest(encoded(job)),
        "part": {**section, **transform, "unit": "mm"},
        "mesh": mesh(body),
    }
