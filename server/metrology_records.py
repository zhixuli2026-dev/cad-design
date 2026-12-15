"""Measurement requests remain separate from both the fixed equipment and approval."""

import json

from . import batch_records as reviews
from . import holding_records as holds
from . import metrology as design
from . import metrology_source as sources
from .engine import digest, encoded
from .metrology_plan import plan
from .projects import Conflict
from .storage import ObjectUnavailable

LIMIT = 40 * 1024**2


def last(db, identity):
    return db.execute(
        "SELECT * FROM cad_range_studies WHERE holding_id=%s ORDER BY revision DESC LIMIT 1",
        (identity,),
    ).fetchone()


def find(db, identity):
    row = db.execute("SELECT * FROM cad_range_studies WHERE id=%s", (identity,)).fetchone()
    if row is None:
        raise Conflict("未找到该量程评审版")
    return row


def unpack(row):
    try:
        data = bytes(row["snapshot"])
        item = json.loads(data)
        form = design.Save.model_validate(item["form"])
        entry = item["archive"]
        if (
            digest(data) != row["seal"]
            or item["form"] != form.model_dump(mode="json")
            or row["id"] != form.operation
            or row["revision"] != item["revision"]
            or row["holding_id"] != form.spec.hold.id
            or row["parent"] != (form.base.id if form.base else None)
            or not entry["bucket"]
            or entry["version"] in ("", None, "null")
            or len(entry["sha256"]) != 64
            or not 0 < entry["size"] <= LIMIT
        ):
            raise ValueError
        return form, entry
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise ObjectUnavailable("量程评审记录有误，请核对原版本") from exc


def describe(row, latest):
    form, entry = unpack(row)
    return {
        "ref": reviews.ref(row),
        "revision": row["revision"],
        "form": form.model_dump(mode="json"),
        "latest": reviews.ref(latest) | {"revision": latest["revision"]},
        "sha256": entry["sha256"],
    }


def opening(db, ref, identity=None):
    tip = last(db, ref.id)
    row = find(db, identity) if identity else tip
    if not row:
        return None, None, None
    form, entry = unpack(row)
    if form.spec.hold != ref:
        raise Conflict("量程评审方案不属于所选保持版")
    return describe(row, tip), form, entry


def scope(ref):
    return f"metrology/{ref.id}"


def material(projects, form, entry):
    return projects.store.read_export(scope(form.spec.hold), form.operation, entry, LIMIT)


def replay(db, form):
    row = db.execute("SELECT * FROM cad_range_studies WHERE id=%s", (form.operation,)).fetchone()
    if row:
        if unpack(row)[0] != form:
            raise Conflict("此操作号已用于另一量程版本")
        return {"record": describe(row, last(db, row["holding_id"])), "replayed": True}


def upstream(db, ref):
    row = holds.find(db, ref.id)
    if row["seal"] != ref.seal:
        raise Conflict("请选择封存的保持版本")
    form, entry = holds.unpack(row)
    parent = holds.describe(row, holds.last(db, row["mount"]))
    installation = holds.upstream(db, form.spec.mount)
    ref_review = installation[3][1].spec.review
    review = reviews.describe(db, reviews.fetch(db, ref_review.id))
    if review["ref"] != ref_review.model_dump(mode="json"):
        raise Conflict("评审引用已变化")
    return parent, form, entry, installation, review


def stale(up):
    return any(a["latest"]["id"] != a["ref"]["id"] for a in (up[0], up[3][0], up[3][3][0], up[4]))


def read_source(projects, up):
    parent, form, entry, mount, review = up
    # Verify the pinned live versions too. A nested copy must not mask a lost source.
    holds.parent_bytes(projects, *mount)
    data = holds.material(projects, form, entry)
    return data, sources.extract(data, parent, mount[0], mount[3][0], review)


def current(up, record, base):
    if stale(up) or (record["ref"] if record else None) != (
        base.model_dump(mode="json") if base else None
    ):
        raise Conflict("量程评审或上游已更新，请从最新的保持版继续")


def verify(form, proof):
    if form.expected != proof["fingerprint"]:
        raise Conflict("量程或尺寸链已变化，请重新核对")


def preview(projects, request):
    edit = isinstance(request, design.Trial)
    ref = request.spec.hold if edit else request.hold
    identity = None if edit else request.identity
    with projects.connect() as db:
        up = upstream(db, ref)
        record, saved, entry = opening(db, ref, identity)
    if edit:
        current(up, record, request.base)
    if saved:
        material(projects, saved, entry)
    _, source = read_source(projects, up)
    q = request.spec if edit else saved.spec if saved else design.initial(ref, source)
    proof, advice = plan(q, source, request.intent if edit else "")
    if saved and not edit:
        verify(saved, proof)
    with projects.connect() as db:
        if upstream(db, ref) != up or opening(db, ref, identity)[0] != record:
            raise Conflict("核对期间依据已变，请重开")
    return {
        "parent": up[0],
        "outdated": stale(up),
        "record": record,
        "preview": proof,
        "advice": advice,
    }


def next_version(db, form):
    ref = form.spec.hold
    up = upstream(db, ref)
    record, saved, entry = opening(db, ref)
    current(up, record, form.base)
    return (record["revision"] + 1 if record else 1), up, saved, entry


def save(projects, form):
    ref = form.spec.hold
    with projects.connect() as db:
        if existing := replay(db, form):
            return existing
        before = next_version(db, form)
    no, up, saved, entry = before
    if saved:
        material(projects, saved, entry)
    data, source = read_source(projects, up)
    proof = design.compute(form.spec, source)
    verify(form, proof)
    raw = sources.package(form, no, data, proof)
    if not 0 < len(raw) <= LIMIT:
        raise Conflict("量程交接包超出容量")
    receipt = projects.store.save_export(scope(ref), form.operation, raw)
    snap = encoded({"revision": no, "form": form.model_dump(mode="json"), "archive": receipt})
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,2)")
        db.execute("SELECT pg_advisory_xact_lock(44129,3)")
        if existing := replay(db, form):
            return existing
        if next_version(db, form) != before:
            raise Conflict("保持或量程依据已变化，请重开")
        row = db.execute(
            """INSERT INTO cad_range_studies (id,holding_id,revision,parent,snapshot,seal)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
            (form.operation, ref.id, no, form.base.id if form.base else None, snap, digest(snap)),
        ).fetchone()
        return {"record": describe(row, row), "replayed": False}


def delivery(projects, ref):
    with projects.connect() as db:
        row = find(db, ref.id)
        if row["seal"] != ref.seal:
            raise Conflict("量程评审引用不一致")
        form, entry = unpack(row)
        up = upstream(db, form.spec.hold)
    _, source = read_source(projects, up)
    proof = design.compute(form.spec, source)
    verify(form, proof)
    return material(projects, form, entry)
