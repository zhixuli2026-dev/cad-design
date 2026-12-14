"""Rigid alignment of measured planes, in a parent frame. No STEP reader or meshing here."""

import re
from math import atan2, cos, degrees, hypot, radians, sin

from pydantic import Field

from .chain_plan import Input
from .engine import digest, encoded
from .incoming import Placement
from .reviews import HEX

ANGLE = 1e-8
LENGTH = 1e-6
AXES = ("x", "y", "z")
EYE = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


class Pair(Input):
    part: int = Field(strict=True, gt=0, le=240)
    base: int = Field(strict=True, gt=0, le=240)
    rule: str = Field(min_length=1, max_length=36)


class Selection(Input):
    seed: Placement
    pairs: list[Pair] = Field(max_length=6)


class Binding(Selection):
    basis: str = Field(pattern=HEX)
    solution: str = Field(pattern=HEX)
    confirmed: bool = Field(strict=True)


def identity(d):
    return digest(encoded(d))


def basis(source, base, part):
    return identity({"source": source, "fixed": base, "part": part})


def parse(text):
    m = re.fullmatch(
        r"(同向|反向)\s*(?:贴合|对齐|齐平|(?:偏置|偏移)\s*([+\-−]?[0-9]{1,4}(?:\.[0-9]{1,4})?)\s*(?:mm|毫米)?)",
        text.strip(),
        re.IGNORECASE,
    )
    if not m:
        raise ValueError("请说明平面方向和偏置，如「反向贴合」或「同向偏置 -2.5 mm」")
    offset = float((m[2] or "0").replace("−", "-"))
    if abs(offset) > 1000:
        raise ValueError("偏置范围为 ±1000 mm")
    return 1 if m[1] == "同向" else -1, offset


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def add(a, b, k=1):
    return [x + k * y for x, y in zip(a, b, strict=True)]


def unit(v):
    size = hypot(*v)
    if size < ANGLE:
        raise ValueError("基准方向退化")
    return [x / size for x in v]


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return [y * k - z * j, z * i - x * k, x * j - y * i]


def mv(r, x):
    return [dot(row, x) for row in r]


def transpose(a):
    return list(map(list, zip(*a, strict=True)))


def product(a, b):
    cols = transpose(b)
    return [[dot(row, col) for col in cols] for row in a]


def frame(a, b):
    n = unit(a)
    v = unit(cross(a, b))
    return [n, cross(v, n), v]


def align(a, b, u, v):
    return product(transpose(frame(u, v)), frame(a, b))


def rotation(p):
    a, b, c = [radians(p[k]) for k in ("rx", "ry", "rz")]
    x = [[1, 0, 0], [0, cos(a), -sin(a)], [0, sin(a), cos(a)]]
    y = [[cos(b), 0, sin(b)], [0, 1, 0], [-sin(b), 0, cos(b)]]
    z = [[cos(c), -sin(c), 0], [sin(c), cos(c), 0], [0, 0, 1]]
    return product(product(z, y), x)


def orient(r, a, b):
    # Minimal rotation from the seed, with a deterministic preview for antiparallel normals.
    u = mv(r, a)
    axis = cross(u, b)
    if hypot(*axis) < ANGLE:
        if dot(u, b) > 0:
            return r
        axis = cross(u, min(EYE, key=lambda v: abs(dot(u, v))))
    return product(align(u, axis, b, axis), r)


def clean(v):
    return [round(x, 10) + 0.0 for x in v]


def matrix(r, t):
    return clean([v for row, d in zip(r, t, strict=True) for v in (*row, d)])


def pose(r, t):
    c = hypot(r[0][0], r[1][0])
    y = atan2(-r[2][0], c)
    if c > 1e-10:
        x = atan2(r[2][1], r[2][2])
        z = atan2(r[1][0], r[0][0])
    else:
        x = 0
        z = atan2(-r[0][1], r[1][1])
    out = clean(t + [degrees(x), degrees(y), degrees(z)])
    return dict(zip(("x", "y", "z", "rx", "ry", "rz"), out, strict=True))


def face(group, key):
    plane = next((f for f in group["planes"] if f["id"] == key), None)
    if plane is None:
        raise ValueError("选中面不存在或不是可用平面")
    return plane


def solve(source, base, part, selection):
    data = selection.model_dump(mode="json", include={"seed", "pairs"})
    seed = data["seed"]
    if seed["sha256"] != part["sha256"]:
        raise ValueError("初始位姿与当前文件不符")
    r = rotation(seed)
    t = [seed[k] for k in AXES]
    axes = []
    rows = []
    pivot = None
    second = None
    for i, pair in enumerate(selection.pairs):
        a = face(part, pair.part)
        b = face(base, pair.base)
        sign, offset = parse(pair.rule)
        source_n = unit(a["n"])
        n = unit(b["n"])
        target = [sign * x for x in n]
        if pivot is None:
            pivot = (source_n, target)
            r = orient(r, *pivot)
        elif (
            second is None
            and min(hypot(*cross(pivot[0], source_n)), hypot(*cross(pivot[1], target))) > ANGLE
        ):
            r = align(pivot[0], source_n, pivot[1], target)
            second = i
        rows.append((a, b, source_n, target, n, offset, sign))

    facts = []
    issues = []
    for i, (a, b, source_n, target, n, offset, sign) in enumerate(rows):
        direction = hypot(*add(mv(r, source_n), target, -1))
        error = dot(n, add(add(mv(r, a["center"]), t), b["center"], -1)) - offset
        normal = n.copy()
        for u in axes:
            normal = add(normal, u, -dot(u, normal))
        length = hypot(*normal)
        issue = None
        if direction > ANGLE:
            issue = "orientation"
        elif length < ANGLE and abs(error) > LENGTH:
            issue = "offset"
        independent = length >= ANGLE and not issue
        if independent:
            axis = unit(normal)
            t = add(t, axis, -error / length)
            axes.append(axis)
        if issue:
            issues.append({"index": i, "reason": issue})
        facts.append(
            {
                "part": a["id"],
                "base": b["id"],
                "sign": sign,
                "offset": offset,
                "role": issue or ("datum" if independent else "redundant"),
            }
        )

    loc = pose(r, t)
    # The transmitted pose, including a gimbal-lock branch, is the one that must satisfy every row.
    r = rotation(loc)
    t = [loc[k] for k in AXES]
    for i, (a, b, source_n, target, n, offset, _) in enumerate(rows):
        residual = dot(n, add(add(mv(r, a["center"]), t), b["center"], -1)) - offset
        normal = hypot(*add(mv(r, source_n), target, -1))
        facts[i].update(residual=round(residual, 9) + 0.0, normalError=round(normal, 10) + 0.0)
        if not issues and (abs(residual) > LENGTH or normal > ANGLE):
            issues.append({"index": i, "reason": "residual"})
    if any(abs(x) > 1000 for x in t):
        issues.append({"index": -1, "reason": "range"})
    rank = len(axes)
    free = (6, 3, 1, 0)[rank]
    dof = {
        "translation": 3 - rank,
        "rotation": 3 if not rank else 1 if rank == 1 else 0,
        "axis": clean(axes[0]) if rank == 1 else clean(unit(cross(*axes))) if rank == 2 else None,
    }
    result = {
        "basis": basis(source, base, part),
        "selection": data,
        "pose": loc,
        "matrix": matrix(r, t),
        "rank": rank,
        "free": free,
        "dof": dof,
        "issues": issues,
        "rows": facts,
        "state": "conflict" if issues else "partial" if free else "located",
    }
    return {**result, "solution": identity(result)}


def verify(source, base, part, binding, position):
    item = solve(source, base, part, binding)
    if not binding.confirmed or item["state"] != "located":
        raise ValueError("请补齐独立基准、解除冲突并确认试摆")
    if (
        item["basis"] != binding.basis
        or item["solution"] != binding.solution
        or binding.seed.base != position["base"]
        or part["sha256"] != position["sha256"]
        or any(abs(position[k] - v) > 1e-9 for k, v in item["pose"].items())
    ):
        raise ValueError("基准、来件或实际位姿与试摆不一致，请重新定位")
    return item
