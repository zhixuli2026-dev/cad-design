"""A commission and the first editable edition are one database transaction."""

import json

from . import batch_plan as batch
from . import batch_records as reviews
from . import concept
from .concept_intent import Save
from .engine import digest, encoded
from .projects import Conflict
from .reach_policy import Ref
from .storage import ObjectUnavailable


def fetch(db, identity):
    return db.execute(
        "SELECT * FROM cad_station_concepts WHERE review_id=%s", (identity,)
    ).fetchone()


def unpack(row, edition):
    if not row:
        raise Conflict("找不到该项委托，请核对项目目录。")
    try:
        raw = bytes(row["snapshot"])
        value = json.loads(raw)
        form = Save.model_validate(value["form"])
        record = value["record"]
        if (
            row["seal"] != digest(raw)
            or form.operation != row["review_id"]
            or form.model_dump(mode="json") != value["form"]
            or record["request"] != value["form"]["request"]
            or record["format"] != concept.FORMAT
            or record["issues"]
            or record["ready"] is not True
            or digest(encoded(record)) != form.expected
            or value["review"] != edition["ref"]
            or edition["revision"] != 1
            or record["review"] != edition["proof"]["fingerprint"]
            or form.confirm != edition["proof"]["confirm"]
            or form.title != edition["title"]
        ):
            raise ValueError
        return value
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ObjectUnavailable("总体方案与双规格原版不一致，请核对备份。") from exc


def history(projects, before=None):
    with projects.connect() as db:
        sql = "SELECT * FROM cad_station_concepts "
        params = ()
        if before:
            cursor = fetch(db, before)
            if not cursor:
                raise Conflict("请刷新委托清单")
            sql += "WHERE (created_at,review_id)<(%s,%s) "
            params = (cursor["created_at"], before)
        rows = db.execute(
            sql + "ORDER BY created_at DESC,review_id DESC LIMIT 31", params
        ).fetchall()
        items = []
        for row in rows[:30]:
            key = row["review_id"]
            try:
                first = reviews.fetch(db, key)
                value = reviews.unpack(first)
                base = reviews.summary(first, value)
                unpack(row, base | {"proof": value["proof"]})
                items.append(base)
            except (ObjectUnavailable, Conflict):
                items.append({"unavailable": str(key)})
        return {"items": items, "more": len(rows) > 30}


def replay(db, edition, cmd):
    base = reviews.describe(db, edition)
    row = fetch(db, edition["id"])
    if not row or unpack(row, base)["form"] != cmd:
        raise Conflict("此编号已用于另一份方案，请检查已建项目。")
    return {"edition": base, "replayed": True}


def save(projects, form, body):
    files = batch.split(form.request, body)
    cmd = form.model_dump(mode="json")
    with projects.connect() as db:
        if old := reviews.fetch(db, form.operation):
            return replay(db, old, cmd)
    result = concept.evaluate(form.request, body, display=False)
    if not result["record"]["ready"] or result["seal"] != form.expected:
        raise Conflict("条件已变或仍有阻断，请重新审阅方案。")
    proof = result["preview"]
    accepted = batch.Accept(
        operation=form.operation,
        base=None,
        title=form.title,
        query=proof["report"]["query"],
        expected=proof["fingerprint"],
        decision="study",
        confirm=form.confirm,
    )
    batch.confirm(accepted, proof)
    objects = [
        projects.store.save_review(reviews.scope(form.operation), s.sha256, raw)
        for s, raw in zip(accepted.query.parts, files, strict=True)
    ]
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,2)")
        if old := reviews.fetch(db, form.operation):
            return replay(db, old, cmd)
        edition = reviews.insert(db, accepted, proof, objects)["record"]
        snapshot = encoded({"record": result["record"], "review": edition["ref"], "form": cmd})
        row = db.execute(
            """INSERT INTO cad_station_concepts (review_id,snapshot,seal)
            VALUES (%s,%s,%s) RETURNING *""",
            (form.operation, snapshot, digest(snapshot)),
        ).fetchone()
        unpack(row, edition)
        return {"edition": edition, "replayed": False}


def restore(projects, identity, *, display=True):
    with projects.connect() as db:
        edition = reviews.describe(db, reviews.fetch(db, identity))
        saved = unpack(fetch(db, identity), edition)
    ref = Ref.model_validate(edition["ref"])
    _, body = reviews.source(projects, ref)
    form = Save.model_validate(saved["form"])
    result = concept.evaluate(form.request, body, display=display)
    if (
        result["record"] != saved["record"]
        or result["seal"] != form.expected
        or any(result["preview"][k] != v for k, v in edition["proof"].items())
    ):
        raise Conflict("原件或当前计算与委托不一致，请核对后再交接。")
    return result | {"edition": edition}


def archive(projects, ref):
    result = restore(projects, ref.id, display=False)
    edition = result["edition"]
    if edition["ref"] != ref.model_dump(mode="json"):
        raise Conflict("所选工位的版本已变。")
    record = result["record"]
    decision = edition["proof"]["report"]["decision"]
    lines = [
        edition["title"] + " · 总体方案与双规格第 1 版",
        record["request"]["brief"],
        "按批更换定位座，原件、基座、测头和公共接口保留。总装 +Y 轴向，Y=0 控制截面，+Z 向上。单位 mm，角度 °。",
        "原理取舍和计算见 concept.json，工件、止挡和测线见 review.zip。仅供设计，不含实物或生产批准。",
        f"原头最小量程余量 {decision['range']['currentMargin']:.6f} mm。量测组需确认量程与判废方法。材料、强度、完整运动、互锁仍需验证。",
        *(" · ".join(r) for r in record["functions"]),
        "本包可离线核对。原系统继续设计的双规格首版编号 " + str(ref.id),
    ]
    return reviews.archive(
        {
            "concept.json": encoded(
                {
                    "record": record,
                    "seal": result["seal"],
                    "review": edition["ref"],
                    "choice": "exchange",
                }
            ),
            "review.zip": reviews.handover(projects, ref),
            "readme.txt": ("\n".join(lines) + "\n").encode(),
        }
    )
