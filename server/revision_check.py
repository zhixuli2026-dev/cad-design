"""Controlled two-way STEP solid difference inside the limited native worker."""

import math
from itertools import pairwise
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID

from . import route
from .engine import digest, encoded
from .incoming_check import at, extent, hardware, measure, require
from .inspection import display_mesh, parts

EPS = 1e-6
MAX_REGIONS = 12


def boolean(operation, a, b):
    builder = operation(a, b)
    require(builder.IsDone() and not builder.Shape().IsNull(), "改版布尔运算未完成，不能定位差区")
    shape = builder.Shape()
    require(BRepCheck_Analyzer(shape).IsValid(), "差区或共同区域拓扑无效")
    solids = list(parts(shape, TopAbs_SOLID))
    require(
        bool(solids) or not any(True for _ in parts(shape, TopAbs_FACE)),
        "结果仅有曲面，无法按实体判断",
    )
    return shape, solids


def mass(solid):
    v = route.volume(solid)
    require(math.isfinite(v) and v > EPS, "差区过小或体积无效，无法可靠区分")
    return v


def mesh(shape):
    require(sum(1 for _ in parts(shape, TopAbs_FACE)) <= 480, "差区面数超限")
    data = display_mesh(shape, classify=lambda _: "surface", require_mount=False)
    require(0 < sum(len(f["indices"]) for f in data["faces"]) <= 240000, "差区显示网格超限")
    return data


def balance(first, second):
    require(
        math.isclose(first, second, abs_tol=2e-5, rel_tol=1e-8), "差区体积不守恒，未给出改版结论"
    )


def regions(pieces, targets):
    result = []
    for solid in pieces:
        overlaps = {}
        for key, target in targets.items():
            _, inside = boolean(BRepAlgoAPI_Common, solid, target)
            v = sum(mass(item) for item in inside)
            if v > EPS:
                overlaps[key] = round(v, 6)
        result.append(
            {
                "bounds": extent(solid),
                "volume": round(mass(solid), 6),
                "overlap": overlaps,
                "mesh": mesh(solid),
            }
        )
    return sorted(result, key=lambda item: (item["bounds"], item["volume"]))


def reproduce(z, old, new, left, right):
    # Compare both shafts at ONE position, even when their individual extrema differ.
    ranking = {"interference": 0, "contact": 1, "separate": 2}
    choices = sorted([right, left], key=lambda leg: (ranking[leg["status"]], leg["gap"]))
    if not (witness := choices[0]["witness"]):
        return None
    point = witness["point"]
    return {"point": point, "before": at(z, point, old), "after": at(z, point, new)}


def compare_shapes(job):
    source = {k: job[k] for k in ("pose", "seat", "station")}
    other = {**source, "pose": {**source["pose"], "sha256": job["after"]}}
    old, before = measure(source, Path("part.step"))
    new, after = measure(other, Path("after.step"))
    require(before["matrix"] == after["matrix"], "总装位姿不匹配")
    common, shared = boolean(BRepAlgoAPI_Common, old, new)
    _, plus = boolean(BRepAlgoAPI_Cut, new, old)
    _, minus = boolean(BRepAlgoAPI_Cut, old, new)
    require(len(plus) + len(minus) <= MAX_REGIONS, "差区过多，请简化到 12 个以内")
    kept = sum(mass(item) for item in shared)
    added = sum(mass(item) for item in plus)
    removed = sum(mass(item) for item in minus)
    balance(mass(old), kept + removed)
    balance(mass(new), kept + added)
    state = job["station"]
    z = state["shaftZ"]
    targets = hardware(Path("seat.step"), state)
    for i, (a, b) in enumerate(pairwise(state["points"])):
        targets[f"leg-{i}"] = route.sweep(z, a, b)
    added_regions = regions(plus, targets)
    removed_regions = regions(minus, targets)

    def lookup(report):
        return {**report["installed"], **{f"leg-{i}": s for i, s in enumerate(report["segments"])}}

    a, b = lookup(before), lookup(after)
    for key in targets:
        balance(
            a[key]["volume"] + sum(r["overlap"].get(key, 0) for r in added_regions),
            b[key]["volume"] + sum(r["overlap"].get(key, 0) for r in removed_regions),
        )
    return {
        "basis": digest(encoded(job)),
        "before": before,
        "after": after,
        "shared": round(kept, 6),
        "sharedMesh": mesh(common) if shared else None,
        "added": round(added, 6),
        "removed": round(removed, 6),
        "plus": added_regions,
        "minus": removed_regions,
        "positions": [
            reproduce(z, old, new, a, b)
            for a, b in zip(before["segments"], after["segments"], strict=True)
        ],
    }
