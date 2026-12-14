"""Temporary setup trial. A pin only borrows a single empty fastener position."""

from collections import OrderedDict
from typing import Literal

from pydantic import Field

from . import attitude, change_plan, changes, datum, incoming, locator
from . import guide_plan as gp
from .engine import digest, encoded

_catalog = OrderedDict()
_history = OrderedDict()


class Inspect(gp.Part):
    reference: gp.Sha | None = None


class Ticket(gp.Data):
    format: Literal["cad-design/guide-input-1"]
    record: change_plan.Record
    request: gp.Task
    shape: list[gp.Positive] = Field(min_length=7, max_length=7)
    previous: gp.Sha
    checksum: gp.Sha


def file_ok(req, raw):
    if not 0 < len(raw) <= incoming.MAX_BYTES or digest(raw) != req.sha256:
        raise ValueError("请重新选择与摘要对应的来件")


def inspect(req, raw, support=None):
    file_ok(req, raw)
    state = changes.recall(req.source, support)
    prior = datum.get(_history, req.reference, req.source) if req.reference else None
    data = incoming.inspect_boundary(raw, guide={"sha256": req.sha256})
    locator.current(support, state["previous"]["plan"]["basis"]["revision"])
    key = changes.identity([req.source, req.sha256])
    datum.remember(_catalog, key, {"source": req.source, "tool": data["tool"]})
    return {
        "tool": data["tool"],
        "mesh": data["mesh"],
        "fixed": state["sockets"],
        "history": gp.correspondence(prior, data["tool"]),
    }


def solve(req, support=None):
    state = changes.recall(req.source, support)
    key = changes.identity([req.source, req.sha256])
    tool = datum.get(_catalog, key, req.source)["tool"]
    return gp.place(state["sockets"], tool, req.links.model_dump())


def reopen(form, support=None):
    if not form.confirmed:
        raise ValueError("请先确认工位复验")
    record = Ticket.model_validate_json(form.ticket)
    payload = record.model_dump(mode="json", exclude={"checksum"})
    req = record.request
    changes.require(
        changes.identity(payload) == record.checksum
        and changes.identity(payload["record"]) == req.source,
        "导向销输入记录已变化",
    )
    args = (changes.Exercise if support is None else changes.Project)(
        parent=form.parent, record=record.record, confirmed=True
    )
    start = changes.start(args, support)
    changes.require(start["source"] == req.source, "上游记录已改变")
    token = record.checksum
    datum.remember(
        _history,
        token,
        {
            "source": req.source,
            "sha256": req.sha256,
            "shape": record.shape,
            "links": payload["request"]["links"],
        },
    )
    return {
        "session": start,
        "request": payload["request"],
        "reference": token,
        "previous": record.previous,
    }


def evaluate(req, raw, support=None):
    file_ok(req, raw)
    state = changes.recall(req.source, support)
    task = req.model_dump(mode="json", exclude={"run"})
    query = {"fixed": state["sockets"], "task": task}
    data = incoming.inspect_boundary(raw, guide=query)
    review = data["review"]
    version = state["previous"]["plan"]["basis"]["revision"]
    locator.current(support, version)
    if req.run is None:
        return {k: v for k, v in data.items() if k != "basis"}
    changes.require(req.run.preview == review["preview"], "请按当前原件与条件重新预览")
    if not (
        req.run.confirmed
        and req.run.trial
        and req.run.remove
        and req.phase == "temporary"
        and review["state"] in ("keep", "manual", "trim")
        and not review["after"]["issues"]
    ):
        raise ValueError("需明确临时借孔、复核限制并确认紧固前撤销临时件")
    args = (changes.Exercise if support is None else changes.Project).model_validate(
        {"parent": state["parent"], "record": state["record"], "confirmed": True}
    )
    if not attitude.BUSY.acquire(blocking=False):
        raise changes.Conflict("已有工位复验在运行")
    try:
        work = {"raw": raw, "spec": {**query, "preview": review["preview"]}}
        fresh = changes.Replay(args, support, guide=work)
        proof = work["proof"]
        codes = set(fresh.report["plan"]["basis"]["codes"])
        checks = proof["checks"]
        removed = set(proof["omittedDuringSetup"])
        original = set(fresh.report["proof"]["placements"][0]["checks"]) | {
            "carrier",
            "setting0",
            "setting1",
        }
        changes.require(
            fresh.report["receipt"] == state["previous"]["receipt"]
            and fresh.sockets == state["sockets"]
            and fresh.record.model_dump(mode="json") == state["record"]
            and proof["step"] == digest(work["step"])
            and proof["preview"] == review["preview"]
            and removed in ({"shank0", "driver0"}, {"shank1", "driver1"})
            and set(checks) == {"sweep", "beam"}
            and set(checks["beam"]) == original
            and set(checks["sweep"]) == original - removed
            and all(v["safe"] for row in checks.values() for v in row.values())
            and set(proof["channels"]) == codes
            and all(
                set(row) == {"sweep", "beam"} and all(v["safe"] for v in row.values())
                for row in proof["channels"].values()
            ),
            "定位依据、通道或试配证据不完整",
        )
        report = {
            "format": "cad-design/guide-1",
            "state": "conditional",
            "review": review,
            "proof": proof,
            "confirmation": req.run.model_dump(mode="json"),
            "setting": fresh.report["receipt"],
            "pending": [
                *fresh.report["pending"],
                "emptyBeforeFastening",
                "removeBeforeFastening",
                "shaftFormAndFinish",
                "clockRetention",
                "toolForce",
                "actualSweepAndGrip",
            ],
        }
        report["receipt"] = changes.identity(report)
        ticket = {
            "format": "cad-design/guide-input-1",
            "record": state["record"],
            "request": task,
            "shape": review["shape"],
            "previous": report["receipt"],
        }
        ticket["checksum"] = changes.identity(ticket)
        Ticket.model_validate_json(encoded(ticket))
        members = {
            **fresh.blocks,
            "guide.step": work["step"],
            "guide.json": encoded(report),
            "reopen.json": encoded(ticket),
        }
        delivery = locator.package(
            fresh.report, fresh.files, members, fresh.result, handover=state["record"]
        )
        locator.current(support, version)
        return {"report": report, "ticket": encoded(ticket).decode(), **delivery}
    finally:
        attitude.BUSY.release()
