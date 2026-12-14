"""Persistent, revision-bound M12 exports. The browser supplies no model or storage key."""

import json
from io import BytesIO
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from fastapi import Response
from psycopg.errors import UniqueViolation

from . import retainer_records as records
from . import shaft
from .chain_plan import Input
from .datum import Sha
from .engine import VERSION, digest, encoded
from .projects import Conflict
from .reach_policy import Ref
from .storage import ObjectUnavailable

LIMIT = 16 * 1024**2
ACTIVE = "phase NOT IN ('cancelled','failed','ready')"
SERIAL = 43129
TERMINAL = ("cancelled", "failed", "ready")
CAPACITY = 8


class Start(Input):
    base: Ref
    operation: UUID
    previous: UUID | None


class Target(Input):
    base: Ref
    id: UUID


class Download(Target):
    sha256: Sha


def bound(row, value, job):
    if job and (
        job["record_id"] != row["id"]
        or job["seal"] != row["seal"]
        or job["design"] != value["save"]["job"]["expected"]
        or job["source_sha"] != value["object"]["sha256"]
    ):
        raise Conflict("任务与保存时的版本、原件或固定研究不符")


def binding(job):
    return {
        "format": "cad-design/M12-export-1",
        "id": str(job["id"]),
        "attempt": job["attempt"],
        "record": str(job["record_id"]),
        "seal": job["seal"],
        "design": job["design"],
        "source": job["source_sha"],
    }


def artifact(job):
    try:
        raw = bytes(job["receipt"])
        meta = json.loads(raw)
        entry = meta.pop("file")
        if (
            digest(raw) != job["checksum"]
            or meta != binding(job)
            or type(entry["size"]) is not int
            or not 0 < entry["size"] <= LIMIT
            or not isinstance(entry["version"], str)
            or entry["version"] in ("", "null")
            or len(bytes.fromhex(entry["sha256"])) != 32
            or not entry["bucket"]
        ):
            raise ValueError
        return entry
    except (TypeError, KeyError, ValueError, AttributeError) as exc:
        raise ObjectUnavailable("出件凭据校验失败，请核对存储和备份") from exc


def latest(db, record):
    return db.execute(
        "SELECT * FROM cad_retainer_exports WHERE record_id=%s ORDER BY attempt DESC LIMIT 1",
        (record,),
    ).fetchone()


def public(job):
    if not job:
        return None
    file = None
    if job["phase"] == "ready":
        data = artifact(job)
        file = {"size": data["size"], "sha256": data["sha256"]}
    return {
        "id": str(job["id"]),
        "attempt": job["attempt"],
        "runs": job["runs"],
        "previous": str(job["previous"]) if job["previous"] else None,
        "phase": job["phase"],
        "failure": job["failure"],
        "created": job["created_at"].isoformat(),
        "updated": job["updated_at"].isoformat(),
        "file": file,
    }


def status(projects, identity):
    with projects.connect() as db:
        row = records.fetch(db, identity)
        value = records.unpack(row)
        job = latest(db, identity)
        bound(row, value, job)
        head = db.execute(
            "SELECT id,seal,revision FROM cad_retainer_records WHERE series=%s ORDER BY revision DESC LIMIT 1",
            (row["series"],),
        ).fetchone()
    report = value["report"]
    return {
        "base": {"id": str(identity), "seal": row["seal"]},
        "revision": row["revision"],
        "series": str(row["series"]),
        "latest": {"id": str(head["id"]), "seal": head["seal"], "revision": head["revision"]},
        "source": value["object"]["sha256"],
        "design": value["save"]["job"]["expected"],
        "land": report["land"],
        "datum": report["datum"],
        "unit": "mm",
        "reach": report["reach"],
        "job": public(job),
    }


def recent(projects, before=None):
    # Show the latest attempt per revision. A new attempt cannot move the cursor itself.
    with projects.connect() as db:
        params = ()
        where = ""
        if before:
            cursor = db.execute(
                "SELECT created_at FROM cad_retainer_exports WHERE id=%s", (before,)
            ).fetchone()
            if not cursor:
                raise Conflict("出件列表已变化，请刷新")
            where = "WHERE (created_at,id)<(%s,%s)"
            params = (cursor["created_at"], before)
        jobs = db.execute(
            "SELECT * FROM (SELECT DISTINCT ON (record_id) * FROM cad_retainer_exports "
            "ORDER BY record_id,attempt DESC) chosen "
            + where
            + " ORDER BY created_at DESC,id DESC LIMIT 31",
            params,
        ).fetchall()
        items = []
        for job in jobs[:30]:
            try:
                row = records.fetch(db, job["record_id"])
                value = records.unpack(row)
                bound(row, value, job)
                items.append(
                    {
                        "ref": {"id": str(row["id"]), "seal": row["seal"]},
                        "series": str(row["series"]),
                        "revision": row["revision"],
                        "title": value["save"]["title"],
                        "land": value["report"]["land"],
                        "reach": value["report"]["reach"],
                        "id": str(job["id"]),
                        "phase": job["phase"],
                        "updated": job["updated_at"].isoformat(),
                    }
                )
            except (ObjectUnavailable, Conflict):
                items.append({"id": str(job["id"]), "unavailable": True})
    return {"items": items, "more": len(jobs) > 30}


def enqueue(projects, cmd):
    with projects.connect() as db:
        # Atomic admission and double-click coalescing only. No geometry inside the lock.
        db.execute("SELECT pg_advisory_xact_lock(%s,1)", (SERIAL,))
        row = records.fetch(db, cmd.base.id)
        value = records.unpack(row)
        if row["seal"] != cmd.base.seal or value["report"]["issues"]:
            raise Conflict("该版本已变或仍有阻断条件，请先复核")
        last = latest(db, cmd.base.id)
        bound(row, value, last)
        seen = db.execute(
            "SELECT * FROM cad_retainer_exports WHERE id=%s", (cmd.operation,)
        ).fetchone()
        if seen:
            if not last or last["id"] != cmd.operation or seen["previous"] != cmd.previous:
                raise Conflict("该操作属于其他版本或已被新尝试取代")
            return
        if (
            last
            and last["previous"] == cmd.previous
            and last["phase"] not in ("cancelled", "failed")
        ):
            return
        if (not last and cmd.previous) or (
            last and (last["id"] != cmd.previous or last["phase"] not in ("cancelled", "failed"))
        ):
            raise Conflict("出件状态已变化，请先查看当前尝试")
        if (
            db.execute("SELECT count(*) n FROM cad_retainer_exports WHERE " + ACTIVE).fetchone()[
                "n"
            ]
            >= CAPACITY
        ):
            raise Conflict("本机已有八项待处理出件，请稍后再发起")
        try:
            db.execute(
                "INSERT INTO cad_retainer_exports(id,record_id,seal,design,source_sha,attempt,previous,phase) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,'queued')",
                (
                    cmd.operation,
                    row["id"],
                    row["seal"],
                    value["save"]["job"]["expected"],
                    value["object"]["sha256"],
                    last["attempt"] + 1 if last else 1,
                    cmd.previous,
                ),
            )
        except UniqueViolation as exc:
            raise Conflict("其他操作已发起出件，请刷新查看") from exc


def target(db, cmd):
    job = latest(db, cmd.base.id)
    if not job or job["id"] != cmd.id or job["seal"] != cmd.base.seal:
        raise Conflict("出件任务与选中版本或当前尝试不一致")
    return job


def cancel(projects, cmd):
    with projects.connect() as db:
        job = target(db, cmd)
        if job["phase"] == "cancelled":
            return
        if not db.execute(
            "UPDATE cad_retainer_exports SET phase='cancelled',updated_at=clock_timestamp() "
            "WHERE id=%s AND " + ACTIVE,
            (job["id"],),
        ).rowcount:
            raise Conflict("任务已经结束，请查看结果")


def verified_zip(payload, value):
    # These are service-generated candidate bytes, never a user-uploaded archive.
    if not 0 < len(payload) <= LIMIT:
        raise ValueError("出件大小异常")

    def files(raw, names, kind):
        with ZipFile(BytesIO(raw)) as archive:
            if (
                len(archive.infolist()) != len(names) + 1
                or set(archive.namelist()) != names | {"manifest.json"}
                or sum(e.file_size for e in archive.infolist()) > LIMIT * 4
            ):
                raise ValueError
            data = {k: archive.read(k) for k in names}
            manifest = json.loads(archive.read("manifest.json"))
            if (
                manifest["format"] != kind
                or manifest["engine"] != VERSION
                or manifest["provisional"] is not True
                or manifest["sha256"] != {k: digest(v) for k, v in data.items()}
            ):
                raise ValueError
            return manifest, data

    try:
        m, x = files(
            payload,
            {
                "original.zip",
                "jaw.sc",
                "jaw.step",
                "screw.sc",
                "screw.step",
                "jaw-seed.json",
                "screw-seed.json",
                "study.json",
                "checks.json",
            },
            "cad-design/M12-retainer-candidate-1",
        )
        pm, p = files(
            x["original.zip"],
            {"fence.sc", "fence.step", "seed.json", "study.json", "checks.json"},
            "cad-design/M12-fence-candidate-1",
        )
        report = value["report"]
        if (
            x["study.json"] != encoded(report)
            or digest(p["study.json"]) != report["request"]["parent"]["expected"]
            or pm["mm"] != report["reach"]
            or m["stem"] != report["request"]["setup"]["length"]
            or m["screwCount"] != 2
            or m["jaw"] != json.loads(p["checks.json"])["placement"]
            or len(json.loads(x["checks.json"])["screws"]) != 2
            or any(
                digest(x[k + "-seed.json"]) != value["dependencies"][k + "Seed"]
                for k in ("screw", "jaw")
            )
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError, BadZipFile) as exc:
        raise ObjectUnavailable("固定件包与设计依据不一致") from exc
    return x, p


@shaft.record_session()
def download(projects, cmd):
    with projects.connect() as db:
        job = target(db, cmd)
    if job["phase"] != "ready":
        raise Conflict("该次出件尚无可用的验证结果")
    entry = artifact(job)
    if cmd.sha256 != entry["sha256"]:
        raise Conflict("所选出件的摘要已变，请刷新")
    row, value, _, _ = records.verify(projects, cmd.base, fresh=True)
    bound(row, value, job)
    try:
        raw = projects.store.read_export(row["id"], job["id"], entry, LIMIT)
        verified_zip(raw, value)
    except ObjectUnavailable as exc:
        # Do not invalidate a receipt on a network outage. A lost version or corrupt
        # payload can be explicitly regenerated in a new attempt.
        cause = exc.__cause__
        code = getattr(cause, "response", {}).get("Error", {}).get("Code")
        if (
            cause is None
            or isinstance(cause, (ValueError, TypeError, KeyError, BadZipFile))
            or code in ("NoSuchKey", "NoSuchVersion", "404")
        ):
            with projects.connect() as db:
                db.execute(
                    "UPDATE cad_retainer_exports SET phase='failed',failure='artifact',receipt=NULL,checksum=NULL,"
                    "updated_at=clock_timestamp() WHERE id=%s AND phase='ready' AND checksum=%s",
                    (job["id"], job["checksum"]),
                )
        raise
    with projects.connect() as db:
        final = target(db, cmd)
        if final["phase"] != "ready" or artifact(final) != entry:
            raise Conflict("结果状态已变，请重新核对")
    filename = f"m12-{str(row['series'])[:8]}-v{row['revision']:02}-{value['report']['land']}-{value['report']['reach']:g}mm-{str(job['id'])[:8]}.zip"
    return Response(
        raw,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Cad-Export": str(job["id"]),
            "X-Cad-Record": str(row["id"]),
            "X-Cad-Seal": row["seal"],
            "X-Cad-Sha256": entry["sha256"],
        },
    )
