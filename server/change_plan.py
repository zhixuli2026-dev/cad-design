"""Bounded changes to a two-land setting. Inputs are commitments, never a saved verdict."""

import re
from decimal import ROUND_FLOOR
from decimal import Decimal as D
from typing import Literal

from pydantic import Field

from . import chain_plan, locator_plan, performance_plan, reviews
from .engine import digest, encoded
from .projects import Conflict

Base = chain_plan.Input
MAX_CHANGES = 8
CLAUSES = {
    "gap": r"(?:下?台肩(?:与底脚)?(?:的)?(?:让位|间隙)|底脚间隙)(?:至少(?:留)?|不小于|≥)",
    "transfer": r"配作残差(?:改为|调整为|上限)",
    "space": r"临时[Xx]上限(?:缩至|改为|调整为)?",
}


class Choice(Base):
    brief: performance_plan.Brief
    choice: Literal["keep", "x", "yaw", "pair"]
    preview: str = Field(pattern=reviews.HEX)
    expected: str = Field(pattern=reviews.HEX)


class Notice(Base):
    instruction: str = Field(min_length=1, max_length=100)
    owner: str = Field(max_length=64)
    lockLand: bool = Field(strict=True)
    lockSpacing: bool = Field(strict=True)
    manual: str = Field(default="", max_length=8)
    veto: Literal["", "reuse", "process", "pending"] = ""


class Change(Base):
    action: Notice
    checksum: str = Field(pattern=reviews.HEX)


class Record(Base):
    format: Literal["cad-design/change-1"]
    origin: Literal["practice", "project"]
    scope: str = Field(pattern=reviews.HEX)
    decision: Choice
    setup: locator_plan.Setup
    first: str = Field(pattern=reviews.HEX)
    updates: list[Change] = Field(max_length=MAX_CHANGES)


class Confirm(Base):
    preview: str = Field(pattern=reviews.HEX)
    confirmed: bool = Field(strict=True)
    preload: bool = Field(strict=True)
    trial: bool = Field(strict=True)


class Request(Base):
    source: str = Field(pattern=reviews.HEX)
    action: Notice
    run: Confirm | None = None


def parse(text):
    text = re.sub(r"(?<=[\u4e00-\u9fffXx]) +(?=[Xx\u4e00-\u9fff])", "", text)
    for key, clause in CLAUSES.items():
        match = re.fullmatch(clause + r" *([0-9]{1,2}(?:\.[0-9]{1,4})?) *(?:mm|毫米)[。.]?", text)
        if match:
            raw = match[1]
            high, places = {"gap": (20, 2), "transfer": (1, 4), "space": (99, 2)}[key]
            locator_plan.number(raw, 0, high, places)
            return key, raw
    raise ValueError(
        "一次请说明一个变化，例如「台肩让位至少 2.5 mm」「配作残差改为 0.0215 mm」或「临时 X 上限 53 mm」"
    )


def constraints():
    return {"gap": 0.0, "lockLand": False, "lockSpacing": False}


def room(land):
    # Floor of the carrier is at Z=30. The lower land starts at Z=22.
    return round(8 - land - locator_plan.Z_TOL, 6)


def propose(previous, carried, action):
    kind, raw = parse(action.instruction)
    value = float(raw)
    if action.owner:
        reviews.Save.label(action.owner)
    old = previous["plan"]
    data = old["setup"].copy()
    h, s = old["land"], old["spacing"]
    # In particular, freeze an automatically chosen spacing at its previous value.
    data.update(land=f"{h:g}", spacing=f"{s:g}")
    issues = []
    if not action.owner:
        issues.append("owner")
    if action.veto:
        issues.append("veto")
    locks = {k: carried[k] or getattr(action, k) for k in ("lockLand", "lockSpacing")}
    gap = carried["gap"]
    candidate = None
    target = None
    if kind == "gap":
        if value < gap:
            issues.append("relax")
        gap = max(gap, value)
        # Highest remaining 0.1 mm height keeps the most of the contact face.
        ceiling = (D(8) - D(str(locator_plan.Z_TOL)) - D(str(gap))).quantize(
            D("0.1"), rounding=ROUND_FLOOR
        )
        target = "land"
        if ceiling < 4:
            issues.append("range")
        else:
            candidate = min(h, float(ceiling))
    elif kind == "transfer":
        if data["method"] != "matched":
            issues.append("method")
        else:
            data.update(transfer=raw, source=action.owner)
            check = locator_plan.plan(old["basis"], locator_plan.Setup(**data))
            target = "spacing"
            if check["minSpacing"] is None or check["minSpacing"] > check["maxSpacing"]:
                issues.append("span")
            else:
                candidate = max(s, check["minSpacing"])
    else:
        if value > float(data["space"]):
            issues.append("expand")
        else:
            data.update(space=raw, authority=action.owner)
    if action.manual and not target:
        raise ValueError("本次条件没有可手调的尺寸")
    if target:
        old_value = old[target]
        selected = candidate
        if action.manual:
            lo, hi = (4, 10) if target == "land" else (8, 32)
            selected = locator_plan.number(action.manual, lo, hi, 1)
        lock = "lockLand" if target == "land" else "lockSpacing"
        if selected is not None and selected != old_value:
            if locks[lock]:
                issues.append("locked")
            else:
                data[target] = f"{selected:g}"
        if action.manual:
            locks[lock] = True
    plan = locator_plan.plan(old["basis"], locator_plan.Setup(**data))
    if room(plan["land"]) + 1e-9 < gap:
        issues.append("gap")
    issues.extend(plan["blocks"] + plan["issues"])
    outcome = "keep"
    if plan["land"] != h:
        outcome = "reshape"
    elif plan["spacing"] != s:
        outcome = "move"
    control = {**locks, "gap": gap}
    effects = {
        "base": "keep",
        "carrier": "keep",
        "pattern": "keep",
        "block": "edit" if outcome == "reshape" else "keep",
        "instances": "edit" if outcome == "move" else "keep",
        "fit": "check",
        "channels": "check",
        "withdrawal": "check",
    }
    if issues:
        outcome = "stop"
    result = {
        "fromReceipt": previous["receipt"],
        "action": action.model_dump(),
        "kind": kind,
        "value": value,
        "target": target,
        "suggested": candidate,
        "outcome": outcome,
        "before": carried,
        "control": control,
        "issues": sorted(set(issues)),
        "oldRoom": room(h),
        "newRoom": room(plan["land"]),
        "effects": effects,
        "plan": plan,
    }
    return result


def clearance(report, minimum):
    # Use the exact gap of the *lower* swept segment, not the intended upper contact.
    rows = report["proof"]["placements"]
    if len(rows) != 2:
        raise Conflict("缺少定位实例")
    values = []
    for row in rows:
        leg = row["contacts"]["carrier"]["path"][0]
        gap = leg["exactGap"]
        if leg["status"] != "separate" or abs(gap - (8 - report["plan"]["land"])) > 1e-6:
            raise Conflict("下台肩与安装件的实际净距不符")
        values.append(round(gap, 7))
        if gap - locator_plan.Z_TOL + 1e-9 < minimum:
            raise Conflict("实体让位余量不足")
    return values


def preview(source, previous, carried, action):
    data = propose(previous, carried, action)
    return {**data, "preview": digest(encoded({"source": source, **data}))}
