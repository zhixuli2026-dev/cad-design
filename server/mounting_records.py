"""Independent, versioned removable mounts under a pinned mechanical edition."""

import json

from . import batch_records as reviews
from . import mechanism_records as assemblies
from . import mounting as design
from .engine import digest, encoded
from .projects import Conflict
from .storage import ObjectUnavailable

LIMIT = 24 * 1024**2


def last(db, identity):
    return db.execute(
        "SELECT * FROM cad_seat_mounts WHERE mechanism=%s ORDER BY revision DESC LIMIT 1",
        (identity,),
    ).fetchone()


def find(db, identity):
    row = db.execute("SELECT * FROM cad_seat_mounts WHERE id=%s", (identity,)).fetchone()
    if row is None:
        raise Conflict("未找到该支承安装版")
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
            or row["mechanism"] != form.spec.mechanism.id
            or row["parent"] != (form.base.id if form.base else None)
            or not entry["bucket"]
            or entry["version"] in ("", None, "null")
            or len(entry["sha256"]) != 64
            or not 0 < entry["size"] <= LIMIT
        ):
            raise ValueError
        return form, entry
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise ObjectUnavailable("支承安装记录有误，请核对原版本") from exc


def describe(row, latest):
    form, entry = unpack(row)
    return {
        "ref": reviews.ref(row),
        "revision": row["revision"],
        "form": form.model_dump(mode="json"),
        "latest": reviews.ref(latest) | {"revision": latest["revision"]},
        "sha256": entry["sha256"],
    }


def upstream(db, ref):
    row = assemblies.get(db, ref.id)
    if row["seal"] != ref.seal:
        raise Conflict("请重开指定的机械版本")
    form, entry = assemblies.unpack(row)
    return assemblies.describe(row, assemblies.latest(db, row["review"])), form, entry


def opening(db, ref, identity=None):
    tip = last(db, ref.id)
    row = find(db, identity) if identity else tip
    if not row:
        return None, None, None
    form, entry = unpack(row)
    if form.spec.mechanism != ref:
        raise Conflict("支承安装方案不属于所选机械版")
    return describe(row, tip), form, entry


def scope(ref):
    return f"seat-mounts/{ref.id}"


def material(projects, form, entry):
    return projects.store.read_export(scope(form.spec.mechanism), form.operation, entry, LIMIT)


def verify(form, preview):
    if preview["report"]["issues"] or preview["fingerprint"] != form.expected:
        raise Conflict("定位、工具或运动结果变化，请重建后核对")


def parent_bytes(projects, form, entry, full=False):
    if full:
        assemblies.verified(projects, form, False)
    else:
        reviews.source(projects, form.spec.review)
    return assemblies.material(projects, form, entry)


def current(parent, record, base):
    if parent["latest"]["id"] != parent["ref"]["id"] or (record["ref"] if record else None) != (
        base.model_dump(mode="json") if base else None
    ):
        raise Conflict("机械版或支承方案已更新，请重开最新版")


def preview(projects, request):
    edit = isinstance(request, design.Trial)
    ref = request.spec.mechanism if edit else request.mechanism
    identity = None if edit else request.identity
    with projects.connect() as db:
        parent, form, entry = upstream(db, ref)
        record, saved, artifact = opening(db, ref, identity)
    if edit:
        current(parent, record, request.base)
    if saved:
        material(projects, saved, artifact)
    raw = parent_bytes(projects, form, entry)
    q = request.spec if edit else saved.spec if saved else design.initial(ref)
    result, _ = design.geometry(q, raw, parent, display=True)
    if not edit and saved:
        verify(saved, result)
    with projects.connect() as db:
        if upstream(db, ref)[0] != parent or opening(db, ref, identity)[0] != record:
            raise Conflict("安装依据已变化，请重新打开")
    return {"parent": parent, "record": record, "preview": result}


def replay(db, form):
    row = db.execute("SELECT * FROM cad_seat_mounts WHERE id=%s", (form.operation,)).fetchone()
    if row:
        if unpack(row)[0] != form:
            raise Conflict("此操作号已用于另一支承版本")
        return {"record": describe(row, last(db, row["mechanism"])), "replayed": True}


def next_version(db, form):
    ref = form.spec.mechanism
    info = upstream(db, ref)
    record, saved, artifact = opening(db, ref)
    current(info[0], record, form.base)
    return (record["revision"] + 1 if record else 1), info, saved, artifact


def save(projects, form):
    ref = form.spec.mechanism
    with projects.connect() as db:
        if existing := replay(db, form):
            return existing
        before = next_version(db, form)
    no, (parent, original, entry), saved, artifact = before
    if saved:
        material(projects, saved, artifact)
    raw = parent_bytes(projects, original, entry, True)
    preview, files = design.geometry(form.spec, raw, parent, export=True)
    verify(form, preview)
    data = design.package(form, no, raw, preview, files)
    if not 0 < len(data) <= LIMIT:
        raise Conflict("支承交接包超出容量")
    receipt = projects.store.save_export(scope(ref), form.operation, data)
    snap = encoded({"revision": no, "form": form.model_dump(mode="json"), "archive": receipt})
    with projects.connect() as db:
        # Same lock as the parent commit. No OCCT or object-store writes under the lock.
        db.execute("SELECT pg_advisory_xact_lock(44129,3)")
        if existing := replay(db, form):
            return existing
        if next_version(db, form) != before:
            raise Conflict("请核对更新后的机械和安装版本")
        row = db.execute(
            """INSERT INTO cad_seat_mounts (id,mechanism,revision,parent,snapshot,seal)
              VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
            (form.operation, ref.id, no, form.base.id if form.base else None, snap, digest(snap)),
        ).fetchone()
        return {"record": describe(row, row), "replayed": False}


def delivery(projects, ref):
    with projects.connect() as db:
        row = find(db, ref.id)
        if row["seal"] != ref.seal:
            raise Conflict("支承版本引用已变化")
        form, entry = unpack(row)
        parent, original, receipt = upstream(db, form.spec.mechanism)
    raw = parent_bytes(projects, original, receipt, True)
    proof, _ = design.geometry(form.spec, raw, parent)
    verify(form, proof)
    return material(projects, form, entry)
