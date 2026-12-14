"""Revision-specific intent for the axial projection of one M12 stop."""

from math import ceil, floor
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from .chain_plan import Input
from .datum import Sha
from .projects import Conflict

FORMAT = "cad-design/M12-reach-1"
Scope = Literal["trial", "prefer", "hard"]


class Ref(Input):
    id: UUID
    seal: Sha


class Rationale(Input):
    reason: str = Field(min_length=1, max_length=180)

    @field_validator("reason")
    @classmethod
    def single_line(cls, v):
        if not v.isprintable():
            raise ValueError("请用单行说明外伸依据")
        return v


class Declare(Rationale):
    operation: UUID
    base: Ref
    decision: Literal["declare", "release"]
    previous: UUID | None
    reach: float = Field(strict=True, ge=4, le=20)
    side: Literal["left", "right"]
    scope: Scope


class Amendment(Rationale):
    rule: UUID
    before: float = Field(strict=True, ge=4, le=20)
    after: float = Field(strict=True, ge=4, le=20)


class Prior(Input):
    rule: UUID
    scope: Scope
    reach: float = Field(strict=True, ge=4, le=20)


class Record(Rationale):
    format: Literal["cad-design/M12-reach-1"]
    scope: Scope
    reach: float = Field(strict=True, ge=4, le=20)
    side: Literal["left", "right"]
    datumY: float = Field(strict=True)
    unit: Literal["mm"]
    source: str = Field(min_length=1, max_length=180)
    origin: UUID
    updated: UUID
    event: Literal["declare", "release", "amend", "adjust"]
    base: Ref
    prior: Prior | None


def active(value):
    rule = value.get("control")
    return rule if rule and rule["scope"] != "trial" else None


def window(bounds, sign):
    # The comparison solver works in assembly Y, and proposes on a 1 µm grid.
    if not bounds:
        return None
    a, b = sorted(12 + sign * y for y in bounds)
    first, last = ceil(a * 1000 - 1e-6), floor(b * 1000 + 1e-6)
    return [first / 1000, last / 1000] if first <= last else None


def nearest(band, reach):
    return max(band[0], min(band[1], reach))


def comparison(rule, limits, proposal, outcome):
    if not rule:
        return {}
    band = window(limits["window"], -1 if rule["side"] == "left" else 1) if limits else None
    changed = outcome == "rebuild"
    return {
        "control": rule,
        "impact": {
            "available": band,
            "nearest": nearest(band, rule["reach"]) if band else None,
            "delta": round(proposal["reach"] - rule["reach"], 6) if proposal else None,
            "requiresChange": changed and rule["scope"] == "hard",
        },
    }


def transition(original, form, change, directive):
    previous = original.get("control")
    old = original["report"]
    side = "left" if old["sign"] < 0 else "right"
    before = old["reach"]
    operation = str(form.operation)
    prior = (
        None
        if not previous
        else {"rule": previous["updated"], "scope": previous["scope"], "reach": before}
    )
    if isinstance(directive, Declare):
        if (
            change
            or form.mode != "append"
            or directive.base != form.base
            or directive.operation != form.operation
        ):
            raise Conflict("请从原版单独指定外伸要求")
        if (
            directive.side != side
            or directive.reach != before
            or (str(directive.previous) if directive.previous else None)
            != (previous and previous["updated"])
        ):
            raise Conflict("定位侧、外伸或约束来源已变，请核对原版")
        scope = directive.scope
        if previous and scope == previous["scope"]:
            raise Conflict("本版已经采用该外伸要求")
        releasing = previous and previous["scope"] == "hard"
        if directive.decision != ("release" if releasing else "declare"):
            raise Conflict("解除项目硬点必须明确确认并填写依据")
        event = directive.decision
        reason = source = directive.reason
        reach = before
        origin = operation
    else:
        rule = active(original)
        if change:
            report = change["report"]
            if report.get("control") != rule or report["reach"] != before:
                raise Conflict("换件使用了其他版本的外伸条件")
        moving = change and change["report"]["outcome"] == "rebuild"
        if not rule or not moving:
            if directive is not None:
                raise Conflict("本次没有需要变更的项目硬点")
            return rule
        scope = rule["scope"]
        reach = report["proposal"]["reach"]
        if reach == before:
            raise Conflict("外伸值没有变化")
        if scope == "hard":
            if not isinstance(directive, Amendment):
                raise Conflict("原外伸是项目硬点。请单独确认变更依据，或保留原版")
            if (
                str(directive.rule) != rule["updated"]
                or directive.before != before
                or directive.after != reach
            ):
                raise Conflict("硬点变更与原值或复算方案不符")
            event, reason = "amend", directive.reason
        else:
            if directive is not None:
                raise Conflict("优先保留的尺寸不需要硬点变更")
            event, reason = "adjust", form.reason
        source, origin = rule["source"], rule["origin"]
    return {
        "format": FORMAT,
        "scope": scope,
        "reach": reach,
        "side": side,
        "datumY": round((24 + reach) * (-1 if side == "left" else 1), 6),
        "unit": "mm",
        "source": source,
        "origin": origin,
        "updated": operation,
        "event": event,
        "base": form.base.model_dump(mode="json"),
        "prior": prior,
        "reason": reason,
    }


def validate(value, save):
    """Reconcile the saved intent with this exact assembly, not just the display label."""
    rule = value.get("control")
    change = value.get("change")
    if rule is None:
        return "control" not in value and not (change and change["report"].get("control"))
    data = Record.model_validate(rule)
    report = value["report"]
    sign = report["sign"]
    if not (
        save.base
        and "start" not in value
        and rule["source"].strip()
        and rule["source"].isprintable()
        and data.reach == report["reach"]
        and data.side == ("left" if sign < 0 else "right")
        and data.datumY == round(sign * (24 + data.reach), 6)
        and abs(data.datumY - (value["location"]["midY"] + 36 * sign)) < 1e-6
    ):
        return False
    if change:
        review = change["report"]
        old = review["control"]
        required = comparison(old, review["limits"], review["proposal"], review["outcome"])
        if review["impact"] != required["impact"]:
            return False
        if review["outcome"] == "keep":
            return rule == old and data.scope != "trial" and data.updated != save.operation
        action = None
        if data.scope == "hard":
            action = Amendment(
                rule=old["updated"], before=old["reach"], after=data.reach, reason=data.reason
            )
        return rule == transition(
            {"control": old, "report": {"sign": sign, "reach": old["reach"]}}, save, change, action
        )
    if data.updated != save.operation:
        return data.scope != "trial"
    return (
        save.mode == "append"
        and data.base == save.base
        and data.origin == save.operation
        and data.reason == data.source == save.reason
        and (not data.prior or (data.prior.scope != data.scope and data.prior.reach == data.reach))
        and data.event == ("release" if data.prior and data.prior.scope == "hard" else "declare")
    )
