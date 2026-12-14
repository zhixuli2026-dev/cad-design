"""Controlled metrology study from a freshly verified connection, never from screen coordinates."""

from threading import Lock
from typing import Literal

from pydantic import Field

from . import attitude_plan, chain_plan, joint, joint_plan, practice, reviews
from .engine import digest, encoded
from .incoming import inspect_part
from .projects import Conflict

NUMBER = r"^[0-9]{1,2}(?:\.[0-9]{1,4})?$"
BUSY = Lock()


class Control(chain_plan.Input):
    datum: Literal["pattern-midpoint"]
    kind: Literal["trial", "declared"]
    source: str = Field(min_length=1, max_length=64)
    budget: str = Field(default="", max_length=64)
    travel: str = Field(pattern=NUMBER)
    yaw: str = Field(pattern=NUMBER)
    reserve: str = Field(pattern=NUMBER)
    confirmed: bool = Field(strict=True)
    compare: bool = Field(strict=True)


class Exercise(chain_plan.Input):
    parent: practice.Check
    control: Control


class Project(chain_plan.Input):
    parent: joint_plan.Export
    control: Control


def conditions(form):
    if not form.confirmed:
        raise ValueError("请确认定位基准、偏差独立可组合及保持条件")
    reviews.Save.label(form.source)
    travel, angle, reserve = map(float, (form.travel, form.yaw, form.reserve))
    if reserve or form.budget:
        reviews.Save.label(form.budget)
    if travel > 1 or angle > 3 or reserve > 2:
        raise ValueError("本次限 X 偏差 0 至 1 mm、转角 0 至 3°、附加量程余量 0 至 2 mm")
    return {"x": travel, "angle": angle, "reserve": reserve}


def require_coverage(proof, spec, state, control):
    """Do not treat an empty list or a partial geometry result as positive evidence."""
    fixed = {"base", "seat"}
    if spec["neighbors"]:
        fixed.add("neighbor")
    if state["stop"]:
        fixed.update(("guide", "pin", "retracted"))
    channels = fixed | {"head", "carrier"}
    obstacles = fixed | {"shaft"} | {f"leg-{i}" for i in range(len(state["points"]) - 1)}
    expected = {
        a + "-" + b for a in ("head", "carrier") for b in obstacles if (a, b) != ("carrier", "base")
    }
    points = proof["points"]
    names = [r["code"] for r in spec["rays"]]
    frames = proof["frames"]
    want = attitude_plan.poses(points, spec["joint"]["axis"], control["x"], control["angle"])
    if (
        not names
        or len(state["points"]) < 2
        or [r["code"] for r in points] != names
        or set(proof["clearances"]) != expected
        or any(set(p["channels"]) != channels for p in points)
        or [(f["u"], f["angle"]) for f in frames] != want
        or any([r["code"] for r in f["rays"]] != names for f in frames)
        or any(
            {c["id"] for c in r["channels"]} != channels
            or abs(r["solidDistance"] - r["distance"]) > attitude_plan.EPS
            for f in frames
            for r in f["rays"]
        )
    ):
        raise Conflict("姿态证据不完整，无法核实测量条件")


def verdict(proof):
    missing = [s for s in proof["issues"] if s != "measurement"]
    if any(not c["safe"] for c in proof["clearances"].values()):
        missing.append("boundary")
    if any(not c["safe"] for p in proof["points"] for c in p["channels"].values()):
        missing.append("channel")
    if any(
        c["status"] != "clear"
        for frame in proof["frames"]
        for r in frame["rays"]
        for c in r["channels"]
    ):
        missing.append("sight")
    if missing:
        # A mathematically extreme translation and angle can be mutually
        # impossible in the holes. Never claim a physical miss from that pair.
        return "review", missing
    if "measurement" in proof["issues"]:
        point = proof["points"][proof["critical"]]
        witness = proof["frames"][point["worst"]]["rays"][proof["critical"]]
        if witness["margin"] >= -attitude_plan.EPS:
            return "review", ["edge"]
        if min(witness["rangeLeft"], witness["bandLeft"]) < -attitude_plan.EPS:
            return "fail", ["window"]
        return "fail", ["reserve"]
    return "pass", []


def candidates(basis, x, layout, compare, allow):
    if not compare:
        return [layout]
    if not allow:
        raise ValueError("原委托锁定孔距，请返回修改委托")
    rows = [layout]
    for pitch in (19, 20, 21, 22):
        if pitch == layout["pitch"]:
            continue
        trial = joint_plan.solve(
            basis.model_copy(update={"pitch": str(pitch)}), x, driver=layout.get("driver", 16)
        )
        rows.append({**trial, "radial": layout["radial"]})
    return sorted(rows, key=lambda r: r["pitch"], reverse=True)


def calculate(req, support=None):
    form = req.control
    limits = conditions(form)
    if isinstance(req, Exercise):
        if req.parent.expected is None:
            raise ValueError("请从练习通过的原方案进入")
        prior, ctx, files = practice.check(req.parent, with_context=True)
        basis = joint_plan.Basis.model_validate(practice.load(req.parent.source)[0]["basis"])
        mode, allow = "practice", prior["mode"] == "light"
    else:
        prior, ctx, files = joint.calculate(support, req.parent.request, with_context=True)
        if prior["receipt"] != req.parent.receipt:
            raise Conflict("项目连接已变化，请重新核查")
        basis = req.parent.request.basis
        mode, allow = "project", True
    return assess(form, limits, prior, ctx, files, basis, mode, allow, support)


def assess(form, limits, prior, ctx, files, basis, mode, allow, support):
    if prior["state"] != "pass":
        raise ValueError("须从限定核查通过的连接进入")
    pose, head, seat, state, fixed, spec = ctx
    layout = spec["joint"]
    if limits["x"] > spec["inputs"]["mount"]:
        raise ValueError("定位 X 偏差超过原尺寸链，不可扩大原许可")
    layouts = candidates(basis, pose.x, layout, form.compare, allow)
    case = {k: v for k, v in spec.items() if k != "joint"}
    case.update(attitude=limits, layout=layout)
    result = inspect_part(
        pose,
        head,
        seat,
        state,
        chain=(case, files["carrier.step"], files["base.step"]),
        fixed=fixed,
    )
    proof = result["proof"]
    require_coverage(proof, spec, state, limits)
    status, reasons = verdict(proof)
    options = attitude_plan.compare(
        proof["points"], layouts, spec["inputs"], spec["values"], pose.x + 6, limits
    )
    if mode == "project":
        with support.connect() as db:
            if reviews.head(db) != pose.base:
                raise Conflict("工位已改变，姿态核查已失效")
    data = {
        "format": "cad-design/held-sight-1",
        "origin": mode,
        "parent": prior["receipt"],
        "revision": pose.base,
        "control": form.model_dump(),
        "limits": limits,
        "axis": layout["axis"],
        "pitch": layout["pitch"],
        "play": layout["play"],
        "radial": layout["radial"],
        "shaftZ": state["shaftZ"],
        "layoutSource": basis.authority,
        "process": basis.process,
        "options": options,
        "proof": proof,
        "state": status,
        "reasons": reasons,
        "pending": ["fixture", "retention", "material", "deformation", "uncertainty", "production"],
    }
    # JavaScript normalizes 0.0 and -0.0 to 0. Preserve the exact attested bytes for download.
    record = {**data, "receipt": digest(encoded(data))}
    return {**record, "record": encoded(record).decode("utf-8"), "meshes": result["meshes"]}


def study(req, support=None):
    if not BUSY.acquire(blocking=False):
        raise Conflict("已有姿态核查正在运行，请稍后重试")
    try:
        return calculate(req, support)
    finally:
        BUSY.release()
