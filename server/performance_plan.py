"""Inverse limits for one registered mounting pattern, in 0.0001 mm or degree ticks."""

import re
from decimal import Decimal
from fractions import Fraction
from typing import Literal

from pydantic import Field

from . import attitude_plan, chain_plan, reviews

SCALE = 10000
NUM = r"[0-9]{1,2}(?:\.[0-9]{1,4})?"
Vote = Literal["x", "yaw", "pair"]


class Brief(chain_plan.Input):
    instruction: str = Field(min_length=1, max_length=150)
    point: str = Field(default="", max_length=16)
    kind: Literal["trial", "declared"] = "trial"
    owner: str = Field(default="", max_length=64)
    process: str = Field(default="", max_length=64)
    travel: str = Field(default="", max_length=10)
    yaw: str = Field(default="", max_length=10)
    bestX: str = Field(default="", max_length=10)
    bestYaw: str = Field(default="", max_length=10)
    guard: str = Field(default="", max_length=10)
    rejected: list[Vote] = Field(default_factory=list, max_length=3)
    objections: dict[Vote, Literal["capability", "coordination", "defer"]] = Field(
        default_factory=dict
    )


def ticks(s, limit):
    if not re.fullmatch(NUM, s) or Decimal(s) > limit:
        raise ValueError(f"数值须在 0 至 {limit}，最多四位小数")
    return int(Decimal(s) * SCALE)


def instruction(text, point=""):
    """Recognize only entire clauses. Explicitly separate asking why from proposing a change."""
    amount = None
    mode = None
    ask = False
    focus = point
    if re.search(r"[0-9.]\s+[0-9.]", text):
        raise ValueError("数字中含空格，请确认量程要求")
    raw = re.sub(r"[ \u3000\t]", "", text).upper().rstrip("。?？")
    for word in re.split("[，,。；;、]", raw):
        if word in {
            "保留两个测点",
            "保留双测点",
            "双测点不动",
            "保持双测点",
            "保持孔距",
            "保留原结构",
        }:
            continue
        if m := re.fullmatch(r"(P[0-9]{2})(?:为什么(?:余量)?不足|为什么|怎么改善|的原因)?", word):
            if focus and focus != m[1]:
                raise ValueError("文字与所选测点不一致，请先核对对象")
            focus = m[1]
            ask = ask or "为什么" in word or "原因" in word
            continue
        if word in {
            "为什么",
            "为什么余量不足",
            "只问原因",
            "只分析",
            "只解释",
            "只查原因",
            "只看原因",
        }:
            ask = True
            continue
        if m := re.fullmatch(
            rf"(?:两点|双测点|两个测点)?(?:量程|量程余量|余量)(?:两端|每端|各)?(?:至少|最少|不小于|≥)?(?:留|保留|预留|达到)?({NUM})(?:MM|毫米)",
            word,
        ):
            if amount is not None:
                raise ValueError("存在多项余量要求，请明确本次两点共用的一个目标")
            amount = ticks(m[1], 2)
            continue
        if re.fullmatch(
            r"(?:保持|锁定|保留|维持)(?:现有)?转角(?:能力|不变)?|转角(?:不动|不变|能不能不动)|只(?:改|调整|收紧)X",
            word,
        ):
            value = "x"
        elif re.fullmatch(
            r"(?:保持|锁定|保留|维持)(?:现有)?X(?:偏差|能力|不变)?|X(?:偏差)?(?:不动|不变)|只(?:改|调整|收紧)转角",
            word,
        ):
            value = "yaw"
        elif word in {
            "允许比较",
            "比较方案",
            "都可试算",
            "允许重新分配",
            "比较定位方案",
            "允许比较两者",
            "两项都可试算",
            "比较X和转角",
        }:
            value = "both"
        elif word in {"保持现状", "都不动", "保持原工艺", "仅复核现状", "不改条件"}:
            value = "keep"
        else:
            raise ValueError(
                "有未识别的要求，不能忽略。请用「量程至少留 0.24 mm，转角不动」等完整短句。"
            )
        if mode is not None and value != mode:
            raise ValueError("可改项与锁定要求冲突，请只保留一种范围")
        mode = value
    if ask and mode not in (None, "keep"):
        raise ValueError("只问原因与调整委托冲突，请分开提出")
    return {"mode": "why" if ask else mode or "keep", "point": focus, "target": amount}


def interpret(b):
    intent = instruction(b.instruction, b.point)
    if len(set(b.rejected)) != len(b.rejected):
        raise ValueError("不能重复否决同一方案")
    if set(b.objections) - set(b.rejected):
        raise ValueError("否决原因与对象不符")
    for text in (b.point, b.owner, b.process):
        if text:
            reviews.Save.label(text)
    needs = []
    values = {}
    if intent["target"] is None:
        needs.append("target")
    for k in ("owner", "process"):
        if not getattr(b, k):
            needs.append(k)
    for key, hi in (("travel", 1), ("yaw", 3), ("guard", 2), ("bestX", 1), ("bestYaw", 3)):
        v = getattr(b, key)
        values[key] = ticks(v, hi) if v else None
        if not v and key in {"travel", "yaw", "guard"}:
            needs.append(key)
    for lo, hi in (("bestX", "travel"), ("bestYaw", "yaw")):
        if values[lo] is not None and values[hi] is not None and values[lo] > values[hi]:
            raise ValueError("最小可保持的偏差不能大于现在的偏差")
    if (intent["target"] or 0) + (values["guard"] or 0) > 2 * SCALE:
        raise ValueError("目标与评审预留之和不能超过 2 mm")
    return {**intent, **values, "needs": needs}


def upper(top, feasible):
    """Last admissible grid point for a nested (nondecreasing) uncertainty rectangle."""
    if not feasible(0):
        return None
    lo, hi = 0, top + 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if feasible(mid):
            lo = mid
        else:
            hi = mid
    return lo


def solve(params, b, spec, shaft_z, face):
    j = spec["joint"]
    x, y = params["travel"], params["yaw"]
    if x / SCALE > spec["inputs"]["mount"]:
        raise ValueError("X 偏差越过原尺寸链，请核对当前工位")
    if (
        re.search(r"双测点|两个测点|两点", re.sub(r"\s", "", b.instruction))
        and len(spec["rays"]) != 2
    ):
        raise ValueError("工位与指定的双测点不一致")
    records = attitude_plan.prepare(spec["rays"], shaft_z, j["axis"], x / SCALE)
    if params["point"] and params["point"] not in {r["code"] for r in records}:
        raise ValueError("所选测点不在本工位")
    amount, guard = params["target"], params["guard"]
    mode = params["mode"]
    reject = set(b.rejected)
    rows = []
    scores = {}
    limits = {}

    def trial(u, a, reserve):
        return attitude_plan.study(
            records, j, spec["inputs"], spec["values"], face, u / SCALE, a / SCALE, reserve / SCALE
        )

    def fits(u, a, extra=guard):
        return not trial(u, a, amount + extra)["issues"]

    def add(key, u, a, reason=None, effort=Fraction(0)):
        p = trial(u, a, amount + guard)
        point = p["points"][p["critical"]]
        gap = min(ray["rangeLeft"] for frame in p["frames"] for ray in frame["rays"])
        if p["issues"] and not reason:
            reason = "guard" if guard and fits(u, a, 0) else "limit"
        if key in reject:
            reason = "declined"
        row = {
            "key": key,
            "travel": u,
            "yaw": a,
            "reason": reason,
            "objection": b.objections.get(key, "defer") if key in reject else None,
            "proof": p,
            "gap": gap,
            "spare": gap - amount / SCALE,
            "control": point["code"],
            "effort": float(effort),
        }
        rows.append(row)
        if not reason and mode != "why" and (key == "keep" or guard > 0):
            # Preserve today's capability first, then minimize changes of responsibility
            # and the share consumed from each declared improvement range.
            scores[key] = (
                0 if key == "keep" else 2 if key == "pair" else 1,
                effort,
                -point["margin"],
                key,
            )

    add("keep", x, y)

    def one(key, now, floor, coords):
        if mode not in (key, "both"):
            return
        cap = upper(now, lambda i: fits(*coords(i), 0))
        buffered = upper(now, lambda i: fits(*coords(i)))
        limits[key] = {"targetOnly": cap, "guarded": buffered, "floor": floor}
        if buffered == now:
            return
        if buffered is None:
            limits[key]["reason"] = "noRange"
        elif floor is None:
            limits[key]["reason"] = "unknown"
        elif buffered < floor:
            limits[key]["reason"] = "capacity"
        else:
            add(key, *coords(buffered), effort=Fraction(now - buffered, now - floor))

    bx, by = params["bestX"], params["bestYaw"]
    one("x", x, bx, lambda u: (u, y))
    one("yaw", y, by, lambda a: (x, a))
    if mode == "both" and bx is not None and by is not None and bx < x and by < y:
        # Traverse the same fraction of the two declared capability intervals.
        n = max(x - bx, y - by)

        def pair(i):
            return bx + (x - bx) * i // n, by + (y - by) * i // n

        stop = upper(n, lambda i: fits(*pair(i)))
        if stop is not None and stop < n:
            u, a = pair(stop)
            add("pair", u, a, effort=max(Fraction(x - u, x - bx), Fraction(y - a, y - by)))
        elif stop is None:
            limits["pair"] = {"reason": "capacity"}
    chosen = min(scores, key=scores.get) if scores else None
    return {"rows": rows, "limits": limits, "suggested": chosen}
