"""A review note is an immutable analysis of a specific edition, not approval of a change."""

import json
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import metrology as m
from . import metrology_records as ranges
from . import metrology_source as original
from . import takeover_impact as impact
from . import takeover_scene as scene
from .engine import digest, encoded
from .projects import Conflict
from .storage import ObjectUnavailable

LIMIT = 48 * 1024**2


def reference(row):
    return {"id": str(row["id"]), "seal": row["seal"]}


def resolve(db, identity, seal=None):
    row = ranges.find(db, identity)
    if seal and row["seal"] != seal:
        raise Conflict("量程引用已变，请重开接手记录")
    form, entry = ranges.unpack(row)
    parent = ranges.upstream(db, form.spec.hold)
    item = ranges.describe(row, ranges.last(db, form.spec.hold.id))
    return item, form, entry, parent


def locked(up, item):
    return ranges.stale(up) or item["ref"]["id"] != item["latest"]["id"]


def summary(up, record):
    review = up[4]
    mount = up[3][0]
    mech = up[3][3][0]
    rows = [review, mech, mount, up[0], record]
    history = []
    for name, row in zip(("review", "mechanism", "mount", "hold", "meter"), rows, strict=True):
        ticket = row["form"]
        history.append(
            {
                "name": name,
                "ref": row["ref"],
                "revision": row["revision"],
                "latest": row["latest"],
                "note": ticket.get("note", ""),
                "expected": ticket["expected"],
            }
        )
    return {
        "title": review["title"],
        "series": review["series"],
        "briefs": [a["brief"] for a in review["form"]["query"]["parts"]],
        "created": review["created"],
        "history": history,
        "locked": locked(up, record),
    }


def history(projects, before=None):
    with projects.connect() as db:
        sql = "SELECT id,created_at FROM cad_range_studies "
        params = ()
        if before:
            prior = ranges.find(db, before)
            sql += "WHERE (created_at,id)<(%s,%s) "
            params = (prior["created_at"], prior["id"])
        items = db.execute(sql + "ORDER BY created_at DESC,id DESC LIMIT 13", params).fetchall()
        result = []
        for row in items[:12]:
            item, _, _, up = resolve(db, row["id"])
            p = summary(up, item)
            result.append(
                {
                    "title": p["title"],
                    "series": p["series"],
                    "locked": p["locked"],
                    "ref": item["ref"],
                    "versions": [h["revision"] for h in p["history"]],
                    "note": item["form"]["note"],
                    "time": row["created_at"].isoformat(),
                }
            )
        return {"items": result, "before": str(items[11]["id"]) if len(items) > 12 else None}


def validate(projects, ref, editing):
    with projects.connect() as db:
        context = resolve(db, ref.id, ref.seal)
    record, form, entry, up = context
    if editing and locked(up, record):
        raise Conflict("量程或上游已有新版。本次未写入，请打开最新依据。")
    held, source = ranges.read_source(projects, up)
    proof = m.compute(form.spec, source)
    ranges.verify(form, proof)
    delivery = ranges.material(projects, form, entry)
    try:
        archive = original.unpack(delivery, record["sha256"])
        doc = json.loads(archive["metrology.json"])
        m.require(
            archive["holding.zip"] == held
            and doc == {"proof": proof, "save": record["form"], "revision": record["revision"]}
        )
    except (ValueError, KeyError, TypeError, RuntimeError, OSError) as exc:
        raise ObjectUnavailable("源量程包与工作位不符") from exc
    return context, delivery, held, source, proof


def unchanged(db, ref, context):
    if resolve(db, ref.id, ref.seal) != context:
        raise Conflict("核对过程中上游或量程出现新版，保留原记录，请重新打开。")


def note_row(db, key):
    return db.execute("SELECT * FROM cad_impact_notes WHERE id=%s", (key,)).fetchone()


def unpack(row):
    try:
        blob = bytes(row["snapshot"])
        doc = json.loads(blob)
        form = impact.Save.model_validate(doc["form"])
        entry = doc["archive"]
        if (
            digest(blob) != row["seal"]
            or doc["form"] != form.model_dump(mode="json")
            or row["id"] != form.operation
            or row["meter_id"] != form.query.meter.id
            or not entry["bucket"]
            or entry["version"] in ("", "null", None)
            or not 0 < entry["size"] <= LIMIT
            or len(entry["sha256"]) != 64
        ):
            raise ValueError
        return form, entry
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ObjectUnavailable("影响记录不完整，请核对原版本") from exc


def describe(row):
    form, entry = unpack(row)
    return {
        "ref": reference(row),
        "created": row["created_at"].isoformat(),
        "form": form.model_dump(mode="json"),
        "sha256": entry["sha256"],
    }


def read_note(db, ref, meter=None):
    row = note_row(db, ref.id)
    if not row or row["seal"] != ref.seal:
        raise Conflict("找不到这份影响记录")
    form, entry = unpack(row)
    if meter is not None and form.query.meter != meter:
        raise Conflict("影响记录属于另一量程版")
    return form, entry


def scope(form):
    return f"impacts/{form.query.meter.id}"


def original_note(projects, form, entry):
    return projects.store.read_export(scope(form), form.operation, entry, LIMIT)


def analysis_for(form, proof, src):
    decision = impact.understand(form.query, proof, src)
    after = decision["analysis"]
    if after is None or after["fingerprint"] != form.expected:
        raise Conflict("分析依据或条件不一致，请重新分析")
    return decision


def open_study(projects, request):
    with projects.connect() as db:
        row = ranges.find(db, request.identity)
        ref = m.Ref(id=request.identity, seal=request.seal or row["seal"])
        selected = read_note(db, request.note, ref) if request.note else None
    context, _, held, source, proof = validate(projects, ref, False)
    item, _, _, up = context
    picked = None
    if selected:
        form, entry = selected
        original_note(projects, form, entry)
        picked = analysis_for(form, proof, source)
    model, boxes = scene.placed(held, source, projects.takeover_memo, fresh=request.fresh)
    with projects.connect() as db:
        unchanged(db, ref, context)
        rows = db.execute(
            "SELECT * FROM cad_impact_notes WHERE meter_id=%s ORDER BY created_at DESC,id DESC LIMIT 20",
            (ref.id,),
        ).fetchall()
        notes = [describe(row) for row in rows]
        if request.note and all(n["ref"]["id"] != str(request.note.id) for n in notes):
            notes.append(describe(note_row(db, request.note.id)))
    return {
        "project": summary(up, item),
        "assembly": model,
        "boxes": boxes,
        "notes": notes,
        "selected": picked,
        "data": {
            "parent": up[0],
            "outdated": ranges.stale(up),
            "record": item,
            "preview": proof,
            "advice": {"kind": "edit", "reply": "", "changed": [], "affected": []},
        },
    }


def analyze(projects, query):
    context, _, _, src, proof = validate(projects, query.meter, True)
    answer = impact.understand(query, proof, src)
    with projects.connect() as db:
        unchanged(db, query.meter, context)
    return answer


def package(form, decision, packet, record):
    r = decision["analysis"]["report"]
    notes = [
        "M12 工程变更影响记录 · 仅供评审 · 未采用 · 不用于生产放行",
        "工位量程第 " + str(record["revision"]) + " 版",
        form.query.intent,
        "仅检查假设下的需求，原工作位和安装位置不变。",
        "需复核 " + ("、".join(r["affected"]) or "没有输入变化"),
        f"原测头最小距离余量 {r['physicalMargin']:.9f} mm。",
    ]
    for row in r["states"]:
        notes.append(
            f"Ø{row['diameter']} 轴心高度余量 {row['axisBefore']:.9f} → {row['axisAfter']:.9f} mm。"
        )
        for b in row["lines"]:
            notes.append(
                f"{b['code']} 试案净余量 {b['from']['margin']:.9f} → {b['to']['margin']:.9f} mm。"
            )
    notes.extend(
        [
            "交线偏差包含加工和重复装入。新角度只筛查轴高和接触范围，未生成新实体。",
            "确认被测特征、基准、量程、方法、标定、不确定度、受压变形和判废规则。",
        ]
    )
    buf = BytesIO()
    files = {
        "source.zip": packet,
        "impact.json": encoded(
            {
                "form": form.model_dump(mode="json"),
                "record": {k: record[k] for k in ("ref", "revision", "sha256")},
                "analysis": decision["analysis"],
            }
        ),
        "readme.txt": ("\n".join(notes) + "\n").encode(),
    }
    files["sha256.txt"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    with ZipFile(buf, "w") as z:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 0
            z.writestr(info, data, compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def replay(db, form):
    row = note_row(db, form.operation)
    if row:
        if unpack(row)[0] != form:
            raise Conflict("操作号已经用于另一份影响记录")
        return {"note": describe(row), "replayed": True}


def save(projects, form):
    with projects.connect() as db:
        if existing := replay(db, form):
            return existing
    ref = form.query.meter
    context, packet, _, src, proof = validate(projects, ref, True)
    decision = analysis_for(form, proof, src)
    raw = package(form, decision, packet, context[0])
    if len(raw) > LIMIT:
        raise Conflict("影响记录超出交接容量")
    receipt = projects.store.save_export(scope(form), form.operation, raw)
    snap = encoded({"form": form.model_dump(mode="json"), "archive": receipt})
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,2)")
        db.execute("SELECT pg_advisory_xact_lock(44129,3)")
        if existing := replay(db, form):
            return existing
        unchanged(db, ref, context)
        row = db.execute(
            """INSERT INTO cad_impact_notes (id,meter_id,snapshot,seal)
           VALUES (%s,%s,%s,%s) RETURNING *""",
            (form.operation, ref.id, snap, digest(snap)),
        ).fetchone()
        return {"note": describe(row), "replayed": False}


def delivery(projects, ref):
    with projects.connect() as db:
        form, entry = read_note(db, ref)
    _, _, _, src, proof = validate(projects, form.query.meter, False)
    analysis_for(form, proof, src)
    return original_note(projects, form, entry)
