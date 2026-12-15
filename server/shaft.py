"""Finite turned lands in the M12 frame. The STEP reader owns the geometry."""

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from math import sqrt
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import chain_plan, changeover, datum, incoming, practice
from .engine import digest, encoded
from .projects import Conflict

ROOT = Path(__file__).with_name("studies")
PINS = {
    "shaft-20-translated.step": "d624816633b6b518c2425ed01c29b218e1fb4eb01889476cbb101acc3db986ad",
    "shaft-32-translated.step": "571e724e806fd9a59972ef4fb2e55cd8334b55bc98126c59e6eb96f7767f3ca8",
    "shaft-20-groove.step": "812047b05927b17e7f28dd426adb85aac791ab6aa723babd08477f933d5cdb14",
    "shaft-20-narrow.step": "fbb4b92657589c03b8f831aacf69eaaed1f4617339e143e47c69e51d1acf6171",
    "shaft-20-revision.step": "6d5623c5df8092f1623451d6045070f4d329e067707d0c19b6efcb9b020e04c1",
    "shaft-20-shoulder.step": "24d5d638105a6ca2d275b50e3aca655b0b2990e75a093bd43198595fd9282d7f",
    "shaft-32-groove.step": "375190ec14c7256b9c7a173825ffa5698fe5e41b26b60cff153168351cd5a6b0",
    "shaft-32-narrow.step": "dc8d7f257a04271f8b45964e0978e491aed73566e8753fe932a2cbaa65fe5d2d",
    "shaft-32-revision.step": "2eb55a35aacdfa1cb8ff7396d436aad1ecc2b8d41fe6935b39b4e865cb05325c",
    "shaft-32-shoulder.step": "f42acf5a25b03ae6d639b7394e55036099a3c5fc675420362a2bdffea81ae91c",
}
Example = Literal["groove", "revision", "shoulder", "narrow"]
CATALOG = OrderedDict()
FORMAT = "cad-design/M12-lands-1"
RESERVE = 0.5  # axial edge allowance for the exercise, mm
STROKE = 8.0  # assumed either side of the centred position
EPS = 1e-6


# A local replacement is never a new globally available shaft. Solvers working on
# one request share extracted dimensions only until its outermost operation exits.
_private = ContextVar("workpiece_catalog", default=None)


@contextmanager
def record_session(entries=None):
    # A streamed inspection resumes the same private catalog across worker calls.
    if entries is None and _private.get() is not None:
        yield
        return
    token = _private.set(OrderedDict() if entries is None else entries)
    try:
        yield
    finally:
        _private.reset(token)


def catalog(req):
    current = _private.get()
    return current if current is not None and req.sha256 not in PINS.values() else CATALOG


class Read(chain_plan.Input):
    source: datum.Sha
    sha256: datum.Sha
    diameter: Literal[20, 32]


class Trial(Read):
    basis: datum.Sha
    target: datum.Sha | None
    datumKey: datum.Sha | None
    offset: float = Field(strict=True, ge=-STROKE, le=STROKE)
    pitch: Literal[21, 22]
    microns: Literal[30, 32]
    screen: bool = Field(strict=True)
    mode: Literal["extend", "shift"]
    delta: float = Field(strict=True, ge=0, le=7)


def example(diameter, label):
    name = f"shaft-{diameter}-{label}.step"
    if name not in PINS:
        raise ValueError("样件不存在")
    try:
        content = (ROOT / name).read_bytes()
    except OSError as exc:
        raise Conflict("缺少阶梯轴样件") from exc
    if digest(content) != PINS[name]:
        raise Conflict("阶梯轴样件版本不一致")
    return content


def inspect(req, raw):
    practice.load(req.source)
    if not 0 < len(raw) <= incoming.MAX_BYTES or req.sha256 != digest(raw):
        raise Conflict("原件摘要已变，请重读阶梯轴")
    data = incoming.inspect_boundary(raw, shaft={"sha256": req.sha256, "diameter": req.diameter})
    return identify(req, data)


def discover(raw):
    """Match a new workpiece to a supported seat in one bounded reader run."""
    practice.load(practice.SOURCE)
    if not 0 < len(raw) <= incoming.MAX_BYTES:
        raise ValueError("需要一份非空阶梯轴 STEP，最大 2 MiB")
    identity = digest(raw)
    data = incoming.inspect_boundary(raw, shaft={"sha256": identity, "diameter": None})
    diameters = {l["diameter"] for l in data["part"]["lands"]}
    d = 32 if 32 in diameters else 20
    if d not in diameters or max(diameters) > d + 2:
        raise ValueError("没有与本工位精确匹配的 Ø20 或 Ø32 测量段")
    return identify(Read(source=practice.SOURCE, sha256=identity, diameter=d), data)


def identify(req, data):
    part = data["part"]
    basis = digest(encoded([FORMAT, req.model_dump(), part]))
    for kind in ["lands", "planes"]:
        for i, item in enumerate(part[kind], 1):
            item["key"] = digest(encoded([basis, kind, i, item]))
            item["name"] = ("L" if kind == "lands" else "F") + str(i)
    summary = {**req.model_dump(), "basis": basis, "part": part}
    datum.remember(catalog(req), basis, summary)
    return {**summary, "mesh": data["mesh"]}


def selected(items, key):
    if key is None:
        return None
    match = next((item for item in items if item["key"] == key), None)
    if not match:
        raise Conflict("目标面不属于当前版本，请重新点选")
    return match


def contact(lands, d, offset):
    contacts = []
    fouls = []
    touches = []
    for s in lands:
        lo = max(-14, s["low"] + offset)
        hi = min(14, s["high"] + offset)
        if hi < lo - EPS:
            continue
        r = {"name": s["name"], "span": [lo, hi]}
        if s["diameter"] > d + EPS:
            (fouls if hi - lo > EPS else touches).append(r)
        elif abs(s["diameter"] - d) <= EPS and hi - lo > EPS:
            contacts.append(r)
    section = any(a["span"][0] < -EPS and a["span"][1] > EPS for a in contacts)
    state = (
        "interference"
        if fouls
        else "edge"
        if touches
        else "floating"
        if not contacts
        else "seated"
        if section
        else "unsupported"
    )
    return {"state": state, "contacts": contacts, "intersections": fouls, "touches": touches}


def band(lands, goal, station):
    # Each interval solves the same assembly offset. Positive Y moves the
    # workpiece, so the ray coordinate in the centred part decreases.
    if not goal:
        return {"reason": "select", "interval": None}
    d = station["cut"]["d"]
    if abs(goal["diameter"] - d) > EPS:
        return {"reason": "diameter", "interval": None}
    rays = station["rays"]
    lo = max(r["origin"][1] - goal["high"] + RESERVE for r in rays)
    hi = min(r["origin"][1] - goal["low"] - RESERVE for r in rays)
    bounds = {"beam": [lo, hi]}
    if hi < lo - EPS:
        return {**bounds, "reason": "short", "interval": None}
    lo, hi = max(-STROKE, lo), min(STROKE, hi)
    if hi < lo - EPS:
        return {**bounds, "reason": "travel", "interval": None}
    for s in lands:
        if s["diameter"] <= d + EPS:
            continue
        # A larger shoulder must stay beyond the +/-14 seat span.
        # Since Y=0 is on the selected land the shoulder side is fixed.
        if s["high"] <= goal["low"] + EPS:
            hi = min(hi, -14 - RESERVE - s["high"])
        else:
            lo = max(lo, 14 + RESERVE - s["low"])
    if hi < lo - EPS:
        return {**bounds, "reason": "support", "interval": None}
    if hi - lo <= EPS:
        return {**bounds, "reason": "edge", "interval": None}
    return {**bounds, "reason": "possible", "interval": [lo, hi]}


def trace(row, lands, goal, offset, z):
    x, y, h = row["origin"]
    loc = y - offset
    hit = [s for s in lands if s["low"] - EPS <= loc <= s["high"] + EPS]
    margin = min(loc - goal["low"], goal["high"] - loc) if goal else None
    result = {k: row[k] for k in ("code", "origin", "window", "trial", "band")}
    result.update(edgeMargin=margin, point=None, length=None, face=None, name=None, range=None)
    if row["hit"] == "screen":
        return {**result, "hit": "screen", "point": row["point"], "length": row["length"]}
    if not hit:
        return {**result, "hit": "miss"}
    first = max(hit, key=lambda s: s["diameter"])
    # Coplanar shoulder: the silhouette distance is useful, but attributing
    # this point to a lateral face would assert unearned coverage.
    boundary = len(hit) > 1 or min(loc - first["low"], first["high"] - loc) <= EPS
    radius = first["diameter"] / 2
    if radius <= abs(h - z) + EPS:
        raise Conflict("圆柱超出可证明的命中范围")
    at = sqrt(radius**2 - (h - z) ** 2)
    length = x - at
    result.update(point=[at, y, h], length=length)
    if boundary:
        return {**result, "hit": "edge"}
    state = (
        "unassigned"
        if goal is None
        else "other"
        if first["key"] != goal["key"]
        else "reserve"
        if margin < RESERVE - EPS
        else "target"
    )
    return {
        **result,
        "hit": state,
        "name": first["name"],
        "face": first["face"],
        "diameter": first["diameter"],
        "range": changeover.verdict(length, length, *row["trial"]),
    }


def evaluate(req):
    info = datum.get(catalog(req), req.basis, req.source)
    if info["sha256"] != req.sha256 or info["diameter"] != req.diameter:
        raise Conflict("当前规格或来件已经改变，请重读")
    part = info["part"]
    lands = part["lands"]
    goal = selected(lands, req.target)
    ref = selected(part["planes"], req.datumKey)
    if ref and ref["side"] == "shoulder":
        raise ValueError("本次只允许选外端面作为轴向基准")
    base = changeover.Study(
        **req.model_dump(include=set(changeover.Study.model_fields)), axial="proxy72"
    )
    fixed = changeover.evaluate(base)
    station = fixed["trial"]
    z = station["centerZ"]
    travel = band(lands, goal, station)
    limits = travel["interval"]
    travel["datumRange"] = [v + ref["at"] for v in limits] if limits and ref else None
    blockers = []
    if req.screen:
        blockers.append("screen")
    if not station["inWindow"]:
        blockers.append("range")
    if not station["cut"]["ok"]:
        blockers.append("height")
    # A suggestion centres the feasible interval for robustness. Prevent
    # a placement-only recommendation if another known failure survives.
    inside = bool(limits and limits[0] - EPS <= req.offset <= limits[1] + EPS)
    suggest = None
    if limits and not inside and not blockers:
        suggest = round(sum(limits) / 2, 7)
    support = contact(lands, req.diameter, req.offset)
    rays = [trace(r, lands, goal, req.offset, z) for r in station["rays"]]
    if (
        inside
        and not blockers
        and (
            support["state"] != "seated"
            or any(r["hit"] != "target" or r["range"]["state"] != "inside" for r in rays)
        )
    ):
        raise Conflict("定位区间与实际首点不一致，暂停试算")
    study = changeover.browser_numbers(
        {
            "format": FORMAT,
            "request": req.model_dump(),
            "geometry": station["geometry"],
            "placement": {
                "localCenter": part["center"],
                "rotation": part["rotation"],
                "unit": part["unit"],
                "center": [0, req.offset, z],
                "datumY": ref["at"] + req.offset if ref else None,
                "freeY": not ref,
                "freeSpin": True,
            },
            "reserve": RESERVE,
            "travel": [-STROKE, STROKE],
            "window": travel,
            "inside": inside,
            "suggested": suggest,
            "support": support,
            "rays": rays,
            "target": goal,
            "datum": ref,
            "blockers": blockers,
            "provisional": True,
            "conditionalEnvelope": {
                "height": station["cut"]["margin"],
                "limits": [r["distance"] for r in station["rays"]],
            },
        }
    )
    return {"study": study, "checksum": digest(encoded(study))}
