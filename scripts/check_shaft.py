"""Reopen the eight synthetic millimetre shafts and original supports, without the server."""

import argparse
import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Trsf
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from .check_changeover import ASSETS, DATA, cases, close, sha, signed, verify_margin


def read(raw):
    reader = STEPControl_Reader()
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "original.step"
        path.write_bytes(raw)
        assert reader.ReadFile(str(path)) == IFSelect_RetDone
        assert reader.TransferRoots() == 1
        return reader.OneShape()


def move(body, *matrix):
    tr = gp_Trsf()
    tr.SetValues(*matrix)
    return BRepBuilderAPI_Transform(body, tr, False).Shape()


def faces(body):
    it = TopExp_Explorer(body, TopAbs_FACE)
    while it.More():
        yield TopoDS.Face(it.Current())
        it.Next()


def bounds(face):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(face, box, False, False)
    return (*box.CornerMin().Coord(), *box.CornerMax().Coord())


@lru_cache(maxsize=8)
def inputs(d, fingerprint, supplied=None):
    # Only the offline V0.40 experiment passes an explicit, trusted synthetic STEP.
    if supplied is None:
        candidates = [
            p for p in ASSETS.parent.glob(f"shaft-{d}-*.step") if sha(p.read_bytes()) == fingerprint
        ]
        assert len(candidates) == 1, "verification only covers the distributed examples"
        name = candidates[0].name
        blank = read(candidates[0].read_bytes())
        origin = 46
    else:
        assert sha(supplied) == fingerprint
        name = "workpiece.step"
        blank = read(supplied)
        box = bounds(blank)
        origin = (box[2] + box[5]) / 2
    with ZipFile(DATA / "v02/support-v02.zip") as z:
        raw = z.read(f"baseline/{d}/design.step")
    assert sha(raw) == json.loads(ASSETS.read_bytes())["parts"][str(d)]["step"]
    seat = move(read(raw), 1, 0, 0, 0, 0, 1, 0, 14, 0, 0, 1, 30)
    limits = bounds(seat)
    assert limits[1:2] == (-14,) and limits[4] == 14 and limits[5] < 63
    # Read surface extents in the ORIGINAL part frame, keeping TopExp order.
    lands = []
    for index, face in enumerate(faces(blank)):
        surface = BRepAdaptor_Surface(face)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        box = bounds(face)
        low, high = box[2] - origin, box[5] - origin
        dia = 2 * surface.Cylinder().Radius()
        assert low * 4 == round(low * 4) and high * 4 == round(high * 4)
        if supplied is None:
            assert dia in (d - 2, d, d + 2)
        else:
            assert d - 4 <= dia <= d
        lands.append((low, high, dia, index))
    lands.sort()
    assert lands[0][0] == -36 and lands[-1][1] == 36
    return name, blank, seat, lands


def first(body, line):
    test = IntCurvesFace_ShapeIntersector()
    test.Load(body, 1e-7)
    test.Perform(line, 0, 50)
    assert test.IsDone()
    if not test.NbPnt():
        return None
    i = min(range(1, test.NbPnt() + 1), key=test.WParameter)
    face = next(k for k, f in enumerate(faces(body)) if test.Face(i).IsSame(f))
    return test.WParameter(i), face


@lru_cache(maxsize=64)
def physical(d, raw, offset, z):
    _, blank, seat, _ = inputs(d, raw)
    shaft = move(blank, 1, 0, 0, -7, 0, 0, 1, offset - 46, 0, -1, 0, z - 4)
    gap = BRepExtrema_DistShapeShape(shaft, seat)
    assert gap.IsDone() and gap.Value() < 1e-7
    common = BRepAlgoAPI_Common(shaft, seat)
    assert common.IsDone()
    prop = GProp_GProps()
    BRepGProp.VolumeProperties_s(common.Shape(), prop)
    cuts = []
    mask = BRepPrimAPI_MakeBox(gp_Pnt(18, 1.5, 62), gp_Pnt(19, 2.5, 64)).Shape()
    for y in (0, 2):
        line = gp_Lin(gp_Pnt(22, y, 63), gp_Dir(-1, 0, 0))
        cuts.append((first(shaft, line), first(mask, line)))
    return prop.Mass(), cuts


def interval(target, lands, d):
    if target is None:
        return None, "select"
    lo, hi, dia, _ = target
    if dia != d:
        return None, "diameter"
    # All breakpoints of the synthetic examples fall on this grid. Sample
    # absolute Y positions, not the server's solved interval inequalities.
    valid = []
    for i in range(-800, 801):
        pos = i / 100
        if not all(lo + pos + 0.5 <= y <= hi + pos - 0.5 for y in (0, 2)):
            continue
        if any(
            size > d and end + pos > -14.5 and begin + pos < 14.5 for begin, end, size, _ in lands
        ):
            continue
        valid.append(i)
    if not valid:
        assert hi - lo < 3
        return None, "short"
    assert valid == list(range(valid[0], valid[-1] + 1))
    return [valid[0] / 100, valid[-1] / 100], "possible"


def support(lands, d, offset, vol):
    result = {"contacts": [], "touches": [], "intersections": []}
    for i, (lo, hi, dia, _) in enumerate(lands, 1):
        a, b = max(-14, lo + offset), min(14, hi + offset)
        if b < a or dia < d or (dia == d and a == b):
            continue
        key = "contacts" if dia == d else "touches" if a == b else "intersections"
        result[key].append({"name": f"L{i}", "span": [a, b]})
    assert bool(result["intersections"]) == (vol > 1e-6)
    assert result["contacts"]
    state = (
        "seated"
        if any(t["span"][0] < 0 < t["span"][1] for t in result["contacts"])
        else "unsupported"
    )
    result["state"] = "interference" if vol > 1e-6 else "edge" if result["touches"] else state
    return result


def verify(record):
    t = record["study"]
    assert set(record) == {"study", "checksum"} and signed(t) == record["checksum"]
    assert t["format"] == "cad-design/M12-lands-1" and t["provisional"] is True
    assert set(t) == {
        "format",
        "request",
        "geometry",
        "placement",
        "reserve",
        "travel",
        "window",
        "inside",
        "suggested",
        "support",
        "rays",
        "target",
        "datum",
        "blockers",
        "provisional",
        "conditionalEnvelope",
    }
    c = t["request"]
    assert set(c) == {
        "source",
        "sha256",
        "basis",
        "diameter",
        "target",
        "datumKey",
        "pitch",
        "microns",
        "offset",
        "mode",
        "delta",
        "screen",
    }
    assert t["geometry"] == sha(ASSETS.read_bytes())
    assert c["source"] == json.loads(ASSETS.read_bytes())["source"]
    d = c["diameter"]
    assert d in (20, 32) and c["pitch"] in (21, 22) and c["microns"] in (30, 32)
    assert (
        c["mode"] in ("shift", "extend") and 0 <= c["delta"] <= 7 and isinstance(c["screen"], bool)
    )
    offset = c["offset"]
    assert t["reserve"] == 0.5 and t["travel"] == [-8, 8] and -8 <= offset <= 8
    name, _, _, lands = inputs(d, c["sha256"])
    target = None
    if t["target"]:
        g = t["target"]
        i = int(g["name"][1:]) - 1
        assert g["key"] == c["target"] and g["name"] == f"L{i + 1}" and 0 <= i < len(lands)
        target = lands[i]
        assert tuple(g[k] for k in ("low", "high", "diameter", "face")) == target
    else:
        assert c["target"] is None
    p = t["placement"]
    assert p["localCenter"] == [7, -4, 46] and p["unit"] == "mm"
    assert p["rotation"] == [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
    assert p["center"][:2] == [0, offset] and p["freeSpin"] is True
    assert p["freeY"] is (c["datumKey"] is None)
    ref = t["datum"]
    if ref:
        assert ref["key"] == c["datumKey"]
        assert ref["at"] in (-36, 36) and ref["side"] == ("left" if ref["at"] < 0 else "right")
        assert ref["face"] == (0 if ref["at"] < 0 else 2 * len(lands))
        assert ref["name"] == f"F{1 + ref['face'] // 2}"
        close(p["datumY"], ref["at"] + offset)
    else:
        assert c["datumKey"] is None and p["datumY"] is None
    vals = cases(d, c["microns"])
    _, z = vals[len(vals) // 2]
    close(p["center"][2], z)
    ds, zs = zip(*vals, strict=True)
    height = min(min(zs) - 59.9, 60.1 - max(zs))
    envelope = t["conditionalEnvelope"]
    close(envelope["height"], height)
    volume, cuts = physical(d, c["sha256"], offset, z)
    assert t["support"] == support(lands, d, offset, volume)
    limit, why = interval(target, lands, d)
    w = t["window"]
    assert w["interval"] == limit and w["reason"] == why
    if target and target[2] == d:
        assert w["beam"] == [2.5 - target[1], -0.5 - target[0]]
    assert w["datumRange"] == ([v + ref["at"] for v in limit] if limit and ref else None)
    inside = limit is not None and limit[0] <= offset <= limit[1]
    assert t["inside"] is inside
    blocked = ["screen"] if c["screen"] else []
    err = 0
    for i, (row, (intersection, mask)) in enumerate(zip(t["rays"], cuts, strict=True)):
        y = 2 * i
        assert row["origin"] == [22, y, 63] and row["code"] == f"P0{i + 1}"
        assert row["band"] == ([-2, 2] if not i else [1, 3])
        low, high = ([3, 7], [6, 10])[i]
        assert row["window"] == [low, high]
        a, b = low + (c["delta"] if c["mode"] == "shift" else 0), high + c["delta"]
        assert row["trial"] == [a, b]
        near, far = envelope["limits"][i]
        close(near, min(ds))
        close(far, max(ds))
        if min(near - a, b - far) <= 1e-6 and "range" not in blocked:
            blocked.append("range")
        q = y - offset
        margin = min(q - target[0], target[1] - q) if target else None
        assert row["edgeMargin"] == margin
        length, face = intersection
        if c["screen"] and mask and mask[0] < length:
            length = mask[0]
            expected = "screen"
        elif any(q in part[:2] for part in lands):
            expected = "edge"
        else:
            idx = next(k for k, land in enumerate(lands) if land[3] == face)
            assert (
                row["name"] == f"L{idx + 1}"
                and row["face"] == face
                and row["diameter"] == lands[idx][2]
            )
            verify_margin(row["range"], length, length, a, b)
            expected = (
                "unassigned"
                if target is None
                else "other"
                if face != target[3]
                else "reserve"
                if margin < 0.5
                else "target"
            )
        if expected in ("edge", "screen"):
            assert row["face"] is row["name"] is row["range"] is None
        assert row["hit"] == expected
        err = max(err, abs(row["length"] - length))
        close(row["length"], length)
        close(row["point"][0], 22 - length)
        assert row["point"][1:] == [y, 63]
    if height < 0:
        blocked.append("height")
    assert t["blockers"] == blocked
    assert t["suggested"] == (sum(limit) / 2 if limit and not inside and not blocked else None)
    return {
        "sample": name,
        "offset": offset,
        "commonMm3": round(volume, 9),
        "maxRayErrorMm": err,
        "window": limit,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records", type=Path, nargs="+")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    rows = []
    for path in args.records:
        data = json.loads(path.read_bytes())
        for sample in data if isinstance(data, list) else [data]:
            rows.append({**verify(sample), "checksum": sample["checksum"]})
    print(
        len(rows), "verified, largest discrepancy", max(row["maxRayErrorMm"] for row in rows), "mm"
    )
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(rows, f, indent=2, allow_nan=False)
            f.write("\n")


if __name__ == "__main__":
    main()
