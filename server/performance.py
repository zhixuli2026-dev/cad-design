"""Read-only proposals. Re-authorize and rebuild the chosen connection before handoff."""

import json
from typing import Literal

from pydantic import Field

from . import (
    attitude,
    attitude_plan,
    chain_plan,
    joint,
    joint_plan,
    locator_plan,
    practice,
    reviews,
)
from .engine import digest, encoded
from .performance_plan import SCALE, Brief, interpret, solve
from .projects import Conflict


class Decision(chain_plan.Input):
    key: Literal["keep", "x", "yaw", "pair"]
    preview: str = Field(pattern=reviews.HEX)
    confirmed: bool = Field(strict=True)
    trial: bool = Field(strict=True)
    expected: str | None = Field(default=None, pattern=reviews.HEX)


class Exercise(chain_plan.Input):
    parent: practice.Check
    brief: Brief
    run: Decision | None = None


class Project(chain_plan.Input):
    parent: joint_plan.Export
    brief: Brief
    run: Decision | None = None


def exercise(parent):
    task, _ = practice.load(parent.source)
    offer = practice.propose(parent, task)
    if parent.preview != offer["preview"]:
        raise Conflict("原装入委托已变化，请重新分析")
    if parent.confirmed != (parent.expected is not None):
        raise ValueError("已核查的连接须带原回执，预选方案不能冒用回执")
    if offer["mode"] == "read" or not any(
        r["pitch"] == parent.pitch and r["driver"] == parent.driver and not r["misses"]
        for r in offer["rows"]
    ):
        raise ValueError("超出原委托，或工具与孔组条件不满足")
    basis = joint_plan.Basis.model_validate(task["basis"])
    stack = practice.stack(task)
    layout = practice.option(task, parent.pitch, parent.driver)
    spec = {
        "values": stack["proposal"],
        "inputs": stack["inputs"],
        "rays": task["rays"],
        "joint": {**layout, "radial": float(basis.radial)},
    }
    return basis, spec, task["station"]["shaftZ"], task["pose"]["x"] + 6


def hold(b, params, row):
    def decimal(n):
        return f"{n / SCALE:.4f}"

    return attitude.Control(
        datum="pattern-midpoint",
        kind=b.kind if row["key"] == "keep" else "trial",
        source=b.process,
        budget=b.owner,
        travel=decimal(row["travel"]),
        yaw=decimal(row["yaw"]),
        reserve=decimal(params["target"] + params["guard"]),
        confirmed=True,
        compare=False,
    )


def match(prediction, proof):
    # Compare every registered point in the same pose, not just the best headline.
    if prediction["issues"] != proof["issues"] or prediction["bounds"] != proof["bounds"]:
        raise Conflict("实体工位的装配条件与预估不一致")
    for before, after in zip(prediction["frames"], proof["frames"], strict=True):
        if before["matrix"] != after["matrix"]:
            raise Conflict("复验姿态与预估不一致")
        for a, b in zip(before["rays"], after["rays"], strict=True):
            if a["code"] != b["code"] or any(
                abs(i - j) > attitude_plan.EPS
                for i, j in zip(
                    [*a["end"], a["distance"], a["margin"]],
                    [*b["end"], b["solidDistance"], b["margin"]],
                    strict=True,
                )
            ):
                raise Conflict("复验测点或实体读数与预估不一致")


def calculate(req, support, *, with_context=False):
    parent, b, run = req.parent, req.brief, req.run
    params = interpret(b)
    if run and (not run.confirmed or params["needs"] or params["mode"] == "why"):
        raise ValueError("需有完整依据与明确复验委托，不能从只问原因进入")
    if run and run.key in b.rejected:
        raise ValueError("已否决的方案不能复验")
    if run and (run.key != "keep" or b.kind == "trial") and not run.trial:
        raise ValueError("须确认本次只按假设试算，不能代替工艺承诺")
    if params["needs"]:
        return {"params": params}

    local = isinstance(req, Exercise)
    mode = "practice" if local else "project"
    verified = None
    if local:
        basis, spec, z, face = exercise(parent)
        if parent.confirmed:
            verified = practice.check(parent, with_context=True)
    else:
        verified = joint.calculate(support, parent.request, with_context=True)
        prior, ctx, _ = verified
        if prior["receipt"] != parent.receipt or prior["state"] != "pass":
            raise Conflict("原项目连接未通过或已变化，请重新核查")
        pose, _, _, state, _, spec = ctx
        basis, z, face = parent.request.basis, state["shaftZ"], pose.x + 6

    layout = spec["joint"]
    data = {
        "format": "cad-design/performance-1",
        "origin": mode,
        "scope": digest(encoded(parent.model_dump(mode="json"))),
        "reference": parent.source if local else parent.receipt,
        "authority": basis.authority,
        "process": basis.process,
        "pitch": layout["pitch"],
        "driver": layout.get("driver", 16),
        "axis": layout["axis"],
        "play": layout["play"],
        "mount": spec["inputs"]["mount"],
        "params": params,
        "brief": b.model_dump(),
        "policy": "keep-then-count-then-fraction-v1",
        **solve(params, b, spec, z, face),
    }
    plan = {**data, "preview": digest(encoded(data))}
    if not run:
        if not local:
            # Complete the partly displayed project assembly from its checked sources.
            control = hold(b, params, data["rows"][0])
            current = attitude.assess(
                control, attitude.conditions(control), *verified, basis, mode, False, support
            )
            plan["meshes"] = current["meshes"]
        return plan
    if run.preview != plan["preview"]:
        raise Conflict("委托、来源、否决或上游已变，请重新比较")
    chosen = next((r for r in data["rows"] if r["key"] == run.key), None)
    if chosen is None or (run.key != "keep" and chosen["reason"]):
        raise ValueError("方案超出本次许可或没有能力依据")
    if verified is None:
        verified = practice.check(parent.model_copy(update={"confirmed": True}), with_context=True)
    control = hold(b, params, chosen)
    actual = attitude.assess(
        control, attitude.conditions(control), *verified, basis, mode, False, support
    )
    match(chosen["proof"], actual["proof"])
    record = encoded(
        {
            **plan,
            "choice": run.key,
            "trial": control.kind == "trial",
            "held": json.loads(actual["record"]),
        }
    )
    sha = digest(record)
    if run.expected is not None and run.expected != sha:
        raise Conflict("与导入记录不一致，不能沿用，请核对原工位及委托")
    result = {**plan, "study": actual, "record": record.decode(), "sha256": sha}
    if with_context:
        return result, verified
    locator_plan.remember(req, result, verified[1])
    return result


def study(req, support=None):
    if not attitude.BUSY.acquire(blocking=False):
        raise Conflict("已有姿态核查正在运行，请稍后重试")
    try:
        return calculate(req, support)
    finally:
        attitude.BUSY.release()
