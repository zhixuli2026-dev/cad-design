"""Read-only release library. Only the bundled, byte-pinned synthetic parts enter OCCT."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS

from .assembly import bounds, relation
from .engine import digest, encoded, geometry_lock
from .inspection import coordinates, display_mesh, near, parts, read_shape
from .seat_check import ENVELOPES, ORIGIN, translated

HASHES = {
    "A": "0dafa5b0e0dce0b4be5071e2aaa0261418564a8830aa3ef005b6ba22984f3ff5",
    "B": "7a707b6d03fb1ed03cff307675c213324164b15be731e99a1a163df5e55b6432",
}
POSE = [0, -1, 0, 25, 1, 0, 0, 0, 0, 0, 1, 60]
LIFTS = (0, 1, 16, 32, 48, 64)
EXTRACTION = ((0, 0), (0, 4), (-24, 4), (-48, 4))
LEGACY = {"revision": "BOX", "source": "V0.2", "bounds": ENVELOPES["head"], "unit": "mm"}


def release(rev):
    if rev not in HASHES:
        raise ValueError("未登记的检测头修订")
    return {
        "revision": rev,
        "source": "SYN-H01",
        "sha256": HASHES[rev],
        "unit": "mm",
        "frame": "H01_to_station",
        "matrix": POSE,
    }


def validate(pin, raw):
    if pin == LEGACY and raw == b"":
        return
    if not isinstance(pin, dict) or pin.get("revision") not in HASHES:
        raise ValueError("检测头来源或修订不明确")
    if pin.get("unit") != "mm" or b"SI_UNIT(.MILLI.,.METRE.)" not in raw:
        raise ValueError("检测头长度单位未确认，拒绝载入")
    if pin.get("matrix") != POSE or pin.get("frame") != "H01_to_station":
        raise ValueError("安装坐标系或位姿不匹配，旧版保留")
    if pin != release(pin["revision"]) or digest(raw) != pin["sha256"]:
        raise ValueError("检测头 STEP 摘要校验失败，旧版保留")


def read_release(pin):
    if pin == LEGACY:
        return b""
    if not isinstance(pin, dict) or pin.get("revision") not in HASHES:
        raise ValueError("检测头来源不明")
    try:
        raw = (Path(__file__).with_name("heads") / f"head-{pin['revision']}.step").read_bytes()
    except OSError as exc:
        raise ValueError("缺少指定检测头原件，不能替换为最新文件") from exc
    validate(pin, raw)
    return raw


def mount_role(s):
    if s.GetType() == GeomAbs_Plane:
        p = s.Plane()
        if near(abs(p.Axis().Direction().X()), 1) and near(p.Location().X(), 31):
            return "mount"
    return "surface"


def imported(file, raw, rev):
    if rev == "BOX":
        a, b = ENVELOPES["head"]
        return BRepPrimAPI_MakeBox(gp_Pnt(*a), gp_Pnt(*b)).Shape()
    file.write_bytes(raw)
    head = read_shape(file)
    tr = gp_Trsf()
    tr.SetValues(*POSE)
    return BRepBuilderAPI_Transform(head, tr, False).Shape()


def inspect_head(shape, rev):
    box = bounds(shape)
    extent = coordinates(box.CornerMin()) + coordinates(box.CornerMax())
    if not BRepCheck_Analyzer(shape).IsValid() or sum(1 for _ in parts(shape, TopAbs_SOLID)) != 1:
        raise ValueError("检测头 STEP 不是单个有效实体")
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, p)
    if rev != "BOX":
        holes = []
        for f in parts(shape, TopAbs_FACE):
            s = BRepAdaptor_Surface(TopoDS.Face(f))
            if s.GetType() == GeomAbs_Cylinder:
                c = s.Cylinder()
                holes.append(
                    (c.Location().Y(), c.Location().Z(), c.Radius(), abs(c.Axis().Direction().X()))
                )
        expected = (
            12 * 12 * 36 + 42 * 9 * 4 + {"A": 8, "B": 20}[rev] * 8 * 4 - math.pi * 2.5**2 * 12
        )
        if (
            extent != [12, -6, 60, 31, 48, 96]
            or len(holes) != 1
            or not all(near(x, y) for x, y in zip(holes[0], (0, 67, 2.5, 1), strict=True))
            or not near(p.Mass(), expected)
        ):
            raise ValueError("检测头外形、安装孔或体积与发布记录不一致")
    return {
        "bounds": extent,
        "volume": round(p.Mass(), 6),
        "mesh": display_mesh(shape, classify=mount_role),
    }


@lru_cache(maxsize=24)
def _measure(rev, raw, seats):
    # Cache plain numbers, never mutable kernel handles. The key includes both seat STEP files.
    with geometry_lock, TemporaryDirectory(prefix="cad-head-") as temp:
        file = Path(temp) / "input.step"
        head = imported(file, raw, rev)
        result = inspect_head(head, rev)
        configs = {}
        for d, step, z in seats:
            file.write_bytes(step)
            support = translated(read_shape(file), ORIGIN)
            rows = []
            for lift in LIFTS:
                shaft = BRepPrimAPI_MakeCylinder(
                    gp_Ax2(gp_Pnt(0, -36, z + lift), gp_Dir(0, 1, 0)), int(d) / 2, 72
                ).Shape()
                rows.append({"lift": lift, **relation(shaft, head)})
            travel = [
                {"dy": dy, "dz": dz, **relation(translated(support, (0, dy, dz)), head)}
                for dy, dz in EXTRACTION
            ]
            configs[d] = {
                "shaft": rows,
                "seat": travel,
                "blocked": any(r["status"] != "separate" for r in rows + travel),
            }
        return {
            **result,
            "configs": configs,
            "blocked": any(c["blocked"] for c in configs.values()),
        }


def assess(pin, raw, items):
    validate(pin, raw)
    seats = tuple((k, items[k]["step"], items[k]["shaftZ"]) for k in ("20", "32"))
    dependencies = {
        k: {"definition": items[k]["id"], "sha256": digest(step), "shaftZ": round(z, 8)}
        for k, step, z in seats
    }
    inputs = {
        "head": pin,
        "supports": dependencies,
        "seatPosition": list(ORIGIN),
        "lifts": list(LIFTS),
        "withdraw": [list(x) for x in EXTRACTION],
        "rule": "nominal-v1",
    }
    report = _measure(pin["revision"], raw, seats)
    return {"pin": pin, "basis": digest(encoded(inputs)), **report}


def evidence(report):
    return {k: v for k, v in report.items() if k != "mesh"}


@lru_cache(maxsize=2)
def difference(before, after, old_step, new_step):
    """Cut both ways in the assembly coordinate system. Legacy box has no part identity."""
    if "BOX" in (before, after):
        return None
    for rev, raw in ((before, old_step), (after, new_step)):
        validate(release(rev), raw)

    def subtract(a, b):
        cut = BRepAlgoAPI_Cut(a, b)
        if not cut.IsDone():
            raise ValueError("检测头新旧实体差集未收敛")
        shape = cut.Shape()
        if shape.IsNull() or not any(True for _ in parts(shape, TopAbs_SOLID)):
            return None
        if not BRepCheck_Analyzer(shape).IsValid():
            raise ValueError("检测头差集无效")
        p = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, p)
        box = bounds(shape)
        return {
            "low": coordinates(box.CornerMin()),
            "high": coordinates(box.CornerMax()),
            "volume": round(p.Mass(), 6),
        }

    with geometry_lock, TemporaryDirectory(prefix="cad-diff-") as tmp:
        a = imported(Path(tmp) / "old.step", old_step, before)
        b = imported(Path(tmp) / "new.step", new_step, after)
        return {"added": subtract(b, a), "removed": subtract(a, b)}
