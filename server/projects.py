"""Local single-user project service. PostgreSQL owns the only accepted head."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .assembly import PLACEMENTS, inspect_path
from .engine import digest, encoded, rebuild
from .handoff import package
from .storage import ObjectStore, Settings

PROJECTS = {"bracket": ("single",), "pair": ("left", "right")}
NAMES = {"single": "支架", "left": "左支架", "right": "右支架"}


class Conflict(Exception):
    pass


def materialize(store, project, manifest):
    seen = {}
    result = {}
    if set(manifest) != set(PROJECTS[project]):
        raise Conflict("装配实例与当前修订不符")
    for name, part in manifest.items():
        identity = digest(encoded(part))
        if identity not in seen:
            seen[identity] = store.load(project, part)
        result[name] = {**seen[identity], "translation": list(PLACEMENTS[name])}
    return result


def dimensions(instances):
    return {k: v["report"]["samples"][0] for k, v in instances.items()}


class Projects:
    def __init__(self, settings: Settings):
        self._dsn = settings.dsn
        self.store = ObjectStore(settings)

    def connect(self):
        return psycopg.connect(
            self._dsn,
            row_factory=dict_row,
            connect_timeout=5,
            options="-c statement_timeout=12000 -c lock_timeout=5000",
        )

    def initialize(self):
        self.store.check_versioning()
        with self.connect() as db:
            db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
            existing = {r["id"] for r in db.execute("SELECT id FROM cad_projects")}
        part = None
        for project, names in PROJECTS.items():
            if project in existing:
                continue
            part = part or rebuild()
            manifest = self.store.save(project, part)
            with self.connect() as db:
                added = db.execute(
                    "INSERT INTO cad_projects VALUES (%s,1) ON CONFLICT DO NOTHING RETURNING head",
                    (project,),
                ).fetchone()
                if added:
                    db.execute(
                        """INSERT INTO cad_revisions (project,revision,label,manifest,thicknesses)
                        VALUES (%s,1,%s,%s,%s)""",
                        (
                            project,
                            "原始支架",
                            Jsonb(dict.fromkeys(names, manifest)),
                            Jsonb(dict.fromkeys(names, 6)),
                        ),
                    )

    @staticmethod
    def _head(db, project, base):
        row = db.execute(
            "SELECT head FROM cad_projects WHERE id=%s FOR UPDATE", (project,)
        ).fetchone()
        if row is None or row["head"] != base:
            raise Conflict("工程已更新，刷新后请在新版本上重试")

    @staticmethod
    def _revision(db, project, revision):
        row = db.execute(
            "SELECT manifest FROM cad_revisions WHERE project=%s AND revision=%s",
            (project, revision),
        ).fetchone()
        if not row:
            raise Conflict("找不到所选修订")
        return row["manifest"]

    def state(self, project):
        with self.connect() as db:
            revision = db.execute(
                "SELECT head FROM cad_projects WHERE id=%s", (project,)
            ).fetchone()["head"]
            manifest = self._revision(db, project, revision)
            history = db.execute(
                """SELECT revision,label,created_at,thicknesses FROM cad_revisions
                WHERE project=%s AND revision<=%s ORDER BY revision DESC""",
                (project, revision),
            ).fetchall()
        return {
            "project": project,
            "revision": revision,
            "history": history,
            "instances": materialize(self.store, project, manifest),
        }

    def download(self, project, revision, instance, filename):
        with self.connect() as db:
            manifest = self._revision(db, project, revision)
        return self.store.get(project, manifest[instance], filename)

    def handoff(self, project, revision):
        with self.connect() as db:
            versions = {
                "baseline": self._revision(db, project, 1),
                "current": self._revision(db, project, revision),
            }
        for parts in versions.values():
            if set(parts) != set(PROJECTS[project]):
                raise Conflict("装配实例与修订不匹配，已停止导出")
        return package(self.store, project, revision, versions)

    def withdrawal(self, revision):
        project = "pair"
        with self.connect() as db:
            self._head(db, project, revision)
            manifest = self._revision(db, project, revision)
        report = inspect_path(
            {
                slot: self.store.get(project, manifest[slot], "design.step")
                for slot in PROJECTS[project]
            }
        )
        with self.connect() as db:
            self._head(db, project, revision)
        return {
            **report,
            "revision": revision,
            "definitions": {slot: manifest[slot]["id"] for slot in PROJECTS[project]},
        }

    @staticmethod
    def _claim(db, project, client, epoch):
        result = db.execute(
            """INSERT INTO cad_editors AS e (project,client,epoch) VALUES (%s,%s,%s)
               ON CONFLICT (project,client) DO UPDATE SET epoch=excluded.epoch
               WHERE e.epoch<excluded.epoch RETURNING epoch""",
            (project, client, epoch),
        ).fetchone()
        if not result:
            raise Conflict("已有更新的手改或试算，请以最新输入为准")

    @staticmethod
    def _current(db, project, client, epoch):
        row = db.execute(
            "SELECT epoch FROM cad_editors WHERE project=%s AND client=%s FOR UPDATE",
            (project, client),
        ).fetchone()
        if not row or row["epoch"] != epoch:
            raise Conflict("本次试算已停止或已被手动操作取代")

    def interrupt(self, project, client, epoch):
        with self.connect() as db:
            db.execute(
                """INSERT INTO cad_editors AS e VALUES (%s,%s,%s)
                   ON CONFLICT (project,client) DO UPDATE SET epoch=GREATEST(e.epoch,excluded.epoch)""",
                (project, client, epoch),
            )

    def _load_revision(self, project, manifest):
        return materialize(self.store, project, manifest)

    @staticmethod
    def _thicknesses(parts):
        return dimensions(parts)

    def _save_preview(self, project, base, client, epoch, label, revised):
        candidate = uuid4()
        with self.connect() as db:
            self._head(db, project, base)
            self._current(db, project, client, epoch)
            db.execute(
                """INSERT INTO cad_previews (id,project,client,epoch,base,label,manifest)
                VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (candidate, project, client, epoch, base, label, Jsonb(revised)),
            )
        return candidate

    def preview(self, project, base, instance, target, client, epoch):
        if instance not in PROJECTS[project]:
            raise ValueError("请选择当前装配中的一个支架")
        with self.connect() as db:
            self._head(db, project, base)
            self._claim(db, project, client, epoch)
            previous = self._revision(db, project, base)
        parent = previous[instance]
        old = self.store.load(project, parent)["report"]["requested"]
        if abs(old - target) < 1e-7:
            raise ValueError("该支架已是目标厚度，无需更改")
        native = self.store.get(project, parent, "design.sc")
        part = rebuild(native, target)
        revised = {**previous, instance: self.store.save(project, part)}
        instances = materialize(self.store, project, revised)
        label = f"{NAMES[instance]} · {old:g} → {target:g} mm"
        candidate = self._save_preview(project, base, client, epoch, label, revised)
        return {
            "candidate": candidate,
            "base": base,
            "instance": instance,
            "label": label,
            "epoch": epoch,
            "instances": instances,
        }

    @staticmethod
    def _prior(db, project, client, operation, signature):
        row = db.execute(
            "SELECT * FROM cad_operations WHERE project=%s AND operation=%s", (project, operation)
        ).fetchone()
        if not row:
            return None
        if row["payload_hash"] != signature or row["client"] != client:
            raise Conflict("操作编号已用于不同内容")
        return {"revision": row["revision"], "replayed": True}

    @staticmethod
    def _candidate(db, project, base, client, epoch, candidate):
        row = db.execute(
            """SELECT label,manifest FROM cad_previews
            WHERE id=%s AND project=%s AND base=%s AND client=%s AND epoch=%s
            AND created_at > now() - interval '1 hour'""",
            (candidate, project, base, client, epoch),
        ).fetchone()
        if not row:
            raise Conflict("试算已过期或与本次选择不符，请重新生成")
        return row

    def commit(
        self,
        project: str,
        base: int,
        client: UUID,
        epoch: int,
        operation: UUID,
        candidate: UUID | None = None,
        restore: int | None = None,
    ):
        if (candidate is None) == (restore is None):
            raise ValueError("请选择一次试算或一个历史版本")
        signature = digest(encoded([project, base, str(client), epoch, str(candidate), restore]))
        with self.connect() as db:
            replay = self._prior(db, project, client, operation, signature)
            if replay:
                return replay
            if restore is not None:
                if restore >= base:
                    raise ValueError("只能从先前版本恢复")
                manifest = self._revision(db, project, restore)
                label = f"恢复至 V{restore:02d}"
            else:
                row = self._candidate(db, project, base, client, epoch, candidate)
                manifest, label = row["manifest"], row["label"]
        # All remote reads happen before acquiring the head row.
        parts = self._load_revision(project, manifest)
        with self.connect() as db:
            head = db.execute(
                "SELECT head FROM cad_projects WHERE id=%s FOR UPDATE", (project,)
            ).fetchone()
            replay = self._prior(db, project, client, operation, signature)
            if replay:
                return replay
            if not head or head["head"] != base:
                raise Conflict("另一项修改已采用，请重新比较")
            if restore is not None:
                self._claim(db, project, client, epoch)
                confirmed = self._revision(db, project, restore)
            else:
                self._current(db, project, client, epoch)
                confirmed = self._candidate(db, project, base, client, epoch, candidate)["manifest"]
            if confirmed != manifest:
                raise Conflict("核验时工程内容发生变化，已取消采用")
            revision = base + 1
            db.execute(
                """INSERT INTO cad_revisions (project,revision,label,manifest,thicknesses)
                   VALUES (%s,%s,%s,%s,%s)""",
                (project, revision, label, Jsonb(manifest), Jsonb(self._thicknesses(parts))),
            )
            db.execute("UPDATE cad_projects SET head=%s WHERE id=%s", (revision, project))
            db.execute(
                """INSERT INTO cad_operations (project,operation,client,payload_hash,revision)
                VALUES (%s,%s,%s,%s,%s)""",
                (project, operation, client, signature, revision),
            )
        return {"revision": revision, "replayed": False}
