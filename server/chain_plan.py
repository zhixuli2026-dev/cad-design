"""Bounded Chinese design instructions and exact extremum calculations along assembly X."""

import re
from decimal import ROUND_CEILING, ROUND_FLOOR
from decimal import Decimal as D
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import carrier, reviews
from .engine import digest, encoded


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Dimensions(Input):
    wall: str
    toe: str
    extra: str


class Basis(Input):
    parent: carrier.Handoff
    instruction: str = Field(min_length=1, max_length=140)
    datum: Literal["base-left-x"]
    mount: str
    toeTol: str
    wallTol: str
    baseTol: str
    reserve: str
    process: str
    assembly: str
    edge: str
    authority: str
    manual: Dimensions | None = None


class Preview(Input):
    basis: Basis
    x: float = Field(ge=26, le=34, strict=True)


class Verify(Input):
    basis: Basis
    preview: str = Field(pattern=reviews.HEX)
    choice: Literal["original", "proposal", "manual"]
    confirmed: bool = Field(strict=True)


class Export(Input):
    request: Verify
    receipt: str = Field(pattern=reviews.HEX)


def mm(s, maximum, minimum=0):
    if not re.fullmatch(r"(?:0|[1-9][0-9]?)(?:\.[0-9]{1,2})?", s) or not D(str(minimum)) <= D(
        s
    ) <= D(str(maximum)):
        raise ValueError(f"请填写 {minimum} 到 {maximum} mm，最多两位小数")
    return D(s)


def authority(text):
    # Every clause must be positively understood. Natural language is never an adoption action.
    locks = {
        "检测头和邻件不动",
        "锁定检测头和邻件",
        "保持检测头和邻件不动",
        "检测头、邻件不动",
        "固定检测头和邻件",
        "检测头与邻件锁定",
    }
    recognized = {}

    def take(key, value):
        if key in recognized:
            raise ValueError("同一对象有多个说明，请合并成一条明确的许可")
        recognized[key] = value

    parts = re.split(r"[，,。；;\n]+", text.strip("。；;"))
    for part in parts:
        clause = re.sub(r"[ \t]", "", part.lower().replace("毫米", "mm"))
        if clause in locks:
            take("lock", True)
        elif clause in {"底脚可调", "调整底脚", "允许调整底脚", "可改底脚", "只改底脚"}:
            take("toe", True)
            if clause == "只改底脚":
                take("extend", D(0))
                take("thin", D(0))
        elif clause in {"锁定基座", "基座不动", "基座不改", "基座不变"}:
            take("extend", D(0))
        elif clause in {"板厚不动", "保持板厚", "板厚不变", "锁定板厚"}:
            take("thin", D(0))
        elif match := re.fullmatch(
            r"基座(?:公称)?(?:最多加长|加长不超过|允许加长至多)([0-9.]+)mm", clause
        ):
            take("extend", mm(match[1], 3))
        elif match := re.fullmatch(
            r"板厚(?:公称)?(?:最多减薄|减薄不超过|最多减小)([0-9.]+)mm", clause
        ):
            take("thin", mm(match[1], 2))
        else:
            raise ValueError(
                "未能确认「"
                + part
                + "」。请单独说明锁定对象、底脚权限及基座或板厚的公称上限，单位 mm。"
            )
    if not recognized.get("lock") or not recognized.get("toe"):
        raise ValueError("请明确检测头和邻件不动，并说明允许调整底脚。未说明的基座和板厚保持锁定。")
    return recognized.get("extend", D(0)), recognized.get("thin", D(0))


def down(n):
    return D(n).quantize(D(".01"), rounding=ROUND_FLOOR)


def up(n):
    return D(n).quantize(D(".01"), rounding=ROUND_CEILING)


def solve(b, x):
    for label in (b.process, b.assembly, b.edge, b.authority):
        if len(label) > 64 or not label.strip():
            raise ValueError("请分别补全加工、装配、基座边界与改型许可的依据")
        reviews.Save.label(label)
    extra, thin = authority(b.instruction)
    req = b.parent.request
    w0, t0 = mm(req.wall, 8, 4), mm(req.toe, 8, 1)
    a, o = mm(req.bearing, 8, 1), mm(req.outside, 48, 36)
    e, h, j, k, r = (
        mm(b.mount, 1),
        mm(b.toeTol, 1.5),
        mm(b.wallTol, 1),
        mm(b.baseTol, 1),
        mm(b.reserve, 1),
    )
    f = D(str(x)) + 6

    def option(w, t, p):
        if not (4 + j <= w <= 8 - j and 1 + h <= t <= 8 - h):
            raise ValueError("板厚与底脚的整个公差带须分别落在 4 至 8、1 至 8 mm 内")
        lo = f - t - e - h
        hi = f - t + e + h
        edge = 36 + p - k
        # The same assembly error occurs on both sides of a foot. It cancels in its width.
        width = min(w + t - j - h, edge - hi)
        outside = max(f + w + e + j, 36 + p + k)
        lower = max(1 + h, a + r - w + j + h, a + r + f + e + h - edge)
        upper = min(8 - h, f - 31 - r - e - h)
        margins = {"seat": lo - 31, "bearing": width - a, "outside": o - outside}
        return {
            "wall": float(w),
            "toe": float(t),
            "extra": float(p),
            "edge": [float(edge), float(edge + 2 * k)],
            "inner": [float(lo), float(hi)],
            "gap": float(lo - 30),
            "width": float(width),
            "outside": float(outside),
            "margins": {key: float(m) for key, m in margins.items()},
            "interval": [float(lower), float(upper)],
            "shortfall": float(max(0, lower - upper)),
            "limits": [key for key, m in margins.items() if m < 0],
            "reserveMiss": [key for key, m in margins.items() if m < r],
            "baseVolumeAdded": float(480 * p),
        }

    current = option(w0, t0, D(0))
    w = min(w0, down(o - r - f - e - j))
    ceiling = down(min(8 - h, f - 31 - r - e - h))
    p = max(D(0), up(a + r + f + e + h + k - 36 - ceiling))
    floor = up(max(1 + h, a + r - w + j + h, a + r + f + e + h + k - 36 - p))
    reason = []
    if ceiling < floor:
        reason.append("toe")
    if w < 4 + j:
        reason.append("wall")
    if p > 3 or 36 + p + k > o - r:
        reason.append("space")
    if p > extra:
        reason.append("extend")
    if w0 - w > thin:
        reason.append("thin")
    plan = None
    if not reason:
        plan = option(w, max(floor, min(t0, ceiling)), p)
        if plan["reserveMiss"]:
            raise ValueError("建议尺寸与预留要求不符")
    custom = None
    if d := b.manual:
        cw, ct, cp = mm(d.wall, 8, 4), mm(d.toe, 8, 1), mm(d.extra, 3)
        if not w0 - thin <= cw <= w0 or cp > extra:
            raise ValueError("手动方案超出基座或板厚的许可，未采用")
        custom = option(cw, ct, cp)
    body = {
        "face": float(f),
        "locked": ["head", "neighbor", "bearing", "outside", "tasks"],
        "permission": {"extend": float(extra), "thin": float(thin)},
        "inputs": {
            "mount": float(e),
            "toe": float(h),
            "wall": float(j),
            "base": float(k),
            "reserve": float(r),
            "bearing": float(a),
            "outside": float(o),
        },
        "original": current,
        "manual": custom,
        "proposal": plan,
        "need": {"extra": float(p), "thin": float(w0 - w), "blocked": reason},
    }
    return {**body, "digest": digest(encoded({"basis": b.model_dump(mode="json"), "result": body}))}
