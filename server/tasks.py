"""Versioned support-station design briefs. Never persist previews or run a saved instruction."""

from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import allowances, axial
from .engine import digest, encoded
from .projects import Conflict


class TaskRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    version: int = Field(gt=0, lt=2**31, strict=True)
    base: int = Field(gt=0, lt=2**31, strict=True)
    title: str = Field(min_length=1, max_length=48)
    stamp: str = Field(pattern="^[a-f0-9]{64}$")

    @field_validator("title")
    @classmethod
    def label(cls, value):
        return axial.identifier(value)


def proof(summary, ref):
    return bind(digest(encoded(summary)), ref)


def bind(calculation, ref):
    return calculation if ref is None else digest(encoded([calculation, ref]))


def snapshot(summary, task_id, version, title):
    ctx = summary["context"]
    owners = allowances.contacts(ctx)
    inputs = ctx["inputs"]
    fields = {"id": str(task_id), "version": version, "base": ctx["base"], "title": title}
    data = {
        "conditions": ctx["requirements"],
        "changes": ctx.get("amendment", {}).get("changes"),
        "inputs": inputs,
        "missing": [
            {"key": key, "owner": owners[key]}
            for key in axial.terms("end")
            if not any(t["key"] == key for t in inputs["links"])
        ],
        "best": summary["best"],
        "calculation": proof(summary, None),
    }
    ref = TaskRef(**fields, stamp=digest(encoded([fields, data])))
    return {**data, "ref": ref.model_dump(mode="json")}


def matches(summary, ref):
    return snapshot(summary, ref["id"], ref["version"], ref["title"])["ref"] == ref


def require_latest(db, project, base, ref):
    if ref is None:
        return
    row = db.execute(
        """SELECT snapshot FROM cad_brief_tasks WHERE project=%s AND task=%s
         ORDER BY generation DESC LIMIT 1""",
        (project, ref["id"]),
    ).fetchone()
    if not row or row["snapshot"]["ref"] != ref or ref["base"] != base:
        raise Conflict("任务或工位已经更新。请关闭本次试算并重新读取，核对差异后再接手")


def replay(db, project, request):
    row = db.execute(
        """SELECT snapshot,request_hash FROM cad_brief_tasks
         WHERE project=%s AND operation=%s""",
        (project, request.operation),
    ).fetchone()
    if row:
        if row["request_hash"] != digest(encoded(request.model_dump(mode="json"))):
            raise Conflict("保存编号已用于另一项任务或内容")
        return {**row["snapshot"], "replayed": True}
    return None


def append(db, project, request, summary, ref):
    # The caller holds this project's head lock. A racing commit or edit cannot pass us.
    prior = replay(db, project, request)
    if prior:
        return prior
    require_latest(db, project, request.base, ref)
    if ref:
        if ref["title"] != request.title:
            raise ValueError("续存须沿用原任务名。要保留另一项方案，请另存任务")
        if matches(summary, ref):
            raise ValueError("任务内容未变，无需重复保存")
    elif db.execute(
        """SELECT 1 FROM cad_brief_tasks WHERE project=%s AND generation=1
            AND snapshot->'ref'->>'title'=%s""",
        (project, request.title),
    ).fetchone():
        raise Conflict("已有同名任务，请换一个名称或接手原任务")
    uid = UUID(ref["id"]) if ref else uuid4()
    number = ref["version"] + 1 if ref else 1
    record = snapshot(summary, uid, number, request.title)
    db.execute(
        """INSERT INTO cad_brief_tasks
        (project,task,generation,base,client,operation,request_hash,snapshot)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            project,
            uid,
            number,
            request.base,
            request.client,
            request.operation,
            digest(encoded(request.model_dump(mode="json"))),
            Jsonb(record),
        ),
    )
    return {**record, "replayed": False}


def describe(manifest):
    """Compare the references engineers actually consume, even if the resulting size is equal."""
    route = manifest.get("route")
    stop = manifest.get("stop", {}).get("spec")
    chain = manifest.get("axial", {}).get("inputs")
    items = {
        "检测头": manifest.get("boundary", {}).get("revision", "BOX"),
        "交线偏差": f"±{manifest['dev']:g} mm",
        "共角": "锁定" if manifest["locked"] else "可分角",
        "动作": f"抬 {route['lift']:g}，让 {route['offset']:g}，净空 {route['clearance']:g}"
        if route
        else "未采用",
        "止挡": f"Ø{stop['diameter']:g}，底脚 {stop['foot']:g}，退销 {stop['stroke']:g}"
        if stop
        else "未采用",
        "轴向定位": ("端面" if chain["datum"] == "end" else "中心") if chain else "未采用",
    }
    for size, seat in manifest["spec"].items():
        items[f"Ø{size} 座"] = f"{seat['angle']}°，{seat['height']:g} mm"
    names = {"edge": "折边", "travel": "实际让位", "locate": "定位", "length": "全长"}
    for term in chain["links"] if chain else []:
        source = term["source"]
        ref = (
            term["owner"] + " · " + term["reference"]
            if source == "project"
            else "演练"
            if source == "sample"
            else "手改"
        )
        items[names[term["key"]]] = f"{term['low']:g} 至 {term['high']:g} · {ref}"
    return items


def compare_bases(old, current):
    a, b = describe(old), describe(current)
    return [
        {"field": k, "before": a.get(k, "未定"), "after": b.get(k, "未定")}
        for k in sorted(set(a) | set(b))
        if a.get(k) != b.get(k)
    ]


def list_tasks(db, project, head, manifest):
    latest = db.execute(
        """SELECT DISTINCT ON (task) snapshot,base,created_at
        FROM cad_brief_tasks WHERE project=%s ORDER BY task,generation DESC""",
        (project,),
    ).fetchall()
    used = {
        r["id"]: r["adopted"]
        for r in db.execute(
            """
       SELECT manifest->'brief'->'task'->>'id' AS id,max(revision) AS adopted
       FROM cad_revisions WHERE project=%s AND revision<=%s AND manifest->'brief'->'task' IS NOT NULL
       GROUP BY 1""",
            (project, head),
        )
    }
    original = {}
    active = manifest.get("brief", {}).get("task")
    out = []
    for row in sorted(latest, key=lambda r: r["created_at"], reverse=True):
        saved = row["snapshot"]
        base = row["base"]
        if base not in original:
            original[base] = db.execute(
                "SELECT manifest FROM cad_revisions WHERE project=%s AND revision=%s",
                (project, base),
            ).fetchone()["manifest"]
        old = original[base]
        ref = saved["ref"]
        out.append(
            {
                **saved,
                "active": active == ref,
                "lastUsed": used.get(ref["id"]),
                "delta": compare_bases(old, manifest) if base != head else [],
                "carry": (
                    old.get("boundary") == manifest.get("boundary")
                    and old.get("axial", {}).get("inputs")
                    == manifest.get("axial", {}).get("inputs")
                    and not saved["conditions"]["sample"]
                ),
            }
        )
    return {"revision": head, "tasks": out}
