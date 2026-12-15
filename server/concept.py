"""Select a principle before committing to a particular M12 assembly."""

from math import ceil, cos, floor, radians, sin

from . import batch_plan as batch
from . import shaft
from .changeover import browser_numbers
from .concept_intent import Request, interpret
from .workpiece_change import signature

FORMAT = "cad-design/M12-concept-1"
ANGLES = (90, 100, 110, 120)
EPS = 1e-10
DUTY = [
    ["来料", "控制组核对批号与配方，机械组确认正确座已锁紧。未知件号或换型未确认时禁止进件。"],
    [
        "落座",
        "上方装入。两侧法向约束截面的 X、Z，端面止挡定 Y。自重落座，不保证绕轴止转或抗抬。轴向跨距、偏载和保持另验。",
    ],
    [
        "检测",
        "落座和到位信号交给控制组，再请求量测组采集。量程、精度、方法和判废归量测组，机构只交付位置。",
    ],
    ["退出", "收到测完与放行后解除保持，从上方退出。未确认清空不允许下一件入站。"],
    ["换型", "核对支承和止挡，清洁贴合面，锁紧并以标准件复验。禁止以调头或改孔补偿。"],
    [
        "异常",
        "错批、卡滞、超量程或信号超时，保持互锁、隔离该件。复位后复核空位和首件，恢复策略需控制组确认。",
    ],
]


def interval(d, a, f, target):
    """Use the same extreme radius for the centre and its upper generatrix."""
    small, large = (d - f.diameterTolerance) / 2, (d + f.diameterTolerance) / 2
    lo, hi = radians(a / 2 - 0.02), radians(a / 2 + 0.02)
    z0 = small * (1 / sin(hi) + (target == "top")) - f.microns / 1000
    z1 = large * (1 / sin(lo) + (target == "top")) + f.microns / 1000
    lower, upper = f.height - f.tolerance - z0, f.height + f.tolerance - z1
    first, last = ceil((lower - EPS) * 100), floor((upper + EPS) * 100)
    x0, x1 = small * cos(hi), large * cos(lo)
    flank = x0 >= 5.5 - EPS and x1 <= 12 + EPS
    h = ((first + last) // 2) / 100 if first <= last else None
    margin = min(h - lower, upper - h) if h is not None else None
    return {
        "diameter": d,
        "angle": a,
        "interval": [round(lower, 9), round(upper, 9)],
        "contact": [round(x0, 9), round(x1, 9)],
        "flank": flank,
        "height": h,
        "grid": max(0, last - first + 1),
        "margin": round(margin, 9) if margin is not None else None,
        "extremes": [round(h + z0, 9), round(h + z1, 9)] if h is not None else None,
        "possible": flank and h is not None,
    }


def compare(f, intent, diameters):
    target = intent["target"]
    have = target != "missing" and None not in (
        f.height,
        f.tolerance,
        f.diameterTolerance,
        f.microns,
    )
    rows = [interval(d, a, f, target) for a in ANGLES for d in diameters] if have else []
    common = [a for a in ANGLES if len([r for r in rows if r["angle"] == a and r["possible"]]) == 2]
    # Prefer a shared machining setup, then maximize the worst surplus. No automatic split.
    selected = max(
        common, key=lambda a: min(r["margin"] for r in rows if r["angle"] == a), default=None
    )
    chosen = [r for r in rows if r["angle"] == selected]
    bound = (
        (max(diameters) - min(diameters)) / 2 * (1 + (target == "top"))
        if target != "missing"
        else None
    )
    width = 2 * f.tolerance if f.tolerance is not None else None
    excluded = bound is not None and width is not None and bound > width
    continuous = intent["cycle"] == "continuous"
    fixed = intent["fixedSeat"]
    split = bool(
        not common
        and all(any(r["diameter"] == d and r["possible"] for r in rows) for d in diameters)
    )
    if not have:
        exchange = "待补图纸或工艺条件，先保留可拆分结构。"
    elif not selected:
        exchange = (
            "共角无解。分角有候选，需先确认是否允许。"
            if split
            else "现有角度、接触带和交线公差下无可用组合。"
        )
    else:
        exchange = f"共用 {selected}° 加工角，分开控制交线高度。最小高度余量 {min(r['margin'] for r in chosen) * 1000:.3f} μm。"
    if continuous or fixed:
        exchange += " 换座违反当前节拍或固定座要求。"
    active = "升降台用侧向测量反馈闭环，保留顶部空间。"
    if target == "top":
        active += "需测出实际半径再换算最高点，不能只锁定中心。"
    if bound is not None:
        active += f"若仍用 110° 托面，两种名义工作位相距约 {(max(diameters) - min(diameters)) / 2 * (1 / sin(radians(55)) + (target == 'top')):.3f} mm。"
    recommendation = "clarify"
    if not intent["issues"] and chosen:
        recommendation = "exchange"
    elif (
        not fixed and target != "missing" and (continuous or (have and not selected and not split))
    ):
        recommendation = "investigate"
    return {
        "bound": bound,
        "width": width,
        "excluded": excluded,
        "options": rows,
        "common": common,
        "angle": selected,
        "split": split,
        "recommendation": recommendation,
        "plans": [
            {
                "id": "fixed",
                "name": "单一固定 V 座",
                "finding": (
                    f"理想高差至少 {bound:g} mm，允许带宽 {width:g} mm。"
                    if bound is not None and width is not None
                    else "缺目标或偏差，暂不作高度判定。"
                )
                + (" 两批无法同时满足。" if excluded else " 还需按同一交线高度求交，未证实可用。"),
                "process": "一件刚性座，磨两侧面。无换座复位误差，但改规格可能需要重制。",
                "reverse": "只有改变允许高度带、分开工位或释放调节自由度，才值得再查。",
            },
            {
                "id": "exchange",
                "name": "按批更换定位座",
                "finding": exchange,
                "process": "公共安装架配两件可换座。建议耐磨钢接触面，热处理后同基准磨削。座单独修换，代价是备件、清洁、复位和停机首检。",
                "reverse": "不停机混流、交线误差增大、止挡无法共用或量测接口不能协调时，重新选型。",
            },
            {
                "id": "feedback",
                "name": "闭环升降支承",
                "finding": active,
                "process": "导向、升降、反馈和锁紧分别维护。多出标定、回差、挠曲及失电保持验证，成本和调试工作预计更高。",
                "reverse": "不允许停机时优先论证。须取得传感、重复定位、载荷、节拍及避让数据，误差总和需在目标带内。未建模。",
            },
        ],
    }


@shaft.record_session()
def evaluate(request: Request, body, *, display=True):
    entries = batch.identify(request, body)
    sizes = sorted(e["diameter"] for e in entries)
    parts = [
        {
            "diameter": e["diameter"],
            "sha256": e["sha256"],
            "length": e["part"]["length"],
            "axis": e["part"]["axis"],
            "lands": [l["name"] for l in e["part"]["lands"] if l["diameter"] == e["diameter"]],
        }
        for e in entries
    ]
    f = request.facts
    intent = interpret(request)
    study = compare(f, intent, sizes)
    issues = intent["issues"].copy()
    if study["split"]:
        issues.append("只有分角候选。下一步先取得工艺授权并重建相应支承，不能拿原座代替。")
    elif study["options"] and not study["angle"]:
        issues.append("这组高度、接触带与制造条件没有共角解，需重分配公差或更换原理。")
    if study["angle"] and (
        intent["target"],
        f.height,
        f.tolerance,
        f.diameterTolerance,
        f.microns,
        study["angle"],
    ) != ("axis", 60, 0.1, 0.1, 30, 110):
        issues.append("该截面尚无对应的三维配置。已算的截面不能直接套用原装配。")
    review = None
    if not issues:
        q = batch.Query(
            parts=request.parts,
            pitch=f.pitch,
            oneStop=f.oneStop,
            microns=f.microns,
            screen=False,
            extension=0,
            declined=False,
        )
        review = batch.evaluate_entries(q, entries, display)
        decision = review["report"]["decision"]
        for s in review["report"]["states"]:
            label = f"Ø{s['diameter']}"
            if not s["land"]:
                issues.append(label + " 有多个同径外圆，请选测量段。")
            if not s["terms"].get("side"):
                issues.append(label + " 尚未指定定位端。")
            chosen = next(
                o
                for o in study["options"]
                if o["angle"] == study["angle"] and o["diameter"] == s["diameter"]
            )
            if (
                s["cut"]["angle"] != chosen["angle"]
                or s["cut"]["height"] != chosen["height"]
                or not s["cut"]["ok"]
            ):
                issues.append(label + " 截面与实际工位支承不符。")
        if decision["outcome"] == "blocked":
            issues.append("当前外圆、止挡或几何有阻断。请核对测量段、定位端及共用要求。")
    duty = [r.copy() for r in DUTY]
    if study["recommendation"] == "investigate":
        duty[4][1] = "先验证配方切换、反馈收敛、锁紧与放行时序。失电保持及超时隔离待设计。"
    record = browser_numbers(
        {
            "format": FORMAT,
            "request": request.model_dump(mode="json"),
            "intent": intent,
            "inputs": parts,
            "study": study,
            "issues": issues,
            "functions": duty,
            "model": "local-rules",
            "review": review["fingerprint"] if review else None,
            "ready": bool(review and not issues and study["recommendation"] == "exchange"),
        }
    )
    return {"record": record, "seal": signature(record), "preview": review}
