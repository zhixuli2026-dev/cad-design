"""One review, two exclusive positions, one verified handoff. Separate stream from persistence."""

from pathlib import Path
from uuid import UUID

import OCP
import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from fastapi.responses import StreamingResponse
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from . import batch_records as batches
from . import changeover, datum, engine, mechanism_files, shaft
from . import mechanism as m
from . import mechanism_records as records
from .chain_plan import Input
from .engine import EngineError, digest, encoded
from .projects import Conflict
from .reach_policy import Ref
from .storage import ObjectUnavailable


class Edit(Input):
    spec: m.Spec
    base: Ref | None


class Follow(Input):
    attempt: UUID
    request: m.Open | Edit
    fresh: bool = Field(strict=True)


def dependencies(projects, source):
    # Re-read the actual fixed interfaces on every visit, including a full cache hit.
    report = source["proof"]["report"]
    pitch = report["query"]["pitch"]
    try:
        changeover.station(report["source"])
        fixed, poses = mechanism_files.interfaces(pitch)
        kernel = Path(engine.executable()).stat()
        signatures = {k: digest(raw) for k, raw in {**fixed, **m.seeds()}.items()}
    except OSError as exc:
        raise EngineError("无法核对装配边界或几何内核，请检查工作台") from exc
    return digest(
        encoded(
            {
                "app": projects.assembly_memo.version,
                "schema": m.FORMAT,
                "engine": engine.VERSION,
                "occt": OCP.__version__,
                "executable": [kernel.st_dev, kernel.st_ino, kernel.st_size, kernel.st_mtime_ns],
                "origin": report["source"],
                "geometry": changeover.SHA,
                "budget": m.BUDGET.model_dump(),
                "poses": poses,
                "files": signatures,
            }
        )
    )


def read_part(report, row):
    return shaft.Read(source=report["source"], sha256=row["source"], diameter=row["diameter"])


class Run:
    def __init__(self, projects, request, *, fresh=False):
        self.projects = projects
        self.memo = projects.assembly_memo
        self.request = request
        self.opening = isinstance(request, m.Open)
        self.editing = isinstance(request, Edit)
        self.input = request.spec if self.editing else request
        self.review = self.input.review
        self.identity = request.identity if self.opening else None
        self.scope = str(self.review.id)
        self.ticket = self.memo.begin(self.scope, fresh)
        self.pending = {}
        self.states = []
        self.views = []
        self.fresh = fresh

    def lookup(self, key):
        return None if self.fresh else self.memo.get(self.scope, self.ticket, key)

    def snapshot(self):
        record, form = records.select_version(self.projects, self.review, self.identity)
        if self.editing:
            ref = self.request.base
            if (record["ref"] if record else None) != (
                ref.model_dump(mode="json") if ref else None
            ):
                raise Conflict("机械版本已更新，请先打开最新版本")
        source, raw = batches.source(self.projects, self.review)
        key = digest(
            encoded(
                [
                    self.review.model_dump(mode="json"),
                    source,
                    digest(raw),
                    dependencies(self.projects, source),
                ]
            )
        )
        return key, record, form, source, raw

    def begin(self):
        self.key, self.record, self.form, self.source, self.raw = self.snapshot()
        if self.opening:
            self.q = (
                self.form.spec
                if self.form
                else m.Spec(review=self.review, drives={}, mode="separate", tool=13)
            )
        else:
            self.q = self.input
        return {
            "type": "source",
            "origin": self.source["proof"]["fingerprint"],
            "record": self.record["ref"] if self.record else None,
        }

    @shaft.record_session()
    def plan(self):
        key = ("plan", self.key)
        parts = self.lookup(key)
        if parts is None:
            proof = m.verify_source(self.q, self.source, self.raw)
            self.parts = [
                datum.get(
                    shaft.catalog(read_part(proof["report"], s)),
                    s["basis"],
                    proof["report"]["source"],
                )
                for s in proof["report"]["states"]
            ]
            self.pending[key] = (self.memo.clock(), self.parts)
        else:
            # batches.source already checked the pinned objects and confirmed the archived form.
            proof = self.source["proof"]
            self.parts = parts
        self.proof = proof
        self.report = proof["report"]
        self.groups = m.drivers(self.report, self.q.drives)
        return {
            "type": "plan",
            "reused": parts is not None,
            "order": [s["diameter"] for s in self.report["states"]],
        }

    @shaft.record_session()
    def advance(self):
        index = len(self.states)
        row = self.report["states"][index]
        d = row["diameter"]
        group = "common" if "common" in self.groups else str(d)
        reach = self.groups[group]["value"]
        key = ("state", self.key, d, group, reach, self.q.mode, self.q.tool)
        item = self.lookup(key)
        if item is None:
            entry = self.parts[index]
            reader = read_part(self.report, row)
            if entry["basis"] != row["basis"] or any(
                entry[k] != v for k, v in reader.model_dump().items()
            ):
                raise Conflict("工件与已核对的定位依据不符")
            datum.remember(shaft.catalog(reader), entry["basis"], entry)
            state, view = m.build_state(
                self.q, self.report, row, self.groups, {}, display=True, export=False
            )
            self.pending[key] = (self.memo.clock(), [state, view])
        else:
            state, view = item
        self.states.append(state)
        self.views.append(view)
        return {"type": "position", "diameter": d, "reach": reach, "reused": item is not None}

    def finish(self):
        if len(self.states) != 2:
            raise Conflict("两个工作位置尚未核对完毕")
        preview = m.assemble(self.q, self.report, self.proof, self.groups, self.states, self.views)
        if self.opening and self.form:
            records.validate(self.form, preview)
        current, record, *_ = self.snapshot()
        if current != self.key or record != self.record:
            raise Conflict("装配或评审依据已变化，请重新打开")
        passed = preview["report"]["mechanical"] == "checked"
        self.memo.publish(self.scope, self.ticket, self.pending if passed else {})
        return {"record": self.record, "preview": preview}


def open_version(projects, request):
    work = Run(projects, request)
    work.begin()
    work.plan()
    work.advance()
    work.advance()
    return work.finish()


def trial(projects, request):
    return open_version(projects, request)["preview"]


async def stream(request, projects, form: Follow):
    work = Run(projects, form.request, fresh=form.fresh)
    attempt = str(form.attempt)

    def packet(event):
        return encoded({"attempt": attempt, **event}) + b"\n"

    async def chunks():
        try:
            for stage in (work.begin, work.plan, work.advance, work.advance):
                if await request.is_disconnected():
                    return
                yield packet(await run_in_threadpool(stage))
            if await request.is_disconnected():
                return
            result = await run_in_threadpool(work.finish)
            blob = packet({"type": "result", **result})
            yield blob
            yield packet({"type": "done", "sha256": digest(blob)})
        except Conflict:
            yield packet({"type": "error", "reason": "changed"})
        except ValueError:
            yield packet({"type": "error", "reason": "input"})
        except (
            OSError,
            RuntimeError,
            EngineError,
            ObjectUnavailable,
            psycopg.Error,
            ClientError,
            BotoCoreError,
        ):
            yield packet({"type": "error", "reason": "unavailable"})

    return StreamingResponse(
        chunks(),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )
