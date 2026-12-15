"""Receive a standalone, versioned assembly into an independent editing workspace."""

import json
from uuid import UUID, uuid4

from . import rebuild, takeover_scene
from .engine import digest, encoded
from .mechanism_memo import Memo
from .projects import Conflict
from .receive_pack import LIMIT, require
from .receive_source import read_package, summary
from .storage import ObjectUnavailable


def scope(space):
    return f"received/{space}"


def source_row(db, space):
    row = db.execute(
        "SELECT * FROM cad_received_editions WHERE workspace=%s AND imported", (space,)
    ).fetchone()
    require(row, "没有这个接收项目。请回到接收目录。")
    return row


def current(db, space):
    row = db.execute(
        "SELECT * FROM cad_received_editions WHERE workspace=%s ORDER BY revision DESC LIMIT 1",
        (space,),
    ).fetchone()
    require(row, "没有此接收项目的版本。")
    return row


def lookup(db, space, identity):
    return db.execute(
        "SELECT * FROM cad_received_editions WHERE workspace=%s AND id=%s", (space, identity)
    ).fetchone()


def describe(row):
    item = rebuild.describe(row)
    data = json.loads(bytes(row["snapshot"]))
    if (
        data.get("workspace") != str(row["workspace"])
        or data.get("imported") != row["imported"]
        or data.get("source") != row["source_sha"]
        or (row["imported"] and item["sha256"] != row["source_sha"])
    ):
        raise ObjectUnavailable("接收版本与本地副本不一致。")
    return item


def receipt(row):
    item = describe(row)
    base = json.loads(bytes(row["snapshot"]))["intake"]
    return {"workspace": str(row["workspace"]), "source": item, "summary": base}


def catalog(projects):
    with projects.connect() as db:
        rows = db.execute(
            "SELECT * FROM cad_received_editions WHERE imported ORDER BY created_at DESC LIMIT 30"
        ).fetchall()
        return {
            "items": [receipt(r) | {"latest": describe(current(db, r["workspace"]))} for r in rows]
        }


def archive(projects, row):
    item = describe(row)
    form, entry = rebuild.unpack(row)
    data = projects.store.read_export(scope(row["workspace"]), form.operation, entry, LIMIT)
    if digest(data) != item["sha256"]:
        raise ObjectUnavailable("接收对象与指定版本不符，请恢复该版备份。")
    return data


def issued(projects, row, *, display=False):
    packet = archive(projects, row)
    src, doc, form, view = read_package(
        packet, row["source_sha"] if row["imported"] else describe(row)["sha256"], display=display
    )
    expected, entry = rebuild.unpack(row)
    require(
        form == expected
        and row["revision"] == doc["revision"]
        and row["meter_id"] == UUID(src["policy"]["reference"]["id"]),
        "本地采用记录与包内版本不匹配。",
    )
    if row["imported"]:
        require(
            receipt(row)["summary"] == summary(doc, entry["sha256"], src), "接收时确认的依据已变。"
        )
    return src, doc, view, packet


def insert(db, space, form, revision, entry, meta, *, imported):
    meter = meta["meter"]
    payload = encoded(
        {
            "form": form.model_dump(mode="json"),
            "revision": revision,
            "archive": entry,
            "meter": meter,
            "workspace": str(space),
            "imported": imported,
            "source": meta["sha256"],
            "intake": meta,
        }
    )
    return db.execute(
        """INSERT INTO cad_received_editions
        (workspace,id,meter_id,notice_id,revision,parent,imported,source_sha,snapshot,seal)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            space,
            form.operation,
            UUID(meter["id"]),
            form.trial.notice.id,
            revision,
            form.trial.base.id if form.trial.base else None,
            imported,
            meta["sha256"],
            payload,
            digest(payload),
        ),
    ).fetchone()


def previously_received(db, operation, sha):
    row = db.execute(
        "SELECT * FROM cad_received_editions WHERE imported AND (id=%s OR source_sha=%s)",
        (operation, sha),
    ).fetchone()
    if row:
        require(
            row["id"] == operation and row["source_sha"] == sha,
            "相同来源版本已有另一份包，原记录已保留。",
        )
        return receipt(row)


def receive(projects, raw, sha, chosen=None):
    src, doc, form, _ = read_package(raw, sha, full=True)
    # Recover both source configurations from the supplied holding package, without a sender memo.
    takeover_scene.placed(src["held"], src["source"], Memo("receive"), fresh=True)
    meta = summary(doc, sha, src)
    if chosen is None:
        return {"summary": meta}
    require(chosen == form.operation, "所确认的采用版与文件不一致，请重新核对。")
    with projects.connect() as db:
        if prior := previously_received(db, chosen, sha):
            return prior | {"replayed": True}
    workspace = uuid4()
    entry = projects.store.save_export(scope(workspace), form.operation, raw)
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,4)")
        if prior := previously_received(db, chosen, sha):
            return prior | {"replayed": True}
        row = insert(db, workspace, form, doc["revision"], entry, meta, imported=True)
        return receipt(row) | {"replayed": False}


def origin(meta):
    return {k: meta[k] for k in ("operation", "sha256", "revision", "height", "note")}


def context(projects, space, row, *, display=False):
    with projects.connect() as db:
        first = source_row(db, space)
    if not row:
        raise Conflict("找不到该接收版本。")
    require(row["source_sha"] == first["source_sha"], "接收项目的原包标识不同。")
    original = receipt(first)
    if not row["imported"]:
        archive(projects, first)
    src, doc, view, raw = issued(projects, row, display=display)
    if not row["imported"]:
        require(
            doc.get("origin") == origin(original["summary"])
            and doc["project"]["series"] == original["summary"]["series"],
            "新版本的接收来源不符。",
        )
    return original, src, doc, view, raw


def opening(projects, space, req):
    with projects.connect() as db:
        latest = current(db, space)
        row = lookup(db, space, req.identity) if req.identity else latest
        items = db.execute(
            "SELECT * FROM cad_received_editions WHERE workspace=%s ORDER BY revision DESC LIMIT 30",
            (space,),
        ).fetchall()
    original, src, doc, view, _ = context(projects, space, row, display=True)
    require(req.notice.model_dump(mode="json") == src["policy"]["notice"], "通知与接收项目不符。")
    older, _ = takeover_scene.placed(src["held"], src["source"], projects.takeover_memo)
    with projects.connect() as db:
        require(current(db, space)["seal"] == latest["seal"], "重开时已有新的改型。")
    return {
        "receipt": original,
        "project": src["project"],
        "policy": src["policy"],
        "record": describe(row),
        "latest": describe(latest),
        "history": [describe(v) for v in items],
        "preview": doc["proof"] | {"view": view},
        "original": older["views"],
    }


def basis(projects, space, trial):
    with projects.connect() as db:
        row = current(db, space)
    rebuild.require_current(describe(row), trial)
    original, src, _, _, _ = context(projects, space, row)
    require(
        trial.notice.model_dump(mode="json") == src["policy"]["notice"], "接收项目的工艺通知不符。"
    )
    return original, src, row


def preview(projects, space, trial):
    _, src, _ = basis(projects, space, trial)
    proof, view, _ = rebuild.compute(src, trial, display=True)
    with projects.connect() as db:
        rebuild.require_current(describe(current(db, space)), trial)
    return proof | {"view": view}


def replay(db, space, form):
    row = lookup(db, space, form.operation)
    if row:
        require(not row["imported"] and rebuild.unpack(row)[0] == form, "操作号已用于另一决定。")
        return {"record": describe(row), "replayed": True}


def save(projects, space, form):
    q = form.trial
    require(
        form.confirm and not q.obstacle and q.authorization == "allow-split",
        "未确认分角、接口或退出路径，未保存。",
    )
    with projects.connect() as db:
        if prior := replay(db, space, form):
            return prior
    original, src, base = basis(projects, space, q)
    require(describe(base)["form"]["trial"]["height"] != q.height, "此高度已采用，未新增版本。")
    proof, _, files = rebuild.compute(src, q, export=True)
    require(
        proof["fingerprint"] == form.expected and not proof["report"]["geometry"]["issues"],
        "试案与实际重建不同，保留当前版本。",
    )
    num = base["revision"] + 1
    meta = original["summary"]
    raw = rebuild.package(src, form, num, proof, files, origin=origin(meta))
    require(len(raw) <= LIMIT, "交接包超出上限。")
    read_package(raw, digest(raw))
    entry = projects.store.save_export(scope(space), form.operation, raw)
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,4)")
        if prior := replay(db, space, form):
            return prior
        rebuild.require_current(describe(current(db, space)), q)
        row = insert(db, space, form, num, entry, meta, imported=False)
        return {"record": describe(row), "replayed": False}


def handover(projects, space, ref):
    with projects.connect() as db:
        row = lookup(db, space, ref.id)
    require(row and row["seal"] == ref.seal, "接收版本引用无效，请重开。")
    return context(projects, space, row)[-1]
