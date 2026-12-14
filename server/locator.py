"""Read-only setting design. Frozen inputs for ranking, fresh parent and native geometry for delivery."""

import base64
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from . import attitude, locator_model, locator_plan, performance, practice, reviews
from .engine import digest, encoded
from .incoming import inspect_part
from .projects import Conflict


def current(support, revision):
    if support is not None:
        with support.connect() as db:
            if reviews.head(db) != revision:
                raise Conflict("原工位已换版，定位方案失效")


def cleared(v):
    return (
        v["safe"] is True
        and v["status"] == "separate"
        and v["lower"] > 1e-6
        and v["lower"] + 1e-12 >= v["required"]
    )


def verdict(plan, proof, spec, state, preload):
    b = plan["basis"]
    expected = {"seat", "shaft", "head", "driver0", "driver1", "shank0", "shank1"}
    if spec["neighbors"]:
        expected.add("neighbor")
    if state["stop"]:
        expected.update(("guide", "pin", "retracted"))
    expected.update(f"leg-{k}" for k in range(len(state["points"]) - 1))
    rows = proof["placements"]
    sight = proof["channels"]
    if (
        proof["count"] != 2
        or len(rows) != 2
        or [p["origin"] for p in rows] != plan["origins"]
        or len(state["points"]) < 2
        or not b["codes"]
        or set(sight) != set(b["codes"])
        or any(set(c) != {"setting0", "setting1"} for c in sight.values())
        or any(
            set(p["checks"]) != expected or set(p["contacts"]) != {"base", "carrier"} for p in rows
        )
    ):
        raise Conflict("定位件缺少工位、视线或释放证据")
    issues = list(plan["issues"])
    if not preload:
        issues.append("preload")
    if plan["blocks"] or (not issues and (not plan["bound"] or not plan["bound"]["ok"])):
        raise Conflict("定位依据不完整，请重新分析")
    if not cleared(proof["between"]):
        issues.append("pair")
    if any(
        v["safe"] is not True or v["status"] != "clear" or v["lower"] <= 1e-6
        for row in sight.values()
        for v in row.values()
    ):
        issues.append("sight")
    for row in rows:
        if any(not cleared(v) for v in row["checks"].values()):
            issues.append("clearance")
        for key, c in row["contacts"].items():
            if len(c["path"]) != 3 or any(
                v["status"] not in {"separate", "contact", "interference"} for v in c["path"]
            ):
                raise Conflict("台肩分段核查不完整")
            if c["seat"]["status"] == "interference" or any(
                v["status"] == "interference" for v in c["path"]
            ):
                issues.append("collision")
            area = 4 * (plan["land"] if key == "base" else 8)
            if c["seat"]["status"] != "contact" or abs(c["area"] - area) > 1e-5:
                issues.append("contact")
            if c["released"]["status"] != "separate" or c["released"]["exactGap"] <= 1e-6:
                issues.append("release")
    status = "fail" if "collision" in issues else "review" if issues else "conditional"
    return status, sorted(set(issues))


def package(report, files, blocks, decision, *, handover=None):
    # Only source members generated here are eligible. No client ZIP or STEP input.
    contents = {
        **blocks,
        **{k: files[k] for k in ("base.sc", "base.step", "carrier.sc", "carrier.step")},
        "setting.json": encoded(report),
        "decision.json": decision["record"].encode(),
    }
    if handover is not None:
        contents["change.json"] = encoded(handover)
    contents["manifest.json"] = encoded({k: digest(v) for k, v in contents.items()})
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as z:
        for k, v in contents.items():
            z.writestr(k, v)
    payload = stream.getvalue()
    return {"archive": base64.b64encode(payload).decode("ascii"), "sha256": digest(payload)}


def study(req, support=None):
    mode = "practice" if support is None else "project"
    args, b = locator_plan.recall(req.source, mode)
    parent = (performance.Exercise if mode == "practice" else performance.Project).model_validate(
        args
    )
    if mode == "practice":
        practice.load(parent.parent.source)
    current(support, b["revision"])
    plan = locator_plan.plan(b, req.setup)
    if req.run is None:
        return plan
    if req.run.preview != plan["preview"]:
        raise Conflict("条件或选案变了，请重新分析定位方案")
    if not req.run.confirmed or not req.run.trial or plan["blocks"]:
        raise ValueError("缺少可拆试算许可、临时空间或确认")
    if not attitude.BUSY.acquire(blocking=False):
        raise Conflict("已有工位复验正在运行，请稍后再试")
    try:
        result, (_, ctx, files) = performance.calculate(parent, support, with_context=True)
        if (
            result["study"]["state"] != "pass"
            or locator_plan.basis(result, ctx) != b
            or digest(result["record"].encode()) != req.source
        ):
            raise Conflict("性能委托或原连接已变，请从当前工位进入")
        return rebuild(plan, req.run.preload, result, ctx, files, support)
    finally:
        attitude.BUSY.release()


def rebuild(plan, preload, result, ctx, files, support):
    blocks = locator_model.build(plan["step"], plan["land"])
    report, meshes = measure(plan, preload, result, ctx, files, blocks)
    delivery = package(report, files, blocks, result) if report["state"] == "conditional" else {}
    current(support, ctx[0].base)
    return {**report, "meshes": meshes, **delivery}


def measure(
    plan, preload, result, ctx, files, blocks, *, saddle=None, datums=None, sockets=None, guide=None
):
    pose, raw, seat, state, fixed, spec = ctx
    held = result["study"]
    case = {**spec, "setting": plan, "points": held["proof"]["points"]}
    if datums is not None:
        case["datums"] = True
    rec = inspect_part(
        pose,
        raw,
        seat,
        state,
        chain=(case, files["carrier.step"], files["base.step"]),
        setting=blocks["block.step"],
        saddle=saddle,
        guide=guide,
        fixed=fixed,
    )
    if datums is not None:
        datums.update(rec["fixed"])
        if sockets is not None:
            sockets.update(rec["sockets"])
    if guide is not None:
        guide.update(step=rec["guideStep"], proof=rec["guide"])
    if saddle is not None:
        saddle["verified"] = rec["saddle"]
    proof = rec["proof"]
    if set(rec["meshes"]) != {"setting0", "setting1"}:
        raise Conflict("定位块实例未成对返回")
    status, issues = verdict(plan, proof, spec, state, preload)
    data = {
        "plan": plan,
        "state": status,
        "issues": issues,
        "proof": proof,
        "preload": preload,
        "trial": True,
        "confirmed": True,
        "transforms": {
            "base": [1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20],
            "carrier": [
                -1,
                0,
                0,
                plan["basis"]["skin"],
                0,
                -1,
                0,
                -plan["basis"]["span"] / 2,
                0,
                0,
                1,
                30,
            ],
            **{
                f"setting{i}": [1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z]
                for i, (x, y, z) in enumerate(plan["origins"])
            },
        },
        "pending": [
            "support",
            "preloadForce",
            "slip",
            "repeatability",
            "deformation",
            "calibration",
            "manufacturing",
        ],
    }
    report = {**data, "receipt": digest(encoded(data))}
    return report, rec["meshes"]
