"""One read-only turn on a checked Ø32 task. No prompts or conversation logs are stored."""

import re
from decimal import ROUND_FLOOR, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import allowances, axial
from .engine import digest, encoded
from .projects import Conflict
from .route import plan

NAMES = {"edge": "折边", "travel": "实际让位", "locate": "端面定位"}
KEYS = {name: key for key, name in NAMES.items()}
SOURCE = r"(量测组|控制组|机械组)\s*([A-Za-z0-9][A-Za-z0-9_.+-]{0,55})"
NUMBER = r"[+\-]?\d{1,3}(?:\.\d{1,3})?"
DISTANCE = rf"({NUMBER})\s*(mm|毫米)?"
RANGE = rf"(折边|实际让位|端面定位)(?:的)?(?:偏差)?\s*(?:修正为|改成|改为|为|是)?\s*{DISTANCE}\s*(?:到|至|~|～)\s*{DISTANCE}"
LIMIT = rf"(?:(?:退销别动|保持退销不变|退销不变|别动退销)[,，]?\s*)?(?:把)?(?:单程)?上限\s*(收紧到|放宽到|改回|改成|改为|调到|是|为)?\s*{DISTANCE}\s*(?:呢|试试)?"
FLAGS = re.ASCII | re.IGNORECASE


class Pending(BaseModel):
    """A local, unsaved range awaiting a named owner and document."""

    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    key: Literal["edge", "travel", "locate"]
    low: float = Field(ge=-2, le=2)
    high: float = Field(ge=-2, le=2)
    stamp: str = Field(pattern="^[a-f0-9]{64}$")


def term(row):
    origin = {"manual": "手改", "sample": "演练"}.get(row.get("source"))
    if not origin:
        origin = f"{row['owner']} · {row['reference']}"
    return f"{NAMES[row['key']]} {row['low']:g} 至 {row['high']:+g} mm · {origin}"


def absent(ctx):
    known = {row["key"] for row in ctx["inputs"]["links"]}
    owners = allowances.contacts(ctx)
    return [owners[k] + "的" + name for k, name in NAMES.items() if k not in known]


def locks(req):
    return "，".join(
        name + ("未锁定" if req[key] is None else f"锁定 {req[key]:g} mm")
        for key, name in (("stroke", "退销"), ("offset", "让位"))
    )


def response(message, *lines, kind="answer", **fields):
    return {"kind": kind, "message": message, "details": list(lines), **fields}


def clarify(message, *lines, **fields):
    return response(message, *lines, kind="clarify", **fields)


def focus(report):
    """When the cap alone fails, show the shortest otherwise feasible candidate."""
    rows = report["rows"]
    if report["best"]:
        return next(row for row in rows if row["id"] == report["best"])
    candidates = [
        r for r in rows if r["reserve"] is not None and r["reserve"] >= 0 and r["stop"]["ok"]
    ]
    return min(candidates, key=lambda r: r["route"]["detour"]["length"], default=rows[0])


def within_limit(scope, report, row):
    """Preview one failing counterexample without changing any trial or lock."""
    ctx = report["context"]
    req = ctx["requirements"]
    limit = req["maximum"]
    path = row["route"]["detour"]
    if (
        report["best"]
        or limit is None
        or req["offset"] is not None
        or row["reserve"] is None
        or row["reserve"] < 0
        or not row["stop"]["ok"]
        or path["length"] <= limit
    ):
        return None
    # Only the four-leg axial detour has L = vertical travel + twice the offset.
    lift, distance = row["route"]["lift"], row["route"]["offset"]
    end = path["points"][-1][1]
    if path["points"] != [[0, 0], [0, lift], [-distance, lift], [-distance, end], [0, end]]:
        return None
    bound = (Decimal(str(limit)) - Decimal(str(end))) / 2
    offset = float(bound.quantize(Decimal("0.1"), rounding=ROUND_FLOOR))
    if not 0 < offset < distance:
        return None
    route = plan(*scope, req["clearance"], lift, offset)
    detour = route["detour"]
    if not detour["ok"] or detour["length"] > limit:
        return None
    chain = axial.evaluate(route, ctx["inputs"])
    if chain["missing"] or chain["ok"]:
        return None
    advice = None
    threshold = chain["options"]["locateHigh"]
    locate = next(t for t in ctx["inputs"]["links"] if t["key"] == "locate")
    if threshold is not None and locate["source"] == "project":
        advice = (
            f"若其余偏差不变，可请{locate['owner']}评估将 {locate['reference']} "
            f"的定位上偏差从 {locate['high']:+g} 收至 {threshold:+g} mm。仅供讨论。"
        )
    return {
        "offset": offset,
        "bound": float(bound),
        "travel": detour["length"],
        "pose": chain["worst"],
        "deficit": round(req["clearance"] - chain["minimum"], 6),
        "advice": advice,
    }


def explain(report, row):
    ctx = report["context"]
    req = ctx["requirements"]
    missing = absent(ctx)
    if missing:
        return "待补" + "、".join(missing) + "偏差。", ["未知项不按零计算，暂不能采用。"]
    length = row["route"]["detour"]["length"]
    gap = row["gaps"].get("axial")
    limit = req["maximum"]
    measurements = [
        f"让位 {row['route']['offset']:g} mm，退销 {row['stroke']:g} mm，单程 {length:g} mm。"
    ]
    if gap is not None:
        measurements.append(f"折边极限间隙 {gap:g} mm，目标 {req['clearance']:g} mm。")
    if row["ok"]:
        if limit is not None:
            measurements.append(f"上限 {limit:g} mm，单程还剩 {limit - length:g} mm。")
        return "所选方案通过本次试算，止挡紧固与驱动仍待核。", measurements
    why = "。".join(row["issues"])
    if report["best"] is None:
        why = f"所试 {len(report['rows'])} 项均未通过。所选方案中，" + why
    else:
        why = "所选方案" + why + "。可切换到表中通过项"
    if limit is not None and length > limit:
        measurements.append(f"单程上限 {limit:g} mm。可复核行程约束与让位偏差。")
    return why + "。", measurements


def question(text, report, row):
    ctx = report["context"]
    req = ctx["requirements"]
    if re.fullmatch(
        r"(?:现在|目前)?(?:还)?(?:缺|差|要补|需补|需要补)(?:谁|什么|哪些|哪几项|哪几组)(?:的)?(?:条件|数据|偏差|资料)?",
        text,
    ):
        missing = absent(ctx)
        if not missing:
            return response(
                "端面链三项都有输入，来源仍需核实。", *map(term, ctx["inputs"]["links"])
            )
        return response(
            "待补" + "、".join(missing) + "偏差。",
            "请给出上下偏差、责任组和版本号。",
            *map(term, ctx["inputs"]["links"]),
        )
    if re.fullmatch(
        r"(?:当前|现在|这次)?(?:用了哪些依据|条件来源|依据是什么|来源是什么|谁给的|哪些条件|锁了什么|设计依据|约束是什么)",
        text,
    ):
        limit = "单程不限" if req["maximum"] is None else f"单程上限 {req['maximum']:g} mm"
        return response(
            f"目标净空 {req['clearance']:g} mm，{limit}。",
            locks(req),
            *map(term, ctx["inputs"]["links"]),
        )
    if re.fullmatch(
        r"(?:当前|现在)?(?:工位)?(?:已采用什么|采用了什么|采用的是什么|已采用的动作|原动作是什么)",
        text,
    ):
        old = ctx["previous"]
        if old is None:
            return response("当前工位尚未采用取轴路径。", "模型上的候选是临时试算。")
        stroke = old["stroke"]
        stop = "未采用止挡" if stroke is None else f"退销 {stroke:g} mm"
        return response(f"工位已采用首抬 {old['lift']:g} mm，让位 {old['offset']:g} mm，{stop}。")
    if re.fullmatch(
        r"(?:这个|当前|现在|所选方案)?(?:为什么不能用|为什么不行|为什么没通过|为什么不能采用|为什么不通过|为什么|差多少|哪里不够|还有什么办法|少让一点呢|还能怎么改|能用吗|能通过吗|结果怎么样|净空多少|行程多少|单程多少)",
        text,
    ):
        title, details = explain(report, row)
        return response(title, *details, explain=True)
    return None


def range_edit(ctx, pending, owner, reference):
    key = pending["key"]
    if owner != axial.OWNERS[key]:
        return clarify(
            f"{NAMES[key]}的预设责任方是{axial.OWNERS[key]}。如需变更责任方，请在分项表单核对。"
        )
    if ctx["requirements"]["sample"]:
        return clarify("当前使用演练偏差，请先在表单核对并退出演练，再录入项目依据。")
    previous = next((r for r in ctx["inputs"]["links"] if r["key"] == key), None)
    if previous and previous.get("owner") == owner and previous.get("reference") == reference:
        return clarify("这份依据已在使用。修订数据请提供新的版本或会议编号。")
    entry = {**pending, "owner": owner, "reference": reference, "gain": axial.GAINS[key]}
    prior = ctx.get("amendment", {}).get("changes", {}).get("links", [])
    changes = {r["key"]: r for r in prior}
    changes[key] = entry
    patch = {
        "datum": "end",
        "direction": "+Y",
        "links": [changes[k] for k in NAMES if k in changes],
    }
    before = term(previous) if previous else NAMES[key] + "待补"
    return {"patch": patch, "delta": before + " → " + term(entry)}


def ask_source(key, low, high, proof):
    fragment = {"key": key, "low": low, "high": high}
    return clarify(
        f"{NAMES[key]} {low:g} 至 {high:+g} mm，依据是哪一版？",
        f"请补「{axial.OWNERS[key]} 版本号」。收到之前不计入试算。",
        pending={**fragment, "stamp": digest(encoded([proof, fragment]))},
    )


def interpret(request, report):
    ctx = report["context"]
    req = ctx["requirements"]
    row = next((r for r in report["rows"] if r["id"] == request.choice), None)
    if row is None:
        raise Conflict("当前方案已失效，请重新比较")
    pending = request.pending
    if pending:
        data = pending.model_dump(exclude={"stamp"})
        if digest(encoded([request.proof, data])) != pending.stamp:
            raise Conflict("待补依据与当前任务或试算不符，请重新输入偏差")
    text = request.text.strip().rstrip("？?。").strip().replace("−", "-")
    answer = question(text, report, row)
    if answer:
        if pending:
            answer["pending"] = pending.model_dump()
        return answer
    if re.search(r"采用|保存|提交|写入|撤销|删除|切换|另一|任务|工位|所有|直接改", text):
        return clarify("这里只能追问当前任务或试算。切换、保存与采用请用相应按钮。")
    if re.search(r"别动退销|退销别动", text) is None and re.search(
        r"别|不要|禁止|取消|不许|不改|不是", text
    ):
        return clarify("否定的范围不清，未改变试算。请直接说明要试的分项和值。")
    if re.search(r"退销", text) and not re.search(r"退销别动|保持退销不变|退销不变|别动退销", text):
        return clarify(locks(req) + "。要变更锁定值，请在表单中核对。")
    if re.search(r"(?i)厘米|英寸|微米|(?<![a-z])(?:cm|in|um|μm|m)(?![a-z])", text):
        return clarify("这里的长度单位为 mm，请先换算并注明毫米。")
    source = re.fullmatch(SOURCE, text, FLAGS)
    if source and pending:
        reply = range_edit(ctx, data, *source.groups())
        if reply.get("kind") == "clarify":
            reply["pending"] = pending.model_dump()
        return reply
    if source:
        return clarify("当前没有等待依据的偏差，请同时给出分项、上下偏差和单位。")
    text = re.sub(r"^(?:更正|改口|纠正|说错了|修正)[，,]?\s*", "", text)
    if match := re.fullmatch(LIMIT, text, FLAGS):
        action, value, unit = match.groups()
        if "退销" in text and req["stroke"] is None:
            return clarify("当前退销尚未锁定。请先在表单明确锁定值再比较。")
        old = req["maximum"]
        if not unit and old is None:
            return clarify("当前没有单程上限，请明确新上限的单位为 mm。")
        number = Decimal(value)
        if not 0 <= number <= 200 or number != number.quantize(Decimal("0.1")):
            return clarify("单程上限允许 0 至 200 mm，步距 0.1 mm，请核对数值。")
        updated = float(number)
        if old == updated:
            return response(f"单程上限已经是 {old:g} mm，试算未变。", locks(req))
        if action in ("收紧到", "放宽到") and (
            (action == "放宽到" and (old is None or updated < old))
            or (action == "收紧到" and old is not None and updated > old)
        ):
            return clarify("数值与调整方向冲突，请核对单程上限。")
        before = "不限" if old is None else f"{old:g} mm"
        return {"maximum": updated, "delta": f"单程上限 {before} → {updated:g} mm"}
    if match := re.fullmatch(rf"(?:(?:补充|补上|按)?{SOURCE}\s*[,，]?\s*)?{RANGE}", text, FLAGS):
        owner, ref, item, low, left, high, right = match.groups()
        if not right and not left:
            return clarify(f"请注明{item}偏差的单位，例如在范围末尾写 mm。")
        if not -2 <= Decimal(low) <= Decimal(high) <= 2:
            return clarify("偏差须从小到大，范围为 −2 至 +2 mm。请核对方向和数值。")
        key = KEYS[item]
        if not owner:
            return ask_source(key, float(low), float(high), request.proof)
        return range_edit(ctx, {"key": key, "low": float(low), "high": float(high)}, owner, ref)
    if re.search(r"折边|实际让位|端面定位", text):
        return clarify("请一次给一个分项，写清责任组、版本号、分项、下偏差至上偏差和 mm。")
    if re.search(r"上限|改到|改为|改成|改回|那个|它", text):
        return clarify("请明确要改的分项和单位。单程上限可直接写「上限改为 数值 mm」。")
    return clarify("暂未读懂这句话。可以问「还差谁的条件」「为什么不能用」，或在表单逐项核对。")
