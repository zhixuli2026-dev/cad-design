"""Bounded engineering brief for Ø32. Interpret requirements, then compare before any edit."""

import re
from decimal import ROUND_CEILING, Decimal
from math import ceil
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import allowances, axial, stop, tasks
from .boundary import release
from .engine import digest, encoded
from .route import plan, recipe

RULE = "B-end-comparison-1"
ALLOWANCE = Decimal("0.5")
PROTECTED = ("head", "20", "32", "mounts", "diameter", "foot")


class Conditions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    clearance: float = Field(ge=0.1, le=5)
    preference: Literal["short", "margin"]
    maximum: float | None = Field(default=None, ge=0, le=200)
    offset: float | None = Field(default=None, ge=0.1, le=24)
    stroke: float | None = Field(default=None, ge=0, le=12)
    sample: bool = False


def validate(values):
    normalized = Conditions.model_validate(values).model_dump()
    for v in normalized.values():
        if type(v) is float and round(v, 1) != v:
            raise ValueError("净空、行程和锁定值只接受 0.1 mm 步距")
    return normalized


# Consume the entire utterance. A negation or a second subject cannot be dropped.
PATTERNS = (
    (
        "guard",
        r"(?:别改|不改|保持|保留|不要改|锁定)(?:两只座|两座|两只支承座|支承座|检测头B?|座|基座)(?:(?:和|与|及)(?:检测头B?|两只座|支承座|座|基座))?(?:不变)?",
    ),
    (
        "guard",
        r"(?:只查|先查|先比较|只比较|先给我比较|给我比较|比较方案|联合试算|比较|先试算|不改模型|别改模型|不要改模型|不要采用|不采用|别提交|先看看|只看方案)",
    ),
    ("part", r"(?:Ø|Φ|直径)32(?:mm|毫米)?(?:轴件|轴)?"),
    ("datum", r"(?:按|用|采用)?(?:\+Y)?端面定位"),
    ("guard", r"(?:的)?(?:取轴方案|取轴|绕让方案)"),
    ("short", r"(?:尽量少走|少走|短行程优先|行程最短|行程优先|最短行程|行程尽量短)"),
    ("margin", r"(?:余量优先|优先留余量|多留余量|尽量留余量|净空优先|优先余量)"),
    (
        "clearance",
        r"(?:目标)?(?:净空|间隙)(?:至少|最少|不低于|不小于|为|≥|>=|要)?(\d+(?:\.\d+)?)(?:mm|毫米)?",
    ),
    ("maximum", r"(?:轴件)?单程(?:行程)?(?:不超过|最多|上限|≤|<=)(\d+(?:\.\d+)?)(?:mm|毫米)?"),
    ("offset", r"(?:锁定|固定)让位(?:量)?(\d+(?:\.\d+)?)(?:mm|毫米)?"),
    ("stroke", r"(?:锁定|固定)退销(?:行程)?(\d+(?:\.\d+)?)(?:mm|毫米)?"),
)


def interpret(text):
    if not isinstance(text, str) or len(text) > 180:
        raise ValueError("请简要说明 Ø32 端面定位与净空目标")
    if re.search(r"\d[，,；;、。\s]+\d", text):
        raise ValueError("数值格式不清，请用小数点并保留一个完整数值")
    rest = re.sub(r"[，,。；;、\s]", "", text).upper()
    values = {}
    while rest:
        for key, pattern in PATTERNS:
            m = re.match(pattern, rest, re.IGNORECASE)
            if not m:
                continue
            rest = rest[m.end() :]
            if key == "guard":
                break
            if key in ("short", "margin"):
                value = key
                key = "preference"
            else:
                value = float(m[1]) if m.groups() else True
            if key in values and values[key] != value:
                raise ValueError("委托中的目标或偏好有冲突，请保留一个值")
            values[key] = value
            break
        else:
            if re.match(r"不要|不许|别|不|禁止|取消", rest):
                raise ValueError("否定条件涉及联合试算，已停下。请核对允许的动作")
            if re.match(r"中心|轴向中心|[ØΦ]|直径", rest):
                raise ValueError("只支持 Ø32 轴件按 +Y 端面定位，不能混用其他基准或规格")
            raise ValueError("存在未理解的条件，未发起试算。请核对对象、单位与限制，或使用表单")
    if not values.pop("part", False) or not values.pop("datum", False):
        raise ValueError("请明确写出 Ø32 和端面定位，不能从当前视角猜测定位方式")
    if "clearance" not in values:
        raise ValueError("请补充目标净空，例如净空至少 1 mm")
    values.setdefault("preference", "short")
    try:
        return validate(values)
    except ValueError as e:
        raise ValueError(
            "请核对输入。净空 0.1 至 5，单程上限 0 至 200，让位 0.1 至 24，退销 0 至 12，步距 0.1 mm"
        ) from e


def context(state, base, requirements, changes=None):
    active = state["axial"]
    known = active and active["inputs"]["datum"] == "end"
    if known and requirements["sample"]:
        raise ValueError("原端面条件已受保护，不能用演练偏差覆盖")
    previous = state["stop"]["spec"] if state["stop"] else state["priorStop"]
    ctx = {
        "base": base,
        "requirements": validate(requirements),
        "source": "adopted" if known else "sample" if requirements["sample"] else "unknown",
        "previousDatum": active["inputs"]["datum"] if active else None,
        "inputs": active["inputs"]
        if known
        else axial.example("end")
        if requirements["sample"]
        else {"datum": "end", "direction": "+Y", "links": []},
        "diameter": previous["diameter"] if previous else 10.0,
        "foot": previous["foot"] if previous else 15.0,
        "hardware": "adopted" if state["stop"] else "prior" if previous else "proposal",
        "previous": None
        if not state["route"]
        else {
            "lift": state["route"]["lift"],
            "offset": state["route"]["offset"],
            "stroke": state["stop"]["spec"]["stroke"] if state["stop"] else None,
        },
    }

    if changes is None:
        return ctx
    return allowances.amend(ctx, changes, state["route"]["clearance"] if known else None)


def up(v):
    return float(v.quantize(Decimal("0.1"), rounding=ROUND_CEILING))


def stable(value):
    return Decimal(str(value))


def result_values(row):
    route, chain, concept = row["route"], row["chain"], row["stop"]
    return {
        "route": recipe(route),
        "chain": axial.stored(chain) if chain else None,
        "stop": stop.stored(concept) if concept else None,
    }


def evaluate_candidate(route, inputs, items, stroke, ctx):
    req = ctx["requirements"]
    path = route["detour"]
    issues = []
    chain = concept = None
    if not path["ok"]:
        seg = path["segments"][path["limiting"]]
        obj = {"seat": "支承座", "head": "检测头", "base": "基座"}[seg["critical"]]
        issues.append(
            f"第 {path['limiting'] + 1} 段距{obj} {seg['focus']['gap']:g} mm，公称扫掠未通过"
        )
    else:
        chain = axial.evaluate(route, inputs)
        if chain["missing"]:
            owners = allowances.contacts(ctx)
            names = {"edge": "折边", "travel": "实际让位", "locate": "端面定位"}
            issues.append(
                "缺" + "、".join(owners[k] + "的" + names[k] for k in chain["missing"]) + "偏差"
            )
        elif not chain["ok"]:
            issues.append(f"折边极限间隙差 {-chain['remaining']:g} mm")
        else:
            concept = stop.evaluate(
                route,
                chain,
                items,
                {"diameter": ctx["diameter"], "foot": ctx["foot"], "stroke": stroke},
            )
            issues.extend(concept["issues"])
    if req["maximum"] is not None and path["length"] > req["maximum"]:
        issues.append(f"轴件单程超出 {path['length'] - req['maximum']:g} mm")
    critical = path["segments"][path["limiting"]]
    gaps = {"path": critical["focus"]["gap"]}
    if chain and not chain["missing"]:
        gaps["axial"] = chain["minimum"]
    if concept:
        gaps["stop"] = min(s["gap"] for s in concept["legs"])
    limiting = min(gaps, key=gaps.get)
    return {
        "route": route,
        "chain": chain,
        "stop": concept,
        "stroke": stroke,
        "ok": not issues,
        "issues": issues,
        "gaps": gaps,
        "limiting": limiting,
        "reserve": round(min(gaps.values()) - req["clearance"], 6) if len(gaps) == 3 else None,
    }


def compare(scope, items, ctx):
    if scope[0]["pin"] != release("B"):
        raise ValueError("请先核对并接收检测头 B，不会自动替换边界")
    req = validate(ctx["requirements"])
    inputs = axial.inputs(ctx["inputs"])
    source = ctx["source"]
    revised = source == "revised"
    if revised != ("amendment" in ctx):
        raise ValueError("改版缺少变更依据")
    impact = allowances.impact(scope, ctx) if revised else None
    if (
        inputs["datum"] != "end"
        or source not in ("sample", "unknown", "adopted", "revised")
        or not revised
        and (
            req["sample"] != (source == "sample")
            or source == "sample"
            and inputs != axial.example("end")
            or source == "unknown"
            and inputs["links"]
        )
    ):
        raise ValueError("端面条件来源与委托不符")
    g = req["clearance"]
    auto = plan(*scope, g)
    lift = auto["lift"]
    suggestion = auto["suggestion"]
    nominal = up(stable(suggestion["half"]) - stable(suggestion["edge"]) + stable(g))
    # Size the axial retreat from the adverse contributions at the nominal threshold.
    incomplete = len(inputs["links"]) != 3
    adverse = sum(
        min(stable(row["low"]) * stable(row["gain"]), stable(row["high"]) * stable(row["gain"]))
        for row in inputs["links"]
    )
    short = max(nominal, up(stable(nominal) - adverse))
    choices = [("nominal", nominal, g)]
    if not incomplete:
        choices.extend(
            [("short", short, g), ("margin", up(stable(short) + ALLOWANCE), float(ceil(g + 0.5)))]
        )
    else:
        choices.append(("margin", float(suggestion["offset"]), float(ceil(g + 0.5))))
    old = ctx["previous"]
    if (
        revised
        and old
        and old["stroke"] is not None
        and not incomplete
        and short > old["offset"]
        and req["offset"] in (None, short)
        and req["stroke"] in (None, old["stroke"])
    ):
        choices.append(("repair", short, old["stroke"]))
    if old and (
        not revised
        or (req["offset"] in (None, old["offset"]) and req["stroke"] in (None, old["stroke"]))
    ):
        choices.append(
            (
                "previous",
                old["offset"],
                old["stroke"] if old["stroke"] is not None else float(ceil(g + 0.5)),
            )
        )
    rows = []
    seen = set()
    for name, offset, stroke in choices:
        if req["offset"] is not None:
            offset = req["offset"]
        if req["stroke"] is not None:
            stroke = req["stroke"]
        h = old["lift"] if name in ("previous", "repair") else lift
        key = (h, offset, stroke)
        if key in seen:
            continue
        seen.add(key)
        trial = plan(*scope, g, h, offset)
        row = evaluate_candidate(trial, inputs, items, stroke, ctx)
        rows.append({"id": name, **row})

    def cost(r):
        length = r["route"]["detour"]["length"]
        total = (length, r["stroke"], -r["reserve"])
        return total if req["preference"] == "short" else (-r["reserve"], length, r["stroke"])

    ok = [r for r in rows if r["ok"]]
    best = min(ok, key=cost)["id"] if ok else None
    return {
        "rule": "B-end-revision-1" if revised else RULE,
        **({"impact": impact} if revised else {}),
        "context": ctx,
        "protected": list(PROTECTED),
        "minimumOffset": None if incomplete else short,
        "rows": rows,
        "best": best,
    }


def summary(report):
    compact = []
    for row in report["rows"]:
        metrics = {k: v for k, v in row.items() if k not in ("route", "chain", "stop")}
        compact.append(
            {**metrics, **result_values(row), "travel": row["route"]["detour"]["length"]}
        )
    return {**report, "rows": compact}


def decision(report, choice, task=None):
    if not any(row["id"] == choice and row["ok"] for row in report["rows"]):
        raise ValueError("当前方案条件不全或违反限制，不能采用")
    info = summary(report)
    if task is not None and not tasks.matches(info, task):
        raise ValueError("采用内容与保存任务不符，请先保存最新试算")
    data = {**info, "choice": choice, **({"task": task} if task is not None else {})}
    return {**data, "digest": digest(encoded(data))}


def recover(saved, scope, items, route, chain, concept):
    if saved is None:
        return None
    if not route or not chain or not concept:
        raise ValueError("联合方案缺少已采用的路径、端面条件或止挡")
    report = compare(scope, items, saved["context"])
    rebuilt = decision(report, saved["choice"], saved.get("task"))
    chosen = next(r for r in report["rows"] if r["id"] == saved["choice"])
    if rebuilt != saved or result_values(chosen) != result_values(
        {"route": route, "chain": chain, "stop": concept}
    ):
        raise ValueError("联合方案依据或零件已变更，请重新试算")
    return rebuilt
