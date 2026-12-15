"""Bounded engineering language for reviewing a saved M12 station. No executable text."""

import re
import unicodedata
from math import ceil, cos, floor, radians, sin
from typing import Literal
from uuid import UUID

from pydantic import Field, ValidationError, field_validator

from . import metrology as m
from . import metrology_plan as planner
from .changeover import browser_numbers
from .engine import digest, encoded

FORMAT = "cad-design/M12-impact-1"
ANGLES = (90, 100, 110, 120)


class Open(m.Input):
    identity: UUID
    seal: m.Sha | None = None
    note: m.Ref | None = None
    fresh: bool = Field(default=False, strict=True)


class Query(m.Input):
    meter: m.Ref
    target: Literal[20, 32]
    line: Literal["P01", "P02"]
    intent: str = Field(min_length=1, max_length=200)

    @field_validator("intent")
    @classmethod
    def printable(cls, v):
        if not v.isprintable():
            raise ValueError("请用单行文字说明这一项变更")
        return v


class Save(m.Input):
    query: Query
    operation: UUID
    expected: m.Sha


class Unknown(ValueError):
    def __init__(self, message, kind="clarify"):
        self.kind = kind
        super().__init__(message)


def angle_window(d, um, a):
    """Screen only the centreline and contact bands on the drawing's .01 mm grid."""
    low = round(radians(a / 2 - 0.02), 14)
    high = round(radians(a / 2 + 0.02), 14)
    small = (d - 0.1) / 2
    large = (d + 0.1) / 2
    bottom = 59.9 + um / 1000 - small / sin(high)
    top = 60.1 - um / 1000 - large / sin(low)
    x = small * cos(high), large * cos(low)
    flank = x[0] > 5.5 and x[1] < 12
    first = floor((bottom + 1e-11) * 100) + 1
    last = ceil((top - 1e-11) * 100) - 1
    steps = [p / 100 for p in range(first, last + 1)]
    return {
        "angle": a,
        "interval": [round(bottom, 9), round(top, 9)],
        "contacts": [round(v, 9) for v in x],
        "flank": flank,
        "grid": steps,
        "possible": bool(steps) and flank,
    }


def scope(text, request):
    targets = set()
    for d, name in ((20, "小轴"), (32, "大轴")):
        if re.search(rf"(?:ø{d}(?!\d)|{name}|{'小规格' if d == 20 else '大规格'})", text):
            targets.add(d)
    if re.search(r"(?:当前|所选|这)(?:一|根|个)?(?:轴|工件|批|规格)", text):
        targets.add(request.target)
    if re.search(r"(?:两批|两种规格|大小轴|所有工件|全部工件|两根轴)", text):
        if targets and "大小轴" not in text:
            raise Unknown("同时出现单批和两批范围。请明确交线偏差属于哪一批。")
        targets = {20, 32}
    rays = {s.upper() for s in re.findall(r"p0[12](?!\d)", text)}
    if re.search(r"(?:这条|所选|当前)(?:测线|线)", text):
        rays.add(request.line)
    if re.search(r"(?:两条测线|两线|两条线)", text):
        if len(rays) == 1:
            raise Unknown("同时指定一条线和两条线。请给出唯一范围。")
        rays = set(m.CODES)
    return sorted(targets), sorted(rays)


def parse(req, q, src):
    s = (
        unicodedata.normalize("NFKC", req.intent)
        .lower()
        .replace(" ", "")
        .replace("φ", "ø")
        .replace("微米", "μm")
        .replace("毫米", "mm")
        .replace("+/-", "±")
        .replace("µm", "μm")
    )
    protected = bool(
        re.search(
            r"(?:(?:不|别|禁止|保留|沿用|锁定|保持|固定)(?:要|再|许|能|可)?(?:动|换|改|挪|移动|更换|调整)?(?:原|现有)?(?:测头|检测头|传感器|头)|(?:测头|检测头|传感器)(?:不动|不换|固定|不许动))",
            s,
        )
    )
    common = bool(
        re.search(r"(?:共角锁定|必须共角|保持共角|不许分角|不能分角|锁定共角|共用角度不能变)", s)
    )
    options = {"fixed": protected, "common": common}
    action = re.sub(
        r"(?:先|请)?(?:不要|不许|不能|不准|不|别|禁止)(?:再|直接)?(?:动|换|挪|移动|改|改动|调整|变更|更换)(?:原|现有)?(?:测头|检测头|传感器|工件|基座|底座|模型|数模|头|硬点)",
        "",
        s,
    )
    if re.search(
        r"代签|签字|批准|放行|审批通过|确认合格|改写|覆盖原|立即执行|直接改(?:模型|数模)|(?:挪动|移动|更换|平移|调整|改动|挪|换|动|改)(?:一下|一下子)?(?:原|现有|这个)?(?:测头(?:位置|安装)?|检测头|基座|底座|工件位置|硬点|止挡|安装架|支承角|夹角|端面基准)|(?:测头|检测头|基座|底座|硬点).{0,5}(?:移|挪|升高|降低|前进|后退|换成)",
        action,
    ):
        raise Unknown(
            "测头位置、基座和其他组的决定受保护。可以核对原量程或反求需求，不能替量测组签认。",
            "guard",
        )
    if re.search(
        r"不改|未改|勿改|不要改|不是|不用改|不调整|别改|不动交线|禁止|并非|不应|不按|不采纳|而非|不要按|不要用|不用|不考虑|排除|取消|不再|暂不|未定|待定|反对|不接受|不允许|暂缓|不变.{0,4}(?:改|调)|取消|撤销|忽略|撤回|或者|二选一|(?:大轴|小轴)不变|[<>≤≥]|不超过|不低于|不小于|小于|大于|不高于|少于|多于|至少|至多|以内|以上|以下|左右",
        action,
    ):
        raise Unknown("有否定、限值或多个选择。原版未动。请把要评估的单一假设单独说明。")
    if re.search(r"ø(?!20(?!\d)|32(?!\d))|p\d(?![12](?!\d))|p[1-9]\d", s):
        raise Unknown("未找到这个规格或测线。可选 Ø20、Ø32、P01、P02。")
    batches, rays = scope(s, req)
    rest = re.sub("ø(?:20|32)|p0[12]", "", s)
    values = re.findall(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)", rest)
    root = bool(re.search(r"交线|v形?面高度|v形?支承高度", s))
    ends = [
        k for k, v in {"near": "近端|下限|起点", "far": "远端|上限|终点"}.items() if re.search(v, s)
    ]
    reserve = bool(re.search(r"预留|留出|各留|留量|多留", s))
    original = bool(re.search(r"原始?量程|原测头|现有测头|原窗口|原检测头|原有测头", s))
    if re.search(
        r"直径(?:改|调整|变|偏差|公差)|工件公差|平行度|轮廓度|同轴度|压力|压紧力|弯曲|硬度|材料|跳动公差|改基准|改角度|支承材料",
        action,
    ):
        raise Unknown(
            "这里仅评估交线总偏差、测线端点和预留。请单独说明，不能代替其他特征或性能变更。"
        )
    if not values:
        if original and re.search(r"反求|求量程|量程需求|需要多大量程", s):
            raise Unknown("请分开核对原测头和反求量程需求，原版未动。")
        if root or reserve or ends:
            raise Unknown("缺少试算值。交线总偏差用 μm 或 mm，测线端点和预留用 mm。")
        if original or protected:
            if len(rays) == 1 or len(batches) == 1:
                raise Unknown("共用测头的原量程要同时核对两批两条线，请确认按原测头整体复核。")
            return planner.patch(q, **planner.controls("window", src)), "original", options
        if re.search(r"反求|求量程|量程需求|需要多大量程|都能覆盖", s):
            return planner.propose(q, src), "offer", options
        if re.search(
            r"哪里|哪些|谁|依据|测什么|测量目的|被测量|定位|硬点|交接|能测吗|能不能测|怎么测|怎么看|还有什么",
            s,
        ):
            return q, "explain", options
        raise Unknown("请说明要核对的轴件或测线。例如「这根轴的交线总偏差按 ±32 μm，影响哪里？」")
    if re.search(
        r"增加|增大|降低|减少|减小|扩大|缩小|减去|加上|多留|再加|另外加|提高|再多|往外|向内|内缩|相对|上调|下调|加大|放宽了|收紧了|变小|多加|减掉|差值",
        s,
    ):
        raise Unknown("请给变更后的绝对值，不能把增减量当作最终条件。")
    if len(values) != 1 or len(ends) > 1 or sum((root, bool(ends), reserve)) != 1:
        raise Unknown("一次只评估一个条件。请指明交线总偏差、近端、远端或两端预留，并注明单位。")
    value = values[0]
    if not re.fullmatch(r"\d{1,2}(?:\.\d{1,6})?", value):
        raise Unknown("请提供一个非负幅值，最多六位小数。总偏差按 ± 的单边幅值输入。")
    units = re.findall(r"(?:μm|mm|um)", rest)
    if len(units) != 1 or value + units[0] not in rest:
        raise Unknown("数值后需要明确单位。可用 mm 或 μm，不能混用。")
    unit = units[0]
    number = float(value)
    if root:
        if (
            not batches
            or rays
            or not re.search(r"偏差|公差|±", s)
            or re.search(
                r"加工偏差|重复装入偏差|另加|叠加|再加|附加|增加|增大|降低|缩小|减小|减少", s
            )
        ):
            raise Unknown(
                "请指明小轴、大轴或两批，并给装入后的交线总偏差。加工与重复装入不能再加一遍。"
            )
        um = round(number * 1000, 6) if unit == "mm" else number
        if um != int(um) or not 10 <= um <= 60:
            raise Unknown("交线总偏差须换算成 10 至 60 的整微米。")
        return planner.patch(q, **{"root" + str(d): int(um) for d in batches}), "root", options
    if unit != "mm" or "±" in s or re.search("移动|平移", s):
        raise Unknown("请给量程端点或预留的绝对值，单位 mm。")
    if reserve:
        if len(batches) == 1 or len(rays) == 1:
            raise Unknown("预留同时作用于两批和两条线。单独改变端点请给测线号和近端或远端。")
        return planner.patch(q, reserve=number), "reserve", options
    if not rays or len(batches) == 1:
        raise Unknown("请明确 P01 或 P02 的端点。两批共用测线，不能把量程改动限定到一个工件。")
    patch = {k.lower(): getattr(q, k.lower()).model_dump() | {ends[0]: number} for k in rays}
    return planner.patch(q, **patch), "window", options


def trace(before, after, origin, hardware):
    cases = []
    changes = []
    for old, current, original, physical in zip(
        before["states"], after["states"], origin["states"], hardware["states"], strict=True
    ):
        d = current["diameter"]
        altered = current["chain"]["rootUm"] != old["chain"]["rootUm"]
        checks = []
        for p, n, r, h in zip(
            old["lines"], current["lines"], original["lines"], physical["lines"], strict=True
        ):
            reasons = []
            if altered:
                reasons.append("root")
            if n["test"] != p["test"]:
                reasons.append("window")
            if before["spec"]["reserve"] != after["spec"]["reserve"]:
                reasons.append("reserve")
            a = p["candidate"]["net"]
            b = n["candidate"]["net"]
            reading = abs(a["margin"] - b["margin"]) > 1e-10
            changed = reading or a["state"] != b["state"] or a["side"] != b["side"]
            row = {
                "code": n["code"],
                "from": a,
                "to": b,
                "reasons": reasons,
                "changed": changed,
                "source": r["candidate"]["net"],
                "physical": h["candidate"]["net"],
                "gap": n["gap"],
                "action": "none"
                if not reasons
                else "coordinate"
                if b["state"] != "inside"
                else "check",
            }
            checks.append(row)
            if reasons:
                changes.append(f"{d}-{n['code']}")
        pending = not current["chain"]["axisOk"]
        cases.append(
            {
                "diameter": d,
                "rootChanged": altered,
                "axisBefore": old["chain"]["axisMargin"],
                "axisAfter": current["chain"]["axisMargin"],
                "affected": any(v["reasons"] for v in checks),
                "seat": "redesign" if pending else "verify" if altered else "same",
                "contactReview": altered,
                "lines": checks,
            }
        )
    return cases, changes


def screen(report):
    windows = {
        str(v["diameter"]): [angle_window(v["diameter"], v["chain"]["rootUm"], a) for a in ANGLES]
        for v in report["states"]
    }
    common = [a for i, a in enumerate(ANGLES) if all(x[i]["possible"] for x in windows.values())]
    return {"windows": windows, "common": common, "increment": 0.01, "qualified": False}


def understand(req, basis, src):
    q = m.Spec.model_validate(basis["report"]["spec"])
    m.require(m.compute(q, src) == basis)
    try:
        edited, kind, options = parse(req, q, src)
    except Unknown as exc:
        return {"kind": exc.kind, "reply": str(exc), "analysis": None}
    except ValidationError:
        return {
            "kind": "clarify",
            "reply": "输入超出工作范围或端点倒置。请核对单位、近端和远端。没有修改。",
            "analysis": None,
        }
    original = planner.controls("window", src)
    baseline = m.compute(planner.patch(m.initial(q.hold, src), **original), src)["report"]
    now = m.compute(edited, src)
    r = now["report"]
    hardware = m.compute(planner.patch(edited, **original, reserve=0), src)["report"]
    rows, touched = trace(basis["report"], r, baseline, hardware)
    choices = screen(r)
    amended = edited != q
    active = not r["axisOk"]
    if active:
        primary = "height"
        affected = next(s for s in rows if s["diameter"] == r["selected"]["diameter"])
        default = [affected["diameter"], "P01", r["selected"]["pose"], "seat"]
    else:
        pool = [
            (line["to"]["margin"], row["diameter"], line["code"], line["to"]["side"])
            for row in rows
            for line in row["lines"]
            if line["reasons"] or not touched
        ]
        _, d, k, side = min(pool)
        default = [d, k, side, "head"]
        primary = (
            "coverage"
            if not r["distanceOnly"]
            else "physical"
            if hardware["coverage"] != "inside"
            else "method"
        )
    if kind == "explain":
        default = [req.target, req.line, "nominal", "shaft"]
    required = []
    if active:
        required.append("process")
    if hardware["coverage"] != "inside" or r["coverage"] != "inside":
        required.append("metrology")
    required.extend(["measurand", "release"])
    conclusion = browser_numbers(
        {
            "format": FORMAT,
            "query": req.model_dump(mode="json"),
            "kind": kind,
            "basis": basis["fingerprint"],
            "after": now,
            "hardpoints": options,
            "originalCoverage": baseline["coverage"],
            "physicalCoverage": hardware["coverage"],
            "physicalMargin": hardware["margin"],
            "physicalFocus": min(
                (
                    [s["diameter"], v["code"], v["physical"]["side"], v["physical"]["margin"]]
                    for s in rows
                    for v in s["lines"]
                ),
                key=lambda a: a[3],
            ),
            "states": rows,
            "affected": touched,
            "screen": choices,
            "primary": primary,
            "focus": default,
            "pending": required,
            "canTry": amended,
            "accepted": False,
            "modifiedBodies": [],
            "qualified": False,
            "production": False,
        }
    )
    return {
        "kind": kind,
        "reply": "分析已完成，原版未动。" if amended else "已按当前条件核对，没有需要带入的参数。",
        "analysis": {"report": conclusion, "fingerprint": digest(encoded(conclusion))},
    }
