"""Plan one authorized translation of a compared part, without editing the assembly."""

import re
from decimal import ROUND_CEILING, Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from . import reviews
from .coverage import allocate, snapshot
from .engine import digest, encoded
from .incoming import Placement, inspect_part, request_data
from .projects import Conflict

NUMBER = r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,7})?"
GOAL = re.compile(
    rf"(?:(?:取轴|取出轴件)(?:时)?\s*(?:净空|间隙)?\s*(?:至少留|至少|不小于|不少于|≥)\s*)?"
    rf"({NUMBER})\s*(?:mm|毫米)(?:[，,]\s*(?:看看能怎么避让|试算避让))?[。.]?",
    re.IGNORECASE,
)


class Neighbor(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ref: reviews.Link
    clearance: str = Field(min_length=1, max_length=12)
    source: str = Field(min_length=1, max_length=64)
    confirmed: bool = Field(strict=True)


class Deviation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    datum: str = Field(min_length=1, max_length=64)
    source: str = Field(min_length=1, max_length=64)
    axis: Literal["+X", "-X", "+Y", "-Y", "+Z", "-Z"]
    low: str = Field(min_length=1, max_length=13)
    high: str = Field(min_length=1, max_length=13)
    scope: Literal["actual", "nominal"]
    confirmed: bool = Field(strict=True)

    def interval(self, direction, limit):
        if not self.confirmed or direction[1] != self.axis[1]:
            raise ValueError("请确认安装偏差依据，偏差正向须与试移同轴")
        for name in (self.datum, self.source):
            reviews.Save.label(name)
        if not all(re.fullmatch(r"[+-]?" + NUMBER, x) for x in (self.low, self.high)):
            raise ValueError("上下偏差须用带符号的毫米数，最多七位小数")
        if not -100 <= Decimal(self.low) < Decimal(self.high) <= 100:
            raise ValueError("下偏差须小于上偏差，限 ±100 mm")
        return {**self.model_dump(), "direction": direction, "limit": limit}


class Travel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    stage: Literal["seated"]
    source: str = Field(min_length=1, max_length=64)
    clearance: str = Field(min_length=1, max_length=12)
    confirmed: bool = Field(strict=True)

    def motion(self, direction):
        if not self.confirmed:
            raise ValueError("请核实调节工序、在场件和直移净空")
        reviews.Save.label(self.source)
        return {
            "stage": self.stage,
            "direction": direction,
            "required": float(number(self.clearance)),
        }


class Sight(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    target: Literal["seated-od"]
    x: str = Field(min_length=1, max_length=13)
    y: str = Field(min_length=1, max_length=13)
    z: str = Field(min_length=1, max_length=13)
    axis: Literal["+X", "-X", "+Y", "-Y", "+Z", "-Z"]
    yLow: str = Field(min_length=1, max_length=13)
    yHigh: str = Field(min_length=1, max_length=13)
    near: str = Field(min_length=1, max_length=12)
    far: str = Field(min_length=1, max_length=12)
    source: str = Field(min_length=1, max_length=64)
    confirmed: bool = Field(strict=True)

    def geometry(self):
        if not self.confirmed:
            raise ValueError("请确认检测头局部发出点、方向、落座目标与工作距离依据")
        reviews.Save.label(self.source)
        coords = (self.x, self.y, self.z, self.yLow, self.yHigh)
        if not all(re.fullmatch(r"[+-]?" + NUMBER, v) for v in coords):
            raise ValueError("测量坐标须为十进制毫米数，整数最多三位，小数最多七位")
        if not -36 <= Decimal(self.yLow) < Decimal(self.yHigh) <= 36:
            raise ValueError("落座轴件有效带须在总装 Y −36 至 36 mm 内，下限须小于上限")
        if number(self.near) >= number(self.far):
            raise ValueError("工作距离下限须小于上限")
        return {
            "axis": self.axis,
            "target": self.target,
            "local": list(map(float, coords[:3])),
            "band": list(map(float, coords[3:])),
            "window": [float(self.near), float(self.far)],
        }


class Duty(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9._-]{0,19}$")
    revision: str = Field(min_length=1, max_length=24)
    owner: Literal["A", "B", "either", "pending"]
    sight: Sight


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mode: Literal["same", "split"]
    source: str = Field(min_length=1, max_length=64)
    confirmed: bool = Field(strict=True)
    tasks: list[Duty] = Field(min_length=2, max_length=4)

    def geometry(self):
        reviews.Save.label(self.source)
        if not self.confirmed:
            raise ValueError("请确认分工依据与独立布置范围")
        if len({t.code for t in self.tasks}) != len(self.tasks):
            raise ValueError("检测任务编号重复，请逐项核对")
        for task in self.tasks:
            reviews.Save.label(task.revision)
            reviews.Save.label(task.code)
        return [{"code": t.code, "sight": t.sight.geometry()} for t in self.tasks]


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
    neighbors: list[Neighbor] = Field(default_factory=list, max_length=1)

    deviation: Deviation | None = None
    travel: Travel | None = None
    sight: Sight | None = None
    inspection: Inspection | None = None

    def payload(self):
        # Optional extensions must not change the hashes of existing studies.
        exclude = set()
        if not self.neighbors:
            exclude.add("neighbors")
        if self.deviation is None:
            exclude.add("deviation")
        if self.travel is None:
            exclude.add("travel")
        if self.sight is None:
            exclude.add("sight")
        if self.inspection is None:
            exclude.add("inspection")
        return self.model_dump(mode="json", exclude=exclude)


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


def context(support, req):
    if not req.neighbors:
        return [], [], []
    items, inputs, files = [], [], []
    used = {req.comparison.before.id, req.comparison.after.id}
    with support.connect() as db:
        for guard in req.neighbors:
            if not guard.confirmed:
                raise ValueError("请确认固定邻件的总装位姿和净空来源")
            if guard.ref.id in used:
                raise ValueError("固定邻件须选择独立的评估实例")
            used.add(guard.ref.id)
            reviews.Save.label(guard.source)
            clearance = float(number(guard.clearance))
            entry = reviews.parent_entry(db, guard.ref.model_dump(mode="json"))
            card = reviews.card(*entry)
            if card["placement"]["base"] != req.comparison.base:
                raise Conflict("固定邻件不在本次工位，请先按现版复查并另存")
            # Avoid embedding a recursive history of earlier adjustments.
            item = {k: card[k] for k in ("ref", "title", "issue", "source", "placement", "proof")}
            items.append(item)
            inputs.append(
                {"id": item["ref"]["id"], "pose": item["placement"], "clearance": clearance}
            )
            files.append(reviews.original(support, *entry))
    return items, inputs, files


def calculate(support, req, *, historical=False):
    target, offsets = scope(req)
    spec, first, second, _, raw, pose, seat, station, _, recheck = reviews.comparison_inputs(
        support, req.comparison, historical=historical
    )
    if digest(encoded(request_data(pose, seat, station, raw, spec))) != req.basis:
        raise Conflict("比对依据已改变，请重新比对两件")
    placement = {**second["placement"], "base": spec["base"]}
    if any(getattr(pose, k) != placement[k] for k in ("x", "y", "z", "rx", "ry", "rz")):
        raise Conflict("共同比对位置与新件原位不同，请以新件位姿重新比对")
    if station["target"] is not None and target < station["target"]:
        raise ValueError("净空不能低于当前工位的取轴目标")
    moves = proposed_moves(placement, req.direction, offsets)
    request = req.payload()
    items, specs, files = context(support, req)
    plan = {"moves": moves, "target": target, "requestHash": digest(encoded(request))}
    if specs:
        plan["neighbors"] = specs
    if req.deviation:
        plan["deviation"] = req.deviation.interval(req.direction, req.limit)
    if req.travel:
        plan["travel"] = req.travel.motion(req.direction)
    if req.inspection:
        if req.sight:
            raise ValueError("单点与多项任务不能同时声明")
        if station["diameter"] != 32:
            raise ValueError("当前测量模型仅支持落座 Ø32 轴件")
        plan["inspection"] = req.inspection.geometry()
    if req.sight:
        if station["diameter"] != 32:
            raise ValueError("当前测量模型仅支持落座 Ø32 轴件")
        plan["sight"] = req.sight.geometry()
    result = inspect_part(
        Placement.model_validate(placement), raw, seat, station, adjustment=plan, fixed=files
    )
    meshes = result.pop("neighborMeshes", [])
    if items:
        if (
            context(support, req)[0] != items
            or len(meshes) != len(items)
            or len(result.get("neighbors", [])) != len(items)
        ):
            raise Conflict("固定邻件依据有变化，请核对原始评估")
        for check, item in zip(result["neighbors"], items, strict=True):
            if (
                check["id"] != item["ref"]["id"]
                or check["proof"] != item["proof"]
                or reviews.proof(check["report"]) != item["proof"]
            ):
                raise Conflict("固定邻件与原评估不一致，请复查")
            check["item"] = item
        result["withoutNeighbors"] = next(
            (i for i, r in enumerate(result["options"]) if r["withoutNeighbors"]), None
        )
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
    if req.deviation:
        for row in rows:
            check = row.get("deviation", {})
            if (
                check.get("status") not in {"pass", "fail", "review", "outside", "skipped"}
                or row.get("terminal", row["eligible"])
                is not (row.get("nominal") is True and check["status"] == "pass")
                or row["nominal"] is not (not row["issues"])
            ):
                raise Conflict("安装偏差复核未完成，不能推荐")
        result["nominalRecommended"] = next((i for i, r in enumerate(rows) if r["nominal"]), None)
    if req.travel:
        ids = {"site-base", "site-seat", "site-shaft"}
        if station["stop"]:
            ids.update({"site-guide", "site-pin"})
        if items:
            ids.add("neighbor-0")
        for i, row in enumerate(rows):
            trip = row.get("travel", {})
            checks = trip.get("checks", [])
            state = trip.get("status")
            terminal = not row["issues"] and (
                not req.deviation or row["deviation"]["status"] == "pass"
            )
            if (
                trip.get("distance") != row["offset"]
                or row.get("terminal") is not terminal
                or row["eligible"] is not (terminal and state == "pass")
                or (not i and state != "stationary")
                or (
                    i
                    and (
                        state not in {"pass", "fail", "review"}
                        or trip.get("stage") != req.travel.stage
                        or trip.get("required") != plan["travel"]["required"]
                        or len(checks) != len(ids)
                        or {c.get("id") for c in checks} != ids
                        or trip.get("id") not in ids
                        or not trip.get("witness")
                        or (
                            state == "pass"
                            and not all(
                                c.get("status") == "pass"
                                and c.get("spans")
                                and c.get("lower", -1) >= trip["required"]
                                for c in checks
                            )
                        )
                    )
                )
            ):
                raise Conflict("直移核查未完成，不能推荐")
        result["terminalRecommended"] = next((i for i, r in enumerate(rows) if r["terminal"]), None)
    if req.sight or req.inspection:
        result["mechanicalRecommended"] = next(
            (i for i, r in enumerate(rows) if r["eligible"]), None
        )
        keys = {"head", "site-seat", "site-base"}
        if station["stop"]:
            keys.update({"site-guide", "site-pin"})
        if items:
            keys.add("neighbor-0")
        offsets = [0.0]
        if req.deviation:
            offsets.extend(
                v for v in (float(req.deviation.low), float(req.deviation.high)) if v != 0
            )

        def validate_reading(sight):
            samples = sight.get("samples", [])
            state = sight.get("status")
            if (
                state not in {"pass", "fail", "review"}
                or [s.get("at") for s in samples] != offsets
                or sight.get("selected") not in range(len(samples))
                or (
                    state == "pass"
                    and (
                        sight.get("proof") != ("nested" if req.deviation else "nominal")
                        or any(
                            s.get("status") != "pass"
                            or s.get("margin", 0) <= 1e-6
                            or len(s.get("channels", [])) != len(keys)
                            or {b.get("id") for b in s["channels"] if b.get("status") == "clear"}
                            != keys
                            for s in samples
                        )
                    )
                )
            ):
                raise Conflict("测量通道未完整复核，不能推荐")

        for row in rows:
            row["mechanical"] = row["eligible"]
            if req.inspection:
                readings = row.get("readings", [])
                if [r.get("code") for r in readings] != [t.code for t in req.inspection.tasks]:
                    raise Conflict("测量任务不完整，不能推荐")
                for reading in readings:
                    validate_reading(reading)
            else:
                validate_reading(row.get("sight", {}))
                row["eligible"] = row["mechanical"] and row["sight"]["status"] == "pass"
        if req.inspection:
            coverage = allocate(req.inspection.tasks, req.inspection.mode, rows)
            result["coverage"] = coverage
            for i, row in enumerate(rows):
                row["eligible"] = coverage["state"] == "ready" and any(
                    x["index"] == i for x in coverage["layouts"]
                )
    # Moves are ordered by distance from the current mounting position.
    choice = next((i for i, r in enumerate(rows) if r["eligible"]), None)
    # A rigid translation can close a positive clearance deficit by at most
    # the length of that translation. This is a probe, never a validated row.
    refinement = None
    if (
        choice
        and req.manual is None
        and not req.deviation
        and not req.travel
        and not req.sight
        and not req.inspection
    ):
        prior = rows[choice - 1]
        deficit = target - prior["minimum"]
        probe = round(prior["offset"] + deficit, 7)
        if (
            prior["minimum"] > 0
            and prior["offset"] < probe < rows[choice]["offset"]
            and all(key.startswith(("leg-", "sample-")) for key in prior["issues"])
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
    if meshes:
        result["neighborMeshes"] = meshes
    return result, second, raw


def study(support, req):
    return calculate(support, req)[0]


def restore(support, trace, placement, proof):
    # Historical reads use their own immutable station even after an undo.
    result, _, _ = calculate(support, Request.model_validate(trace["request"]), historical=True)
    if result["receipt"] != trace["receipt"] or trace["selected"] >= len(result["options"]):
        raise Conflict("原试算无法复现，请核对工位和评估依据")
    row = result["options"][trace["selected"]]
    if (
        not row["eligible"]
        or row["pose"] != placement.model_dump()
        or row["proof"] != proof
        or row.get("neighbors") != trace.get("pairs")
        or row.get("sight") != trace.get("sight")
        or (snapshot(result) if "coverage" in result else None) != trace.get("inspection")
        or result.get("mechanicalRecommended") != trace.get("mechanicalRecommended")
        or row.get("travel") != trace.get("travel")
        or result.get("terminalRecommended") != trace.get("terminalRecommended")
        or row.get("deviation") != trace.get("deviation")
        or result.get("nominalRecommended") != trace.get("nominalRecommended")
    ):
        raise Conflict("安装校核与原选择不符")
    return result.get("neighborMeshes", [])


def keep(support, req):
    if not req.confirmed:
        raise ValueError("请先确认另存为新评估")
    title = reviews.Save.label(req.title)
    key = digest(encoded({**req.model_dump(mode="json"), "request": req.request.payload()}))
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
    if req.request.travel and chosen["travel"]["status"] != "pass":
        raise ValueError("现场直移未通过，不能按直移方案另存")
    if req.request.sight and chosen["sight"]["status"] != "pass":
        raise ValueError("测量几何未通过，不能按当前条件另存")
    if req.request.inspection and not chosen["eligible"]:
        raise ValueError("当前分工或所选位置未通过整组复核，不能另存")
    if not chosen["eligible"]:
        raise ValueError("安装、取轴、邻件或偏差条件不满足，不能作为避让方案另存")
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
    if req.request.neighbors:
        trace["neighbors"] = [
            {
                **{k: n[k] for k in ("item", "clearance", "minimum", "issues", "limit")},
                "bounds": n["report"]["bounds"],
            }
            for n in result["neighbors"]
        ]
        trace["pairs"] = chosen["neighbors"]
        trace["withoutNeighbors"] = result["withoutNeighbors"]
        for option, summary in zip(result["options"], trace["options"], strict=True):
            summary["neighbors"] = option["neighbors"]
    if req.request.deviation:
        trace["deviation"] = chosen["deviation"]
        trace["nominalRecommended"] = result["nominalRecommended"]
        for option, summary in zip(result["options"], trace["options"], strict=True):
            summary["deviation"] = {
                k: v for k, v in option["deviation"].items() if k not in {"checks", "witness"}
            }
    if req.request.travel:
        trace["travel"] = chosen["travel"]
        trace["terminalRecommended"] = result["terminalRecommended"]
        for option, summary in zip(result["options"], trace["options"], strict=True):
            summary["terminal"] = option["terminal"]
            summary["travel"] = {
                k: v for k, v in option["travel"].items() if k not in {"checks", "witness"}
            }
    if req.request.sight:
        trace["sight"] = chosen["sight"]
        trace["mechanicalRecommended"] = result["mechanicalRecommended"]
        for option, summary in zip(result["options"], trace["options"], strict=True):
            summary["mechanical"] = option["mechanical"]
            summary["sight"] = {k: v for k, v in option["sight"].items() if k != "samples"}
    if req.request.inspection:
        trace["inspection"] = snapshot(result)
        trace["mechanicalRecommended"] = result["mechanicalRecommended"]
        for option, summary in zip(result["options"], trace["options"], strict=True):
            summary["mechanical"] = option["mechanical"]
            summary["readings"] = [
                {k: v for k, v in reading.items() if k != "samples"}
                for reading in option["readings"]
            ]
    return reviews.save(
        support, Placement.model_validate(chosen["pose"]), raw, meta, adjustment=trace
    )
