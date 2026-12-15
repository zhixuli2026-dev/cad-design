"""Deterministic engineering requests. Each accepted phrase produces a bounded, reviewable draft."""

import re
import unicodedata

from pydantic import ValidationError

from .metrology import CODES, Spec, compute, initial


def patch(q, **kwargs):
    return Spec.model_validate(q.model_dump() | kwargs)


def controls(target, source):
    return {
        k.lower(): dict(zip(("near", "far"), b[target], strict=True))
        for k, b in zip(CODES, source["states"][0]["beams"], strict=True)
    }


def propose(q, source):
    r = compute(q, source)["report"]
    return patch(
        q,
        **{k["code"].lower(): {"near": k["span"][0], "far": k["span"][1]} for k in r["recommend"]},
    )


def interpret(q, source, line):
    t = re.sub(r"[ \t]", "", unicodedata.normalize("NFKC", line).lower()).strip("。!?")
    t = t.replace("毫米", "mm").replace("微米", "μm").replace("φ", "ø")
    if not line:
        return q, "edit", "按输入核对两批。"
    if any(x in t for x in ("代签", "签字", "放行", "批准", "量测合格", "检测合格")):
        return q, "guard", "量程覆盖不能证明测量能力。校准、不确定度、重复性和判废仍需量测组确认。"
    if re.search(
        r"(?:移动|平移|挪|调|改|偏移|前移|后移|移)(?:一下)?(?:测头|基座|检测头|工件|硬点)|(?:测头|基座|检测头|硬点).*(?:移|挪|调整位置)",
        t,
    ):
        return q, "guard", "测头、工件位置和基座是保护接口。可以保留安装位置，按两批反求量程。"
    if t in ("恢复原量程", "原始窗口", "原测头", "试原量程"):
        return (
            patch(q, **controls("window", source)),
            "original",
            "仅恢复两条线的原量程。交线偏差和预留仍按当前输入。",
        )
    if t in ("退回上游", "沿用上游", "恢复上游条件"):
        return initial(q.hold, source), "inherited", "已取回上游的量程和交线总偏差，另加预留归零。"
    if t in ("按两批反求量程", "两批都要覆盖", "两批都能测吗", "求共同量程", "覆盖两批"):
        return (
            propose(q, source),
            "plan",
            "按两批当前极限向外取整到 0.001 mm，保留已足够的端点。只改协调需求。",
        )
    if t in ("只看名义", "只按名义值", "名义刚好覆盖", "试名义量程"):
        values = controls("window", source)
        for span in values.values():
            span["far"] = 12.5
        return (
            patch(q, **values),
            "nominal",
            "把两线远端试设为 12.5 mm。工作位能命中，须继续看极限。",
        )
    if t in ("只平移量程", "平移原量程", "量程整体平移"):
        first = source["meter"]["suggestion"]
        if first is None:
            return q, "clarify", "上游没有平移候选，请逐线核对。"
        values = controls("window", source)
        for span in values.values():
            for k in span:
                span[k] = round(span[k] + first, 6)
        return (
            patch(q, **values),
            "translate",
            f"原窗口整体加 {first:g} mm。小轴远端得到补偿，大轴近端会失去覆盖。测头未动。",
        )
    if t in ("恢复交线偏差", "恢复交线总偏差"):
        return (
            patch(q, root20=source["root"], root32=source["root"]),
            "restore",
            "恢复原交线总偏差。加工和重复装入已包含，不再叠加。",
        )
    n = r"([0-9]{1,2}(?:\.[0-9]{1,6})?)"
    line_match = re.fullmatch(
        r"(?:只改|只把|把|试)?(p0[12])(?:的)?(远端|近端)(?:改为|改到|调到|设为|到|为|=)?"
        + n
        + "mm",
        t,
    )
    if line_match:
        key, side, num = line_match.groups()
        span = getattr(q, key).model_dump()
        span["far" if side == "远端" else "near"] = float(num)
        return (
            patch(q, **{key: span}),
            "window",
            f"只改 {key.upper()} {side}，同一条测线要核对两批。",
        )
    batch = re.fullmatch(
        r"(?:只改|把|试)?(ø20|ø32|小轴|大轴)(?:的)?交线(?:高度|高)?(?:总)?偏差(?:改为|改到|调到|设为|到|为|=)?±?([0-9]{1,2})μm",
        t,
    )
    if batch:
        d = 20 if batch[1] in ("ø20", "小轴") else 32
        return (
            patch(q, **{"root" + str(d): int(batch[2])}),
            "root",
            f"仅替换 Ø{d} 的交线总偏差，原值仍保留。两条测线一起复核。",
        )
    reserve = re.fullmatch(
        r"(?:给)?(?:两批|两条线|每条线)?(?:都|各)?(?:预留|留出|留)" + n + "mm(?:余量|裕量)?", t
    )
    if reserve:
        return (
            propose(patch(q, reserve=float(reserve[1])), source),
            "plan",
            "对每条测线的近端和远端都留出指定余量。按两批反求，待量测组确认。",
        )
    return (
        q,
        "clarify",
        "请明确对象、端点和单位。可说「P01 远端改到 12.5 mm」或「两批各留 0.1 mm」。",
    )


def plan(q, source, line):
    try:
        chosen, kind, reply = interpret(q, source, line)
    except ValidationError:
        chosen, kind, reply = (
            q,
            "clarify",
            "输入超出试算范围或端点次序不对。请核对单位和数值，原值保留。",
        )
    proof = compute(chosen, source)
    old = q.model_dump()
    new = chosen.model_dump()
    changed = [k for k in old if old[k] != new[k]]
    touched = [
        f"{d}-{code}"
        for d in (20, 32)
        for code in CODES
        if set(changed) & {"reserve", "root" + str(d), code.lower()}
    ]
    return proof, {"kind": kind, "reply": reply, "changed": changed, "affected": touched}
