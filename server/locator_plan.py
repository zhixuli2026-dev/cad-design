"""Bounded two-land setting against an existing right-hand datum, mm and degrees."""

import json
import re
from collections import OrderedDict
from decimal import Decimal
from math import atan, cos, degrees, floor
from threading import Lock
from typing import Literal

from pydantic import Field

from . import chain_plan, reviews
from .engine import VERSION, digest, encoded
from .projects import Conflict

# Only immutable requests and scalar context. Never cache geometry verdicts for execution.
_RECENT: OrderedDict[str, bytes] = OrderedDict()
_LOCK = Lock()
WIDTH = 4
Y_TOL = 0.1
Z_TOL = 0.1
RELEASE = 8
EDGE = 0.5
SCALE = 10000


class Setup(chain_plan.Input):
    permission: Literal["review", "removable", "modify"] = "review"
    authority: str = Field(default="", max_length=64)
    source: str = Field(default="", max_length=64)
    method: Literal["stock", "matched"] = "stock"
    space: str = Field(default="", max_length=8)
    transfer: str = Field(default="", max_length=8)
    grind: str = Field(default="", max_length=8)
    seat: str = Field(default="", max_length=8)
    shift: str = Field(default="", max_length=8)
    spacing: str = Field(default="", max_length=8)
    land: str = Field(default="6", max_length=8)


class Verify(chain_plan.Input):
    preview: str = Field(pattern=reviews.HEX)
    confirmed: bool = Field(strict=True)
    preload: bool = Field(strict=True)
    trial: bool = Field(strict=True)


class Request(chain_plan.Input):
    source: str = Field(pattern=reviews.HEX)
    setup: Setup
    run: Verify | None = None


def basis(result, ctx):
    pose, _, _, _, _, spec = ctx
    j, v, a = spec["joint"], spec["values"], spec["inputs"]
    r = result["study"]
    return {
        "engine": VERSION,
        "origin": r["origin"],
        "revision": r["revision"],
        "authority": j["digest"],
        "selection": json.loads(result["record"])["choice"],
        "decision": result["sha256"],
        "parent": r["parent"],
        "held": r["receipt"],
        "x": r["limits"]["x"],
        "yaw": r["limits"]["angle"],
        "axis": j["axis"],
        "pitch": j["pitch"],
        "span": j["span"],
        "driver": j.get("driver", 16),
        "radial": j["radial"],
        "base": round(36 + v["extra"], 6),
        "skin": round(pose.x + 6 + v["wall"], 6),
        "stock": round(a["base"] + a["wall"], 6),
        "ySpread": r["proof"]["bounds"]["ySpread"],
        "codes": [row["code"] for row in r["proof"]["points"]],
    }


def remember(request, result, ctx):
    if result["study"]["state"] != "pass":
        return
    item = basis(result, ctx)
    args = request.model_dump(mode="json")
    args["run"]["expected"] = item["decision"]
    key = item["decision"]
    raw = encoded({"request": args, "basis": item})
    with _LOCK:
        _RECENT[key] = raw
        _RECENT.move_to_end(key)
        while len(_RECENT) > 16:
            _RECENT.popitem(last=False)


def recall(key, origin):
    with _LOCK:
        raw = _RECENT.get(key)
    if not raw:
        raise Conflict("请先在该工位重开性能记录并复验原选案")
    data = json.loads(raw)
    if data["basis"]["origin"] != origin or data["basis"]["engine"] != VERSION:
        raise Conflict("来源或内核不符，请回原工位复验")
    return data["request"], data["basis"]


def number(s, lo, hi, places=4):
    if (
        not re.fullmatch(rf"[0-9]{{1,2}}(?:\.[0-9]{{1,{places}}})?", s)
        or not lo <= Decimal(s) <= hi
    ):
        raise ValueError(f"输入范围 {lo} 至 {hi} mm，最多 {places} 位小数")
    return float(s)


def limits(b, spacing, error):
    # The world-X residual at contact y is affine in y. The two contacts
    # straddle y=0 even at the inner edges, so their interpolated residual
    # is bounded by the same error, not twice that error.
    effective = spacing - WIDTH - 2 * Y_TOL
    angle = atan(2 * error / effective)
    x = error + abs(b["skin"] - b["axis"]) * (1 / cos(angle) - 1)
    return {
        "effective": effective,
        "x": x,
        "yaw": degrees(angle),
        "ok": x <= b["x"] + 1e-12 and degrees(angle) <= b["yaw"] + 1e-12,
    }


def capacity(b, spacing):
    lo, hi = 0, round(b["x"] * SCALE) + 1
    while lo + 1 < hi:
        n = (lo + hi) // 2
        if limits(b, spacing, n / SCALE)["ok"]:
            lo = n
        else:
            hi = n
    return lo / SCALE


def minimum(b, error):
    # First admissible 0.1 mm centre spacing, capped by this station family.
    lo, hi = 79, 321
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if limits(b, mid / 10, error)["ok"]:
            hi = mid
        else:
            lo = mid
    return hi / 10 if hi <= 320 else None


def plan(b, o):
    for v in (o.authority, o.source):
        if v:
            reviews.Save.label(v)
    land = number(o.land, 4, 10, 1)
    space = number(o.space, 0, 99, 2) if o.space else None
    clear = []
    for name in ("transfer", "grind", "seat", "shift"):
        s = getattr(o, name)
        if s:
            number(s, 0, 1)
        if (name != "transfer" or o.method == "matched") and not s:
            clear.append(name)
    span = min(48, b["span"] - 2 * b["ySpread"])
    max_distance = floor((span - WIDTH - 2 * (EDGE + Y_TOL)) * 10) / 10
    spacing = number(o.spacing, 8, 32, 1) if o.spacing else max(8, min(32, max_distance))
    step = round(b["skin"] - b["base"], 6)
    if not 0.5 <= step <= 10:
        raise ValueError("侧面台阶超出本系列范围，请重新选择基准")
    budget = (
        None
        if clear
        else round(
            (float(o.transfer) if o.method == "matched" else b["stock"])
            + sum(float(getattr(o, k)) for k in ("grind", "seat", "shift")),
            6,
        )
    )
    required = round(b["skin"] + 6 + RELEASE + b["stock"] + 0.2, 6)
    blocks = []
    if o.permission != "removable":
        blocks.append("upstream" if o.permission == "modify" else "readonly")
    if not o.authority:
        blocks.append("authority")
    if space is None or space < required:
        blocks.append("access")
    issues = []
    if not o.source:
        issues.append("source")
    if clear:
        issues.append("unknown")
    if spacing > max_distance:
        issues.append("edge")
    if land + Z_TOL >= 8:
        issues.append("land")
    bound = None if budget is None else limits(b, spacing, budget)
    if bound and not bound["ok"]:
        issues.append("capacity")
    status = "hold" if blocks or issues else "keep" if b["selection"] == "keep" else "pair"
    data = {
        "format": "cad-design/setting-1",
        "basis": b,
        "setup": o.model_dump(),
        "width": WIDTH,
        "edge": EDGE,
        "yTol": Y_TOL,
        "zTol": Z_TOL,
        "step": step,
        "land": land,
        "spacing": spacing,
        "maxSpacing": max_distance,
        "minSpacing": None if budget is None else minimum(b, budget),
        "capacity": capacity(b, spacing),
        "budget": budget,
        "bound": bound,
        "rawBound": limits(b, spacing, b["stock"]),
        "space": required,
        "release": RELEASE,
        "blocks": blocks,
        "issues": issues,
        "missing": clear,
        "advice": status,
        "origins": [[b["base"], sign * spacing / 2 + WIDTH / 2, 22] for sign in (-1, 1)],
    }
    return {**data, "preview": digest(encoded(data))}
