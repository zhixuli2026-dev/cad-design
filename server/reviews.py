"""Append-only external STEP trials. The support assembly is never advanced here."""

import json
import re
from threading import Lock
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .engine import digest, encoded
from .incoming import MAX_BYTES, Placement, inspect_part
from .projects import Conflict
from .storage import ObjectUnavailable
from .support import PROJECT

_saving = Lock()
HEX = r"^[a-f0-9]{64}$"


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    seal: str = Field(pattern=HEX)


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: UUID
    proof: str = Field(pattern=HEX)
    title: str = Field(min_length=1, max_length=48)
    source: str = Field(min_length=1, max_length=64)
    issue: str = Field(min_length=1, max_length=32)
    parent: Link | None = None

    @field_validator("title", "source", "issue")
    @classmethod
    def label(cls, value):
        word = value.strip()
        if (
            not word
            or not word.isprintable()
            or re.search(r"[\\/:<>]|(?:sk|mk)-[A-Za-z0-9_-]{16,}", word, re.IGNORECASE)
        ):
            raise ValueError("请填写可读名称、责任来源和版次，不要输入路径或密钥")
        return word


def measures(report):
    return {k: v for k, v in report.items() if k != "mesh"}


def proof(report):
    return digest(encoded(measures(report)))


def read(row):
    raw = bytes(row["snapshot"])
    if digest(raw) != row["seal"]:
        raise ObjectUnavailable("评估记录校验失败，不能使用原结论")
    entry = json.loads(raw)
    req = entry["request"]
    p = req["placement"]
    item = req["metadata"]
    parent = item["parent"]
    if not (
        req["project"] == row["project"] == PROJECT
        and item["operation"] == str(row["id"])
        and p["base"] == row["base"] == entry["report"]["base"]
        and (parent["id"] if parent else None) == (str(row["parent"]) if row["parent"] else None)
        and digest(encoded(req)) == row["request_hash"]
        and item["proof"] == proof(entry["report"])
        and p["sha256"] == entry["object"]["sha256"] == entry["report"]["sha256"]
    ):
        raise ObjectUnavailable("评估与工位、原件或来源不符")
    return entry


def verdict(report):
    fixed = list(report["installed"].values())
    legs = report["segments"]
    if any(r["status"] == "interference" for r in fixed):
        return "安装干涉"
    if any(r["status"] == "interference" for r in legs):
        return "取轴干涉"
    if any(r["status"] == "contact" for r in fixed + legs + report["samples"]):
        return "存在接触"
    if any(not leg["meets"] for leg in legs):
        return "低于目标净空"
    return "公称分离"


def card(row, entry):
    req = entry["request"]
    meta = req["metadata"]
    return {
        "ref": {"id": meta["operation"], "seal": row["seal"]},
        "title": meta["title"],
        "verdict": verdict(entry["report"]),
        "source": meta["source"],
        "issue": meta["issue"],
        "parent": meta["parent"],
        "placement": req["placement"],
        "created": row["created_at"].isoformat(),
        "proof": meta["proof"],
        **({"adjustment": req["adjustment"]} if "adjustment" in req else {}),
    }


def find(db, identity, *, optional=False):
    row = db.execute(
        "SELECT * FROM cad_incoming_reviews WHERE project=%s AND id=%s", (PROJECT, identity)
    ).fetchone()
    if not row and not optional:
        raise Conflict("本项目找不到该评估，请刷新记录")
    return (row, read(row)) if row else None


def original(support, row, entry):
    return support.store.read_review(PROJECT, row["id"], entry["object"], MAX_BYTES)


def parent_entry(db, link):
    if not link:
        return None
    row, entry = find(db, UUID(link["id"]))
    if link["seal"] != row["seal"]:
        raise Conflict("起始评估的依据已变，不能关联")
    return row, entry


def head(db):
    return db.execute("SELECT head FROM cad_projects WHERE id=%s", (PROJECT,)).fetchone()["head"]


def catalog(support, before=None):
    support.ensure()
    with support.connect() as db:
        args = [PROJECT]
        condition = ""
        if before:
            marker = db.execute(
                "SELECT created_at FROM cad_incoming_reviews WHERE project=%s AND id=%s",
                (PROJECT, before),
            ).fetchone()
            if not marker:
                raise Conflict("列表位置已失效，请重新打开评估记录")
            condition = " AND (created_at,id)<(%s,%s)"
            args.extend([marker["created_at"], before])
        rows = db.execute(
            "SELECT * FROM cad_incoming_reviews WHERE project=%s"
            + condition
            + " ORDER BY created_at DESC,id DESC LIMIT 31",
            args,
        ).fetchall()
        items = []
        for row in rows[:30]:
            try:
                items.append(card(row, read(row)))
            except ObjectUnavailable:
                items.append({"broken": True, "id": str(row["id"])})
        return {
            "items": items,
            "next": str(rows[29]["id"]) if len(rows) > 30 else None,
            "head": head(db),
        }


def download(support, identity):
    with support.connect() as db:
        row, entry = find(db, identity)
    return original(support, row, entry)


def reopen(support, identity):
    with support.connect() as db:
        row, entry = find(db, identity)
        parent = parent_entry(db, entry["request"]["metadata"]["parent"])
    placement = Placement.model_validate(entry["request"]["placement"])
    raw = original(support, row, entry)
    report, state = support.incoming_at(placement, raw, historical=True)
    if proof(report) != entry["request"]["metadata"]["proof"]:
        raise Conflict("重算结果与原记录不同，不能复现。请单独核对原件和工位")
    fixed = {}
    trace = entry["request"].get("adjustment")
    if trace and (
        trace.get("neighbors")
        or trace.get("deviation")
        or trace.get("travel")
        or trace.get("sight")
        or trace.get("inspection")
    ):
        from .adjust import restore

        fixed["neighborMeshes"] = restore(support, trace, placement, proof(report))
    comparison = None
    if parent:
        previous, old = parent
        comparison = {"item": card(previous, old), "report": old["report"]}
    with support.connect() as db:
        current = head(db)
    return {
        "item": card(row, entry),
        "state": state,
        "report": report,
        "head": current,
        "comparison": comparison,
        **fixed,
    }


def save(support, placement, raw, meta, *, adjustment=None):
    if digest(raw) != placement.sha256:
        raise ValueError("试放原件与保存输入不同")
    request = {
        "project": PROJECT,
        "metadata": meta.model_dump(mode="json"),
        "placement": placement.model_dump(),
    }
    if adjustment is not None:
        request["adjustment"] = adjustment
    signature = digest(encoded(request))

    def replay(pair):
        existing, data = pair
        if existing["request_hash"] != signature:
            raise Conflict("同一保存请求的原件、位姿或来源不一致")
        original(support, existing, data)
        return {"item": card(existing, data), "replayed": True}

    # Serialize explicit saves in this process, then arbitrate across processes on
    # the project row. No project lock is held while OCCT is running.
    with _saving:
        with support.connect() as db:
            if prior := find(db, meta.operation, optional=True):
                return replay(prior)
            parent = parent_entry(db, request["metadata"]["parent"])
        if parent:
            original(support, *parent)
        report = support.inspect_incoming(placement, raw)
        if proof(report) != meta.proof:
            raise Conflict("原件、位姿、工位或分析结果已变化，请重新检查再保存")
        with support.connect() as db:
            support._head(db, PROJECT, placement.base)
            if prior := find(db, meta.operation, optional=True):
                return replay(prior)
            parent_entry(db, request["metadata"]["parent"])
            for neighbor in (adjustment or {}).get("neighbors", []):
                original(support, *parent_entry(db, neighbor["item"]["ref"]))
            obj = support.store.save_review(PROJECT, meta.operation, raw)
            snapshot = encoded({"request": request, "object": obj, "report": measures(report)})
            row = db.execute(
                """INSERT INTO cad_incoming_reviews
                (project,id,base,parent,request_hash,snapshot,seal)
                VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    PROJECT,
                    meta.operation,
                    placement.base,
                    meta.parent.id if meta.parent else None,
                    signature,
                    snapshot,
                    digest(snapshot),
                ),
            ).fetchone()
            return {"item": card(row, read(row)), "replayed": False}


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: Link
    after: Link
    base: int = Field(gt=0, lt=2**31, strict=True)
    reference: Literal["before", "after"]
    sameDatum: bool = Field(strict=True)


def comparison_inputs(support, req, *, historical=False):
    if not req.sameDatum:
        raise ValueError("请先核对两件的局部原点和坐标轴是否一致")
    if req.before.id == req.after.id:
        raise ValueError("请选择两条不同的评估记录")
    spec = req.model_dump(mode="json")

    def pair():
        with support.connect() as db:
            if not historical:
                support._head(db, PROJECT, req.base)
            return [parent_entry(db, spec[k]) for k in ("before", "after")]

    old, new = pair()
    first, second = card(*old), card(*new)
    a, b = original(support, *old), original(support, *new)
    position = first["placement"] if req.reference == "before" else second["placement"]
    pose = Placement.model_validate({**position, "base": req.base, "sha256": digest(a)})
    seat, station, state = support.incoming_resources(req.base, historical=historical)
    return spec, first, second, a, b, pose, seat, station, state, pair


def compare(support, req):
    spec, first, second, a, b, pose, seat, station, state, pair = comparison_inputs(support, req)
    result = inspect_part(pose, a, seat, station, other=b, comparison=spec)
    if (
        result["before"]["sha256"] != first["placement"]["sha256"]
        or result["after"]["sha256"] != second["placement"]["sha256"]
    ):
        raise Conflict("比对的原件摘要已改变")
    pair()
    return {
        "before": first,
        "after": second,
        "reference": req.reference,
        "state": state,
        "result": result,
    }
