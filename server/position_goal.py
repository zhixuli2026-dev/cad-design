"""One-shot additional assembly Y reserve for one of two independent duty stations."""

import re
import unicodedata
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from pydantic import Field

from . import fence_plan as fp
from .chain_plan import Input
from .datum import Sha
from .projects import Conflict


class Goal(Input):
    target: Sha
    text: str = Field(min_length=1, max_length=144)


OWNER = r"(?:工位)?([AB])(?:工位)?"
KEEP = re.compile(
    rf"(?:{OWNER}(?:别动|不动|不改|保持不变|沿用原挡)|(?:保留|不改|别动|不要改){OWNER})"
)
SUBJECT = re.compile(rf"(?:{OWNER})?(?:的)?(L(?:1[0-2]|[1-9]))?(?:的)?(?:止挡)?(.*)")
LEAST = r"(?:尽量少改|尽量少动|最小改动|改动最小|尽可能少改)"
REQUEST = re.compile(
    rf"(?:{LEAST})?定位余量(?:至少(?:留出|留|为|保留)?|不低于|不少于|>=|≥)"
    r"([0-9]{1,4}(?:\.[0-9]{1,6})?)(MM|毫米|ΜM|微米)"
)


def interpret(text, owner, protected, land):
    """Consume every clause. Unsupported operations or scope never become permissions."""
    value = unicodedata.normalize("NFKC", text).upper()
    if not value.isprintable() or re.search(r"[0-9.]\s+[0-9.]", value):
        raise ValueError("请分项写成一行，数字中间不能有空格")
    minimum = None
    preserve = False
    for clause in filter(None, re.split("[,。;]", value.replace(" ", ""))):
        if keep := KEEP.fullmatch(clause):
            if (keep[1] or keep[2]) != protected:
                raise ValueError(
                    f"选中的是工位 {owner}，与要求保持的工位冲突。请切换求解工位或改写委托"
                )
            preserve = True
            continue
        subject = SUBJECT.fullmatch(clause)
        who, name, condition = subject.groups()
        if (who and who != owner) or (name and name != land):
            raise ValueError(f"委托与选中的工位 {owner} · {land} 不一致。请更改求解对象或改写委托")
        if re.fullmatch(LEAST, condition):
            continue
        if (
            "测线" in condition
            or "边距" in condition
            or ("余量" in condition and "定位余量" not in condition)
        ):
            raise ValueError(
                "指工件中点的定位余量，还是测线到段边的距离？本次只接受定位余量，测线边距单独复核"
            )
        match = REQUEST.fullmatch(condition)
        if not match:
            if "定位余量" in condition or "多留" in condition:
                raise ValueError(
                    "请给出定位余量的明确下限和单位，例如“定位余量至少留 0.5 mm”。其他条件请单独核实"
                )
            raise ValueError(
                "还有未识别的条件。请仅说明哪个工位保持、哪个尽量少改，以及定位余量下限"
            )
        if minimum is not None:
            raise ValueError("有多个余量要求，请只保留一个定位余量下限")
        minimum = Decimal(match[1])
        if match[2] in ("ΜM", "微米"):
            minimum /= 1000
        if minimum <= 0 or minimum != minimum.quantize(Decimal("0.000001")):
            raise ValueError("定位余量须大于零，换算成 mm 后最多六位小数")
    if minimum is None:
        raise ValueError("定位余量至少留多少？请给出数值和单位，如 0.5 mm")
    return {"minimum": float(minimum), "explicitProtection": preserve}


def bind(goal, selection, slots):
    if not selection or goal.target not in selection.targets:
        raise Conflict("请先选定两个测量段，求解对象必须来自本次选择")
    if any(not s["owner"] or not s["prior"] for s in slots):
        raise Conflict("仍有任务待分配，先落实两项工位再保护另一项")
    if slots[0]["owner"] == slots[1]["owner"]:
        raise Conflict("同一工位换位可能共用接口，不能按两个独立工位调整")
    if not all(s["overlap"] and s["check"] for s in slots):
        raise Conflict("新旧段对应关系待核实。请先核对两项测量段")
    i = selection.targets.index(goal.target)
    s, other = slots[i], slots[1 - i]
    if s["target"]["key"] != goal.target:
        raise Conflict("求解外圆与所选工位不符")
    parsed = interpret(goal.text, s["owner"], other["owner"], s["target"]["name"])
    return {
        **parsed,
        "unit": "mm",
        "index": i,
        "owner": s["owner"],
        "protected": other["owner"],
        "target": s["target"]["key"],
        "land": s["target"]["name"],
        "end": s["end"]["key"],
        "side": s["end"]["side"],
    }


def band(bounds, end, reach, minimum):
    """Erode the allowable centre interval, then round the reach inwards to 1 µm."""
    if bounds is None:
        return {"maxReserve": None, "allowedY": None, "allowedReach": None, "reach": None}
    lo, hi = (Decimal(str(y)) for y in bounds)
    required = Decimal(str(minimum))
    mid = Decimal(str((hi + lo) / 2))
    old = Decimal(str(reach))
    sign = fp.direction(end)
    origin = Decimal(str(end["at"]))

    def length(y):
        return sign * (y + origin) - fp.BASE

    def y(r):
        return sign * (fp.BASE + r) - origin

    def reserve(r):
        return min(y(r) - lo, hi - y(r))

    def grid(r, up):
        return r.quantize(Decimal("0.001"), rounding=ROUND_CEILING if up else ROUND_FLOOR)

    # A confirmed off-grid part can stay untouched. New dimensions use the design grid.
    best = max(reserve(r) for r in [old, grid(length(mid), False), grid(length(mid), True)])
    a, b = lo + required, hi - required
    allowed = None
    selection = None
    if a <= b:
        low, high = sorted([length(a), length(b)])
        first, last = grid(low, True), grid(high, False)
        if first <= last:
            allowed = [float(first), float(last)]
            selection = max(first, min(last, old))
        if reserve(old) >= required:
            selection = old
    return {
        "maxReserve": float(best) if best >= 0 else None,
        "allowedY": [float(a), float(b)] if a <= b else None,
        "allowedReach": allowed,
        "reach": float(selection) if selection is not None else None,
    }


def solve(scope, slots):
    i = scope["index"]
    s = slots[i]
    c = s["check"]["report"]
    limits = c["limits"]
    result = band(limits["window"], s["end"], c["reach"], scope["minimum"])
    other = slots[1 - i]["check"]["report"]
    status = (
        "protected"
        if other["outcome"] != "keep"
        else "blocked"
        if not limits["window"]
        else "insufficient"
        if result["reach"] is None
        else "candidate"
    )
    return {
        **scope,
        **result,
        "status": status,
        "lower": limits["lower"]["name"],
        "upper": limits["upper"]["name"],
    }


def complete(plan, check, worst):
    if plan["status"] != "candidate":
        if check or worst:
            raise Conflict("不可行的委托不应包含候选")
        return {**plan, "worst": None}
    if not check:
        raise Conflict("缺少目标位置的实体复核")
    r = check["report"]
    p = r["proposal"]
    usable = (
        r["outcome"] in ("keep", "rebuild")
        and p
        and p["geometry"]["ok"]
        and not p["fixedIssues"]
        and p["reach"] == plan["reach"]
        and p["slack"] >= plan["minimum"]
        and worst
        and worst["hit"] == "target"
        and worst["distance"] >= worst["reserve"]
    )
    return {**plan, "status": "ready" if usable else "geometry", "worst": worst}
