"""Read-only trial of a removable rigid saddle on the last verified setting."""

from . import attitude, changes, locator, saddle_model, saddle_plan
from .engine import digest, encoded


def verdict(plan, proof, upstream):
    require = changes.require
    checks = proof["checks"]
    require(
        set(checks) == set(upstream["placements"][0]["checks"]) | {"base", "carrier"}
        and set(proof["channels"]) == set(plan["codes"])
        and set(proof["joints"]) == {"setting0", "setting1"}
        and set(proof["grip"]) == {"jaw0", "jaw1"},
        "托架复验缺少接触、工位或通道",
    )
    require(abs(proof["volume"] - plan["volume"]) < 1e-5, "托架体积不符")
    env = proof["envelope"]
    expected = [
        plan["origin"][0] - plan["guard"],
        -plan["side"],
        plan["bottom"],
        plan["origin"][0] + plan["depth"] + plan["release"] + plan["guard"],
        plan["side"],
        plan["top"],
    ]
    require(
        len(env) == 6
        and all(abs(x - y) < 1e-5 for x, y in zip(env, expected, strict=True))
        and env[3] <= plan["limit"] + 1e-6,
        "托架全程占用与原许可不符",
    )
    stop = proof["stop"]
    require(set(stop["blocks"]) == set(proof["joints"]), "定高块核查不完整")
    for item, expected_area in [
        (stop, 10),
        *((m, plan["bearing"]) for m in proof["joints"].values()),
        *((m, 15) for m in proof["grip"].values()),
    ]:
        require(
            item["seat"]["status"] == "contact" and abs(item["area"] - expected_area) < 1e-6,
            "接触证据不符",
        )
    for jaw in proof["grip"].values():
        require(
            jaw["sweep"]["status"] == "contact"
            and jaw["opened"]["status"] == "separate"
            and abs(jaw["opened"]["exactGap"] - 3) < 1e-6
            and set(jaw["clear"]) == {"setting0", "setting1", "stop", "opposite"},
            "夹指不能连续松开",
        )
        require(all(locator.cleared(v) for v in jaw["clear"].values()), "夹指扫掠受阻")
    require(all(locator.cleared(v) for v in stop["blocks"].values()), "顶面阻挡")
    require(all(locator.cleared(v) for v in checks.values()), "托持全程与工位、工具或测量部件冲突")
    require(
        all(
            v["safe"] is True and v["status"] == "clear" and v["lower"] > 1e-6
            for v in proof["channels"].values()
        ),
        "测量通道受阻",
    )


def matrix(pos):
    x, y, z = pos
    return [1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z]


def rebuild(form, support, plan, req, *, passage=None):
    files = saddle_model.build(plan["width"], plan["depth"])
    trial = {"plan": plan, "step": files["saddle.step"]}
    if passage is not None:
        trial["passage"] = passage
    parent = changes.Replay(form, support, saddle=trial)
    report = parent.report
    record = parent.record.model_dump(mode="json")
    require = changes.require
    require(
        changes.identity(record) == req.source
        and plan == saddle_plan.plan(req.source, report, parent.first, parent.control, req.design),
        "工位或定位记录有变",
    )
    verified = trial["verified"]
    require(set(verified["meshes"]) == {"saddle", "jaw0", "jaw1", "stop"}, "托架或夹持面缺失")
    proof = verified["proof"]
    verdict(plan, proof, report["proof"])
    content = {
        "plan": plan,
        "state": "conditional",
        "proof": proof,
        "setting": changes.identity(report),
        "step": digest(trial["step"]),
        "upstream": changes.fingerprints(parent.files, parent.blocks),
        "transforms": {**report["transforms"], "saddle": matrix(plan["origin"])},
        "sequence": [
            {"stage": name, "x": x, "open": dy}
            for name, x, dy in (
                ("offer", 8, 3),
                ("hold", 8, 0),
                ("seat", 0, 0),
                ("fasten", 0, 0),
                ("unload", 0, 0),
                ("withdraw", 8, 0),
                ("handoff", 8, 3),
            )
        ],
        "pending": [
            *report["pending"],
            "bond",
            "jawForce",
            "stopAccuracy",
            "gripperBody",
            "handoff",
        ],
        "confirmation": req.run.model_dump(),
    }
    result = {**content, "receipt": changes.identity(content)}
    bundle = {**parent.blocks, **files, "saddle.json": encoded(result)}
    fields = {}
    if passage is not None:
        from .passage import deliver

        fields, members = deliver(passage, verified, result, record, report)
        bundle.update(members)
    package = locator.package(report, parent.files, bundle, parent.result, handover=record)
    locator.current(support, parent.ctx[0].base)
    return {**result, "meshes": verified["meshes"], **package, **fields}


def study(req, support=None):
    data = changes.recall(req.source, support)
    plan = saddle_plan.plan(
        req.source, data["previous"], data["first"], data["control"], req.design
    )
    if req.run is None:
        return plan
    changes.require(req.run.preview == plan["preview"], "试算条件已变，请先更新建议")
    if plan["issues"] or not req.run.confirmed or not req.run.grip or not req.run.trial:
        raise ValueError("请解决托持阻碍并确认试算范围和外部夹持条件")
    form = (changes.Exercise if support is None else changes.Project).model_validate(
        {"parent": data["parent"], "record": data["record"], "confirmed": True}
    )
    changes.require(attitude.BUSY.acquire(blocking=False), "已有工位复验正在运行，请稍后再试")
    try:
        return rebuild(form, support, plan, req)
    finally:
        attitude.BUSY.release()
