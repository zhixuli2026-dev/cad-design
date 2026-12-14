"""Deterministic positioning and scoped changes for a removable setup pin."""

import re
from math import ceil, cos, hypot, isfinite, radians, sin
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from . import registration as reg
from .chain_plan import Input
from .datum import Sha

Number = Annotated[float, Field(ge=-1000, le=1000)]
Positive = Annotated[float, Field(gt=0, le=100)]
Id = Annotated[int, Field(gt=0, le=240)]
Label = Annotated[str, Field(min_length=1, max_length=64)]


class Data(Input):
    model_config = ConfigDict(strict=True)


class Part(Data):
    source: Sha
    sha256: Sha


class Links(Data):
    pin: Id | None = None
    bore: Id | None = None
    shoulder: Id | None = None
    seat: Id | None = None
    side: Id | None = None
    clock: Id | None = None
    slide: float = Field(default=3, ge=-20, le=50)
    spin: float = Field(default=0, ge=-360, le=360)
    dx: float = Field(default=0, ge=-5, le=5)
    dy: float = Field(default=0, ge=-5, le=5)
    flip: bool = False


class Trial(Part):
    links: Links


class Limits(Data):
    drawing: Label
    boreMin: Positive
    boreMax: Positive
    pinMin: Positive
    pinMax: Positive


class Beam(Data):
    owner: Label
    lo: tuple[Number, Number, Number]
    hi: tuple[Number, Number, Number]

    @model_validator(mode="after")
    def valid(self):
        if any(b - a < 0.01 for a, b in zip(self.lo, self.hi, strict=True)):
            raise ValueError("请检查横梁最小与最大坐标")
        return self


class Task(Trial):
    edition: Label
    authority: Label
    instruction: str = Field(min_length=1, max_length=96)
    phase: Literal["unconfirmed", "occupied", "temporary"]
    travel: Positive
    length: Positive
    area: float = Field(gt=0, le=500)
    radial: Positive
    play: Positive
    clearance: Positive
    retain: Positive
    limits: Limits | None
    beam: Beam | None
    manual: Positive | None = None


class Approval(Data):
    preview: Sha
    confirmed: bool
    remove: bool
    trial: bool


class Request(Task):
    run: Approval | None = None


Axis = Literal["+X", "-X", "+Y", "-Y"]


class Axial(Data):
    drawing: Label
    stroke: Label
    pinMin: Positive
    pinMax: Positive
    plateMin: Positive
    plateMax: Positive
    travelMin: Positive
    travelMax: Positive
    recess: float = Field(ge=0, le=100)


class Grip(Data):
    owner: Label
    bite: Positive
    width: Positive
    drop: Positive
    overhang: float = Field(ge=0, le=100)
    window: tuple[Number, Number, Number, Number]

    @model_validator(mode="after")
    def valid(self):
        left, bottom, right, top = self.window
        if min(right - left, top - bottom) < 0.01:
            raise ValueError("请核对工具操作窗口")
        return self


class Comparison(Task):
    axial: Axial | None
    grip: Grip | None
    directions: list[Axis] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def valid(self):
        if self.manual is not None or len(set(self.directions)) != len(self.directions):
            raise ValueError("比选不接受固定端距或重复方向")
        return self


class Choice(Approval):
    pick: Axis
    witness: Sha
    veto: list[Axis] = Field(max_length=4)


class ComparisonRequest(Comparison):
    run: Choice | None = None


def intent(text):
    s = re.sub(r"[\s，。,.、]+", "", text)
    if s == "沿原孔导向仅保留原件":
        return "keep"
    if re.fullmatch(r"只(?:查|检查|核对)(?:导向和抽出|装卸|导向与抽出)", s):
        return "check"
    if re.fullmatch(
        r"(?:不动基座|保留原孔)?(?:按|沿)?原孔导向(?:且|要)?(?:能|可)抽出只(?:许|允许|能)缩短手柄",
        s,
    ):
        return "trim"
    raise ValueError(
        "请明确委托权限，例如「沿原孔导向，能抽出，只许缩短手柄」或「只检查导向和抽出」"
    )


def pick(items, key, role):
    for item in items:
        if item["id"] == key:
            return item
    raise ValueError("请在当前模型上重选" + role)


def signature(tool, side):
    return [tool["diameter"], tool["depth"], tool["thickness"], *side["span"]]


def correspondence(old, tool):
    if not old:
        return None
    matches = [s["id"] for s in tool["sides"] if signature(tool, s) == old["shape"]]
    links = old["links"]
    if old["sha256"] == tool["sha256"] and links["side"] in matches:
        state = "same"
        matches = [links["side"]]
    elif not matches:
        state = "changed"
    elif len(matches) > 1:
        state = "ambiguous"
    else:
        state = "matched"
    return {
        "state": state,
        "sides": matches,
        "links": {**links, "pin": tool["pin"], "shoulder": tool["shoulder"], "side": matches[0]}
        if len(matches) == 1
        else None,
    }


def place(fixed, tool, links):
    p = Links.model_validate(links)
    if p.pin is not None and p.pin != tool["pin"]:
        raise ValueError("请选择导向销的外圆柱")
    if p.shoulder is not None and p.shoulder != tool["shoulder"]:
        raise ValueError("请选择销肩端面")
    if p.seat is not None and p.seat != fixed["seat"]:
        raise ValueError("本例从下方插入，请选基座底面")
    bore = pick(fixed["bores"], p.bore, "基座通孔") if p.bore else fixed["bores"][0]
    side = (
        pick(tool["sides"], p.side, "手柄定向面")
        if p.side
        else max(tool["sides"], key=lambda s: s["span"][0])
    )
    clock = pick(fixed["directions"], p.clock, "基座侧面") if p.clock else None
    axis = bool(p.pin and p.bore)
    stop = bool(axis and p.shoulder and p.seat)
    lock = bool(axis and p.side and clock)
    free = 6 if not axis else 2 - int(stop) - int(lock)
    angle = radians(p.spin)
    z = [0, 0, -1 if p.flip else 1]
    x = clock["n"] if lock else [cos(angle), sin(angle), 0]
    rot = reg.align(tool["axis"], side["n"], z, x)
    slide = 0 if stop else p.slide
    center = [bore["x"] + p.dx, bore["y"] + p.dy, fixed["bottom"] - slide]
    trans = reg.add(center, reg.mv(rot, tool["origin"]), -1)
    issue = "reverse" if p.flip else "range" if max(map(abs, trans)) > 1000 else None
    return {
        "free": free,
        "slideFree": not stop,
        "spinFree": not lock,
        "axis": axis,
        "state": "conflict" if issue else "partial" if free else "located",
        "issue": issue,
        "matrix": reg.matrix(rot, trans),
        "center": reg.clean(center),
        "clock": x,
        "bore": bore,
        "side": side,
    }


def limits(q, p, tool):
    pin = tool["diameter"]
    hole = p["bore"]["diameter"]
    offset = hypot(q.links.dx, q.links.dy)
    result = {
        "nominal": round(hole - pin, 8),
        "offset": round(offset, 8),
        "nominalRadial": round((hole - pin) / 2 - offset, 8),
    }
    tol = q.limits
    if tol is None:
        return result
    if not tol.boreMin <= hole <= tol.boreMax or not tol.pinMin <= pin <= tol.pinMax:
        raise ValueError("直径极限未包住本次实体公称值，请核对图样和来件版次")
    lower = tol.boreMin - tol.pinMax
    upper = tol.boreMax - tol.pinMin
    return {
        **result,
        "min": round(lower, 8),
        "max": round(upper, 8),
        "radial": round(lower / 2 - offset, 8),
        "ok": lower / 2 - offset >= q.radial - 1e-10 and upper <= q.play + 1e-10,
    }


def design(task, fixed, tool):
    q = Task.model_validate(task)
    mode = intent(q.instruction)
    p = place(fixed, tool, q.links.model_dump())
    if p["state"] != "located":
        raise ValueError("请检查入口方向，补齐轴线、销肩和手柄朝向")
    if q.manual is not None and mode != "trim":
        raise ValueError("当前委托不能改动手柄")
    full, back, left, right = p["side"]["span"]
    safe = max(q.retain, tool["diameter"] / 2 + 0.1)
    if q.manual is not None and (q.manual < safe or q.manual > full):
        raise ValueError("手调超出保留长度、轴根边距或原件外形")
    if q.manual is not None and abs(round(q.manual, 3) - q.manual) > 1e-10:
        raise ValueError("手调端距最多三位小数")
    if not isfinite(safe):
        raise ValueError("端距无效")
    return {
        "placement": p,
        "mode": mode,
        "fit": limits(q, p, tool),
        "minimum": round(safe, 8),
        "reach": full,
        "span": [back, left, right],
    }


def handle(plan, tool, reach, travel=0):
    p = plan["placement"]
    back, left, right = plan["span"]
    x, y, z = p["center"]
    a, b, _ = p["clock"]
    corners = [
        (x + a * u - b * v, y + b * u + a * v) for u in (-back, reach) for v in (-left, right)
    ]
    return [
        min(i for i, _ in corners),
        min(j for _, j in corners),
        z - tool["thickness"] - travel,
        max(i for i, _ in corners),
        max(j for _, j in corners),
        z,
    ]


def distance(a, b):
    return hypot(*(max(0, a[i] - b[i + 3], b[i] - a[i + 3]) for i in range(3)))


def shorten(q, plan, tool):
    if q.manual is not None:
        return q.manual
    if not q.beam or plan["mode"] != "trim":
        return None
    # Only the selected end can move. The largest tenth that clears the beam removes least stock.
    for n in range(ceil(plan["reach"] * 10) - 1, ceil(plan["minimum"] * 10 - 1e-9) - 1, -1):
        gap = distance(handle(plan, tool, n / 10, q.travel), q.beam.lo + q.beam.hi)
        if gap + 1e-10 >= q.clearance:
            return n / 10
    return None
