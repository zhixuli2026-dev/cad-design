"""Pair of underside shoulder fasteners on a protected 16 mm central land.

F2 is a declared exercise envelope, not a catalog specification. Distances in mm.
"""

import math
import re
from decimal import ROUND_HALF_UP
from decimal import Decimal as D

from pydantic import Field

from . import chain_plan, reviews
from .engine import digest, encoded


class Basis(chain_plan.Input):
    parent: chain_plan.Export
    instruction: str = Field(min_length=1, max_length=110)
    pitch: str
    axis: str | None = None
    radial: str
    turn: str
    depth: str
    hardware: str
    process: str
    access: str
    authority: str


class Preview(chain_plan.Input):
    basis: Basis
    x: float = Field(ge=26, le=34, strict=True)


class Verify(chain_plan.Input):
    basis: Basis
    preview: str = Field(pattern=reviews.HEX)
    confirmed: bool = Field(strict=True)


class Export(chain_plan.Input):
    request: Verify
    receipt: str = Field(pattern=reviews.HEX)


def permission(instruction):
    if instruction in ("只查上装", "仅核对上装", "不改件，只查上装"):
        return D(0)
    hit = re.fullmatch(
        r"(?:允许下装|从下方安装)[，,](?:两件可开孔|允许两件开孔)[，,]安装件(?:可加宽至|宽度不超过) *([0-9.]+) *(?:mm|毫米)[。]?",
        instruction,
    )
    if not hit:
        raise ValueError("请核对装入方向、两件开孔许可及安装件总宽上限，或写「只查上装」")
    return chain_plan.mm(hit[1], 36, 16)


def solve(b, x, *, driver=16):
    if driver not in (13, 16):
        raise ValueError("仅支持本例的两种工具包络")
    for key in [b.hardware, b.process, b.access, b.authority]:
        if not key or len(key) > 64:
            raise ValueError("请补全紧固件、孔加工、下方通道与设计许可的依据")
        reviews.Save.label(key)
    parent = b.parent.request
    plan = chain_plan.solve(parent.basis, x)
    v = plan[parent.choice]
    if not parent.confirmed or not v or v["reserveMiss"] or plan["digest"] != parent.preview:
        raise ValueError("请先核对原尺寸链及其确认记录")
    f = D(str(plan["face"]))
    w, t, p = [D(str(v[key])) for key in ("wall", "toe", "extra")]
    e, h, j, k = [D(str(plan["inputs"][key])) for key in ("mount", "toe", "wall", "base")]
    allowed = permission(b.instruction)
    pitch = chain_plan.mm(b.pitch, 26, 18)
    depth = chain_plan.mm(b.depth, 90, 10)
    radial = chain_plan.mm(b.radial, D("0.20"))
    turn = chain_plan.mm(b.turn, 5, D("0.01"))
    y = pitch / 2
    # Smallest even width containing the blind bores, 1 mm of metal on both sides.
    span = 2 * math.ceil(y + 2 + radial)
    left, edge = f - t, 36 + p
    # For the blind holes the shifting head datum is shared, so e cancels.
    # The bores in the stationary base see the whole displacement.
    low = max(left + h + 2 + radial, 31 + D("1.41") + radial)
    high = min(
        edge - k - D("2.41") - radial,
        edge - k - D("2.30") - e - radial,
        f + w - j - 2 - radial,
    )
    preferred = ((left + edge) / 2).quantize(D("0.1"), rounding=ROUND_HALF_UP)
    axis = (
        chain_plan.mm(b.axis, 39, 30)
        if b.axis is not None
        else max(chain_plan.up(low), min(preferred, chain_plan.down(high)))
    )
    fit = e + 2 * radial
    # Ø2.80 ±0.02 bore, Ø2.40 ±0.01 shoulder. Position limits are radial, not diameter.
    residual = D("0.185") - fit
    upper = math.degrees(2 * math.asin(float((D("0.215") + 2 * radial) / pitch)))
    web = {
        "foot": min(axis - (left + h), f + w - j - axis) - 1 - radial,
        "side": D(span) / 2 - y - 1 - radial,
        "roof": w - j - 4,
        "base": edge - k - axis - D("1.41") - radial,
        "head": edge - k - axis - e - radial - D("2.20"),
        "band": y - 8 - D("1.41") - radial,
        "seat": axis - D("1.41") - radial - 30,
        "ring": D("2.20") - D("1.41") - fit,
    }
    blocked = []
    if not allowed:
        blocked.append("permission")
    elif allowed < span:
        blocked.append("span")
    for key, value in web.items():
        need = {"head": D("0.10"), "band": 0, "ring": D("0.50")}.get(key, 1)
        if value < need:
            blocked.append(key)
    # 13 under head + 1 lead-in + 2 head + driver. Support the tool clear of the floor.
    misses = []
    if residual < D("0.02"):
        misses.append("fit")
    if upper > float(turn):
        misses.append("turn")
    if depth < D("16.50") + driver:
        misses.append("depth")
    outside = D(str(plan["inputs"]["outside"])) - D(str(plan["inputs"]["reserve"]))
    if axis + e + radial + D("2.20") > outside:
        blocked.append("outside")
    output = {
        "spec": "F2-1",
        "top": {"available": float(t), "required": 4.9, "deficit": float(max(0, D("4.9") - t))},
        "locked": ["land16", "head", "neighbor", "station", "tasks", "stack"],
        "maxWidth": float(allowed),
        "span": span,
        "pitch": float(pitch),
        "axis": float(axis),
        "range": [float(low), float(high)],
        "web": {key: float(n) for key, n in web.items()},
        "fit": float(residual),
        "offset": float(fit),
        "play": upper,
        "room": float(depth - 16 - driver),
        "blocked": blocked,
        "misses": misses,
    }
    if driver != 16:
        output["driver"] = driver
    return {
        **output,
        "digest": digest(encoded({"basis": b.model_dump(mode="json"), "result": output})),
    }
