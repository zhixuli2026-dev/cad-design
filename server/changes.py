"""Replay a typed chain of engineering changes from the current station, never from uploaded CAD."""

import json
from collections import OrderedDict
from io import BytesIO
from threading import Lock
from zipfile import ZipFile

from pydantic import Field

from . import (
    attitude,
    chain_plan,
    change_plan,
    joint_plan,
    locator,
    locator_model,
    locator_plan,
    performance,
    practice,
    reviews,
)
from .engine import VERSION, digest, encoded
from .projects import Conflict

# Only compact inputs and scalar plan facts, no geometry, archives or cached permission.
_RECENT: OrderedDict[str, bytes] = OrderedDict()
_LOCK = Lock()


class Session(chain_plan.Input):
    source: str = Field(pattern=reviews.HEX)
    setup: locator_plan.Setup
    receipt: str = Field(pattern=reviews.HEX)


class Open(chain_plan.Input):
    record: change_plan.Record | Session
    confirmed: bool = Field(strict=True)


class Exercise(Open):
    parent: practice.Check


class Project(Open):
    parent: joint_plan.Export


def require(value, message):
    if not value:
        raise Conflict(message)


def identity(data):
    return digest(encoded(data))


def origin(support):
    return "practice" if support is None else "project"


def parent_request(form, support):
    mode = origin(support)
    item = form.record
    if isinstance(item, Session):
        args, _ = locator_plan.recall(item.source, mode)
        require(args["parent"] == form.parent.model_dump(mode="json"), "原连接与当前分支不一致")
        choice = change_plan.Choice(
            brief=args["brief"],
            choice=args["run"]["key"],
            preview=args["run"]["preview"],
            expected=item.source,
        )
    else:
        require(
            item.origin == mode and item.scope == identity(form.parent.model_dump(mode="json")),
            "请在原工位和原连接下接手",
        )
        choice = item.decision
    request = (performance.Exercise if support is None else performance.Project)(
        parent=form.parent,
        brief=choice.brief,
        run=performance.Decision(
            key=choice.choice,
            confirmed=True,
            trial=True,
            expected=choice.expected,
            preview=choice.preview,
        ),
    )
    return request, choice


def fingerprints(files, blocks):
    results = {}
    for key in ("base", "carrier", "block"):
        source = blocks if key == "block" else files
        with ZipFile(BytesIO(source[key + ".sc"])) as archive:
            document = identity(json.loads(archive.read("document.json")))
        results[key] = {"document": document, "step": digest(source[key + ".step"])}
    return results


def seal(report, change, record, previous, files, old_blocks, blocks):
    require(
        report["state"] == "conditional" and not report["issues"],
        "变更后的定位、测量或退出条件未通过",
    )
    gaps = change_plan.clearance(report, change["control"]["gap"])
    before = fingerprints(files, old_blocks)
    after = fingerprints(files, blocks)
    modified = change["outcome"] == "reshape"
    moved = change["outcome"] == "move"
    for k in ("block", "carrier", "base"):
        for part in ("document", "step"):
            require(
                (before[k][part] != after[k][part]) == (k == "block" and modified),
                "实际改件超出本次变更范围",
            )
    for k in ("carrier", "base", "setting0", "setting1"):
        require(
            (previous["transforms"][k] != report["transforms"][k])
            == (k.startswith("setting") and moved),
            "实例位置变化与委托不符",
        )
    delta = {
        "index": len(record.updates) + 1,
        "parent": identity(record.model_dump(mode="json")),
        "fromReceipt": previous["receipt"],
        "action": change["action"],
        "outcome": change["outcome"],
        "effects": change["effects"],
        "control": change["control"],
        "gaps": gaps,
        "room": round(min(gaps) - locator_plan.Z_TOL, 7),
        "before": before,
        "after": after,
        "oldLand": previous["plan"]["land"],
        "oldSpacing": previous["plan"]["spacing"],
        "oldVolume": previous["proof"]["volume"],
    }
    content = {k: v for k, v in report.items() if k != "receipt"}
    content["revision"] = delta
    return {**content, "receipt": identity(content)}


class Replay:
    """All native data is built inside this confirmation and discarded afterwards."""

    def __init__(self, form, support, *, saddle=None, guide=None):
        parent, choice = parent_request(form, support)
        item = form.record
        if item.setup.permission != "removable" or not item.setup.authority:
            raise ValueError("没有可拆定位试算许可")
        result, (_, ctx, files) = performance.calculate(parent, support, with_context=True)
        require(
            result["sha256"] == choice.expected and result["study"]["state"] == "pass",
            "原性能委托不再成立",
        )
        plan = locator_plan.plan(locator_plan.basis(result, ctx), item.setup)
        require(not plan["blocks"] and not plan["issues"], "原定位条件不完整或不再成立")
        self.result, self.ctx, self.files = result, ctx, files
        self.blocks = locator_model.build(plan["step"], plan["land"])
        self.first = {"spacing": plan["spacing"], "land": plan["land"]}
        updates = [] if isinstance(item, Session) else item.updates
        self.datums = {}
        self.sockets = {}
        self.report, self.meshes = locator.measure(
            plan,
            True,
            result,
            ctx,
            files,
            self.blocks,
            datums=self.datums,
            sockets=self.sockets,
            guide=None if updates else guide,
            saddle=None if updates else saddle,
        )
        require(self.report["state"] == "conditional", "旧定位方案未通过当前复验")
        self.control = change_plan.constraints()
        change_plan.clearance(self.report, 0)
        checksum = identity(self.report)
        if isinstance(item, Session):
            require(item.receipt == self.report["receipt"], "定位记录与当前结果不同")
            self.record = change_plan.Record(
                format="cad-design/change-1",
                origin=origin(support),
                scope=result["scope"],
                decision=choice,
                setup=item.setup,
                first=checksum,
                updates=[],
            )
        else:
            require(checksum == item.first, "原始定位文件与复验结果不同")
            self.record = item.model_copy(update={"updates": []})
            for index, step in enumerate(updates):
                last = index + 1 == len(updates)
                self.apply(
                    step.action, saddle=saddle if last else None, guide=guide if last else None
                )
                require(identity(self.report) == step.checksum, "历史变更与实体不符，请取回原记录")
        locator.current(support, ctx[0].base)

    def apply(self, action, *, saddle=None, guide=None):
        change = change_plan.propose(self.report, self.control, action)
        require(change["outcome"] != "stop", "原设计受到锁定或上游条件限制")
        blocks = self.blocks
        plan = change["plan"]
        if change["outcome"] == "reshape":
            native, step = locator_model.change(self.blocks["block.sc"], plan["land"])
            blocks = {**self.blocks, "block.sc": native, "block.step": step}
        # Even if the nominal shape stays the same, check the current station and withdrawal.
        report, meshes = locator.measure(
            plan, True, self.result, self.ctx, self.files, blocks, saddle=saddle, guide=guide
        )
        updated = seal(report, change, self.record, self.report, self.files, self.blocks, blocks)
        new = change_plan.Change(action=action, checksum=identity(updated))
        self.record = self.record.model_copy(update={"updates": [*self.record.updates, new]})
        self.control = change["control"]
        self.report, self.meshes, self.blocks = updated, meshes, blocks

    def save(self, parent, support, *, deliver):
        ticket = self.record.model_dump(mode="json")
        key = identity(ticket)
        report = self.report
        response = {
            "source": key,
            "record": encoded(ticket).decode(),
            "report": {**report, "meshes": self.meshes},
            "control": self.control,
            "initial": self.result["study"]["meshes"],
        }
        if deliver:
            response["report"].update(
                locator.package(report, self.files, self.blocks, self.result, handover=ticket)
            )
        locator.current(support, self.ctx[0].base)
        snapshot = {
            "parent": parent.model_dump(mode="json"),
            "record": ticket,
            "first": self.first,
            "previous": {"plan": report["plan"], "receipt": report["receipt"]},
            "fixed": self.datums,
            "sockets": self.sockets,
            "control": self.control,
        }
        with _LOCK:
            _RECENT[key] = encoded(snapshot)
            _RECENT.move_to_end(key)
            while len(_RECENT) > 16:
                _RECENT.popitem(last=False)
        return response


def start(form, support=None):
    if not form.confirmed:
        raise ValueError("请先确认按原委托复验定位记录")
    if not attitude.BUSY.acquire(blocking=False):
        raise Conflict("已有工位复验正在运行，请稍后再试")
    try:
        return Replay(form, support).save(form.parent, support, deliver=False)
    finally:
        attitude.BUSY.release()


def recall(source, support):
    with _LOCK:
        snapshot = _RECENT.get(source)
    require(snapshot, "接手记录已失效，请重新打开并复验")
    data = json.loads(snapshot)
    prev = data["previous"]
    b = prev["plan"]["basis"]
    require(b["origin"] == origin(support) and b["engine"] == VERSION, "请在原工位重新复验")
    if support is None:
        practice.load(data["parent"]["source"])
    locator.current(support, b["revision"])
    return data


def change(req, support=None):
    data = recall(req.source, support)
    require(
        len(data["record"]["updates"]) < change_plan.MAX_CHANGES,
        "本试算最多保留八次变更，当前版只读",
    )
    prev = data["previous"]
    plan = change_plan.preview(req.source, prev, data["control"], req.action)
    if req.run is None:
        return plan
    require(req.run.preview == plan["preview"], "变更条件已变，请重新分析影响")
    if not req.run.confirmed or not req.run.preload or not req.run.trial or plan["issues"]:
        raise ValueError("请解决变更阻碍并确认试算与压靠条件")
    form = (Exercise if support is None else Project).model_validate(
        {"parent": data["parent"], "confirmed": True, "record": data["record"]}
    )
    if not attitude.BUSY.acquire(blocking=False):
        raise Conflict("已有工位复验正在运行，请稍后再试")
    try:
        replay = Replay(form, support)
        require(
            change_plan.preview(req.source, replay.report, replay.control, req.action) == plan,
            "上游定位依据已变化",
        )
        replay.apply(req.action)
        return replay.save(form.parent, support, deliver=True)
    finally:
        attitude.BUSY.release()
