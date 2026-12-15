"""Rebuild from a versioned impact note, never mutate a source assembly."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool, field_validator

from . import batch_records, concept_records, fence, takeover_scene
from . import rebuild_shape as geometry
from . import takeover_records as notes
from .chain_check import mesh
from .chain_plan import Input
from .datum import Sha
from .engine import digest, encoded
from .mechanism_geometry import read
from .metrology_source import unpack as extract
from .projects import Conflict
from .reach_policy import Ref
from .storage import ObjectUnavailable

FORMAT = "cad-design/M12-rebuild-1"
LIMIT = 64 * 1024**2


class Open(Input):
    notice: Ref
    identity: UUID | None


class Trial(Input):
    notice: Ref
    base: Ref | None
    authorization: Literal["inspect", "common", "allow-split"]
    height: float = Field(strict=True, ge=36, le=50)
    obstacle: StrictBool

    @field_validator("height")
    @classmethod
    def grid(cls, v):
        if round(v, 2) != v:
            raise ValueError("高度按 0.01 mm 取值")
        return v


class Save(Input):
    trial: Trial
    operation: UUID
    expected: Sha
    confirm: StrictBool
    note: str = Field(min_length=1, max_length=156)

    @field_validator("note")
    @classmethod
    def plain(cls, text):
        if not text.isprintable():
            raise ValueError("请单行说明改型依据")
        return text


def fetch(db, key):
    row = db.execute("SELECT * FROM cad_insert_versions WHERE id=%s", (key,)).fetchone()
    if not row:
        raise Conflict("找不到所选的支承版本。")
    return row


def latest(db, key):
    return db.execute(
        "SELECT * FROM cad_insert_versions WHERE meter_id=%s ORDER BY revision DESC LIMIT 1", (key,)
    ).fetchone()


def scope(key):
    return f"inserts/{key}"


def unpack(row):
    try:
        data = bytes(row["snapshot"])
        value = json.loads(data)
        form = Save.model_validate(value["form"])
        entry = value["archive"]
        if (
            digest(data) != row["seal"]
            or value["form"] != form.model_dump(mode="json")
            or form.operation != row["id"]
            or form.trial.notice.id != row["notice_id"]
            or value["revision"] != row["revision"]
            or value["meter"]["id"] != str(row["meter_id"])
            or (form.trial.base.id if form.trial.base else None) != row["parent"]
            or form.trial.authorization != "allow-split"
            or form.trial.obstacle
            or not form.confirm
            or not entry["bucket"]
            or entry["version"] in ("", None, "null")
            or not 0 < entry["size"] <= LIMIT
            or len(entry["sha256"]) != 64
        ):
            raise ValueError
        return form, entry
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ObjectUnavailable("支承版本信息损坏，请核对原记录。") from exc


def describe(row):
    form, entry = unpack(row)
    return {
        "ref": notes.reference(row),
        "revision": row["revision"],
        "form": form.model_dump(mode="json"),
        "sha256": entry["sha256"],
        "created": row["created_at"].isoformat(),
    }


def source(projects, ref, *, editing):
    with projects.connect() as db:
        form, entry = notes.read_note(db, ref)
    meter = form.query.meter
    context, original, held, src, basis = notes.validate(projects, meter, editing)
    record, conditions, _, up = context
    packet = notes.original_note(projects, form, entry)
    material = extract(packet, entry["sha256"])
    decision = notes.analysis_for(form, basis, src)["analysis"]
    proposal = decision["report"]
    if (
        material["source.zip"] != original
        or json.loads(material["impact.json"])["analysis"] != decision
    ):
        raise Conflict("通知与原量程的依据不一致。")
    after = proposal["after"]["report"]
    with projects.connect() as db:
        first = batch_records.describe(db, batch_records.fetch(db, UUID(up[4]["series"])))
        row = concept_records.fetch(db, UUID(first["series"]))
        brief = concept_records.unpack(row, first) if row else None
    for stamp in (first, up[4]) if first["ref"] != up[4]["ref"] else (first,):
        batch_records.source(projects, Ref.model_validate(stamp["ref"]))
    policy = design_policy(form, ref, proposal, src, conditions, basis, brief)
    return {
        "assembly": (up[3][0], up[3][3][0]),
        "context": context,
        "meter": meter,
        "project": notes.summary(up, record),
        "source": src,
        "held": held,
        "policy": policy,
        "change": after,
        "impact": packet,
        "commission": brief,
        "first": first,
    }


def design_policy(form, ref, proposal, src, conditions, basis, brief):
    meter = form.query.meter
    after = proposal["after"]["report"]
    if not (
        proposal["kind"] == "root"
        and src["root"] == 30
        and conditions.spec.root20 == conditions.spec.root32 == 30
        and after["spec"] == basis["report"]["spec"] | {"root32": 32}
        and not after["axisOk"]
        and after["selected"]["diameter"] == 32
    ):
        raise Conflict("仅接受两批原为 ±30 μm、只将大轴改为 ±32 μm 的工艺通知。")
    options = proposal["screen"]["windows"]["32"]
    rule = next(a for a in options if a["angle"] == 120)
    common = proposal["hardpoints"]["common"] or bool(
        re.search(
            r"共角(?!优先|可变)|同角|同一角度|(?:不可|不准|不得|不允许|禁止|严禁|不能|不许|不)分角|角度(?:不能变|一致|不许调整)|夹角(?:一致|相同|锁定)",
            form.query.intent.replace(" ", ""),
        )
    )
    return {
        "common": common,
        "angles": options,
        "grid": rule["grid"] if rule["possible"] else [],
        "original": next(s for s in after["states"] if s["diameter"] == 32)["chain"],
        "small": next(s for s in after["states"] if s["diameter"] == 20)["chain"],
        "fixedMargin": proposal["physicalMargin"],
        "reference": meter.model_dump(mode="json"),
        "notice": ref.model_dump(mode="json"),
        "text": form.query.intent,
        "concept": brief is not None,
        "approvedForProduction": False,
    }


def state(db, src):
    meter = src["meter"]
    notes.unchanged(db, meter, src["context"])
    tip = latest(db, meter.id)
    return describe(tip) if tip else None


def require_current(current, trial):
    if (current["ref"] if current else None) != (
        trial.base.model_dump(mode="json") if trial.base else None
    ):
        raise Conflict("支承已有新版本，迟到的试案未采用。请重开核对人工修改。")
    if current and current["form"]["trial"]["notice"] != trial.notice.model_dump(mode="json"):
        raise Conflict("该量程已有另一份通知的改型，请回到已采用的通知。")


def allowed(src, trial):
    if src["policy"]["common"] or trial.authorization == "common":
        raise Conflict("共角已锁定。大件 110° 的 0.01 mm 网格无解，不能改用分角。")
    if trial.authorization != "allow-split":
        raise Conflict("当前只查影响。须明确允许分角后才能生成大轴支承。")
    if trial.height not in src["policy"]["grid"]:
        raise Conflict("该交线高度不在可用档位内，请重新选择。")


def compute(src, trial, *, display=False, export=False):
    allowed(src, trial)
    geometry_report, view, files = geometry.rebuild(
        src["held"],
        *src["assembly"],
        src["change"],
        trial.height,
        trial.obstacle,
        display=display,
        export=export,
    )
    report = {
        "format": FORMAT,
        "trial": trial.model_dump(mode="json"),
        "policy": src["policy"],
        "geometry": geometry_report,
        "source": digest(src["impact"]),
        "series": src["project"]["series"],
        "production": False,
        "quantityApproved": False,
    }
    return {"report": report, "fingerprint": digest(encoded(report))}, view, files


def verify_base(projects, src, trial):
    with projects.connect() as db:
        current = state(db, src)
        require_current(current, trial)
        row = fetch(db, trial.base.id) if trial.base else None
    if row:
        material(projects, src, row, False)
    return current


def preview(projects, trial):
    src = source(projects, trial.notice, editing=True)
    verify_base(projects, src, trial)
    proof, view, _ = compute(src, trial, display=True)
    with projects.connect() as db:
        require_current(state(db, src), trial)
    return {**proof, "view": view}


def package(src, form, num, proof, files, *, origin=None):
    g = proof["report"]["geometry"]
    files["impact.zip"] = src["impact"]
    files["rebuild.json"] = encoded(
        {
            "proof": proof,
            "save": form.model_dump(mode="json"),
            "revision": num,
            "project": src["project"],
            "commission": src["commission"],
            **({"origin": origin} if origin is not None else {}),
        }
    )
    lines = [
        f"{src['project']['title']} · 大轴支承改型第 {num} 版 · 仅供机械设计评审",
        "依据 " + src["policy"]["text"],
        "决定 " + form.note,
        f"大轴 120°，交线 {form.trial.height:.2f} mm，装入总偏差 ±32 μm。小轴与外部接口沿用原版。",
        "支承零件原点在安装面，放入总装时平移 [0,14,30] mm。沿 +Y 为工件正轴，Z 向上。",
        f"轴心极限 {g['chain']['heights']}，接触横距 {g['chain']['contacts']}，上压杆与工件随动 {g['shiftZ']} mm。",
        "held 是工作装配，clear 是退出终点。profile.json 为生成指令，seat-32.sc 是 SolidCraft 原件。",
        "原委托见 rebuild.json 的 commission（旧项目可为空）。impact.zip 逐层包含通知、量程、保持、安装、机械、原评审及轴件。",
        f"原头两批最小余量 {src['policy']['fixedMargin']:.6f} mm。量程协调、载荷、压痕、动力学和安全联锁未验。没有生产批准。",
    ]
    if origin is not None:
        lines.append(
            f"接收源第 {origin['revision']} 版，交线高 {origin['height']} mm，来源摘要 {origin['sha256']}。独立副本，源决定见 rebuild.json。"
        )
    files["readme.txt"] = ("\n".join(lines) + "\n").encode()
    return batch_records.archive(files)


def replay(db, form):
    row = db.execute("SELECT * FROM cad_insert_versions WHERE id=%s", (form.operation,)).fetchone()
    if row:
        if unpack(row)[0] != form:
            raise Conflict("操作号已被其他改型使用。")
        return {"record": describe(row), "replayed": True}


def save(projects, form):
    q = form.trial
    if not form.confirm or q.obstacle or q.authorization != "allow-split":
        raise Conflict("仅可在确认接口、分角及退出路径后保存无干涉的改型。")
    with projects.connect() as db:
        if prior := replay(db, form):
            return prior
    src = source(projects, q.notice, editing=True)
    current = verify_base(projects, src, q)
    if current and current["form"]["trial"]["height"] == q.height:
        raise Conflict("该高度已采用，未创建重复版本。")
    num = current["revision"] + 1 if current else 1
    proof, _, files = compute(src, q, export=True)
    if proof["fingerprint"] != form.expected or proof["report"]["geometry"]["issues"]:
        raise Conflict("候选与实际装配不一致，保留原版。请重新试改。")
    data = package(src, form, num, proof, files)
    if not 0 < len(data) <= LIMIT:
        raise Conflict("改型包超出容量。")
    key = src["meter"].id
    receipt = projects.store.save_export(scope(key), form.operation, data)
    snap = encoded(
        {
            "revision": num,
            "meter": src["policy"]["reference"],
            "form": form.model_dump(mode="json"),
            "archive": receipt,
        }
    )
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,2)")
        db.execute("SELECT pg_advisory_xact_lock(44129,3)")
        if prior := replay(db, form):
            return prior
        require_current(state(db, src), q)
        row = db.execute(
            """INSERT INTO cad_insert_versions
        (id,meter_id,notice_id,revision,parent,snapshot,seal) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                form.operation,
                key,
                q.notice.id,
                num,
                q.base.id if q.base else None,
                snap,
                digest(snap),
            ),
        ).fetchone()
        return {"record": describe(row), "replayed": False}


def material(projects, src, row, display):
    form, entry = unpack(row)
    if (
        row["meter_id"] != src["meter"].id
        or form.trial.notice.model_dump(mode="json") != src["policy"]["notice"]
    ):
        raise Conflict("工位或通知不匹配。")
    packet = projects.store.read_export(scope(row["meter_id"]), form.operation, entry, LIMIT)
    try:
        files = extract(packet, entry["sha256"])
        doc = json.loads(files["rebuild.json"])
        proof = doc["proof"]
        r = proof["report"]
        g = r["geometry"]
        if (
            doc["save"] != form.model_dump(mode="json")
            or doc["revision"] != row["revision"]
            or doc["commission"] != src["commission"]
            or r["series"] != src["project"]["series"]
            or proof["fingerprint"] != form.expected
            or digest(encoded(r)) != form.expected
            or r["policy"] != src["policy"]
            or r["format"] != FORMAT
            or r["trial"] != doc["save"]["trial"]
            or r["production"]
            or r["quantityApproved"]
            or g["issues"]
            or files["impact.zip"] != src["impact"]
            or r["source"] != digest(src["impact"])
            or digest(files["held-20.step"]) != g["small"]
            or g["small"]
            != next(s["heldSha256"] for s in src["source"]["states"] if s["diameter"] == 20)
        ):
            raise ValueError
        view = {}
        with fence.BUSY, TemporaryDirectory(prefix="cad-insert-read-") as tmp:
            folder = Path(tmp)
            local = read(folder, "insert.step", files["seat-32.step"])
            geometry.check(geometry.measure_seat(local, 32, 120, form.trial.height)["ok"])
            step = read(folder, "working.step", files["held-32.step"])
            actual = geometry.placed(step, g["bodies"])
            if display:
                view = {k: mesh(v) for k, v in actual.items()}
        return packet, proof | {"view": view}
    except (TypeError, ValueError, KeyError, AttributeError, OSError, RuntimeError) as exc:
        raise ObjectUnavailable("改型包或保存实体与该版本不符，请核对备份。") from exc


def opening(projects, req):
    src = source(projects, req.notice, editing=False)
    key = src["meter"].id
    with projects.connect() as db:
        current = state(db, src)
        rows = db.execute(
            "SELECT * FROM cad_insert_versions WHERE meter_id=%s AND notice_id=%s ORDER BY revision DESC LIMIT 30",
            (key, req.notice.id),
        ).fetchall()
        row = fetch(db, req.identity) if req.identity else rows[0] if rows else None
        items = [describe(v) for v in rows]
    preview = None
    record = None
    if row:
        record = describe(row)
        _, preview = material(projects, src, row, True)
    old, _ = takeover_scene.placed(src["held"], src["source"], projects.takeover_memo)
    with projects.connect() as db:
        if state(db, src) != current:
            raise Conflict("重开期间工作位出现新版，请刷新。")
    return {
        "project": src["project"],
        "policy": src["policy"],
        "history": items,
        "record": record,
        "latest": current,
        "preview": preview,
        "original": old["views"],
    }


def handover(projects, ref):
    with projects.connect() as db:
        row = fetch(db, ref.id)
        if row["seal"] != ref.seal:
            raise Conflict("支承版本引用已变。")
        form, _ = unpack(row)
    src = source(projects, form.trial.notice, editing=False)
    return material(projects, src, row, False)[0]
