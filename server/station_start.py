"""Design a first M12 station from the supplied shaft, never from an existing record."""

import re
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from . import fence, fence_check, incoming, practice, shaft
from . import fence_plan as fp
from . import retainer_plan as rp
from . import retainer_records as records
from . import workpiece_change as change
from .chain_plan import Input
from .changeover import browser_numbers
from .datum import Sha
from .engine import digest
from .projects import Conflict

FORMAT = "cad-design/M12-start-1"
Side = Literal["left", "right"]
Drive = Literal["separate", "together"]
BUDGET = fp.Budget(part=400, mount=100, cut=100, repeat=100, beam=50, common=200)
LABELS = {
    "diameter": "工件直径",
    "land": "测量段",
    "side": "定位侧",
    "access": "可安装侧",
    "drive": "工具操作方式",
    "tool": "套筒外径",
    "reach": "止挡外伸",
}


class Locks(Input):
    basis: Sha
    target: Sha | None
    side: Side | None
    drive: Drive | None
    tool: float | None = Field(strict=True, ge=11, le=18)
    reach: float | None = Field(strict=True, ge=4, le=20)

    @field_validator("reach", "tool")
    @classmethod
    def precision(cls, n):
        if n is not None and abs(n - round(n, 3)) > 1e-10:
            raise ValueError("最多保留三位小数")
        return n


class Query(Input):
    sha256: Sha
    size: int = Field(strict=True, gt=0, le=incoming.MAX_BYTES)
    brief: str = Field(max_length=160)
    locks: Locks | None


class Accept(Input):
    operation: UUID
    query: Query
    expected: Sha
    decision: Literal["create"]
    axis: Literal["X", "Y", "Z"]
    confirm: change.Selection
    title: str = Field(min_length=1, max_length=48)
    reason: str = Field(min_length=1, max_length=180)
    todo: str = Field(max_length=180)


# Match entire clauses. A partly understood sentence must never authorize a design.
NUMBER = r"([0-9]{1,2}(?:\.[0-9]{1,3})?)"
UNIT = r"(?:MM|毫米)?"
MARK = r"(?:[ØΦ⌀]|直径)"
MEASURE = r"(?:请)?(?:(?:检测|测量|检查|测|量|目标段|目标外圆|目标|选)(?:为)?)?"
LAND = r"(L(?:1[0-2]|[1-9]))(?:段|外圆)?"
END = r"([左右])(?:侧|端面|端)?"
DRIVE = {
    "同时": "together",
    "同步": "together",
    "依次": "separate",
    "分开": "separate",
    "逐个": "separate",
    "分步": "separate",
}


def put(values, k, v):
    if k in values and values[k] != v:
        raise ValueError(f"{LABELS[k]}有冲突，请修改委托或解除对应的选择")
    values[k] = v


def interpret(brief):
    text = unicodedata.normalize("NFKC", brief).strip().upper()
    if re.search(r"[0-9]\s+[0-9]", text) or (text and not text.isprintable()):
        raise ValueError("委托含有无法识别的数字或换行，请分项用逗号隔开")
    values = {}
    for phrase in re.split(r"[,。;、]+", text):
        row = re.sub(r" +", "", phrase)
        if not row:
            continue
        if m := re.fullmatch(
            MEASURE + MARK + r"(20|32)" + UNIT + r"(?:的)?(?:" + LAND + r")?(?:外圆)?", row
        ):
            put(values, "diameter", int(m[1]))
            if m[2]:
                put(values, "land", m[2])
        elif m := re.fullmatch(MEASURE + LAND, row):
            put(values, "land", m[1])
        elif m := re.fullmatch(
            r"(?:从|以|用|靠)?" + END + r"(?:定位|靠紧|止挡|为基准|作基准|作为基准)", row
        ):
            put(values, "side", "left" if m[1] == "左" else "right")
        elif m := re.fullmatch(
            r"(?:仅|只能|只)(?:允许)?(?:从)?" + END + r"(?:安装|装入|可装|可安装)", row
        ):
            put(values, "access", "left" if m[1] == "左" else "right")
        elif m := re.fullmatch(END + r"(?:禁装|不能安装|不可安装)", row):
            put(values, "access", "right" if m[1] == "左" else "left")
        elif row in ("两侧禁装", "两侧不可安装", "两端都不能安装"):
            put(values, "access", "none")
        elif m := re.fullmatch(
            r"(?:(?:两把|两个|双)?(?:工具|套筒|螺钉))?("
            + "|".join(DRIVE)
            + r")(?:操作|装卸|拧紧|拧|使用|安装)?",
            row,
        ):
            put(values, "drive", DRIVE[m[1]])
        elif m := re.fullmatch(
            r"(?:用|使用|锁定)?套筒(?:外径|直径)?(?:为)?[ØΦ⌀]?" + NUMBER + UNIT, row
        ):
            if not 11 <= float(m[1]) <= 18:
                raise ValueError("套筒外径限 11 至 18 mm")
            put(values, "tool", float(m[1]))
        elif m := re.fullmatch(
            r"(?:锁定|固定)?(?:止挡)?外伸(?:量)?(?:锁定|为|固定为|固定)?" + NUMBER + UNIT, row
        ):
            if not 4 <= float(m[1]) <= 20:
                raise ValueError("止挡外伸限 4 至 20 mm")
            put(values, "reach", float(m[1]))
        else:
            raise ValueError(
                f"未能完整理解“{phrase.strip()[:32]}”。先核对这项要求，或用选面与参数表达。"
            )
    if text and not values:
        raise ValueError("请填写可识别的要求，或留空后选面")
    return values


def resolve(query, entry, text):
    d = entry["diameter"]
    part = entry["part"]
    if text.get("diameter", d) != d:
        raise ValueError(f"委托直径与识别出的 Ø{d} 支承规格不匹配")
    choices = [l for l in part["lands"] if l["diameter"] == d]
    requirements = dict(text)
    locks = query.locks
    if locks:
        if locks.basis != entry["basis"]:
            raise Conflict("来件依据已变，请重选工件及测量段")
        if locks.target:
            target = shaft.selected(part["lands"], locks.target)
            put(requirements, "land", target["name"])
        for k in ("side", "tool", "drive", "reach"):
            if (v := getattr(locks, k)) is not None:
                put(requirements, k, v)
    target = None
    if "land" in requirements:
        target = next((l for l in choices if l["name"] == requirements["land"]), None)
        if target is None:
            raise ValueError(f"指定段不是这件工件上的 Ø{d} 外圆，请按图样核对")
    elif len(choices) == 1:
        target = choices[0]
    drive = requirements.get("drive", "separate")
    tool = requirements.get("tool", 11.5 if drive == "together" else 13)
    setup = rp.Setup(
        thread=True,
        length=11,
        diameter=tool,
        setback=12,
        drop=33,
        advance=3,
        drive=drive,
        spread=200,
        relief=0.6,
    )
    trial = shaft.Trial(
        source=entry["source"],
        sha256=entry["sha256"],
        basis=entry["basis"],
        diameter=d,
        target=target["key"] if target else None,
        datumKey=None,
        pitch=22,
        offset=0,
        screen=False,
        mode="extend",
        delta=5.645 if d == 20 else 0,
        microns=30,
    )
    return requirements, choices, setup, trial


def proposal(entry, trial, end, limits, setup, station, display):
    # Evaluate each real datum separately. Installation access and a locked reach
    # remain in the actual engineering calculation, not merely in the ranking.
    probe = trial.model_copy(update={"datumKey": end["key"]})
    initial = shaft.evaluate(probe)
    request = fp.Ask(
        trial=probe,
        checksum=initial["checksum"],
        end=end["key"],
        access=limits.get("access", "both"),
        reach=limits.get("reach"),
        budget=BUDGET,
    )
    draft, _ = fp.solve(request)
    option = draft["options"][draft["selected"]]
    if request.reach is None and option["suggested"] is not None:
        request = request.model_copy(update={"reach": option["suggested"]})
        draft, _ = fp.solve(request)
    issues = list(draft["issues"])
    row = {
        "end": end,
        "window": option["window"],
        "lower": option["lower"],
        "upper": option["upper"],
        "available": option["limits"],
        "reach": draft["reach"] if not issues or request.reach is not None else None,
        "y": draft["position"],
        "slack": draft["slack"],
        "issues": issues,
        "geometry": None,
        "fixed": None,
        "parent": None,
        "axes": None,
        "extremes": change.compact_poses(draft),
        "critical": None,
        "checks": [],
    }
    if issues:
        return row, None, None, None
    parent = fp.Generate(request=request, expected=change.signature(draft))
    ask = rp.Ask(parent=parent, setup=setup)
    fixed, _, _ = rp.solve(ask)
    job = rp.Generate(request=ask, expected=change.signature(fixed))
    _, at = change.at_position(probe, entry, end, trial.target, draft["position"])
    proof, clip = change.exact(station, entry, at["study"], draft["reach"])
    if not proof["ok"]:
        issues.append("contact")
    issues.extend(fixed["issues"])
    row.update(
        geometry=proof,
        fixed=job.expected,
        parent=parent.expected,
        axes=fixed["axes"],
        critical=fixed["critical"],
        checks=fixed["checks"],
    )
    return row, job, at["study"], fence_check.mesh(clip) if display else None


@shaft.record_session()
def plan(query, raw, *, display=True):
    if query.size != len(raw) or digest(raw) != query.sha256:
        raise Conflict("文件内容或长度已变，请重新选择 STEP")
    text = interpret(query.brief)
    with records._reading:
        entry = shaft.discover(raw)
    return from_entry(query, entry, text, display=display)


def from_entry(query, entry, text, *, display, initial_y=0):
    """Evaluate one duty inside the caller's isolated session with its verified STEP."""
    part = entry["part"]
    if abs(part["length"] - 72) > shaft.EPS:
        raise ValueError("当前 M12 工位仅支持总长 72 mm 的阶梯轴")
    requirements, choices, setup, trial = resolve(query, entry, text)
    centered = shaft.evaluate(trial)["study"]
    # Keep the original reference position of a carried-forward installation.
    if initial_y:
        trial = trial.model_copy(update={"offset": float(initial_y)})
    options = []
    selected = None
    with fence.BUSY, TemporaryDirectory(prefix="cad-first-station-") as temp:
        if trial.target:
            station = fence_check.station(Path(temp), trial.model_dump())
            for end in (part["planes"][0], part["planes"][-1]):
                options.append(proposal(entry, trial, end, requirements, setup, station, display))
            permitted = [
                r
                for r in options
                if requirements.get("side", r[0]["end"]["side"]) == r[0]["end"]["side"]
            ]
            selected = min(
                permitted,
                key=lambda r: (
                    bool(r[0]["issues"]),
                    r[1] is None,
                    -r[0]["slack"] if r[0]["slack"] is not None else float("inf"),
                    r[0]["reach"] or float("inf"),
                ),
            )
    chosen, job, scene, clip = selected or (None, None, None, None)
    # Only rank feasible, permitted alternatives. An infeasible selection is shown
    # for explanation, never converted into an unconstrained recommendation.
    margins, tools = rp.margins(setup)
    report = browser_numbers(
        {
            "format": FORMAT,
            "provisional": True,
            "query": query.model_dump(mode="json"),
            "basis": entry["basis"],
            "source": trial.source,
            "axis": part["axis"],
            "rotation": part["rotation"],
            "center": part["center"],
            "length": part["length"],
            "diameter": trial.diameter,
            "interpreted": text,
            "requirements": requirements,
            "choices": choices,
            "target": centered["target"],
            "budget": BUDGET.model_dump(),
            "setup": setup.model_dump(),
            "limits": tools,
            "toolChecks": margins,
            "station": centered["geometry"],
            "alternatives": [r[0] for r in options],
            "chosen": chosen,
            "outcome": "choose" if not chosen else "blocked" if chosen["issues"] else "ready",
        }
    )
    payload = {"report": report, "fingerprint": change.signature(report)}
    if display:
        payload.update(
            data=practice.start(),
            result=change.result_for(trial),
            workpiece=entry,
            centered=centered,
            placed=scene,
            stop=clip,
        )
    return payload, job


@shaft.record_session()
def create(projects, form, raw):
    receipt, job = plan(form.query, raw, display=False)
    report = receipt["report"]
    if receipt["fingerprint"] != form.expected:
        raise Conflict("工位提案与采纳依据不符，请重新试算")
    if report["outcome"] != "ready" or not job:
        raise ValueError("先解决测量任务、定位和装卸条件，当前不能采纳")
    if form.axis != report["axis"] or form.confirm.model_dump() != {
        "basis": report["basis"],
        "target": report["target"]["key"],
        "end": report["chosen"]["end"]["key"],
    }:
        raise Conflict("确认的方向、测量段或定位端与提案不符")
    request = first(form.operation, form.title, form.reason, form.todo, report, job)
    return records.save(projects, request, upload=raw, start=receipt)


def first(operation, title, reason, todo, report, job):
    count = len(rp.sequence(fp.direction(report["chosen"]["end"]), job.request.setup))
    return records.Save(
        operation=operation,
        base=None,
        mode="new",
        title=title,
        reason=reason,
        todo=todo,
        job=job,
        view=records.View(index=count - 1, mode=1, reverse=False, picked="shaft"),
    )
