"""Local HTTP boundary. Single operator on loopback. No user-supplied file paths."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    adjust,
    assessment,
    attitude,
    batch_plan,
    batch_records,
    carrier,
    chain,
    chain_plan,
    change_plan,
    changeover,
    changes,
    concept,
    concept_intent,
    concept_records,
    datum,
    duty_change,
    duty_plan,
    duty_records,
    fence,
    fence_plan,
    guide,
    guide_plan,
    holding,
    holding_records,
    joint,
    joint_plan,
    locator,
    locator_plan,
    mechanism,
    mechanism_memo,
    mechanism_records,
    mechanism_run,
    metrology,
    metrology_records,
    mounting,
    mounting_records,
    part_list,
    part_memo,
    part_sheet,
    part_stream,
    passage,
    performance,
    practice,
    reach_policy,
    rebuild,
    receive,
    retainer,
    retainer_exports,
    retainer_plan,
    retainer_records,
    retainer_worker,
    reviews,
    saddle,
    saddle_plan,
    shaft,
    station_start,
    takeover_impact,
    takeover_records,
    workpiece_change,
)
from .allowances import Changes, Replacement
from .bracket import normalized_thickness
from .brief import Conditions
from .dialogue import Pending
from .engine import EngineError
from .incoming import MAX_BYTES, Placement
from .intent import agent_available, interpret
from .projects import PROJECTS, Conflict, Projects
from .storage import ObjectUnavailable, Settings
from .support import PROJECT as SUPPORT
from .support import Supports
from .tasks import TaskRef

Project = Literal["bracket", "pair"]
Instance = Literal["single", "left", "right"]
File = Literal["design.sc", "design.step"]
UI = Path(__file__).resolve().parents[1] / "web" / "dist"


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    client: UUID
    epoch: int = Field(gt=0, lt=2**53, strict=True)


class Preview(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    instance: Instance
    face: Literal["part", "mount", "sole", "hole1", "hole2", "fillet", "back", "surface"]
    face_index: int | None = Field(default=None, ge=0, strict=True)
    definition: str = Field(pattern="^[a-f0-9]{32}$")
    thickness: float | None = Field(default=None, strict=True)
    instruction: str | None = Field(default=None, max_length=200)
    use_model: bool = Field(default=False, strict=True)


class SeatChange(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    diameter: Literal[20, 32]
    angle: Literal[90, 100, 110, 120]
    height: float


class Study(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    dev: float = Field(ge=0, le=0.1, strict=True)
    locked: bool = Field(strict=True)
    instruction: str | None = Field(default=None, max_length=160)
    action: Literal["check", "manual", "preview"] | None = None
    manual: SeatChange | None = None


class BriefStudy(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    action: Literal["check", "prepare"]
    instruction: str | None = Field(default=None, max_length=180)
    conditions: Conditions | None = None
    changes: Changes | None = None
    task: TaskRef | None = None
    proof: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    choice: Literal["nominal", "short", "margin", "previous", "repair"] | None = None
    concept_only: bool = Field(default=False, strict=True)


class BriefTurn(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    task: TaskRef
    proof: str = Field(pattern="^[a-f0-9]{64}$")
    choice: Literal["nominal", "short", "margin", "previous", "repair"]
    conditions: Conditions
    changes: Changes | None = None
    text: str = Field(min_length=1, max_length=160)
    pending: Pending | None = None


class TaskSave(Edit):
    action: Literal["keep"] = "keep"
    operation: UUID
    base: int = Field(gt=0, lt=2**31, strict=True)
    title: str = Field(min_length=1, max_length=48)
    task: TaskRef | None = None
    conditions: Conditions
    changes: Changes | None = None
    proof: str = Field(pattern="^[a-f0-9]{64}$")


class StopInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    diameter: float
    foot: float
    stroke: float


class StopStudy(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    action: Literal["check", "prepare"]
    inputs: StopInputs
    proof: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    concept_only: bool = Field(default=False, strict=True)


class AxialTerm(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    key: Literal["edge", "locate", "travel", "length"]
    gain: float
    low: float
    high: float
    source: Literal["sample", "manual"]


class ProjectTerm(Replacement):
    source: Literal["project"]


class AxialInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datum: Literal["center", "end"]
    direction: str = Field(max_length=3)
    links: list[AxialTerm | ProjectTerm] = Field(max_length=4)


class AxialStudy(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    action: Literal["check", "prepare"]
    inputs: AxialInputs
    proof: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


class RouteStudy(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    action: Literal["check", "prepare"]
    clearance: float = Field(strict=True, ge=0.1, le=5)
    lift: float | None = Field(default=None, strict=True, ge=0.1, le=63.9)
    offset: float | None = Field(default=None, strict=True, ge=0.1, le=24)
    proof: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


class BoundaryStudy(Edit):
    base: int = Field(gt=0, lt=2**31, strict=True)
    action: Literal["check", "prepare"]
    revision: Literal["A", "B"]
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    proof: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    accept_blocked: bool = Field(default=False, strict=True)


class Commit(Edit):
    operation: UUID
    base: int = Field(gt=0, lt=2**31, strict=True)
    candidate: UUID | None = None
    restore: int | None = Field(default=None, gt=0, lt=2**31, strict=True)


def create_app(settings: Settings | None = None, *, directory: Path = UI):
    settings = settings or Settings.from_env()
    projects = Projects(settings)
    supports = Supports(settings)

    @asynccontextmanager
    async def lifespan(app):
        projects.initialize()
        runner = retainer_worker.Runner(projects)
        app.state.exports = runner
        runner.start()
        try:
            yield
        finally:
            await run_in_threadpool(runner.stop)

    app = FastAPI(
        title="CAD Design", version="0.59.0", lifespan=lifespan, docs_url=None, redoc_url=None
    )
    projects.verified_models = part_memo.VerifiedModels(app.version)
    projects.takeover_memo = mechanism_memo.Memo(app.version)
    projects.holding_memo = mechanism_memo.Memo(app.version)
    projects.assembly_memo = mechanism_memo.Memo(app.version)
    app.state.projects = projects
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[
            "localhost",
            "127.0.0.1",
            "testserver",
            *filter(None, os.getenv("CAD_HOSTS", "").split(",")),
        ],
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if (
            request.url.path.startswith("/api/")
            and request.method not in {"HEAD", "GET"}
            and request.headers.get("x-cad-intent") != "local-workbench"
        ):
            return JSONResponse({"detail": "只接受工作台发起的操作"}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        return JSONResponse({"detail": "请核对选中的安装面、尺寸和工程版本"}, status_code=422)

    async def failure(request, exc):
        if isinstance(exc, (Conflict, ValueError, EngineError)):
            msg = (
                str(exc)
                if isinstance(exc, (Conflict, EngineError)) or type(exc) is ValueError
                else "输入或模型数据无效"
            )
            return JSONResponse(
                {"detail": msg}, status_code=409 if isinstance(exc, Conflict) else 422
            )
        reason = (
            str(exc)
            if isinstance(exc, ObjectUnavailable)
            else "工程存储暂不可用，请重新核对当前版本"
        )
        return JSONResponse({"detail": reason}, status_code=503)

    for typ in (
        ValueError,
        Conflict,
        EngineError,
        ObjectUnavailable,
        psycopg.Error,
        ClientError,
        BotoCoreError,
    ):
        app.add_exception_handler(typ, failure)

    @app.get("/api/health")
    def health():
        return {"service": "cad-design", "version": app.version}

    @app.get("/api/practice")
    def practice_start():
        return practice.start()

    @app.post("/api/practice/assessment")
    def practice_assessment(form: assessment.Read):
        return assessment.read(form)

    @app.post("/api/practice/changeover")
    def study_changeover(form: changeover.Study):
        return changeover.evaluate(form)

    @app.post("/api/practice/plan")
    def practice_plan(form: practice.Ask):
        return practice.plan(form)

    @app.post("/api/practice/check")
    def practice_check(form: practice.Check):
        return practice.check(form)

    @app.post("/api/practice/saddle")
    def exercise_saddle(form: saddle_plan.Request):
        return saddle.study(form)

    @app.post("/api/projects/support/incoming/joint/saddle")
    def project_saddle(form: saddle_plan.Request):
        return saddle.study(form, supports)

    @app.post("/api/practice/changes/open")
    def open_exercise(form: changes.Exercise):
        return changes.start(form)

    @app.post("/api/projects/support/incoming/joint/changes/open")
    def open_project(form: changes.Project):
        return changes.start(form, supports)

    @app.post("/api/practice/changes")
    def change_exercise(form: change_plan.Request):
        return changes.change(form)

    @app.post("/api/projects/support/incoming/joint/changes")
    def change_project(form: change_plan.Request):
        return changes.change(form, supports)

    @app.post("/api/practice/locator")
    def exercise_locator(form: locator_plan.Request):
        return locator.study(form)

    @app.post("/api/projects/support/incoming/joint/locator")
    def project_locator(form: locator_plan.Request):
        return locator.study(form, supports)

    @app.post("/api/practice/performance")
    def exercise_performance(form: performance.Exercise):
        return performance.study(form)

    @app.post("/api/projects/support/incoming/joint/performance")
    def project_performance(form: performance.Project):
        return performance.study(form, supports)

    @app.post("/api/practice/attitude")
    def exercise_attitude(form: attitude.Exercise):
        return attitude.study(form)

    @app.post("/api/projects/support/incoming/joint/attitude")
    def project_attitude(form: attitude.Project):
        return attitude.study(form, supports)

    @app.get("/api/projects/pair/withdrawal/{revision}")
    def withdrawal(revision: int):
        if not 0 < revision < 2**31:
            raise HTTPException(404, "没有此装配修订")
        return projects.withdrawal(revision)

    @app.get("/api/projects/support")
    def supports_state():
        return supports.current()

    async def incoming_body(request: Request, *, form_type=Placement):
        # No filename or local path crosses the API. Bound the body before native parsing.
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "请选择一份 STEP 原件")
        if request.headers.get("content-encoding", "identity") != "identity":
            raise HTTPException(415, "请提供未压缩的 STEP 原件")
        length = request.headers.get("content-length", "")
        pair = form_type in (
            batch_plan.Query,
            batch_plan.Accept,
            concept_intent.Request,
            concept_intent.Save,
        )
        limit = 2 * MAX_BYTES if pair else MAX_BYTES
        if not length.isdecimal() or len(length) > 9 or not 0 < int(length) <= limit:
            if pair:
                raise HTTPException(413, "需要两份工件，每件最多 2 MiB")
            raise HTTPException(413, "单件限 2 MiB，不能使用空文件")
        data = request.headers.get("x-cad-placement", "")
        maximum = (
            6144
            if form_type
            in (
                workpiece_change.FileAdopt,
                workpiece_change.FileAmend,
                station_start.Accept,
                batch_plan.Accept,
                concept_intent.Request,
                concept_intent.Save,
                duty_plan.Accept,
                duty_change.Adopt,
            )
            else 4096
        )
        if not data or len(data) > (640 if form_type is Placement else maximum):
            raise HTTPException(422, "需指定工位基版、摘要和位姿")
        try:
            placement = form_type.model_validate_json(data)
        except ValueError as exc:
            if pair:
                raise HTTPException(422, "请核对两份工件、选段、基座与量程条件") from exc
            if form_type in (
                duty_plan.Query,
                duty_plan.Accept,
                duty_change.Query,
                duty_change.Adopt,
            ):
                raise HTTPException(422, "请核对来件、两项职责、工位版本与分工依据") from exc
            if form_type in (station_start.Query, station_start.Accept):
                raise HTTPException(
                    422, "请检查委托、来件、选面和数值范围。尺寸最多三位小数"
                ) from exc
            if form_type in (
                workpiece_change.FileQuery,
                workpiece_change.FileAdopt,
                workpiece_change.FileAmend,
            ):
                raise HTTPException(422, "请核对方案版本、来件摘要、选面和确认信息") from exc
            raise HTTPException(422, "请核对工位、摘要、平移量与旋转角") from exc
        buf = bytearray()
        async for chunk in request.stream():
            if len(buf) + len(chunk) > int(length):
                raise HTTPException(413, "文件大小与声明不符")
            buf.extend(chunk)
        if len(buf) != int(length):
            raise HTTPException(422, "STEP 未传输完整")
        return placement, bytes(buf)

    @app.get("/api/practice/shaft/sample/{diameter}/{label}")
    def shaft_step(diameter: int, label: shaft.Example):
        raw = shaft.example(diameter, label)
        return Response(
            raw,
            media_type="application/step",
            headers={
                "Content-Disposition": f'attachment; filename="shaft-{diameter}-{label}.step"'
            },
        )

    @app.post("/api/practice/shaft/read")
    async def read_shaft(request: Request):
        form, raw = await incoming_body(request, form_type=shaft.Read)
        return await run_in_threadpool(shaft.inspect, form, raw)

    @app.post("/api/practice/shaft/solve")
    def solve_shaft(form: shaft.Trial):
        return shaft.evaluate(form)

    @app.post("/api/practice/fence/plan")
    def plan_fence(form: fence_plan.Ask):
        return fence.plan(form)

    @app.post("/api/practice/fence/generate")
    def generate_fence(form: fence_plan.Generate):
        return fence.generate(form)

    @app.post("/api/practice/retainer/plan")
    def plan_retainer(form: retainer_plan.Ask):
        return retainer.plan(form)

    @app.post("/api/practice/retainer/generate")
    def generate_retainer(form: retainer_plan.Generate):
        return retainer.generate(form)

    @app.get("/api/practice/records")
    def records(offset: int = 0, before: UUID | None = None):
        if not 0 <= offset <= 2**31 - 1 or (offset and before is not None):
            raise ValueError("请核对列表位置")
        return retainer_records.history(projects, offset, before)

    @app.get("/api/practice/records/{identity}")
    def record(identity: UUID):
        return retainer_records.read(projects, identity)

    @app.post("/api/practice/records")
    def save_record(form: retainer_records.Save):
        return retainer_records.save(projects, form)

    @app.post("/api/practice/records/reach")
    def set_reach(form: reach_policy.Declare):
        return retainer_records.declare(projects, form)

    @app.post("/api/practice/records/amend")
    def amend_reach(form: workpiece_change.Amend):
        return workpiece_change.adopt(projects, form)

    @app.post("/api/practice/records/files/amend")
    async def amend_file(request: Request):
        form, raw = await replacement_body(request, workpiece_change.FileAmend)
        return await run_in_threadpool(workpiece_change.adopt, projects, form, upload=raw)

    @app.post("/api/practice/records/compare")
    def compare_workpiece(form: workpiece_change.Query):
        return workpiece_change.assess(projects, form)[0]

    @app.post("/api/practice/records/adopt")
    def adopt_workpiece(form: workpiece_change.Adopt):
        return workpiece_change.adopt(projects, form)

    async def replacement_body(request, model):
        try:
            async with asyncio.timeout(30):
                return await incoming_body(request, form_type=model)
        except TimeoutError as exc:
            raise HTTPException(408, "文件传输超时，请重新选择工件") from exc

    @app.post("/api/practice/concepts/plan")
    async def plan_concept(request: Request):
        form, body = await replacement_body(request, concept_intent.Request)
        return await run_in_threadpool(concept.evaluate, form, body)

    @app.post("/api/practice/concepts/save")
    async def create_concept(request: Request):
        form, body = await replacement_body(request, concept_intent.Save)
        return await run_in_threadpool(concept_records.save, projects, form, body)

    @app.get("/api/practice/concepts")
    def concept_list(before: UUID | None = None):
        return concept_records.history(projects, before)

    @app.get("/api/practice/concepts/{identity}")
    def restore_concept(identity: UUID):
        return concept_records.restore(projects, identity)

    @app.post("/api/practice/concepts/handover")
    def concept_handover(ref: retainer_records.Ref):
        return Response(
            concept_records.archive(projects, ref),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="concept.zip"'},
        )

    @app.get("/api/practice/receipts")
    def receipts():
        return receive.catalog(projects)

    async def package_bytes(request: Request):
        if request.headers.get("content-type") != "application/zip":
            raise HTTPException(415, "请使用完整工程 ZIP 包。")
        size = request.headers.get("content-length")
        if size is not None and (
            not size.isascii()
            or not size.isdecimal()
            or len(size) > 10
            or int(size) > receive.LIMIT
        ):
            raise HTTPException(413, "工程包大小上限为 8 MiB。")
        buf = bytearray()
        async for chunk in request.stream():
            if len(buf) + len(chunk) > receive.LIMIT:
                raise HTTPException(413, "工程包大小上限为 8 MiB。")
            buf.extend(chunk)
        return bytes(buf)

    @app.post("/api/practice/receipts/check")
    async def inspect_received_package(request: Request, sha256: rebuild.Sha):
        return await run_in_threadpool(
            receive.receive, projects, await package_bytes(request), sha256
        )

    @app.post("/api/practice/receipts/accept")
    async def accept_incoming(request: Request, sha256: rebuild.Sha, confirm: UUID):
        return await run_in_threadpool(
            receive.receive, projects, await package_bytes(request), sha256, confirm
        )

    @app.post("/api/practice/receipts/{space}/open")
    def open_receipt(space: UUID, form: rebuild.Open):
        return receive.opening(projects, space, form)

    @app.post("/api/practice/receipts/{space}/preview")
    def preview_receipt(space: UUID, trial: rebuild.Trial):
        return receive.preview(projects, space, trial)

    @app.post("/api/practice/receipts/{space}/save")
    def revise_receipt(space: UUID, form: rebuild.Save):
        return receive.save(projects, space, form)

    @app.post("/api/practice/receipts/{space}/handover")
    def deliver_receipt(space: UUID, ref: metrology.Ref):
        return Response(
            receive.handover(projects, space, ref),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="received.zip"'},
        )

    @app.post("/api/practice/inserts/open")
    def open_insert(request: rebuild.Open):
        return rebuild.opening(projects, request)

    @app.post("/api/practice/inserts/preview")
    def rebuild_insert(trial: rebuild.Trial):
        return rebuild.preview(projects, trial)

    @app.post("/api/practice/inserts/save")
    def commit_insert(form: rebuild.Save):
        return rebuild.save(projects, form)

    @app.post("/api/practice/inserts/handover")
    def insert_delivery(ref: metrology.Ref):
        return Response(
            rebuild.handover(projects, ref),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="insert.zip"'},
        )

    @app.get("/api/practice/takeover")
    def takeover_history(before: UUID | None = None):
        return takeover_records.history(projects, before)

    @app.post("/api/practice/takeover/open")
    def open_takeover(request: takeover_impact.Open):
        return takeover_records.open_study(projects, request)

    @app.post("/api/practice/takeover/analyze")
    def analyze_takeover(request: takeover_impact.Query):
        return takeover_records.analyze(projects, request)

    @app.post("/api/practice/takeover/save")
    def save_takeover(request: takeover_impact.Save):
        return takeover_records.save(projects, request)

    @app.post("/api/practice/takeover/handover")
    def export_takeover(ref: metrology.Ref):
        return Response(
            takeover_records.delivery(projects, ref),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="impact.zip"'},
        )

    @app.post("/api/practice/metrology/open")
    def open_measurement(request: metrology.Open):
        return metrology_records.preview(projects, request)

    @app.post("/api/practice/metrology/preview")
    def preview_measurement(request: metrology.Trial):
        return metrology_records.preview(projects, request)

    @app.post("/api/practice/metrology/save")
    def save_measurement(request: metrology.Save):
        return metrology_records.save(projects, request)

    @app.post("/api/practice/metrology/handover")
    def export_measurement(ref: metrology.Ref):
        return Response(
            metrology_records.delivery(projects, ref),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="metrology.zip"'},
        )

    @app.post("/api/practice/holds/open")
    def open_work_hold(request: holding.Open):
        return holding_records.preview(projects, request)

    @app.post("/api/practice/holds/preview")
    def preview_work_hold(request: holding.Trial):
        return holding_records.preview(projects, request)

    @app.post("/api/practice/holds/save")
    def save_work_hold(request: holding.Save):
        return holding_records.save(projects, request)

    @app.post("/api/practice/holds/handover")
    def export_work_hold(ref: holding.Ref):
        return Response(
            holding_records.delivery(projects, ref),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="workpiece-hold.zip"'},
        )

    @app.post("/api/practice/mounts/open")
    def open_seat_mount(request: mounting.Open):
        return mounting_records.preview(projects, request)

    @app.post("/api/practice/mounts/preview")
    def check_seat_mount(request: mounting.Trial):
        return mounting_records.preview(projects, request)

    @app.post("/api/practice/mounts/save")
    def save_seat_mount(request: mounting.Save):
        return mounting_records.save(projects, request)

    @app.post("/api/practice/mounts/handover")
    def export_seat_mount(ref: retainer_records.Ref):
        return Response(
            mounting_records.delivery(projects, ref),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="seat-mount.zip"'},
        )

    @app.post("/api/practice/mechanisms/open")
    def read_mechanism(request: mechanism.Open):
        return mechanism_run.open_version(projects, request)

    @app.post("/api/practice/mechanisms/preview")
    def preview_mechanism(request: mechanism.Spec):
        return mechanism_run.trial(projects, request)

    @app.post("/api/practice/mechanisms/progress")
    async def assembly_progress(request: Request, form: mechanism_run.Follow):
        return await mechanism_run.stream(request, projects, form)

    @app.post("/api/practice/mechanisms/save")
    def save_mechanism(request: mechanism.Save):
        return mechanism_records.save(projects, request)

    @app.post("/api/practice/mechanisms/handover")
    def deliver_mechanism(base: retainer_records.Ref):
        return Response(
            mechanism_records.delivery(projects, base),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="mechanical-assembly.zip"'},
        )

    @app.post("/api/practice/batches/plan")
    async def plan_batches(request: Request):
        form, body = await replacement_body(request, batch_plan.Query)
        return await run_in_threadpool(batch_plan.plan, form, body)

    @app.post("/api/practice/batches/save")
    async def save_batches(request: Request):
        form, body = await replacement_body(request, batch_plan.Accept)
        return await run_in_threadpool(batch_records.save, projects, form, body)

    @app.post("/api/practice/batches/source")
    def batch_source(base: retainer_records.Ref):
        _, body = batch_records.source(projects, base)
        return Response(body, media_type="application/octet-stream")

    @app.post("/api/practice/batches/handover")
    def batch_handover(base: retainer_records.Ref):
        return Response(
            batch_records.handover(projects, base),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="batch-study.zip"'},
        )

    @app.get("/api/practice/batches")
    def batch_list(before: UUID | None = None):
        return batch_records.history(projects, before)

    @app.get("/api/practice/batches/{identity}")
    def batch_record(identity: UUID):
        return batch_records.read(projects, identity)

    @app.post("/api/practice/duties/review")
    async def review_duties(request: Request):
        form, raw = await replacement_body(request, duty_change.Query)
        preview, _ = await run_in_threadpool(duty_change.assess, projects, form, raw)
        return preview

    @app.post("/api/practice/duties/adopt")
    async def adopt_duties(request: Request):
        form, raw = await replacement_body(request, duty_change.Adopt)
        return await run_in_threadpool(duty_change.adopt, projects, form, raw)

    @app.post("/api/practice/duties/plan")
    async def plan_duties(request: Request):
        form, raw = await replacement_body(request, duty_plan.Query)
        preview, _ = await run_in_threadpool(duty_plan.plan, form, raw)
        return preview

    @app.post("/api/practice/duties/save")
    async def save_duties(request: Request):
        form, raw = await replacement_body(request, duty_plan.Accept)
        return await run_in_threadpool(duty_records.save, projects, form, raw)

    @app.post("/api/practice/duties/source")
    def duty_source(base: retainer_records.Ref):
        return Response(duty_records.source(projects, base), media_type="application/step")

    @app.get("/api/practice/duties")
    def duty_list(before: UUID | None = None):
        return duty_records.history(projects, before)

    @app.get("/api/practice/duties/{identity}")
    def duty_record(identity: UUID):
        return duty_records.read(projects, identity)

    @app.post("/api/practice/records/files/plan")
    async def design_station(request: Request):
        query, raw = await replacement_body(request, station_start.Query)
        answer, _ = await run_in_threadpool(station_start.plan, query, raw)
        return answer

    @app.post("/api/practice/records/files/create")
    async def create_station(request: Request):
        form, raw = await replacement_body(request, station_start.Accept)
        return await run_in_threadpool(station_start.create, projects, form, raw)

    @app.post("/api/practice/records/files/compare")
    async def compare_file(request: Request):
        query, raw = await replacement_body(request, workpiece_change.FileQuery)
        answer, _ = await run_in_threadpool(workpiece_change.assess, projects, query, upload=raw)
        return answer

    @app.post("/api/practice/records/files/adopt")
    async def adopt_file(request: Request):
        form, raw = await replacement_body(request, workpiece_change.FileAdopt)
        return await run_in_threadpool(workpiece_change.adopt, projects, form, upload=raw)

    @app.post("/api/practice/records/reopen")
    def reopen_record(form: retainer_records.Ref):
        return retainer_records.reopen(projects, form)

    @app.post("/api/practice/records/revise")
    def revise_record(form: retainer_records.Change):
        return retainer_records.revise(projects, form)

    @app.post("/api/practice/records/generate")
    def generate_record(form: retainer_records.Export):
        return retainer_records.generate(projects, form)

    @app.post("/api/practice/parts")
    def part_plan(query: part_list.Query):
        return part_list.build(projects, query, check=False)

    @app.post("/api/practice/parts/check")
    def part_check(query: part_list.Query):
        return part_list.build(projects, query, check=True)

    @app.post("/api/practice/parts/progress")
    async def part_progress(request: Request, form: part_stream.Follow):
        return await part_stream.follow(request, projects, form)

    @app.post("/api/practice/parts/download")
    def part_download(query: part_list.Download):
        return part_sheet.download(projects, query)

    @app.get("/api/practice/exports")
    def export_list(before: UUID | None = None):
        return retainer_exports.recent(projects, before)

    @app.get("/api/practice/exports/{identity}")
    def export_status(identity: UUID):
        return retainer_exports.status(projects, identity)

    @app.post("/api/practice/exports")
    def request_export(cmd: retainer_exports.Start):
        retainer_exports.enqueue(projects, cmd)
        app.state.exports.wake.set()
        return retainer_exports.status(projects, cmd.base.id)

    @app.post("/api/practice/exports/cancel")
    def cancel_export(cmd: retainer_exports.Target):
        retainer_exports.cancel(projects, cmd)
        return retainer_exports.status(projects, cmd.base.id)

    @app.post("/api/practice/exports/download")
    def download_export(cmd: retainer_exports.Download):
        return retainer_exports.download(projects, cmd)

    @app.post("/api/practice/guide/read")
    async def read_practice_guide(request: Request):
        form, raw = await incoming_body(request, form_type=guide.Inspect)
        return await run_in_threadpool(guide.inspect, form, raw)

    @app.post("/api/practice/guide/solve")
    def solve_practice_guide(form: guide_plan.Trial):
        return guide.solve(form)

    @app.post("/api/practice/guide")
    async def evaluate_practice_guide(request: Request):
        form, raw = await incoming_body(request, form_type=guide_plan.Request)
        return await run_in_threadpool(guide.evaluate, form, raw)

    @app.post("/api/practice/guide/compare")
    async def compare_practice_guide(request: Request):
        form, raw = await incoming_body(request, form_type=guide_plan.ComparisonRequest)
        return await run_in_threadpool(guide.evaluate, form, raw)

    @app.post("/api/practice/guide/open")
    def open_practice_guide(form: passage.Exercise):
        return guide.reopen(form)

    @app.post("/api/projects/support/incoming/joint/guide/read")
    async def read_project_guide(request: Request):
        form, raw = await incoming_body(request, form_type=guide.Inspect)
        return await run_in_threadpool(guide.inspect, form, raw, supports)

    @app.post("/api/projects/support/incoming/joint/guide/solve")
    def solve_project_guide(form: guide_plan.Trial):
        return guide.solve(form, supports)

    @app.post("/api/projects/support/incoming/joint/guide")
    async def evaluate_project_guide(request: Request):
        form, raw = await incoming_body(request, form_type=guide_plan.Request)
        return await run_in_threadpool(guide.evaluate, form, raw, supports)

    @app.post("/api/projects/support/incoming/joint/guide/compare")
    async def compare_project_guide(request: Request):
        form, raw = await incoming_body(request, form_type=guide_plan.ComparisonRequest)
        return await run_in_threadpool(guide.evaluate, form, raw, supports)

    @app.post("/api/projects/support/incoming/joint/guide/open")
    def open_project_guide(form: passage.Project):
        return guide.reopen(form, supports)

    @app.post("/api/practice/passage/datum")
    async def inspect_datum(request: Request):
        form, raw = await incoming_body(request, form_type=datum.Inspect)
        return await run_in_threadpool(datum.inspect, form, raw)

    @app.post("/api/projects/support/incoming/joint/passage/datum")
    async def inspect_project_datum(request: Request):
        form, raw = await incoming_body(request, form_type=datum.Inspect)
        return await run_in_threadpool(datum.inspect, form, raw, supports)

    @app.post("/api/practice/passage/solve")
    def solve_datum(form: datum.Suggest):
        return datum.suggest(form)

    @app.post("/api/projects/support/incoming/joint/passage/solve")
    def solve_project_datum(form: datum.Suggest):
        return datum.suggest(form, supports)

    @app.post("/api/practice/passage/open")
    def reopen_exercise_passage(form: passage.Exercise):
        return passage.reopen(form)

    @app.post("/api/projects/support/incoming/joint/passage/open")
    def reopen_project_passage(form: passage.Project):
        return passage.reopen(form, supports)

    @app.post("/api/practice/passage")
    async def inspect_exercise_passage(request: Request):
        form, raw = await incoming_body(request, form_type=passage.Request)
        return await run_in_threadpool(passage.inspect, form, raw)

    @app.post("/api/projects/support/incoming/joint/passage")
    async def inspect_project_passage(request: Request):
        form, raw = await incoming_body(request, form_type=passage.Request)
        return await run_in_threadpool(passage.inspect, form, raw, supports)

    @app.post("/api/projects/support/incoming")
    async def inspect_incoming(request: Request, response: Response):
        placement, raw = await incoming_body(request)
        result = await run_in_threadpool(supports.inspect_incoming, placement, raw)
        response.headers["X-Cad-Report"] = reviews.proof(result)
        return result

    @app.post("/api/projects/support/incoming/compare")
    def compare_reviews(req: reviews.Comparison):
        return reviews.compare(supports, req)

    @app.post("/api/projects/support/incoming/adjust")
    def adjust_trials(req: adjust.Request):
        return adjust.study(supports, req)

    @app.post("/api/projects/support/incoming/adjust/save")
    def save_adjustment(req: adjust.Keep):
        return adjust.keep(supports, req)

    @app.post("/api/projects/support/incoming/joint/preview")
    def preview_joint(form: joint_plan.Preview):
        return joint_plan.solve(form.basis, form.x)

    @app.post("/api/projects/support/incoming/joint")
    def study_joint(form: joint_plan.Verify):
        return joint.study(supports, form)

    @app.post("/api/projects/support/incoming/joint/export")
    def export_joint(form: joint_plan.Export):
        return Response(
            joint.package(supports, form),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="mount-joint.zip"'},
        )

    @app.post("/api/projects/support/incoming/joint/reopen")
    async def reopen_joint(request: Request):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > carrier.LIMIT:
                raise HTTPException(413, "连接包超过 2 MiB")
            data.extend(chunk)
        return await run_in_threadpool(joint.reopen, supports, bytes(data))

    @app.post("/api/projects/support/incoming/chain/preview")
    def preview_chain(form: chain_plan.Preview):
        return chain_plan.solve(form.basis, form.x)

    @app.post("/api/projects/support/incoming/chain")
    def study_chain(form: chain_plan.Verify):
        return chain.study(supports, form)

    @app.post("/api/projects/support/incoming/chain/export")
    def export_chain(form: chain_plan.Export):
        return Response(
            chain.package(supports, form),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="mount-chain.zip"'},
        )

    @app.post("/api/projects/support/incoming/chain/reopen")
    async def reopen_chain(request: Request):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > carrier.LIMIT:
                raise HTTPException(413, "尺寸链包超过 2 MiB")
            data.extend(chunk)
        return await run_in_threadpool(chain.reopen, supports, bytes(data))

    @app.post("/api/projects/support/incoming/carrier")
    def carrier_study(req: carrier.Boundary):
        return carrier.study(supports, req)

    @app.post("/api/projects/support/incoming/carrier/export")
    def export_carrier(req: carrier.Handoff):
        return Response(
            carrier.package(supports, req),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="carrier.zip"'},
        )

    @app.post("/api/projects/support/incoming/carrier/reopen")
    async def reopen_carrier(request: Request):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > carrier.LIMIT:
                raise HTTPException(413, "安装件包超过 2 MiB")
            data.extend(chunk)
        return await run_in_threadpool(carrier.reopen, supports, bytes(data))

    @app.get("/api/projects/support/incoming/reviews")
    def list_reviews(before: UUID | None = None):
        return reviews.catalog(supports, before)

    @app.post("/api/projects/support/incoming/reviews")
    async def save_review(request: Request):
        data = request.headers.get("x-cad-review", "")
        if not data or len(data) > 2048:
            raise HTTPException(422, "需提供评估的名称、来源、版次及检查依据")
        try:
            meta = reviews.Save.model_validate_json(data)
        except ValueError as exc:
            raise HTTPException(
                422, "请核对名称、来源、版次与评估依据，不要输入路径或密钥"
            ) from exc
        placement, raw = await incoming_body(request)
        return await run_in_threadpool(reviews.save, supports, placement, raw, meta)

    @app.get("/api/projects/support/incoming/reviews/{identity}")
    def open_review(identity: UUID):
        return reviews.reopen(supports, identity)

    @app.get("/api/projects/support/incoming/reviews/{identity}/part.step")
    def review_file(identity: UUID):
        raw = reviews.download(supports, identity)
        return Response(
            raw,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="review-{identity}.step"'},
        )

    @app.get("/api/projects/support/tasks")
    def task_list():
        return supports.task_list()

    @app.post("/api/projects/support/tasks")
    def keep_task(req: TaskSave):
        return supports.keep_task(req)

    @app.post("/api/projects/support/dialogue")
    def discuss(req: BriefTurn):
        return supports.discuss(req)

    @app.post("/api/projects/support/brief")
    def compare_brief(req: BriefStudy):
        return supports.compare_brief(req)

    @app.post("/api/projects/support/stop")
    def design_stop(req: StopStudy):
        return supports.design_stop(req)

    @app.post("/api/projects/support/axial")
    def check_axial(req: AxialStudy):
        return supports.check_axial(req)

    @app.post("/api/projects/support/route")
    def compare_route(req: RouteStudy):
        return supports.compare_route(req)

    @app.post("/api/projects/support/boundary")
    def compare_boundary(req: BoundaryStudy):
        return supports.compare_boundary(req)

    @app.post("/api/projects/support/study")
    def support_study(req: Study):
        return supports.evaluate(req)

    @app.post("/api/projects/support/interrupt", status_code=204)
    def stop_support(req: Edit):
        supports.interrupt(SUPPORT, req.client, req.epoch)
        return Response(status_code=204)

    @app.post("/api/projects/support/commit")
    def apply_support(req: Commit):
        return supports.commit(SUPPORT, **req.model_dump())

    @app.get("/api/projects/support/handoff/{revision}")
    def support_package(revision: int):
        if not 0 < revision < 2**31:
            raise HTTPException(404, "没有此工位修订")
        return Response(
            supports.export(revision),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="support-v{revision:02}.zip"'},
        )

    @app.get("/api/projects/{project}")
    def state(project: Project):
        return {**projects.state(project), "deepseek": agent_available()}

    @app.post("/api/projects/{project}/preview")
    def preview(project: Project, req: Preview):
        if req.instance not in PROJECTS[project]:
            raise ValueError("当前装配中无此实例")
        current = projects.state(project)
        parent = current["instances"][req.instance]
        if current["revision"] != req.base or parent["id"] != req.definition:
            raise Conflict("选择对应的模型已更新，请重新载入")
        if req.face != "part":
            hits = [
                surface
                for surface in parent["mesh"]["faces"]
                if surface["role"] == req.face
                and (req.face_index is None or surface["id"] == req.face_index)
            ]
            if not hits:
                raise Conflict("所选面与当前模型不符，请重新选择")
        elif req.face_index is not None:
            raise Conflict("整件选择不能引用局部面编号")
        if (req.instruction is None) == (req.thickness is None):
            raise ValueError("请使用文字或参数中的一种方式试算")
        if req.instruction is not None:
            plan = interpret(
                req.instruction,
                req.instance,
                parent["report"]["requested"],
                use_model=req.use_model,
                editable=req.face in {"part", "mount"},
            )
            if plan["action"] == "inspect":
                return {**plan, "report": parent["report"], "base": req.base}
            if plan["action"] == "withdrawal":
                return {**plan, "study": projects.withdrawal(req.base), "base": req.base}
            target = plan["mm"]
            source = plan["source"]
        else:
            if req.face != "mount":
                raise ValueError("手动试算需要以固定的安装面为基准")
            target = normalized_thickness(req.thickness)
            source = "manual"
        result = projects.preview(project, req.base, req.instance, target, req.client, req.epoch)
        return {**result, "action": "preview", "source": source}

    @app.post("/api/projects/{project}/interrupt", status_code=204)
    def interrupt(project: Project, req: Edit):
        projects.interrupt(project, req.client, req.epoch)
        return Response(status_code=204)

    @app.post("/api/projects/{project}/commit")
    def commit(project: Project, req: Commit):
        return projects.commit(project, **req.model_dump())

    @app.get("/api/projects/{project}/files/{revision}/{instance}/{filename}")
    def download(project: Project, revision: int, instance: Instance, filename: File):
        if instance not in PROJECTS[project] or not 0 < revision < 2**31:
            raise HTTPException(404, "未找到该实例或修订")
        data = projects.download(project, revision, instance, filename)
        name = f"{project}-{instance}-v{revision:02}." + filename.split(".")[1]
        return Response(
            data,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @app.get("/api/projects/{project}/handoff/{revision}")
    def handoff(project: Project, revision: int):
        if not 0 < revision < 2**31:
            raise HTTPException(404, "没有此工程修订")
        name = f"{project}-v{revision:02}-handoff.zip"
        return Response(
            projects.handoff(project, revision),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    if directory.is_dir():
        app.mount("/", StaticFiles(directory=directory, html=True), name="workbench")

    return app
