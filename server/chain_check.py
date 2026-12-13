"""Independent solid witnesses for the X stack. Extreme witnesses do not replace bounds."""

import math
from itertools import pairwise
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

from .assembly import relation
from .carrier_check import bore, patch
from .engine import digest, encoded
from .incoming_check import extent, hardware, measure, read_part, require, segment
from .inspection import display_mesh
from .route import volume
from .seat_check import ENVELOPES, translated
from .sight_check import evaluate


def box(a, b):
    return BRepPrimAPI_MakeBox(gp_Pnt(*a), gp_Pnt(*b)).Shape()


def checked(op):
    require(
        op.IsDone() and not op.Shape().IsNull() and BRepCheck_Analyzer(op.Shape()).IsValid(),
        "极限实体生成失败",
    )
    return op.Shape()


def section(lo, f, hi, w, half=8):
    return checked(
        BRepAlgoAPI_Fuse(
            box([f, -half, 30], [hi, half, 76]), box([lo, -half, 30], [f, half, 30 + w])
        )
    )


def extreme(f, w, t):
    axis = gp_Ax2(gp_Pnt(f - 1, 0, 67), gp_Dir(1, 0, 0))
    hole = BRepPrimAPI_MakeCylinder(axis, 2.5, w + 2).Shape()
    return checked(BRepAlgoAPI_Cut(section(f - t, f, f + w, w), hole))


def mesh(s):
    return display_mesh(s, classify=lambda _: "surface", require_mount=False)


def near(a, b):
    require(abs(a - b) < 1e-5, "极限实体与尺寸链结果不一致")


def dimensions(shape, expected):
    for a, b in zip(extent(shape), expected, strict=True):
        near(a, b)


def sourced(name, key, faces):
    path = Path(name + ".step")
    raw = path.read_bytes()
    require(digest(raw) == key, "候选交换件内容有变")
    s, n = read_part(path, raw)
    require(n == faces, "候选实体面数不符")
    return s


def evidence(s, gap, *, movement=0):
    bound = s["exactGap"] - movement
    return {
        "status": s["status"],
        "gap": s["gap"],
        "required": gap,
        "lower": round(bound, 9),
        "safe": s["status"] == "separate" and bound > 1e-6 and bound + 1e-12 >= gap,
    }


def evaluate_chain(job):
    spec = job["chain"]
    seat_file = Path("seat.step")
    state = job["station"]
    support = hardware(seat_file, state)
    base_min, base_max = ENVELOPES["base"]
    require(list(base_min) == [-36, -24, 20] and list(base_max) == [36, 24, 30], "基座不适用")
    head, rep = measure(job, Path("part.step"), exact=True)
    neighbor = None
    if spec["neighbors"]:
        guard = spec["neighbors"][0]
        neighbor, _ = measure({**job, "pose": guard["pose"]}, Path("fixed-0.step"))
        support["neighbor"] = neighbor
    v = spec["values"]
    f = job["pose"]["x"] + 6
    w, t, p = v["wall"], v["toe"], v["extra"]
    a = spec["inputs"]
    e, h, j, k = a["mount"], a["toe"], a["wall"], a["base"]
    local = sourced("carrier", spec["mountSha"], 9)
    blank = sourced("base", spec["baseSha"], 6)
    dimensions(blank, [0, 0, 0, 72 + p, 48, 10])
    near(volume(blank), (72 + p) * 480)
    xf = gp_Trsf()
    xf.SetValues(-1, 0, 0, f + w, 0, -1, 0, -8, 0, 0, 1, 30)
    nominal = BRepBuilderAPI_Transform(local, xf, False).Shape()
    platform = translated(blank, base_min)
    target = spec["target"]
    pairs = list(pairwise(state["points"]))
    require(pairs, "缺少取轴轨迹")
    # All actual sections fit this union, including their inside corner.
    # Filling the bore is conservative for all forbidden objects.
    cover = section(f - e - t - h, f - e, f + e + w + j, w + j)
    max_base = box(base_min, [36 + p + k, 24, 30])
    certificates = {}
    for key, shape in support.items():
        if key == "base":
            continue
        need = target if key == "shaft" else guard["clearance"] if key == "neighbor" else 1.0
        certificates["carrier-" + key] = evidence(relation(cover, shape, exact=True), need)
        ref = rep["installed"][key] if key != "neighbor" else relation(head, shape, exact=True)
        certificates["head-" + key] = evidence(
            ref, need if key in ("neighbor", "shaft") else 0, movement=e
        )
        if key == "neighbor":
            certificates["base-neighbor"] = evidence(relation(max_base, shape, exact=True), need)
        elif p + k > 0 and key != "seat":
            land = box([36, -24, 20], [36 + p + k, 24, 30])
            certificates["land-" + key] = evidence(
                relation(land, shape, exact=True), target if key == "shaft" else 0
            )
    certificates["base-head"] = evidence(relation(head, max_base, exact=True), 0, movement=e)
    for i, ((start, end), prior) in enumerate(zip(pairs, rep["segments"], strict=True)):
        certificates[f"head-leg-{i}"] = evidence(prior, target, movement=e)
        for key, shape in (("carrier", cover), ("base", max_base)):
            swept = segment(state["shaftZ"], start, end, shape, target, exact=True)
            certificates[f"{key}-leg-{i}"] = evidence(swept, target)
    cases = []
    meshes = []
    for name, u, dt, dw, db in (
        ("nominal", 0, 0, 0, 0),
        ("seat", -e, h, j, k),
        ("bearing", e, -h, -j, -k),
        ("outside", e, h, j, k),
    ):
        face = f + u
        toe = t + dt
        wall = w + dw
        edge = 36 + p + db
        emitter = translated(head, [u, 0, 0])
        mount = nominal if name == "nominal" else extreme(face, wall, toe)
        base = platform if name == "nominal" else box(base_min, [edge, 24, 30])
        dimensions(mount, [face - toe, -8, 30, face + wall, 8, 76])
        dimensions(base, [-36, -24, 20, edge, 24, 30])
        near(volume(mount), 16 * wall * (46 + toe) - math.pi * 6.25 * wall)
        hole = bore(mount)
        source = bore(emitter)
        near(hole[0], face)
        near(hole[3], face + wall)
        near(source[3], face)
        contact = patch(mount, emitter, 1, face)
        near(contact, 192 - math.pi * 6.25)
        require(relation(mount, emitter)["status"] == "contact", "检测头贴面失效")
        width = patch(mount, base, 3, 30) / 16
        near(width, max(0, min(edge, face + wall) - face + toe))
        require(
            relation(mount, base)["status"] == ("contact" if width > 1e-6 else "separate"),
            "底脚与基座关系不符",
        )
        rel = relation(support["seat"], mount, locate=True, exact=True)
        near(rel["exactGap"], max(0, face - toe - 30))
        rays = []
        for r in spec["rays"]:
            src = r["source"]
            require(
                r["direction"] == [-1, 0, 0]
                and r["origin"][0] + e < f - e
                and r["origin"][2] > 30 + w + j,
                "首版限从立板内侧沿总装 −X 测量的检测头",
            )
            objects = {
                key: shape
                for key, shape in support.items()
                if key not in ("shaft", "base", "retracted")
            }
            objects.update(carrier=cover, base=max_base)
            reading = evaluate(
                {
                    "window": [float(src["near"]), float(src["far"])],
                    "band": [float(src["yLow"]), float(src["yHigh"])],
                },
                state["shaftZ"],
                r["direction"],
                r["origin"],
                head,
                objects,
                u,
                [1, 0, 0],
            )
            if reading.get("distance") is not None:
                near(reading["distance"], r["distance"] + u)
            rays.append({"code": r["code"], **reading})
        cases.append(
            {
                "name": name,
                "offset": u,
                "wall": round(wall, 6),
                "toe": round(toe, 6),
                "bounds": extent(mount),
                "base": extent(base),
                "bore": hole,
                "sourceBore": source,
                "volume": round(volume(mount), 6),
                "contact": round(contact, 6),
                "width": round(width, 6),
                "seat": rel,
                "rays": rays,
            }
        )
        meshes.append({"carrier": mesh(mount), "base": mesh(base)})
    near(cases[1]["bounds"][0] - 30, v["gap"])
    near(cases[2]["width"], max(0, v["width"]))
    near(max(cases[3]["bounds"][3], cases[3]["base"][3]), v["outside"])
    return {
        "basis": digest(encoded(job)),
        "meshes": meshes,
        "proof": {
            "cases": cases,
            "certificates": certificates,
            "mountMatrix": [round(xf.Value(i, j), 10) for i in range(1, 4) for j in range(1, 5)],
            "baseMatrix": [1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20],
        },
    }
