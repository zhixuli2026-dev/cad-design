"""Two drawing duties on one inspected STEP. A reading belongs to its selected land."""

import re
import unicodedata
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from . import fence_plan as fp
from . import incoming, shaft
from . import retainer_records as records
from . import station_start as start
from .chain_plan import Input
from .changeover import browser_numbers
from .datum import Sha
from .engine import digest, encoded
from .projects import Conflict
from .reach_policy import Ref

FORMAT = "cad-design/M12-duties-1"
Owner = Literal["A", "B"]


class Installation(Input):
    side: start.Side
    reach: float | None = Field(strict=True, ge=4, le=20)
    initialY: float = Field(strict=True, ge=-8, le=8)


class Picks(Input):
    basis: Sha
    targets: tuple[Sha | None, Sha | None]
    side: start.Side | None
    installations: tuple[Installation, Installation] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class Query(Input):
    sha256: Sha
    size: int = Field(strict=True, gt=0, le=incoming.MAX_BYTES)
    brief: str = Field(max_length=144)
    picks: Picks | None


class Assignment(Input):
    target: Sha
    end: Sha
    owner: Owner | None
    link: Ref | None


class Accept(Input):
    operation: UUID
    base: Ref | None
    query: Query
    expected: Sha
    axis: Literal["X", "Y", "Z"]
    basis: Sha
    title: str = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=1, max_length=156)
    decision: Literal["split", "relocate", "partial"]
    duties: tuple[Assignment, Assignment]

    @field_validator("title", "reason")
    @classmethod
    def line(cls, text):
        if not text.isprintable():
            raise ValueError("请用单行说明分工依据")
        return text


ROUTES = {
    "一次装夹": "once",
    "一次摆放": "once",
    "不许换位": "once",
    "分工位": "split",
    "分两套夹具": "split",
    "同工位换位": "relocate",
    "同一工位换位": "relocate",
    "同一工位分两次": "relocate",
    "同一夹具换位": "relocate",
}
LAND = r"L(?:1[0-2]|[1-9])"
TASK = re.compile(
    r"(?P<order>先|再)?(?:(?P<owner>[AB])(?:工位|夹具)?(?:负责)?)?"
    r"(?:请)?(?:测量|测|检测|检查)?"
    r"(?:(?P<dia>" + start.MARK + r"(?:20|32)" + start.UNIT + r")(?:的)?)?"
    r"(?P<first>" + LAND + r")(?:段|外圆)?"
    r"(?:(?:和|与|及|、|\+)(?P<second>" + LAND + r")(?:段|外圆)?)?"
)


def interpret(brief):
    text = unicodedata.normalize("NFKC", brief).upper()
    if re.search(r"[0-9]\s+[0-9]", text) or (text and not text.isprintable()):
        raise ValueError("请用逗号分项，数字中不能留空格")
    rows = re.sub(" +", "", text)
    rows = re.sub(r"(?<=[0-9段圆])再(?=[AB测检L])", ",再", rows)
    tasks = []
    common = []
    route = "open"
    for line in filter(None, re.split("[,。;]", rows)):
        if match := TASK.fullmatch(line):
            if match["dia"]:
                common.append(match["dia"])
            for key in ("first", "second"):
                if match[key]:
                    tasks.append((match[key], match["owner"], match["order"]))
        elif line in ROUTES:
            if route not in ("open", ROUTES[line]):
                raise ValueError("一次装夹、换位和分工位的要求有冲突")
            route = ROUTES[line]
        else:
            # Only single-station engineering constraints may pass through.
            # In particular, never strip a negation or silently discard a third duty.
            if "land" in start.interpret(line):
                raise ValueError("请按顺序写两段，如测 L2 和 L4")
            common.append(line)
    if len(tasks) > 2:
        raise ValueError("本次只核对两项职责，请检查是否多写或重复")
    if len({x[0] for x in tasks}) != len(tasks):
        raise ValueError("两个职责重复指向同一段，请核对图样")
    orders = [x[2] for x in tasks]
    ordered = any(orders)
    if ordered and orders != ["先", "再"]:
        raise ValueError("测量顺序不明确，请写成先测 L2，再测 L4")
    if rows and not (tasks or common or route != "open"):
        raise ValueError("请填写有效委托或留空选面")
    base = ",".join(common)
    limits = start.interpret(base)
    tasks += [(None, None, None)] * (2 - len(tasks))
    owners = [x[1] for x in tasks]
    if (
        all(owners)
        and route in ("split", "relocate")
        and (owners[0] == owners[1]) != (route == "relocate")
    ):
        raise ValueError("委托中的指定工位与换位或分工要求冲突")
    return {
        "names": [x[0] for x in tasks],
        "owners": owners,
        "ordered": ordered,
        "route": route,
        "common": base,
        "limits": limits,
    }


def request(query, intent, index):
    name = intent["names"][index]
    brief = ",".join(filter(None, (intent["common"], name)))
    pick = query.picks
    saved = pick.installations[index] if pick and pick.installations else None
    if saved and (not pick.targets[index] or pick.side and saved.side != pick.side):
        raise Conflict("工位安装侧或测量段不符，请重新核对")
    locks = (
        start.Locks(
            basis=pick.basis,
            target=pick.targets[index],
            side=saved.side if saved else pick.side,
            drive=None,
            tool=None,
            reach=saved.reach if saved else None,
        )
        if pick
        else None
    )
    sub = start.Query(sha256=query.sha256, size=query.size, brief=brief, locks=locks)
    return sub, start.interpret(brief)


def compare(a, b):
    """Intervals refer to the same assembly midpoint. No margin inferred across datums."""
    if a["end"] != b["end"]:
        raise Conflict("定位面不同，不能比较两项的摆放区间")
    ok = not a["issues"] and not b["issues"]
    result = {
        "end": a["end"],
        "windows": [a["window"], b["window"]],
        "usable": ok,
        "gap": None,
        "intersection": None,
        "moves": None,
    }
    if ok:
        lo = max(a["window"][0], b["window"][0])
        hi = min(a["window"][1], b["window"][1])
        result.update(
            gap=fp.mm(max(0, lo - hi)),
            intersection=[lo, hi] if hi >= lo else None,
            moves=fp.mm(abs(a["y"] - b["y"])),
        )
    return result


def strategy(intent, tasks):
    a, b = tasks
    if any(
        a[k] != b[k]
        for k in (
            "basis",
            "source",
            "axis",
            "rotation",
            "center",
            "budget",
            "station",
            "setup",
            "choices",
        )
    ):
        raise Conflict("工件方向、测线、工位或误差预算不一致")
    result = {"ends": [], "route": "choose", "owners": list(intent["owners"]), "commonSide": None}
    if not a["target"] or not b["target"]:
        return result
    if a["target"]["key"] == b["target"]["key"]:
        raise ValueError("职责重复，两个测量段不能相同")
    ends = [compare(x, y) for x, y in zip(a["alternatives"], b["alternatives"], strict=True)]
    result["ends"] = ends
    side = a["requirements"].get("side")
    for end in ends:
        end["permitted"] = side is None or side == end["end"]["side"]
    if any(t["outcome"] != "ready" for t in tasks):
        result["route"] = "blocked"
        return result
    # A single ray cannot land in the interiors of two distinct axial lands at once.
    # An overlapping solution would contradict that invariant. Never release it.
    if any(e["usable"] and e["intersection"] is not None for e in ends):
        raise Conflict("不同轴段出现共同测量位置，需复核几何和预算")
    shared = a["chosen"]["end"] == b["chosen"]["end"]
    result["commonSide"] = shared
    given = intent["route"]
    x, y = intent["owners"]
    if given == "once":
        result["route"] = "incompatible"
        return result
    if given == "open":
        given = "relocate" if x and x == y else "split"
    # A change of locating end also requires a different mounting study.
    if given == "relocate" and not shared:
        result["route"] = "datum"
        return result
    one = x or (y if given == "relocate" else "B" if y == "A" else "A") or "A"
    two = y or (one if given == "relocate" else "B" if one == "A" else "A")
    result.update(route=given, owners=[one, two])
    return result


@shaft.record_session()
def plan(query, raw, *, display=True):
    if query.size != len(raw) or digest(raw) != query.sha256:
        raise Conflict("工件摘要或长度已变，请重选 STEP")
    intent = interpret(query.brief)
    with records._reading:
        entry = shaft.discover(raw)
    return from_entry(query, entry, intent, display=display)


def from_entry(query, entry, intent, *, display):
    if len([l for l in entry["part"]["lands"] if l["diameter"] == entry["diameter"]]) < 2:
        raise ValueError("只有一个匹配的测量段，请从单工位入口设计")
    if query.picks and query.picks.basis != entry["basis"]:
        raise Conflict("来件已变，需重新核对两个测量段和方向")
    jobs = []
    receipts = []
    scenes = []
    common = {}
    for i in (0, 1):
        sub, text = request(query, intent, i)
        installations = query.picks and query.picks.installations
        view, job = start.from_entry(
            sub,
            entry,
            text,
            display=display,
            initial_y=installations[i].initialY if installations else 0,
        )
        receipts.append({k: view[k] for k in ("report", "fingerprint")})
        jobs.append(job)
        if display:
            if not i:
                common = {k: view[k] for k in ("workpiece", "data", "result")}
            scenes.append({k: view[k] for k in ("placed", "stop", "centered")})
    tasks = [r["report"] for r in receipts]
    report = browser_numbers(
        {
            "format": FORMAT,
            "query": query.model_dump(mode="json"),
            "intent": intent,
            "tasks": receipts,
            "advice": strategy(intent, tasks),
        }
    )
    out = {"report": report, "fingerprint": digest(encoded(report))}
    if display:
        out.update(**common, scenes=scenes)
    return out, jobs


def confirm(form, proof, *, deferred=False):
    report = proof["report"]
    advice = report["advice"]
    intent = report["intent"]
    if (
        form.expected != proof["fingerprint"]
        or form.query.model_dump(mode="json") != report["query"]
    ):
        raise Conflict("分工提案已变，请重新试算")
    if advice["route"] not in ("split", "relocate") and not (
        deferred and advice["route"] == "blocked"
    ):
        raise Conflict("测量段、约束或一次装夹要求尚未解决")
    owners = []
    for i, duty in enumerate(form.duties):
        t = report["tasks"][i]["report"]
        if not (
            form.basis == t["basis"]
            and form.axis == t["axis"]
            and duty.target == t["target"]["key"]
            and duty.end == t["chosen"]["end"]["key"]
        ):
            raise Conflict("选定的轴向、定位端或测量段已变")
        if duty.owner and t["outcome"] != "ready":
            raise Conflict("受阻的任务不能指派")
        if (
            intent["owners"][i]
            and intent["owners"][i] != duty.owner
            and not (deferred and not duty.owner)
        ):
            raise Conflict("不能覆盖委托中的指定分工，请先更新依据")
        if not duty.owner and duty.link:
            raise Conflict("待分配的职责不能关联已有工位")
        owners.append(duty.owner)
    if not any(owners):
        raise ValueError("至少需要确认一个工位")
    route = "partial" if not all(owners) else "relocate" if owners[0] == owners[1] else "split"
    if form.decision != route or (route != "partial" and intent["route"] not in (route, "open")):
        raise Conflict("请明确确认分工方式，不能违背原有委托")
    if route == "relocate" and not advice["commonSide"]:
        raise Conflict("定位端不同，需先统一基准或重新研究安装方式")
