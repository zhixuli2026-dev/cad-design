"""Plan one authorized translation of a compared part, without editing the assembly."""

import re
from decimal import ROUND_CEILING, Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from . import reviews
from .engine import digest, encoded
from .incoming import Placement, inspect_part, request_data
from .projects import Conflict

NUMBER = r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,7})?"
GOAL = re.compile(
    rf"(?:(?:取轴|取出轴件)(?:时)?\s*(?:净空|间隙)?\s*(?:至少留|至少|不小于|不少于|≥)\s*)?"
    rf"({NUMBER})\s*(?:mm|毫米)(?:[，,]\s*(?:看看能怎么避让|试算避让))?[。.]?",
    re.IGNORECASE,
)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    comparison: reviews.Comparison
    basis: str = Field(pattern=reviews.HEX)
    instruction: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1, max_length=64)
    permission: str = Field(min_length=1, max_length=64)
    authorized: bool = Field(strict=True)
    direction: Literal["+X", "-X", "+Y", "-Y", "+Z", "-Z"]
    limit: str = Field(min_length=1, max_length=12)
    step: str = Field(min_length=1, max_length=12)
    manual: str | None = Field(default=None, max_length=12)


class Keep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: Request
    receipt: str = Field(pattern=reviews.HEX)
    selected: int = Field(strict=True, ge=1, le=7)
    operation: UUID
    confirmed: bool = Field(strict=True)
    title: str = Field(min_length=1, max_length=48)


def number(raw):
    if not re.fullmatch(NUMBER, raw) or not 0 < Decimal(raw) <= 100:
        raise ValueError("用毫米输入大于零且不超过 100 的数，最多 7 位小数")
    return Decimal(raw)


def scope(req):
    if not req.authorized:
        raise ValueError("安装位置默认锁定。先核实可调方向、范围和许可来源")
    for label in (req.source, req.permission):
        reviews.Save.label(label)
    match = GOAL.fullmatch(req.instruction)
    if not match:
        raise ValueError("只识别取轴净空下限，如「取轴至少留 1 mm」。基准不可动时请保持锁定")
    target = number(match[1])
    step, limit = number(req.step), number(req.limit)
    count = int((limit / step).to_integral_value(rounding=ROUND_CEILING))
    if count > 6:
        raise ValueError("每次最多 6 个非零自动位置，请增大步距或缩小范围")
    values = {step * i for i in range(count)} | {limit}
    if req.manual is not None:
        manual = number(req.manual)
        if manual > limit:
            raise ValueError("手动位置超过许可范围，原位未变")
        values.add(manual)
    return float(target), sorted(values)


def proposed_moves(placement, direction, offsets):
    axis = direction[1].lower()
    sign = 1 if direction[0] == "+" else -1
    moves = []
    for distance in offsets:
        value = float(Decimal(str(placement[axis])) + sign * distance)
        if abs(value) > 1000:
            raise ValueError("候选位置超出工位坐标范围")
        moves.append({"offset": float(distance), "pose": {**placement, axis: value}})
    return moves


def calculate(support, req):
    target, offsets = scope(req)
    spec, first, second, _, raw, pose, seat, station, _, recheck = reviews.comparison_inputs(
        support, req.comparison
    )
    if digest(encoded(request_data(pose, seat, station, raw, spec))) != req.basis:
        raise Conflict("比对依据已改变，请重新比对两件")
    placement = {**second["placement"], "base": spec["base"]}
    if any(getattr(pose, k) != placement[k] for k in ("x", "y", "z", "rx", "ry", "rz")):
        raise Conflict("共同比对位置与新件原位不同，请以新件位姿重新比对")
    if station["target"] is not None and target < station["target"]:
        raise ValueError("净空不能低于当前工位的取轴目标")
    moves = proposed_moves(placement, req.direction, offsets)
    request = req.model_dump(mode="json")
    plan = {"moves": moves, "target": target, "requestHash": digest(encoded(request))}
    result = inspect_part(Placement.model_validate(placement), raw, seat, station, adjustment=plan)
    recheck()
    rows = result["options"]
    if len(rows) != len(moves) or any(
        row["pose"] != move["pose"]
        or row["report"]["sha256"] != placement["sha256"]
        or row["report"]["station"] != station
        or row["proof"] != reviews.proof(row["report"])
        for row, move in zip(rows, moves, strict=True)
    ):
        raise Conflict("试算位置或复核依据不符")
    # Moves are ordered by distance from the current mounting position.
    choice = next((i for i, r in enumerate(rows) if r["eligible"]), None)
    # A rigid translation can close a positive clearance deficit by at most
    # the length of that translation. This is a probe, never a validated row.
    refinement = None
    if choice and req.manual is None:
        prior = rows[choice - 1]
        deficit = target - prior["minimum"]
        probe = round(prior["offset"] + deficit, 7)
        if (
            prior["minimum"] > 0
            and prior["offset"] < probe < rows[choice]["offset"]
            and not any(key.startswith("site-") for key in prior["issues"])
        ):
            refinement = {"from": prior["offset"], "deficit": deficit, "offset": probe}
    result.update(
        refinement=refinement,
        request=request,
        target=target,
        recommended=choice,
        before=first["issue"],
        after=second["issue"],
    )
    result["receipt"] = digest(encoded(result))
    return result, second, raw


def study(support, req):
    return calculate(support, req)[0]


def keep(support, req):
    if not req.confirmed:
        raise ValueError("请先确认另存为新评估")
    title = reviews.Save.label(req.title)
    key = digest(encoded(req.model_dump(mode="json")))
    with support.connect() as db:
        prior = reviews.find(db, req.operation, optional=True)
    if prior:
        row, entry = prior
        if entry["request"].get("adjustment", {}).get("key") != key:
            raise Conflict("同一另存编号的方案或输入已改变")
        reviews.original(support, row, entry)
        return {"item": reviews.card(row, entry), "replayed": True}
    result, parent, raw = calculate(support, req.request)
    if result["receipt"] != req.receipt or req.selected >= len(result["options"]):
        raise Conflict("试算依据已改变，请重新计算后选择")
    chosen = result["options"][req.selected]
    if not chosen["eligible"]:
        raise ValueError("安装或取轴条件不满足，不能作为避让方案另存")
    meta = reviews.Save(
        operation=req.operation,
        title=title,
        parent=req.request.comparison.after,
        source=parent["source"],
        issue=parent["issue"],
        proof=chosen["proof"],
    )
    trace = {
        "key": key,
        "receipt": req.receipt,
        "request": result["request"],
        "target": result["target"],
        "offset": chosen["offset"],
        "minimum": chosen["minimum"],
        "selected": req.selected,
        "recommended": result["recommended"],
        "options": [
            {k: r[k] for k in ("offset", "minimum", "limit", "issues", "proof")}
            for r in result["options"]
        ],
    }
    return reviews.save(
        support, Placement.model_validate(chosen["pose"]), raw, meta, adjustment=trace
    )
