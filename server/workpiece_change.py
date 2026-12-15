"""Compare a registered or uploaded change of workpiece at the actual saved M12 assembly location."""

from collections import OrderedDict
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID

from pydantic import Field

from . import changeover, fence, fence_check, incoming, practice, shaft
from . import fence_plan as fp
from . import reach_policy as policy
from . import retainer_plan as rp
from . import retainer_records as records
from .assembly import relation
from .carrier_check import patch
from .chain_plan import Input
from .datum import Sha, get
from .engine import digest, encoded
from .projects import Conflict

FORMAT = "cad-design/M12-replacement-1"


class Selection(Input):
    basis: Sha
    target: Sha
    end: Sha


class Query(Input):
    strategy: Literal["nearest"] | None = None
    base: records.Ref
    sample: Literal["groove", "revision", "shoulder", "narrow", "translated"]
    selection: Selection | None


class Adopt(Input):
    operation: UUID
    query: Query
    expected: Sha
    decision: Literal["adopt"]
    title: str = Field(min_length=1, max_length=48)
    reason: str = Field(min_length=1, max_length=180)
    todo: str = Field(max_length=180)


class FileQuery(Input):
    strategy: Literal["nearest"] | None = None
    base: records.Ref
    sample: Literal["local"]
    sha256: Sha
    size: int = Field(strict=True, gt=0, le=incoming.MAX_BYTES)
    axis: Literal["X", "Y", "Z"] | None
    selection: Selection | None


class FileAdopt(Adopt):
    query: FileQuery


class Amend(Adopt):
    decision: Literal["amend-reach"]
    amendment: policy.Amendment


class FileAmend(Amend):
    query: FileQuery


def signature(item):
    return digest(encoded(item))


def sections(old, new, y):
    """Overlay both turned profiles at the same assembly midpoint, before a new placement."""
    cuts = sorted({round(r[k], 7) for group in (old, new) for r in group for k in ("low", "high")})

    def diameter(group, pos):
        return next((r["diameter"] for r in group if r["low"] < pos < r["high"]), 0)

    result = []
    for a, b in pairwise(cuts):
        u, v = (diameter(group, (a + b) / 2) for group in (old, new))
        if abs(u - v) > shaft.EPS:
            result.append({"y": [fp.mm(a + y), fp.mm(b + y)], "old": u, "new": v})
    return result


# Only two normalized display meshes. Never cache a decision or a storage receipt.
_meshes = OrderedDict()


def read_for_comparison(read, raw, basis):
    # Called under the single-slot reader lock, after checking the registered bytes.
    if basis in _meshes:
        try:
            entry = get(shaft.CATALOG, basis, read.source)
        except Conflict:
            pass
        else:
            if (
                entry["sha256"] == read.sha256 == digest(raw)
                and entry["diameter"] == read.diameter
                and entry["basis"] == basis
            ):
                return {**entry, "mesh": _meshes[basis]}
    info = shaft.inspect(read, raw)
    _meshes[info["basis"]] = info["mesh"]
    _meshes.move_to_end(info["basis"])
    while len(_meshes) > 2:
        _meshes.popitem(last=False)
    return info


def pair(trial, sample, reuse, raw, upload):
    changed = shaft.example(trial.diameter, sample) if upload is None else upload
    read = shaft.Read(**trial.model_dump(include=set(shaft.Read.model_fields)))

    # Reuse only registered display assets. Uploaded bytes and meshes stay request-local.
    def interpret(request, data, basis):
        if upload is not None or request.sha256 not in shaft.PINS.values():
            return shaft.inspect(request, data)
        return read_for_comparison(request, data, basis)

    with records._reading:
        old = interpret(read, raw, trial.basis if reuse else None)
        if old["basis"] != trial.basis:
            raise Conflict("原件的装配基准已变，请重新查阅")
        new = (
            old
            if raw == changed
            else interpret(
                read.model_copy(update={"sha256": digest(changed)}),
                changed,
                reuse.basis if reuse else None,
            )
        )
    if abs(old["part"]["length"] - new["part"]["length"]) > shaft.EPS:
        raise Conflict("总长改变，需另行协调端面基准")
    if not any(l["diameter"] == trial.diameter for l in new["part"]["lands"]):
        raise ValueError("新版没有与任务公称直径一致的外圆")
    return old, new


def at_position(trial, fresh, end, target, offset):
    q = trial.model_copy(
        update={
            "sha256": fresh["sha256"],
            "basis": fresh["basis"],
            "datumKey": end["key"],
            "target": target,
            "offset": float(offset),
        }
    )
    return q, shaft.evaluate(q)


def exact(station, info, study, reach):
    """Physical clearances for the recognized solid, including the real end-disk contact."""
    end = study["datum"]
    body = fence_check.part(
        info["part"]["lands"],
        {"end": end},
        {
            "z": study["placement"]["center"][2],
            "offset": study["request"]["offset"],
            "errors": {"datum": 0, "edge": 0},
        },
    )
    clip = fence_check.place(fence_check.preview_clip(reach), fp.direction(end))
    pairs = {}
    for key, shape in {**station, "stop": clip}.items():
        row = relation(shape, body)
        pairs[key] = {k: row[k] for k in ("status", "gap", "volume")}
    area = round(patch(clip, body, 2, study["placement"]["datumY"]), 6)
    good = area > 1 and all(
        v["status"] == ("contact" if k in ("seat", "stop") else "separate")
        for k, v in pairs.items()
    )
    return {"contacts": pairs, "area": area, "ok": good}, clip


def result_for(trial):
    return changeover.evaluate(
        changeover.Study(
            **trial.model_dump(include=set(changeover.Study.model_fields)), axial="proxy72"
        )
    )


def candidate(req, current, reading, end, reach, strategy=None, *, required_reach=None):
    # Keep the existing stop whenever every original constraint survives. Only seek a
    # different projection if a real geometric or tolerance condition prevents reuse.
    ask = req.parent.request.model_copy(
        update={
            "trial": current,
            "checksum": reading["checksum"],
            "end": end["key"],
            "reach": reach,
        }
    )
    original, _ = fp.solve(ask)
    opt = original["options"][original["selected"]]
    limits = {
        "window": opt["window"],
        "lower": opt["lower"],
        "upper": opt["upper"],
        "reason": opt["reason"],
        "slack": original["slack"],
        "issues": original["issues"],
        "extremes": compact_poses(original),
    }
    if required_reach is not None:
        # This value is derived by the bound two-duty solver, never from a client dimension.
        ask = ask.model_copy(update={"reach": required_reach})
    elif original["issues"]:
        if opt["suggested"] is None:
            return limits, None, None
        suggested = opt["suggested"]
        if strategy == "nearest":
            band = policy.window(opt["window"], fp.direction(end))
            if not band:
                raise Conflict("当前窗口没有可用外伸")
            suggested = policy.nearest(band, reach)
        ask = ask.model_copy(update={"reach": suggested})
    elif strategy:
        raise Conflict("原外伸已可沿用，无需改动")
    solved, _ = fp.solve(ask)
    if solved["issues"]:
        return limits, None, None
    fixed = rp.Ask(parent=fp.Generate(request=ask, expected=signature(solved)), setup=req.setup)
    report, _, _ = rp.solve(fixed)
    return limits, solved, rp.Generate(request=fixed, expected=signature(report))


def compact_poses(report):
    return [
        {
            "y": v["midY"],
            "entry": v["loading"],
            "support": v["support"]["state"],
            "edges": [r["edgeMargin"] for r in v["rays"]],
            "hits": [r["hit"] for r in v["rays"]],
        }
        for v in report["poses"]
    ]


def geometry(info):
    return {
        "sha256": info["sha256"],
        "basis": info["basis"],
        "center": info["part"]["center"],
        "rotation": info["part"]["rotation"],
        "volume": round(info["part"]["volume"], 6),
    }


def signals(study):
    return {
        "target": study["target"],
        "end": study["datum"],
        "center": study["placement"]["center"],
        "support": study["support"],
        "rays": study["rays"],
    }


@shaft.record_session()
def assess(projects, query, *, display=True, upload=None):
    if isinstance(query, FileQuery):
        if upload is None or len(upload) != query.size or digest(upload) != query.sha256:
            raise Conflict("工件内容或长度已变，请重新选择 STEP")
    elif upload is not None:
        raise ValueError("登记样件不能附带替换文件")
    _, stored, req, raw = records.verify(projects, query.base)
    rule = policy.active(stored)
    if query.strategy and (not rule or not query.selection):
        raise Conflict("请先核对外伸条件并选择测量目标")
    old, new = pair(
        req.parent.request.trial, query.sample, query.selection if display else None, raw, upload
    )
    return compare(query, stored, req, old, new, display=display)


def compare(query, stored, req, old, new, *, display, criterion=None):
    """Run one comparison using the already verified editions in the same shaft session."""
    rule = policy.active(stored)
    prior = stored["report"]
    trial = req.parent.request.trial
    pos = stored["location"]["midY"]
    reach = prior["reach"]
    if isinstance(query, FileQuery) and query.axis != (
        new["part"]["axis"] if query.selection else None
    ):
        raise Conflict("请按新版实际局部轴向核对安装方向后再确认")
    previous = shaft.selected(old["part"]["planes"], stored["location"]["endKey"])
    original = shaft.selected(old["part"]["lands"], trial.target)
    end = next(p for p in new["part"]["planes"] if p["side"] == previous["side"])
    current = None
    pick = query.selection
    if pick:
        if pick.basis != new["basis"] or pick.end != end["key"]:
            raise Conflict("新版依据或定位端不匹配，不能改动安装侧")
        current = shaft.selected(new["part"]["lands"], pick.target)
        if current["diameter"] != trial.diameter:
            raise ValueError("所选外圆不满足任务直径，不能作为测量目标")
    _, was = at_position(trial, old, previous, trial.target, pos)
    now, reading = at_position(trial, new, end, current["key"] if current else None, pos)
    changed = sections(old["part"]["lands"], new["part"]["lands"], pos)
    choices = []
    for part in new["part"]["lands"]:
        if part["diameter"] != trial.diameter:
            continue
        overlap = fp.mm(
            max(0, min(part["high"], original["high"]) - max(part["low"], original["low"]))
        )
        hits = [r["code"] for r in reading["study"]["rays"] if r["name"] == part["name"]]
        choices.append({"land": part, "overlap": overlap, "hits": hits})
    same = old["sha256"] == new["sha256"]
    outcome = "same" if same else "choose"
    limits = proposal = solution = job = proposed = None
    if pick:
        limits, solution, job = candidate(
            req,
            now,
            reading,
            end,
            reach,
            query.strategy,
            required_reach=criterion["reach"] if criterion else None,
        )
        if not same:
            outcome = "blocked"
    with fence.BUSY, TemporaryDirectory(prefix="cad-replacement-") as tmp:
        fixed = fence_check.station(Path(tmp), trial.model_dump())
        before, clip = exact(fixed, old, was["study"], reach)
        after, _ = exact(fixed, new, reading["study"], reach)
        if not before["ok"]:
            raise Conflict("原方案的实体接触与记录不符，请先复核原件")
        new_clip = None
        if solution:
            _, check = at_position(trial, new, end, current["key"], solution["position"])
            proposed = check["study"]
            proof, new_clip = exact(fixed, new, proposed, solution["reach"])
            report, _, _ = rp.solve(job.request)
            if prior["axes"] != report["axes"] or prior["sign"] != report["sign"]:
                raise Conflict("换件改变了既定固定点，请协调后再试")
            rebuild = solution["reach"] != reach
            if not same:
                outcome = (
                    "blocked"
                    if not proof["ok"]
                    else "fixing"
                    if report["issues"]
                    else "rebuild"
                    if rebuild
                    else "keep"
                )
            proposal = {
                "reach": solution["reach"],
                "y": solution["position"],
                "slack": solution["slack"],
                "geometry": proof,
                "extremes": compact_poses(solution),
                "at": signals(proposed),
                "axes": report["axes"],
                "fixedIssues": report["issues"],
                "fixed": job.expected,
                "parent": job.request.parent.expected,
                "rebuild": ["jaw.sc", "jaw.step"] if rebuild else [],
            }
        models = (
            {
                "stop": fence_check.mesh(clip),
                "proposedStop": fence_check.mesh(new_clip) if new_clip else None,
            }
            if display
            else {}
        )
    report = changeover.browser_numbers(
        {
            "format": FORMAT,
            "provisional": True,
            "query": query.model_dump(
                mode="json", exclude={"strategy"} if query.strategy is None else set()
            ),
            **policy.comparison(rule, limits, proposal, outcome),
            **({"criterion": criterion} if criterion else {}),
            "old": geometry(old),
            "new": geometry(new),
            "changes": changed,
            "source": stored["save"]["job"]["expected"],
            "choices": choices,
            "outcome": outcome,
            "reach": reach,
            "original": signals(was["study"]),
            "current": signals(reading["study"]),
            "before": before,
            "after": after,
            "limits": limits,
            "proposal": proposal,
            "axes": prior["axes"],
            "setup": req.setup.model_dump(),
        }
    )
    payload = {"report": report, "fingerprint": signature(report)}
    if display:
        payload.update(
            oldPart=old,
            newPart=new,
            oldStudy=was["study"],
            newStudy=reading["study"],
            nextStudy=proposed,
            data=practice.start(),
            result=result_for(trial),
            **models,
        )
    return payload, job


@shaft.record_session()
def adopt(projects, form, *, upload=None):
    if not form.query.selection:
        raise ValueError("必须明确新版测量目标和定位端")
    result, job = assess(projects, form.query, display=False, upload=upload)
    if result["fingerprint"] != form.expected:
        raise Conflict("换版评估已过期，请重新对照")
    report = result["report"]
    if not job or report["outcome"] not in ("keep", "rebuild"):
        raise ValueError("当前换件结论不可采纳，请先核对目标、干涉和固定条件")
    # The adopted pose shows the workpiece on its support. No stale face index is copied.
    fixed, _, _ = rp.solve(job.request)
    request = records.Save(
        operation=form.operation,
        mode="append",
        base=form.query.base,
        title=form.title,
        reason=form.reason,
        todo=form.todo,
        job=job,
        view=records.View(index=len(fixed["path"]) - 1, mode=1, picked="shaft", reverse=False),
    )
    return records.save(
        projects,
        request,
        change=result,
        upload=upload,
        directive=form.amendment if isinstance(form, Amend) else None,
    )
