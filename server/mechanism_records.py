"""One immutable mechanical lineage per review. Export is part of a successful save."""

import json

from . import batch_records as batches
from . import mechanism as m
from . import mechanism_files
from .engine import digest, encoded
from .projects import Conflict
from .storage import ObjectUnavailable

LIMIT = 16 * 1024**2


def latest(db, review):
    return db.execute(
        "SELECT * FROM cad_batch_mechanisms WHERE review=%s ORDER BY revision DESC LIMIT 1",
        (review,),
    ).fetchone()


def get(db, identity):
    row = db.execute("SELECT * FROM cad_batch_mechanisms WHERE id=%s", (identity,)).fetchone()
    if not row:
        raise Conflict("找不到该版机械装配")
    return row


def unpack(row):
    try:
        data = bytes(row["snapshot"])
        saved = json.loads(data)
        form = m.Save.model_validate(saved["form"])
        artifact = saved["archive"]
        if (
            digest(data) != row["seal"]
            or saved["form"] != form.model_dump(mode="json")
            or row["review"] != form.spec.review.id
            or form.operation != row["id"]
            or row["parent"] != (form.base.id if form.base else None)
            or row["revision"] != saved["revision"]
            or not artifact["version"]
            or artifact["version"] == "null"
            or not artifact["bucket"]
            or not 0 < artifact["size"] <= LIMIT
            or len(artifact["sha256"]) != 64
        ):
            raise ValueError
        return form, artifact
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        raise ObjectUnavailable("该版机械装配记录已损坏，请核对备份") from exc


def describe(row, tip):
    form, entry = unpack(row)
    return {
        "ref": batches.ref(row),
        "revision": row["revision"],
        "form": form.model_dump(mode="json"),
        "latest": batches.ref(tip) | {"revision": tip["revision"]},
        "sha256": entry["sha256"],
    }


def scope(review):
    return f"mechanisms/{review.id}"


def material(projects, form, entry):
    return projects.store.read_export(scope(form.spec.review), form.operation, entry, LIMIT)


def verified(projects, form, display):
    source, raw = batches.source(projects, form.spec.review)
    preview, _ = m.calculate(form.spec, source, raw, display=display, export=False)
    validate(form, preview)
    return preview


def validate(form, preview):
    if preview["fingerprint"] != form.expected or preview["report"]["mechanical"] != "checked":
        raise Conflict("当前装配不符或工具空间不足，请重新核查后保存")


def trial(projects, spec):
    source, raw = batches.source(projects, spec.review)
    return m.calculate(spec, source, raw)[0]


def open_version(projects, request):
    with projects.connect() as db:
        head = latest(db, request.review.id)
        row = get(db, request.identity) if request.identity else head
        if row:
            form, entry = unpack(row)
            if form.spec.review != request.review:
                raise Conflict("装配不属于该版评审")
            info = describe(row, head)
    if not row:
        spec = m.Spec(review=request.review, drives={}, mode="separate", tool=13)
        return {"record": None, "preview": trial(projects, spec)}
    material(projects, form, entry)
    return {"record": info, "preview": verified(projects, form, True)}


def delivery(projects, base):
    with projects.connect() as db:
        row = get(db, base.id)
        form, entry = unpack(row)
        if base.seal != row["seal"]:
            raise Conflict("交接引用已变，请重开原版")
    verified(projects, form, False)
    return material(projects, form, entry)


def check_tip(db, form):
    ref = form.spec.review
    original = batches.fetch(db, ref.id)
    batches.unpack(original)
    if original["seal"] != ref.seal:
        raise Conflict("请核对原评审版本")
    tip = latest(db, ref.id)
    if form.base is None and not tip:
        return 1
    if not tip or not form.base or batches.ref(tip) != form.base.model_dump(mode="json"):
        raise Conflict("已有其他装配版本，不能覆盖，请重开最新版")
    if unpack(tip)[0].spec.review != ref:
        raise Conflict("来源不一致")
    return tip["revision"] + 1


def replay(db, form):
    row = db.execute("SELECT * FROM cad_batch_mechanisms WHERE id=%s", (form.operation,)).fetchone()
    if row:
        if unpack(row)[0] != form:
            raise Conflict("该操作编号已保存了不同的机械装配")
        return {"record": describe(row, latest(db, row["review"])), "replayed": True}


def save(projects, form):
    with projects.connect() as db:
        if previous := replay(db, form):
            return previous
        no = check_tip(db, form)
    spec = form.spec
    source, raw = batches.source(projects, spec.review)
    proof, files = m.calculate(spec, source, raw, display=False, export=True)
    validate(form, proof)
    payload = mechanism_files.pack(form, no, source, raw, proof, files)
    if not 0 < len(payload) <= LIMIT:
        raise Conflict("装配交接包超出本版容量")
    entry = projects.store.save_export(scope(spec.review), form.operation, payload)
    snap = encoded({"revision": no, "archive": entry, "form": form.model_dump(mode="json")})
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,3)")
        if previous := replay(db, form):
            return previous
        if no != check_tip(db, form):
            raise Conflict("该装配已更新")
        row = db.execute(
            """INSERT INTO cad_batch_mechanisms (id,review,revision,parent,snapshot,seal)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                form.operation,
                spec.review.id,
                no,
                form.base.id if form.base else None,
                snap,
                digest(snap),
            ),
        ).fetchone()
        return {"record": describe(row, row), "replayed": False}
