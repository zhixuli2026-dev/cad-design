"""Controlled, nominal head mount. Existing reviews and workstations stay immutable."""

import json
from decimal import ROUND_FLOOR, Decimal
from io import BytesIO
from typing import Literal
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import BaseModel, ConfigDict, Field

from . import adjust, reviews
from .carrier_model import build, seed_script
from .engine import VERSION, digest, encoded
from .incoming import Placement, inspect_part
from .projects import Conflict
from .support import PROJECT

HEAD = "7b7eddc9ef7469b0a35a2629c642d0ff662c746faee672989d7e511b70422d7a"
LIMIT = 2 * 1024 * 1024


class Boundary(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    review: reviews.Link
    station: Literal["single", "A", "B"]
    interface: Literal["rear-x-5"]
    pad: Literal["base-top-30"]
    joint: Literal["face-pad"]
    headSource: str = Field(min_length=1, max_length=64)
    baseSource: str = Field(min_length=1, max_length=64)
    confirmed: bool = Field(strict=True)
    outside: str = Field(max_length=6)
    bearing: str = Field(max_length=5)
    wall: str = Field(max_length=5)
    toe: str = Field(max_length=5)


class Handoff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: Boundary
    receipt: str = Field(pattern=reviews.HEX)


def driver(raw, low, high):
    n = adjust.number(raw)
    if n.as_tuple().exponent < -2 or not low <= n <= high:
        raise ValueError(f"尺寸须在 {low} 至 {high} mm，最多两位小数")
    return float(n)


def position(trace, station):
    if station == "single" and "sight" in trace:
        return None, [("单点", trace["sight"], trace["request"]["sight"])]
    if station != "single" and "inspection" in trace:
        saved = trace["inspection"]
        layouts = saved["coverage"]["layouts"]
        indices = sorted({s["index"] for s in layouts})
        for site in layouts:
            if site["station"] == station:
                record = saved["positions"][indices.index(site["index"])]
                specs = {t["code"]: t["sight"] for t in trace["request"]["inspection"]["tasks"]}
                return record["pose"], [
                    (r["code"], r, specs[r["code"]])
                    for r in record["readings"]
                    if r["code"] in site["codes"]
                ]
    raise ValueError("请从已通过测量核查的评估中选择对应工位")


def suggest(face, outside, bearing):
    # Stay on the interior side of the declared space and seat gap.
    def floor(value):
        return float(value.quantize(Decimal("0.01"), rounding=ROUND_FLOOR))

    x = Decimal(str(face))
    wall = min(6.0, floor(Decimal(str(outside)) - x))
    toe = min(8.0, floor(x - 31))
    if (
        wall < 4
        or toe < 1
        or min(Decimal(36), x + Decimal(str(wall))) - x + Decimal(str(toe)) < Decimal(str(bearing))
    ):
        return None
    return {"wall": wall, "toe": toe}


def calculate(support, req, *, historical=False, with_context=False):
    if not req.confirmed:
        raise ValueError("请先核对安装面、孔、承托条件、空间和连接假设")
    reviews.Save.label(req.headSource)
    reviews.Save.label(req.baseSource)
    wall, toe = driver(req.wall, 4, 8), driver(req.toe, 1, 8)
    outside, bearing = driver(req.outside, 36, 48), driver(req.bearing, 1, 8)
    opened = reviews.reopen(support, req.review.id)
    item = opened["item"]
    if item["ref"] != req.review.model_dump(mode="json"):
        raise Conflict("来源评估已变化")
    trace = item.get("adjustment", {})
    other, duties = position(trace, req.station)
    pose = Placement.model_validate(other or item["placement"])
    if (
        pose.sha256 != HEAD
        or (pose.rx, pose.ry, pose.rz, pose.y, pose.z) != (0, 0, 90, 0, 60)
        or not 26 <= pose.x <= 34
    ):
        raise ValueError("仅支持已核对的内侧薄耳样件与 H01 方向，原点 X 为 26 至 34 mm")
    seat, state, _ = support.incoming_resources(pose.base, historical=historical)
    _, guards, files = adjust.context(support, adjust.Request.model_validate(trace["request"]))
    raw = reviews.download(support, req.review.id)
    rays = []
    for code, r, source in duties:
        shot = r["samples"][0]
        if r["status"] != "pass" or shot["at"] != 0 or shot["status"] != "pass":
            raise Conflict("原工位的公称测量未证实")
        rays.append(
            {
                "code": code,
                "direction": r["direction"],
                "source": source,
                "origin": shot["origin"],
                "end": shot["end"],
                "distance": shot["distance"],
            }
        )
    if not rays:
        raise Conflict("该位置没有可用的测量依据")
    native, step = build(wall, toe)
    spec = {
        "wall": wall,
        "toe": toe,
        "outside": outside,
        "bearing": bearing,
        "neighbors": guards,
        "target": trace["target"],
        "rays": rays,
    }
    result = inspect_part(pose, raw, seat, state, carrier=(spec, step), fixed=files)
    geometry = result["geometry"]
    with support.connect() as db:
        head = reviews.head(db)
    if head != pose.base and not historical:
        raise Conflict("工位版本已改变，请按现版重新评估")
    data = {
        "format": "cad-design/carrier-1",
        "engine": VERSION,
        "request": req.model_dump(mode="json"),
        "pose": pose.model_dump(mode="json"),
        "source": {
            "receipt": trace["receipt"],
            "request": trace["request"],
            "title": item["title"],
            "neighbors": guards,
            "target": trace["target"],
        },
        "suggestion": suggest(pose.x + 6, outside, bearing)
        if set(geometry["issues"]).issubset({"seat", "bearing", "outside"})
        else None,
        "geometry": geometry,
        "nominal": not geometry["issues"],
        "pending": [
            "fastening",
            "fabrication",
            "stiffness",
            "metrology",
            "installation",
            "travel",
            "deviation",
        ],
    }
    data["receipt"] = digest(encoded(data))
    if with_context:
        offset = trace["offset"]
        if other:
            offset = next(
                p["offset"] for p in trace["inspection"]["positions"] if p["pose"] == other
            )
        return data, (seat, state, raw, files, offset)
    return data, result["mesh"], native, step, head


def study(support, req):
    data, mesh, _, _, head = calculate(support, req)
    return {**data, "mesh": mesh, "head": head}


def package(support, form):
    data, _, native, step, _ = calculate(support, form.request)
    if data["receipt"] != form.receipt:
        raise Conflict("试算依据有变，请重新生成安装件")
    if not data["nominal"]:
        raise ValueError("安装件公称几何条件未满足，不能导出设计包")
    files = {
        "carrier.sc": native,
        "carrier.step": step,
        "seed.json": encoded(seed_script()),
        "review.json": encoded(data),
    }
    return register(support, data, files, form.request.review.id, data["pose"]["base"])


def register(support, data, files, review_id, revision):
    files["manifest.json"] = encoded(
        {"format": data["format"], "units": "mm", "files": {k: digest(v) for k, v in files.items()}}
    )
    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    raw = buf.getvalue()
    with support.connect() as db:
        support._head(db, PROJECT, revision)
        db.execute(
            "INSERT INTO cad_carrier_exports(project,sha256,review_id,receipt) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (PROJECT, digest(raw), review_id, data["receipt"]),
        )
    return raw


def registered(support, raw, expected):
    # Authenticate the whole archive against this workspace before even parsing JSON.
    # Never extract or execute native models, STEP files or commands supplied by a client.
    with support.connect() as db:
        row = db.execute(
            "SELECT review_id,receipt FROM cad_carrier_exports WHERE project=%s AND sha256=%s",
            (PROJECT, digest(raw)),
        ).fetchone()
    if not row:
        raise Conflict("不是本工程导出的原始安装件包，或内容已变化")
    with ZipFile(BytesIO(raw)) as z:
        report = json.loads(z.read("review.json"))
    if report.get("format") != expected or report.get("receipt") != row["receipt"]:
        raise Conflict("交接包类型或回执不符，请在对应的工作台重开")
    return report, row["review_id"]


def reopen(support, raw):
    report, review_id = registered(support, raw, "cad-design/carrier-1")
    req = Boundary.model_validate(report["request"])
    if req.review.id != review_id:
        raise Conflict("安装件来源不符")
    data, mesh, _, _, head = calculate(support, req, historical=True)
    if data != report:
        raise Conflict("原工位安装证据未能复现")
    return {**data, "mesh": mesh, "head": head}
