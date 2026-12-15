"""Versioned responsibility decisions, with atomic creation of the selected station records."""

import json
from uuid import UUID, uuid4

from . import duty_plan as plan
from . import retainer_records as records
from . import shaft
from . import station_start as start
from .engine import digest, encoded
from .projects import Conflict
from .reach_policy import Ref
from .storage import ObjectUnavailable

COLUMNS = ("first_record", "second_record")


def reference(row):
    return {"id": str(row["id"]), "seal": row["seal"]}


def fetch(db, identity):
    return db.execute("SELECT * FROM cad_duty_plans WHERE id=%s", (identity,)).fetchone()


def head(db, series):
    return db.execute(
        "SELECT id,seal,revision FROM cad_duty_plans WHERE series=%s ORDER BY revision DESC LIMIT 1",
        (series,),
    ).fetchone()


def unpack(row):
    if not row:
        raise Conflict("没有这版分工，请刷新")
    try:
        raw = bytes(row["snapshot"])
        value = json.loads(raw)
        form = plan.Accept.model_validate(value["form"])
        proof = value["proof"]
        if (
            digest(raw) != row["seal"]
            or form.operation != row["id"]
            or (form.base.id if form.base else None) != row["parent"]
            or str(row["series"]) != value["series"]
            or row["revision"] != value["revision"]
            or digest(encoded(proof["report"])) != proof["fingerprint"]
            or proof["report"]["format"] != plan.FORMAT
        ):
            raise ValueError
        if "change" in value:
            from .duty_change import validate_saved

            validate_saved(value, form)
        plan.confirm(form, proof, deferred="change" in value)
        for column, duty, link in zip(COLUMNS, form.duties, value["links"], strict=True):
            if (
                (UUID(link["id"]) if link else None) != row[column]
                or bool(link) != bool(duty.owner)
                or duty.link
                and link != duty.link.model_dump(mode="json")
            ):
                raise ValueError
        return value
    except (TypeError, AttributeError, KeyError, IndexError, ValueError, Conflict) as exc:
        raise ObjectUnavailable("分工依据不完整，请核对该版备份") from exc


def verify_link(record, value, ref, task):
    r = task["report"]
    c = r["chosen"]
    t = value["save"]["job"]
    if not (
        reference(record) == ref
        and value["dependencies"]["sample"] == records.LOCAL
        and value["object"]["sha256"] == r["query"]["sha256"]
        and value["object"]["size"] == r["query"]["size"]
        and t["expected"] == c["fixed"]
        and t["request"]["parent"]["expected"] == c["parent"]
        and value["location"]["targetKey"] == r["target"]["key"]
        and value["location"]["endKey"] == c["end"]["key"]
        and value["location"]["midY"] == c["y"]
        and value["report"]["reach"] == c["reach"]
        and not value["report"]["issues"]
    ):
        raise Conflict("该版工位的来件、测量段、定位或固定条件不匹配，不能沿用")


def current(db, row):
    return db.execute(
        "SELECT id,seal,revision FROM cad_retainer_records WHERE series=%s ORDER BY revision DESC LIMIT 1",
        (row["series"],),
    ).fetchone()


def summary(row, value):
    return {
        "ref": reference(row),
        "series": str(row["series"]),
        "revision": row["revision"],
        "created": row["created_at"].isoformat(),
        "title": value["form"]["title"],
        "source": value["form"]["query"]["sha256"],
        "decision": value["form"]["decision"],
        "targets": [t["report"]["target"]["name"] for t in value["proof"]["report"]["tasks"]],
        "owners": [d["owner"] for d in value["form"]["duties"]],
    }


def history(projects, before=None):
    with projects.connect() as db:
        query = "SELECT * FROM cad_duty_plans "
        params = ()
        if before:
            cursor = fetch(db, before)
            if not cursor:
                raise Conflict("请刷新分工记录")
            query += "WHERE (created_at,id)<(%s,%s) "
            params = (cursor["created_at"], before)
        rows = db.execute(query + "ORDER BY created_at DESC,id DESC LIMIT 31", params).fetchall()
        items = []
        for row in rows[:30]:
            try:
                items.append(summary(row, unpack(row)))
            except ObjectUnavailable:
                items.append({"unavailable": str(row["id"])})
        return {"items": items, "more": len(rows) > 30}


def describe(db, row):
    value = unpack(row)
    latest = head(db, row["series"])
    stations = []
    for ref, task in zip(value["links"], value["proof"]["report"]["tasks"], strict=True):
        if not ref:
            stations.append(None)
            continue
        station = records.fetch(db, UUID(ref["id"]))
        obj = records.unpack(station)
        verify_link(station, obj, ref, task)
        tip = current(db, station)
        stations.append(
            {
                "item": records.describe(station, obj, detail=True),
                "latest": reference(tip) | {"revision": tip["revision"]},
            }
        )
    return (
        summary(row, value)
        | value
        | {
            "stations": stations,
            "latest": reference(latest) | {"revision": latest["revision"]},
        }
    )


def read(projects, identity):
    with projects.connect() as db:
        return describe(db, fetch(db, identity))


def source(projects, base):
    with projects.connect() as db:
        row = fetch(db, base.id)
        value = unpack(row)
        if row["seal"] != base.seal:
            raise Conflict("分工版本已变，需重新读取")
    i = next(i for i, x in enumerate(value["links"]) if x)
    link = value["links"][i]
    record, obj, _, raw = records.material(projects, Ref.model_validate(link))
    verify_link(record, obj, link, value["proof"]["report"]["tasks"][i])
    return raw


def prepare(projects, form, raw, task, job):
    # Use the same first-edition schema as a single station. Never mutate a linked design.
    report = task["report"]
    item = start.first(
        uuid4(),
        form.title + " · " + report["target"]["name"],
        form.reason,
        "核实靠紧与量具重复性、工具和分工节拍",
        report,
        job,
    )
    return capture(projects, item, raw, item.operation, 1, start_task=task)


def capture(projects, item, raw, series, revision, *, start_task=None, change=None, control=None):
    job = item.job
    trial = job.request.parent.request.trial
    calculated = records.calculate(job, item.view)
    deps = records.dependencies(trial, records.LOCAL)
    data = item.model_dump(mode="json")
    entry = projects.store.save_review(f"{records.SCOPE}/local/{item.operation}", trial.sha256, raw)
    entry["origin"] = str(item.operation)
    sealed = encoded(
        {
            "format": records.FORMAT,
            "series": str(series),
            "revision": revision,
            "save": data,
            "object": entry,
            "dependencies": deps,
            "delta": None,
            **({"start": start_task} if start_task else {}),
            **({"change": change} if change else {}),
            **({"control": control} if control else {}),
            **calculated,
        }
    )
    return (item, series, revision, records.request_key(data, change, start_task, control), sealed)


def replay(db, row, command):
    stored = unpack(row)
    if "change" in stored or stored["form"] != command:
        raise Conflict("操作编号已用于另一项分工，请核对原版")
    return {"board": describe(db, row), "replayed": True}


def parent(db, form):
    if not form.base:
        return form.operation, 1
    row = fetch(db, form.base.id)
    unpack(row)
    if row["seal"] != form.base.seal or head(db, row["series"])["id"] != row["id"]:
        raise Conflict("这个分工已有后续版本或依据已变，请核对最新版")
    return row["series"], row["revision"] + 1


@shaft.record_session()
def save(projects, form, raw):
    command = form.model_dump(mode="json")
    if form.query.size != len(raw) or digest(raw) != form.query.sha256:
        raise Conflict("分工来件已变，请重新核对")
    with projects.connect() as db:
        old = fetch(db, form.operation)
        if old:
            return replay(db, old, command)
        parent(db, form)
    proof, jobs = plan.plan(form.query, raw, display=False)
    plan.confirm(form, proof)
    tasks = proof["report"]["tasks"]
    # Re-read the original objects and recompute each linked design before any writes.
    for duty, task in zip(form.duties, tasks, strict=True):
        if duty.link:
            row, val, _, original = records.verify(projects, duty.link, fresh=True)
            verify_link(row, val, duty.link.model_dump(mode="json"), task)
            if raw != original:
                raise Conflict("关联的工件原始文件不同")
    prepared = [
        prepare(projects, form, raw, task, job) if duty.owner and not duty.link else None
        for duty, task, job in zip(form.duties, tasks, jobs, strict=True)
    ]
    # Only short PG work below. A rollback leaves every prior edition unchanged.
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,1)")
        old = fetch(db, form.operation)
        if old:
            return replay(db, old, command)
        series, number = parent(db, form)
        links = []
        for duty, task, new in zip(form.duties, tasks, prepared, strict=True):
            if duty.link:
                row = db.execute(
                    "SELECT * FROM cad_retainer_records WHERE id=%s FOR UPDATE", (duty.link.id,)
                ).fetchone()
                value = records.unpack(row)
                verify_link(row, value, duty.link.model_dump(mode="json"), task)
                if current(db, row)["id"] != row["id"]:
                    raise Conflict("关联工位已有新版，请复核后再分配")
                links.append(reference(row))
            elif new:
                links.append(records.insert(db, *new)["record"]["ref"])
            else:
                links.append(None)
        return publish(db, form, series, number, command, proof, links)


def publish(db, form, series, number, command, proof, links, *, change=None):
    sealed = encoded(
        {
            "series": str(series),
            "revision": number,
            "form": command,
            "proof": proof,
            "links": links,
            **({"change": change} if change else {}),
        }
    )
    row = db.execute(
        """INSERT INTO cad_duty_plans
           (id,series,revision,parent,first_record,second_record,snapshot,seal)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            form.operation,
            series,
            number,
            form.base.id if form.base else None,
            *[UUID(link["id"]) if link else None for link in links],
            sealed,
            digest(sealed),
        ),
    ).fetchone()
    return {"board": describe(db, row), "replayed": False}
