"""Immutable scheme reviews. The caller never supplies an object key or version."""

import json
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import batch_plan as plan
from . import incoming
from .engine import digest, encoded
from .projects import Conflict
from .storage import ObjectUnavailable


def fetch(db, identity):
    return db.execute("SELECT * FROM cad_batch_reviews WHERE id=%s", (identity,)).fetchone()


def ref(row):
    return {"id": str(row["id"]), "seal": row["seal"]}


def latest(db, series):
    return db.execute(
        "SELECT id,seal,revision FROM cad_batch_reviews WHERE series=%s ORDER BY revision DESC LIMIT 1",
        (series,),
    ).fetchone()


def unpack(row):
    if not row:
        raise Conflict("找不到该版评审，请刷新方案列表")
    try:
        raw = bytes(row["snapshot"])
        value = json.loads(raw)
        form = plan.Accept.model_validate(value["form"])
        if (
            digest(raw) != row["seal"]
            or form.operation != row["id"]
            or (form.base.id if form.base else None) != row["parent"]
            or str(row["series"]) != value["series"]
            or row["revision"] != value["revision"]
            or value["form"] != form.model_dump(mode="json")
        ):
            raise ValueError
        plan.confirm(form, value["proof"])
        for s, obj in zip(form.query.parts, value["objects"], strict=True):
            if (
                obj["sha256"] != s.sha256
                or obj["size"] != s.size
                or not obj["version"]
                or obj["version"] == "null"
                or not obj["bucket"]
            ):
                raise ValueError
        return value
    except (TypeError, AttributeError, KeyError, IndexError, ValueError, Conflict) as exc:
        raise ObjectUnavailable("评审依据缺失，请核对该版备份") from exc


def summary(row, value):
    r = value["proof"]["report"]
    return {
        "ref": ref(row),
        "series": str(row["series"]),
        "revision": row["revision"],
        "title": value["form"]["title"],
        "outcome": r["decision"]["outcome"],
        "created": row["created_at"].isoformat(),
    }


def describe(db, row):
    value = unpack(row)
    tip = latest(db, row["series"])
    return summary(row, value) | {
        "form": value["form"],
        "proof": value["proof"],
        "latest": ref(tip) | {"revision": tip["revision"]},
    }


def history(projects, before=None):
    with projects.connect() as db:
        sql = "SELECT * FROM cad_batch_reviews "
        params = ()
        if before:
            cursor = fetch(db, before)
            if not cursor:
                raise Conflict("列表位置已变，请刷新")
            sql += "WHERE (created_at,id)<(%s,%s) "
            params = (cursor["created_at"], before)
        rows = db.execute(sql + "ORDER BY created_at DESC,id DESC LIMIT 31", params).fetchall()
        items = []
        for row in rows[:30]:
            try:
                items.append(summary(row, unpack(row)))
            except ObjectUnavailable:
                items.append({"unavailable": str(row["id"])})
        return {"items": items, "more": len(rows) > 30}


def read(projects, identity):
    with projects.connect() as db:
        return describe(db, fetch(db, identity))


def scope(identity):
    return f"m12/batches/{identity}"


def source(projects, base):
    with projects.connect() as db:
        row = fetch(db, base.id)
        value = unpack(row)
        if base.seal != row["seal"]:
            raise Conflict("请按原版评审重新读取")
    blobs = [
        projects.store.read_review(scope(base.id), obj["sha256"], obj, incoming.MAX_BYTES)
        for obj in value["objects"]
    ]
    query = plan.Accept.model_validate(value["form"]).query
    body = b"".join(blobs)
    plan.split(query, body)
    return value, body


def parent(db, form):
    if not form.base:
        return form.operation, 1
    row = fetch(db, form.base.id)
    unpack(row)
    if form.base.seal != row["seal"] or latest(db, row["series"])["id"] != row["id"]:
        raise Conflict("评审已有后续版本或依据已变，请核对最新版")
    return row["series"], row["revision"] + 1


def replay(db, row, command):
    if unpack(row)["form"] != command:
        raise Conflict("操作编号已用于另一份评审")
    return {"record": describe(db, row), "replayed": True}


def save(projects, form, body):
    files = plan.split(form.query, body)
    command = form.model_dump(mode="json")
    with projects.connect() as db:
        if old := fetch(db, form.operation):
            return replay(db, old, command)
        parent(db, form)
    proof = plan.plan(form.query, body, display=False)
    plan.confirm(form, proof)
    objects = [
        projects.store.save_review(scope(form.operation), spec.sha256, raw)
        for spec, raw in zip(form.query.parts, files, strict=True)
    ]
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,2)")
        if old := fetch(db, form.operation):
            return replay(db, old, command)
        return insert(db, form, proof, objects)


def insert(db, form, proof, objects):
    """Caller holds the review transaction lock and has checked replay and the proof."""
    command = form.model_dump(mode="json")
    series, num = parent(db, form)
    snap = encoded(
        {
            "series": str(series),
            "revision": num,
            "form": command,
            "proof": proof,
            "objects": objects,
        }
    )
    row = db.execute(
        """INSERT INTO cad_batch_reviews (id,series,revision,parent,snapshot,seal)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (form.operation, series, num, form.base.id if form.base else None, snap, digest(snap)),
    ).fetchone()
    return {"record": describe(db, row), "replayed": False}


def handover(projects, base):
    value, body = source(projects, base)
    form = plan.Accept.model_validate(value["form"])
    proof = plan.plan(form.query, body, display=False)
    plan.confirm(form, proof)
    if value["proof"] != proof:
        raise Conflict("计算与原版依据不同，暂停交接")
    r = proof["report"]
    dec = r["decision"]
    rows = r["states"]
    info = dec["range"]
    files = {
        f"shaft-{s['diameter']}.step": raw
        for s, raw in zip(rows, plan.split(form.query, body), strict=True)
    }
    files["review.json"] = encoded(
        {k: value[k] for k in ("series", "revision", "form", "proof")}
        | {"ref": base.model_dump(mode="json")}
    )
    notes = [
        f"M12 分批检测 · 方案评审第 {value['revision']} 版",
        "单位 mm。两批分别上件，局部正轴对齐总装 +Y，检测头和基座保持不动。",
        "只供设计评审。即使试算覆盖，也需量测组确认能力。没有设备改动或生产批准。",
        f"基座孔距 {form.query.pitch}，交线偏差 ±{form.query.microns} μm，试挡片 {form.query.screen}。",
        f"量程状态 {info['status']}，只扩远端 {form.query.extension:g}。量程最小余量 {info['currentMargin']:.9f}。",
        f"两种支承交线高度相差 {dec['heightDifference']}。止挡 {dec['stop']}。",
        "未决项包括头部精度、换型重复性、工装制造、完整动作、防错联锁和实物试验。",
    ]
    for s in rows:
        notes.append(
            f"Ø{s['diameter']}  局部 +{s['axis']}  测 {s['land']['name']}  定位 {s['end']['name']}  外伸 {s['reach']}  中点 Y {s['midY']}"
        )
    notes.extend(
        [
            "结论 " + dec["outcome"],
            "限制 " + json.dumps(dec["faults"], ensure_ascii=False),
            "建议仅供协调。远端试算增量 "
            + str(info["suggestion"])
            + "，空值表示当前不能单独靠扩程协调。",
            "详见 review.json 中的 query、states、decision。",
        ]
    )
    files["readme.txt"] = ("\n".join(notes) + "\n").encode()
    return archive(files)


def archive(files):
    files["sha256.txt"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    buf = BytesIO()
    with ZipFile(buf, "w") as out:
        for name, raw in sorted(files.items()):
            info = ZipInfo(name)
            # Pin the origin byte in the central directory on both Windows and Unix.
            info.create_system = 0
            out.writestr(info, raw, compress_type=ZIP_DEFLATED)
    return buf.getvalue()
