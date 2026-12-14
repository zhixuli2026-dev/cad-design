"""Boundary check on a trusted setting. STEP always travels separately from the handoff."""

import re
from typing import Literal

from pydantic import Field, TypeAdapter

from . import (
    attitude,
    chain_plan,
    change_plan,
    changes,
    datum,
    incoming,
    joint_plan,
    locator,
    locator_plan,
    practice,
    reviews,
    saddle,
    saddle_plan,
)
from .engine import digest, encoded

Base = chain_plan.Input
require = changes.require
identity = changes.identity


class Run(Base):
    preview: str = Field(pattern=reviews.HEX)
    confirmed: bool = Field(strict=True)
    trial: bool = Field(strict=True)
    grip: bool = Field(strict=True)


class Context(Base):
    source: str = Field(pattern=reviews.HEX)
    design: saddle_plan.Design
    parent: str = Field(pattern=reviews.HEX)
    pose: incoming.Placement
    owner: str = Field(min_length=1, max_length=64)
    edition: str = Field(min_length=1, max_length=32)
    instruction: str = Field(min_length=1, max_length=96)
    clearance: str = Field(max_length=8)
    locked: bool = Field(strict=True)
    manual: str = Field(default="", max_length=8)


class Request(Context):
    alignment: datum.fit.Binding | None = None
    reference: datum.Sha | None = None
    run: Run | None = None


class Ticket(Base):
    format: Literal["cad-design/passage-input-1"]
    record: change_plan.Record
    request: Context
    previous: str = Field(pattern=reviews.HEX)
    checksum: str = Field(pattern=reviews.HEX)


class Aligned(Ticket):
    format: Literal["cad-design/passage-input-2"]
    datum: datum.Memo


class Open(Base):
    ticket: str = Field(min_length=1, max_length=49152)
    confirmed: bool = Field(strict=True)


class Exercise(Open):
    parent: practice.Check


class Project(Open):
    parent: joint_plan.Export


def interpret(instruction):
    text = re.sub(r"[ ，,。？?]", "", instruction)
    if text in {"只检查装卸", "只检查干涉", "检查退出路径", "只检查能否退出"}:
        return "check"
    if text in {
        "不动横梁和原孔组怎样让工装退出",
        "保持横梁不动怎样退出",
        "保留原孔组让托架避开横梁",
        "只改托翼宽度",
        "保持硬点让工装退出",
    }:
        return "auto"
    raise ValueError(
        "尚不能可靠解释这项要求。可用「只检查装卸」或「不动横梁和原孔组，怎样让工装退出」"
    )


def prepare(req, support):
    reviews.Save.label(req.owner)
    reviews.Save.label(req.edition)
    mode = interpret(req.instruction)
    gap = locator_plan.number(req.clearance, 0.01, 2, 2)
    source = changes.recall(req.source, support)
    prior = source["previous"]
    p = prior["plan"]
    require(req.pose.base == p["basis"]["revision"], "边界位姿不属于当前版次")
    a = saddle_plan.plan(req.source, prior, source["first"], source["control"], req.design)
    require(not a["issues"] and req.parent == a["preview"], "原托架条件或临时许可不再匹配")
    manual = None
    if req.manual:
        if req.locked or mode != "auto":
            raise ValueError("只检查或已锁定时不能手调托翼")
        manual = locator_plan.number(req.manual, 16, 40, 1)
        if not a["minWidth"] <= manual <= a["width"]:
            raise ValueError(f"当前托翼可调范围 {a['minWidth']} 至 {a['width']} mm")
    q = {
        "request": req.model_dump(mode="json", exclude={"run", "alignment", "reference"}),
        "setting": p,
        "saddle": a,
        "gap": gap,
        "mode": mode,
        "manual": manual,
    }
    if isinstance(req, Request):
        if req.alignment is not None:
            q["datum"] = datum.prepare(req, source)
        elif req.reference is not None:
            raise ValueError("选择了历史基准，请完成定位或显式放弃")
    return source, q


def reopen(form, support=None):
    if not form.confirmed:
        raise ValueError("请先确认复验同一工位")
    item = TypeAdapter(Aligned | Ticket).validate_json(form.ticket)
    data = item.model_dump(mode="json", exclude={"checksum"})
    require(
        item.checksum == identity(data) and item.request.source == identity(data["record"]),
        "接手记录内容或定位来源有变",
    )
    args = (changes.Exercise if support is None else changes.Project)(
        parent=form.parent, record=item.record, confirmed=True
    )
    base = changes.start(args, support)
    require(base["source"] == item.request.source, "接手记录与原工位不一致")
    source, q = prepare(item.request, support)
    saved = datum.restore(source, item.request, item) if isinstance(item, Aligned) else {}
    return {
        "session": base,
        "plan": q["saddle"],
        "request": q["request"],
        "reference": item.previous,
        **saved,
    }


def deliver(extra, verified, result, record, report):
    proof = verified["boundary"]
    item = extra["preview"]
    plan = result["plan"]
    require(
        proof["motion"] == item["after"]
        and proof["boundary"] == item["boundary"]
        and proof["motion"]["state"] == "clear"
        and proof["motion"]["width"] == plan["width"],
        "新边界与正式实体复验不一致",
    )
    require(
        set(proof["checks"]) == set(result["proof"]["checks"])
        and all(locator.cleared(v) for v in proof["checks"].values())
        and set(proof["channels"]) == set(plan["codes"])
        and all(
            v["safe"] and v["status"] == "clear" and v["lower"] >= item["gap"]
            for v in proof["channels"].values()
        ),
        "现场边界与上游位姿、工位或通道证据不完整",
    )
    require(
        proof.get("registration") == item.get("registration")
        and ("datum" in extra.get("inquiry", {})) == ("registration" in item),
        "装配基准复验缺失或与预览不同",
    )
    carry = item["request"]
    require(
        carry["pose"]["sha256"] == digest(extra["raw"])
        and carry["source"] == identity(record)
        and result["setting"] == identity(report),
        "边界、工位与定位来源不一致",
    )
    data = {
        "format": "cad-design/passage-1",
        "review": item,
        "saddle": result["receipt"],
        "checks": proof["checks"],
        "channels": proof["channels"],
        "state": "conditional",
        "pending": [*result["pending"], "boundarySurvey", "removalAfterHandoff"],
    }
    final = {**data, "receipt": identity(data)}
    adopted = {
        **carry,
        "design": plan["inputs"],
        "parent": plan["preview"],
        "manual": "",
        "locked": carry["locked"] or bool(carry["manual"]),
    }
    ticket = {
        "format": "cad-design/passage-input-1",
        "record": record,
        "request": adopted,
        "previous": final["receipt"],
    }
    if "registration" in item:
        detail = item["registration"]
        ticket.update(
            format="cad-design/passage-input-2",
            datum={"binding": detail["binding"], "part": detail["part"]},
        )
    saved = encoded({**ticket, "checksum": identity(ticket)})
    require(len(saved) <= 49152, "交接记录超限")
    return {"passage": final, "ticket": saved.decode()}, {
        "passage.json": encoded(final),
        "reopen.json": saved,
    }


def inspect(req, raw, support=None):
    if not 0 < len(raw) <= incoming.MAX_BYTES or digest(raw) != req.pose.sha256:
        raise ValueError("请选择与位姿摘要相符的 STEP 原件")
    source, q = prepare(req, support)
    if req.run and (
        not req.run.confirmed or not req.run.trial or not req.run.grip or q["mode"] != "auto"
    ):
        raise ValueError("未确认在本次许可和夹持条件下复验，或委托仅要求检查")
    rec = incoming.inspect_boundary(raw, q)
    item = rec["review"]
    require(item["boundary"]["sha256"] == req.pose.sha256, "边界摘要不符")
    require(("datum" in q) == ("registration" in item), "缺少装配基准证据")
    design = req.design
    if item["after"]["width"] != q["saddle"]["width"]:
        design = design.model_copy(update={"width": f"{item['after']['width']:g}"})
    a = saddle_plan.plan(req.source, source["previous"], source["first"], source["control"], design)
    require(
        not a["issues"]
        and a["width"] == item["after"]["width"]
        and a["width"] <= q["saddle"]["width"]
        and (not req.locked or a["width"] == q["saddle"]["width"]),
        "改法超出本次试算范围",
    )
    data = {**item, "request": q["request"], "gap": q["gap"], "mode": q["mode"], "candidate": a}
    preview = {**data, "preview": identity(data)}
    locator.current(support, req.pose.base)
    if req.run is None:
        return {**preview, "mesh": rec["mesh"]}
    require(req.run.preview == preview["preview"], "文件、位姿、许可或条件已变，请重新分析")
    if item["advice"] not in {"keep", "resize"} or item["after"]["state"] != "clear":
        raise ValueError("当前方案不能通过装卸核查，请保留原版")
    form = (changes.Exercise if support is None else changes.Project).model_validate(
        {"parent": source["parent"], "record": source["record"], "confirmed": True}
    )
    run = saddle_plan.Run(preview=a["preview"], confirmed=True, trial=True, grip=True)
    model = saddle_plan.Request(source=req.source, design=design, run=run)
    require(attitude.BUSY.acquire(blocking=False), "已有工位复验正在运行，请稍后再试")
    try:
        extra = {"raw": raw, "inquiry": q, "preview": preview}
        return saddle.rebuild(form, support, a, model, passage=extra)
    finally:
        attitude.BUSY.release()
