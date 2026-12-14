"""Immutable M12 retainer studies. Read history without fetching geometry, re-prove before reuse."""

import json
from threading import Lock
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from . import changeover, fence, fence_check, incoming, practice, retainer, retainer_model, shaft
from . import reach_policy as reach
from . import retainer_plan as rp
from .chain_plan import Input
from .datum import get
from .engine import VERSION, digest, encoded
from .projects import Conflict
from .reach_policy import Ref
from .storage import ObjectUnavailable

FORMAT = "cad-design/M12-history-1"
SCOPE = "M12-retainer"
LOCAL = "workpiece.step"
_reading = Lock()
Part = Literal["A", "B", "toolA", "toolB", "base", "table", "floor", "jaw", "shaft"]


class View(Input):
    index: int = Field(ge=0, le=19, strict=True)
    reverse: bool = Field(strict=True)
    mode: int = Field(ge=0, le=2, strict=True)
    picked: Part | None


class Save(Input):
    operation: UUID
    base: Ref | None
    mode: Literal["new", "append", "fork"]
    title: str = Field(min_length=1, max_length=48)
    reason: str = Field(min_length=1, max_length=180)
    todo: str = Field(max_length=180)
    view: View
    job: rp.Generate

    @field_validator("title", "reason", "todo")
    @classmethod
    def clean(cls, v):
        if v and not v.isprintable():
            raise ValueError("请使用单行文字")
        return v

    @model_validator(mode="after")
    def branch(self):
        if (self.mode == "new") != (self.base is None):
            raise ValueError("接续方式与来源不符")
        return self


class Change(Input):
    base: Ref
    setup: rp.Setup


class Export(Input):
    base: Ref
    job: rp.Generate


def check_view(report, view):
    if view.index >= len(report["path"]):
        raise ValueError("记录的操作步已不存在")
    pose = report["path"][view.index]
    allowed = {"A", "B", "base", "table", "jaw", None}
    allowed.update("tool" + "AB"[i] for i in pose["drivers"])
    if view.mode == 1 and pose["stage"] == "work":
        allowed.add("shaft")
    if view.mode == 1 or (view.mode == 0 and {"bodyFloor", "floor"}.intersection(report["issues"])):
        allowed.add("floor")
    if view.picked not in allowed:
        raise ValueError("该步骤和视图中没有选中实例，请重新选择")


def source_for(trial):
    name = next(
        (
            k
            for k, h in shaft.PINS.items()
            if h == trial.sha256 and k.startswith(f"shaft-{trial.diameter}-")
        ),
        None,
    )
    if name is None:
        raise Conflict("只保存工位样件目录内的原件。当前来件仍可临时试算")
    label = name.removesuffix(".step").split("-")[-1]
    return name, shaft.example(trial.diameter, label)


def dependencies(trial, name):
    # Check the actual files used for exact output as well as the lesson and solver receipts.
    files = [f"fence-{trial.pitch}-{k}.step" for k in ("base", "carrier")]
    if trial.diameter == 20:
        files.append("fence-20-seat.step")
    pins = {name: trial.sha256}
    for key in files:
        try:
            sha = digest((shaft.ROOT / key).read_bytes())
        except OSError as exc:
            raise Conflict("工位原件缺失，暂不能继续设计") from exc
        if sha != fence_check.PINS[key]:
            raise Conflict("工位原件版本已变，暂不能继续设计")
        pins[key] = sha
    return {
        "sample": name,
        "files": pins,
        "station": trial.source,
        "window": changeover.SHA,
        "engine": VERSION,
        "jawSeed": digest(retainer_model.jaw_seed()),
        "screwSeed": digest(retainer_model.screw_seed()),
    }


def calculate(job, view):
    report, parent, _ = rp.solve(job.request)
    if digest(encoded(report)) != job.expected:
        raise Conflict("试算摘要不一致，请重新核对当前方案")
    check_view(report, view)
    opt = parent["options"][parent["selected"]]
    return {
        "report": report,
        "location": {
            "midY": parent["position"],
            "slack": parent["slack"],
            "window": opt["window"],
            "endKey": opt["end"]["key"],
            "targetKey": parent["target"]["key"],
            "rays": [r["code"] for r in parent["poses"][0]["rays"]],
        },
    }


def inspect(trial, raw, *, fresh=False):
    # The isolated STEP reader has one slot. Reopen always re-reads the pinned original.
    # For edits reuse only a prior inspection of these exact bytes in this process.
    with _reading:
        if not fresh:
            try:
                entry = get(shaft.catalog(trial), trial.basis, trial.source)
            except Conflict:
                pass
            else:
                if (
                    entry["sha256"] == digest(raw) == trial.sha256
                    and entry["diameter"] == trial.diameter
                ):
                    return
        info = shaft.inspect(
            shaft.Read(**trial.model_dump(include=set(shaft.Read.model_fields))), raw
        )
        if info["basis"] != trial.basis:
            raise Conflict("装配基准与原记录不同，请检查来件和选面")


def difference(old, new):
    prior = old["request"]["setup"]
    later = new["request"]["setup"]
    changed = [k for k in sorted(later) if prior[k] != later[k]]
    affected = []
    if "length" in changed:
        affected.extend(["screw.step", "screw.sc", "A", "B"])
    if "thread" in changed:
        affected.extend(["jaw.step", "jaw.sc"])
    if set(changed).intersection({"drive", "diameter"}):
        affected.append("tool")
    if set(changed).intersection({"setback", "drop"}):
        affected.append("stationSpace")
    margins = {r["id"]: r["slack"] for r in old["checks"]}
    return {
        "edits": {k: [prior[k], later[k]] for k in changed},
        "affected": affected,
        "slack": {
            r["id"]: [margins[r["id"]], r["slack"]]
            for r in new["checks"]
            if margins[r["id"]] != r["slack"]
        },
        "previousIssues": old["issues"],
    }


def request_key(save, change, start=None, control=None):
    if control is not None:
        return digest(encoded({"save": save, "change": change, "control": control}))
    if start is not None:
        return digest(encoded({"save": save, "start": start}))
    # Keep the V0.38 hash for ordinary records, bind a replacement to its receipt.
    return digest(encoded(save if change is None else {"save": save, "change": change}))


def local_object(value, trial):
    """Origin is assigned by the service, never taken from a client path or filename."""
    entry = value["object"]
    if "start" in value:
        receipt = value["start"]
        report = receipt["report"]
        choice = report["chosen"]
        query = report["query"]
        return (
            value["dependencies"]["sample"] == LOCAL
            and "change" not in value
            and value["save"]["base"] is None
            and value["revision"] == 1
            and value["series"] == entry["origin"] == value["save"]["operation"]
            and query["size"] == entry["size"]
            and query["sha256"] == trial.sha256
            and report["format"] == "cad-design/M12-start-1"
            and report["outcome"] == "ready"
            and digest(encoded(report)) == receipt["fingerprint"]
            and report["basis"] == trial.basis
            and report["target"]["key"] == trial.target
            and choice["end"]["key"] == trial.datumKey
            and not choice["issues"]
            and choice["fixed"] == value["save"]["job"]["expected"]
            and choice["parent"] == value["save"]["job"]["request"]["parent"]["expected"]
            and choice["reach"] == value["report"]["reach"]
            and choice["y"] == value["location"]["midY"]
            and choice["axes"] == value["report"]["axes"]
        )
    if value["dependencies"]["sample"] != LOCAL:
        return "origin" not in entry
    if not value["save"]["base"] or str(UUID(str(entry["origin"]))) != entry["origin"]:
        return False
    if "change" not in value:
        return True  # A subsequent edit inherits its verified parent's exact object.
    q = value["change"]["report"]["query"]
    return (
        q["sample"] == "local"
        and q["sha256"] == trial.sha256
        and q["size"] == entry["size"]
        and entry["origin"] == value["save"]["operation"]
    )


def valid_change(change, save):
    if change is None:
        return True
    report = change["report"]
    trial = save.job.request.parent.request.trial
    return (
        save.mode == "append"
        and report["outcome"] in ("keep", "rebuild")
        and report["format"] == "cad-design/M12-replacement-1"
        and digest(encoded(report)) == change["fingerprint"]
        and report["query"]["base"] == save.base.model_dump(mode="json")
        and report["query"]["selection"]
        == {"basis": trial.basis, "target": trial.target, "end": trial.datumKey}
        and report["new"]["sha256"] == trial.sha256
        and report["proposal"]["fixed"] == save.job.expected
        and report["proposal"]["parent"] == save.job.request.parent.expected
    )


def unpack(row):
    if not row:
        raise Conflict("未找到这版方案，请刷新列表")
    raw = bytes(row["snapshot"])
    if digest(raw) != row["seal"]:
        raise ObjectUnavailable("记录校验失败，不能按这版继续")
    try:
        value = json.loads(raw)
        save = Save.model_validate(value["save"])
        if not (
            value["format"] == FORMAT
            and value["series"] == str(row["series"])
            and value["revision"] == row["revision"]
            and save.operation == row["id"]
            and (save.base.id if save.base else None) == row["parent"]
            and request_key(
                value["save"], value.get("change"), value.get("start"), value.get("control")
            )
            == row["request_hash"]
            and valid_change(value.get("change"), save)
            and reach.validate(value, save)
            and local_object(value, save.job.request.parent.request.trial)
            and digest(encoded(value["report"])) == save.job.expected
            and rp.Ask.model_validate(value["report"]["request"]) == save.job.request
            and value["object"]["sha256"] == save.job.request.parent.request.trial.sha256
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, Conflict) as exc:
        raise ObjectUnavailable("方案格式或来源不符，不能按这版继续") from exc
    return value


def describe(row, value, *, detail=False):
    item = value["save"]
    report = value["report"]
    trial = report["request"]["parent"]["request"]["trial"]
    head = {
        "ref": {"id": str(row["id"]), "seal": row["seal"]},
        "created": row["created_at"].isoformat(),
        "revision": value["revision"],
        "series": value["series"],
        "title": item["title"],
        "diameter": trial["diameter"],
        "land": report["land"],
        "datum": report["datum"],
        "issues": report["issues"],
    }
    if "control" in value:
        if detail:
            head["control"] = value["control"]
        else:
            head["scope"] = value["control"]["scope"]
    if detail:
        head.update(
            {k: value[k] for k in ("format", "report", "location", "dependencies", "delta")}
        )
        head.update({k: item[k] for k in ("view", "reason", "todo", "base", "mode")})
        head["fingerprint"] = item["job"]["expected"]
        if "start" in value:
            head["start"] = value["start"]
        if "change" in value:
            head["change"] = value["change"]
    return head


def fetch(db, identity):
    return db.execute("SELECT * FROM cad_retainer_records WHERE id=%s", (identity,)).fetchone()


def history(projects, offset=0, before=None):
    with projects.connect() as db:
        if before is None:
            rows = db.execute(
                "SELECT * FROM cad_retainer_records ORDER BY created_at DESC,id DESC LIMIT 31 OFFSET %s",
                (offset,),
            ).fetchall()
        else:
            # The anchor may itself be a damaged entry. Only its ordering keys are needed.
            anchor = db.execute(
                "SELECT created_at, id FROM cad_retainer_records WHERE id=%s", (before,)
            ).fetchone()
            if not anchor:
                raise Conflict("列表位置已失效，请刷新方案")
            rows = db.execute(
                "SELECT * FROM cad_retainer_records WHERE (created_at,id) < (%s,%s) "
                "ORDER BY created_at DESC,id DESC LIMIT 31",
                (anchor["created_at"], anchor["id"]),
            ).fetchall()
    entries = []
    for row in rows[:30]:
        try:
            entries.append(describe(row, unpack(row)))
        except ObjectUnavailable:
            # A damaged row must not hide other work.
            entries.append({"unavailable": str(row["id"])})
    return {"items": entries, "more": len(rows) > 30}


def read(projects, identity):
    with projects.connect() as db:
        row = fetch(db, identity)
    return describe(row, unpack(row), detail=True)


def material(projects, ref):
    with projects.connect() as db:
        row = fetch(db, ref.id)
    value = unpack(row)
    if row["seal"] != ref.seal:
        raise Conflict("方案标识与当前记录不符，请重新查阅")
    save = Save.model_validate(value["save"])
    trial = save.job.request.parent.request.trial
    if value["dependencies"]["sample"] == LOCAL:
        name, sample = LOCAL, None
        scope = f"{SCOPE}/local/{value['object']['origin']}"
    else:
        name, sample = source_for(trial)
        scope = SCOPE
    if dependencies(trial, name) != value["dependencies"]:
        raise Conflict("原件、建模依据或内核版本已变，保留历史记录")
    raw = projects.store.read_review(scope, trial.sha256, value["object"], incoming.MAX_BYTES)
    if digest(raw) != trial.sha256 or (sample is not None and sample != raw):
        raise Conflict("原件与登记样件不一致，不能续改")
    return row, value, save, raw


def recheck(value, save, raw, *, fresh=False):
    inspect(save.job.request.parent.request.trial, raw, fresh=fresh)
    evidence = calculate(save.job, save.view)
    if any(encoded(v) != encoded(value[k]) for k, v in evidence.items()):
        raise Conflict("当前重算与已存结果不一致，不能沿用原结论")


def verify(projects, ref, *, fresh=False):
    row, value, save, raw = material(projects, ref)
    recheck(value, save, raw, fresh=fresh)
    return row, value, save.job.request, raw


@shaft.record_session()
def reopen(projects, ref):
    row, value, req, _ = verify(projects, ref, fresh=True)
    trial = req.parent.request.trial
    result = changeover.evaluate(
        changeover.Study(
            **trial.model_dump(include=set(changeover.Study.model_fields)), axial="proxy72"
        )
    )
    parent = fence.plan(req.parent.request)
    design = retainer.plan(req)
    if (
        parent["fingerprint"] != req.parent.expected
        or design["fingerprint"] != value["save"]["job"]["expected"]
    ):
        raise Conflict("重建期间依据变化，请重新核实")
    return {
        "record": describe(row, value, detail=True),
        "parent": parent,
        "result": result,
        "design": design,
        "data": practice.start(),
    }


@shaft.record_session()
def revise(projects, form):
    _, value, req, _ = verify(projects, form.base)
    design = retainer.plan(rp.Ask(parent=req.parent, setup=form.setup))
    return {**design, "delta": difference(value["report"], design["report"])}


@shaft.record_session()
def generate(projects, form):
    _, _, req, _ = verify(projects, form.base)
    if form.job.request.parent != req.parent:
        raise Conflict("原工位或定位已变化，不能沿用此记录出件")
    return retainer.generate(form.job)


def replay(row, key):
    value = unpack(row)
    if row["request_hash"] != key:
        raise Conflict("保存编号已用于其他内容，请刷新列表后核对")
    return {"record": describe(row, value, detail=True), "replayed": True}


def declare(projects, action: reach.Declare):
    with projects.connect() as db:
        parent = unpack(fetch(db, action.base.id))
    original = Save.model_validate(parent["save"])
    form = original.model_copy(
        update={
            "operation": action.operation,
            "mode": "append",
            "base": action.base,
            "reason": action.reason,
        }
    )
    return save(projects, form, directive=action)


@shaft.record_session()
def save(projects, form, *, change=None, upload=None, start=None, directive=None):
    request = form.model_dump(mode="json")
    if start is not None and (change is not None or form.base or upload is None):
        raise Conflict("新建工位必须从本次来件及委托开始")
    control = None
    with projects.connect() as db:
        if form.base:
            source = fetch(db, form.base.id)
            prior = unpack(source)
            if source["seal"] != form.base.seal:
                raise Conflict("来源已变，请按原版重新确认")
            control = reach.transition(prior, form, change, directive)
        elif directive:
            raise Conflict("请先保存明确的工位版本")
        existing = fetch(db, form.operation)
    key = request_key(request, change, start, control)
    if existing:
        return replay(existing, key)

    job = form.job
    trial = job.request.parent.request.trial
    original = None
    parent = None
    series = form.operation
    number = 1
    if form.base:
        parent, original, req, old_raw = verify(projects, form.base)
        if change is not None:
            if (
                not valid_change(change, form)
                or change["report"]["source"] != original["save"]["job"]["expected"]
                or change["report"]["old"]["sha256"] != req.parent.request.trial.sha256
                or job.request.setup != req.setup
            ):
                raise Conflict("换件与原有的工位依据不符")
        elif req.parent != job.request.parent:
            raise Conflict("不能借接续保存替换工件、定位或测量条件")
        if form.mode == "append":
            series = parent["series"]
            number = parent["revision"] + 1
    if upload is not None:
        if start is not None:
            q = start["report"]["query"]
        elif original and change is not None:
            q = change["report"]["query"]
        else:
            raise Conflict("本地工件需先完成工位设计或换件核对")
        if (
            (start is None and q["sample"] != "local")
            or q["sha256"] != trial.sha256
            or q["size"] != len(upload)
            or digest(upload) != trial.sha256
        ):
            raise Conflict("已选工件与换件记录不符")
        name, raw = LOCAL, upload
    elif original and change is None:
        name, raw = original["dependencies"]["sample"], old_raw
    else:
        name, raw = source_for(trial)
    if not original or change is not None:
        inspect(trial, raw)
    result = calculate(job, form.view)
    deps = dependencies(trial, name)
    delta = (
        difference(original["report"], result["report"]) if original and change is None else None
    )
    # No geometry work under the transaction lock. Lock order is independent of series.
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(3812,hashtext(%s))", (str(form.operation),))
        existing = fetch(db, form.operation)
        if existing:
            return replay(existing, key)
        if parent:
            locked = db.execute(
                "SELECT * FROM cad_retainer_records WHERE id=%s FOR UPDATE", (parent["id"],)
            ).fetchone()
            unpack(locked)
            if locked["seal"] != form.base.seal:
                raise Conflict("来源已变，未保存新版本")
            if (
                form.mode == "append"
                and db.execute(
                    "SELECT 1 FROM cad_retainer_records WHERE series=%s AND revision >= %s",
                    (series, number),
                ).fetchone()
            ):
                raise Conflict("这版已有后续修改。可另存方案，或查阅较新版")
        if parent and change is None:
            entry = original["object"]
        elif upload is not None:
            entry = projects.store.save_review(f"{SCOPE}/local/{form.operation}", trial.sha256, raw)
            entry["origin"] = str(form.operation)
        else:
            entry = projects.store.save_review(SCOPE, trial.sha256, raw)
        sealed = encoded(
            {
                "format": FORMAT,
                "series": str(series),
                "revision": number,
                "save": request,
                "object": entry,
                "dependencies": deps,
                "delta": delta,
                **({"change": change} if change is not None else {}),
                **({"start": start} if start is not None else {}),
                **({"control": control} if control is not None else {}),
                **result,
            }
        )
        return insert(db, form, series, number, key, sealed)


def insert(db, form, series, number, key, sealed):
    row = db.execute(
        """INSERT INTO cad_retainer_records
           (id,series,revision,parent,request_hash,snapshot,seal)
           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            form.operation,
            series,
            number,
            form.base.id if form.base else None,
            key,
            sealed,
            digest(sealed),
        ),
    ).fetchone()
    return {"record": describe(row, unpack(row), detail=True), "replayed": False}
