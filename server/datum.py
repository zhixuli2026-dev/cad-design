"""Datum selection and history. Keep small plane measurements only, never solids or display meshes."""

import json
from collections import OrderedDict
from threading import Lock
from typing import Annotated

from pydantic import Field, model_validator

from . import changes, datum_compare, incoming, locator
from . import registration as fit
from .chain_plan import Input
from .engine import digest, encoded
from .reviews import HEX

Sha = Annotated[str, Field(pattern=HEX)]
Vec = Annotated[list[float], Field(min_length=3, max_length=3)]
_cache: OrderedDict[str, bytes] = OrderedDict()
_history: OrderedDict[str, bytes] = OrderedDict()
_lock = Lock()


class Plane(Input):
    id: int = Field(strict=True, gt=0, le=240)
    n: Vec
    center: Vec
    area: float = Field(gt=0)


class Measured(Input):
    sha256: Sha
    planes: list[Plane] = Field(min_length=1, max_length=24)
    count: int = Field(strict=True, gt=0, le=240)
    bounds: list[float] = Field(min_length=6, max_length=6)
    volume: float = Field(gt=0)
    edges: dict[str, Sha] = Field(max_length=24)

    @model_validator(mode="after")
    def valid(self):
        ids = {str(p.id) for p in self.planes}
        if len(ids) != len(self.planes) or any(
            p.id > self.count or abs(fit.dot(p.n, p.n) - 1) > 1e-7 or max(map(abs, p.center)) > 2000
            for p in self.planes
        ):
            raise ValueError("交接平面量测错误")
        if self.edges and (len(ids) != self.count or set(self.edges) != ids):
            raise ValueError("来件边界不完整")
        return self


class Memo(Input):
    binding: fit.Binding
    part: Measured


class Inspect(Input):
    source: Sha
    pose: incoming.Placement
    reference: Sha | None = None


class Suggest(fit.Selection):
    source: Sha
    basis: Sha


def remember(where, key, data):
    with _lock:
        where[key] = encoded(data)
        where.move_to_end(key)
        while len(where) > 16:
            where.popitem(last=False)


def get(where, key, source):
    with _lock:
        value = where.get(key)
    changes.require(value, "已离开当前基准会话，请重新选件或接手")
    data = json.loads(value)
    changes.require(data["source"] == source, "基准不属于当前定位方案")
    return data


def restore(source, req, entry):
    memo = entry.datum.model_dump(mode="json")
    fit.verify(
        req.source, source["fixed"], memo["part"], entry.datum.binding, req.pose.model_dump()
    )
    token = entry.previous
    remember(_history, token, {"source": req.source, "memo": memo})
    return {"datum": {"reference": token, "selection": memo["binding"]}}


def inspect(req, raw, support=None):
    if not 0 < len(raw) <= incoming.MAX_BYTES or digest(raw) != req.pose.sha256:
        raise ValueError("请重新选择对应的 STEP 文件")
    source = changes.recall(req.source, support)
    version = source["previous"]["plan"]["basis"]["revision"]
    changes.require(req.pose.base == version, "工位版次已变")
    prior = get(_history, req.reference, req.source) if req.reference else None
    native = incoming.inspect_boundary(raw)
    part = native["part"]
    current = datum_compare.compact(part)
    changes.require(current["sha256"] == req.pose.sha256, "来件已改变")
    Measured.model_validate(current)
    fixed = source["fixed"]
    key = fit.basis(req.source, fixed, current)
    history = datum_compare.compare(prior["memo"], part) if prior else None
    locator.current(support, version)
    remember(_cache, key, {"source": req.source, "part": current})
    return {
        "basis": key,
        "fixed": fixed,
        "part": current,
        "history": history,
        "mesh": native["mesh"],
    }


def suggest(req, support=None):
    source = changes.recall(req.source, support)
    changes.require(
        req.seed.base == source["previous"]["plan"]["basis"]["revision"], "工位版次已变"
    )
    part = get(_cache, req.basis, req.source)["part"]
    result = fit.solve(req.source, source["fixed"], part, req)
    changes.require(req.basis == result["basis"], "装配基准已变化")
    return result


def prepare(req, source):
    current = get(_cache, req.alignment.basis, req.source)["part"]
    item = fit.verify(req.source, source["fixed"], current, req.alignment, req.pose.model_dump())
    prior = get(_history, req.reference, req.source)["memo"] if req.reference else None
    return {
        "fixed": source["fixed"],
        "binding": req.alignment.model_dump(mode="json"),
        "expected": item,
        "prior": prior,
        "reference": req.reference,
    }
