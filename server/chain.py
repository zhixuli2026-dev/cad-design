"""Revalidate provenance, approved freedom and interval evidence before issuing a design ZIP."""

from decimal import Decimal

from . import carrier, reviews
from .base_model import base_seed, build_base
from .carrier_model import build, seed_script
from .chain_plan import Verify, solve
from .engine import digest, encoded
from .incoming import Placement, inspect_part
from .projects import Conflict

FORMAT = "cad-design/mount-chain-1"


def conditions(original, offset, inputs):
    prior = original["source"]["request"]
    if prior["direction"] != "+X":
        raise ValueError("本次尺寸链仅支持总装 +X 方向的许可")
    shift = Decimal(str(offset))
    e = Decimal(str(inputs["mount"]))
    if shift - e < 0 or shift + e > Decimal(prior["limit"]):
        raise ValueError("安装偏差超出原评估的移动许可，请核对布置范围")
    dev = prior.get("deviation")
    if dev and (dev["axis"] != "+X" or Decimal(dev["low"]) != -e or Decimal(dev["high"]) != e):
        raise ValueError("已存评估的安装偏差与本次共同偏移不一致，须按原 +X 对称区间核对")


def calculate(support, req, *, historical=False, with_context=False):
    if not req.confirmed:
        raise ValueError("请先核对依据、尺寸链方向和改型权限")
    b = req.basis
    parent = b.parent
    source, materials = carrier.calculate(
        support, parent.request, historical=historical, with_context=True
    )
    if source["receipt"] != parent.receipt:
        raise Conflict("安装件来源回执不符，请重开原评估")
    if not source["nominal"]:
        raise ValueError("请先解决原安装件的公称几何问题")
    seat, state, raw, files, offset = materials
    pose = Placement.model_validate(source["pose"])
    plan = solve(b, pose.x)
    if req.preview != plan["digest"]:
        raise Conflict("输入或工位与预览不符，请重新分析")
    values = plan[req.choice]
    if values is None:
        raise ValueError("没有满足当前许可的对应方案")
    conditions(source, offset, plan["inputs"])
    native, step = build(values["wall"], values["toe"])
    base, base_step = build_base(values["extra"])
    spec = {
        "inputs": plan["inputs"],
        "values": values,
        "neighbors": source["source"]["neighbors"],
        "target": source["source"]["target"],
        "rays": source["geometry"]["rays"],
    }
    result = inspect_part(pose, raw, seat, state, chain=(spec, step, base_step), fixed=files)
    proof = result["proof"]
    failed = list(values["limits"])
    pending = []
    for key in values["reserveMiss"]:
        if key not in failed:
            failed.append("reserve-" + key)
    for key, test in proof["certificates"].items():
        if not test["safe"] and not (key == "carrier-seat" and "seat" in failed):
            pending.append(key)
    for case in proof["cases"]:
        for ray in case["rays"]:
            if ray["status"] != "pass":
                note = "ray-" + ray["code"]
                outcomes = failed if ray["status"] == "fail" else pending
                if note not in outcomes:
                    outcomes.append(note)
    with support.connect() as db:
        head = reviews.head(db)
    if head != pose.base and not historical:
        raise Conflict("工位已变化，请重新评估")
    report = {
        "format": FORMAT,
        "engine": source["engine"],
        "request": req.model_dump(mode="json"),
        "source": {
            "pose": source["pose"],
            "offset": offset,
            "prior": source["source"],
            "seat": source["geometry"]["seat"],
        },
        "plan": plan,
        "proof": proof,
        "failed": failed,
        "unproven": pending,
        "state": "fail" if failed else "review" if pending else "pass",
        "pending": [
            "fastening",
            "fabrication",
            "stiffness",
            "metrology",
            "installation",
            "travel",
            "otherAxes",
            "baseInterfaces",
        ],
    }
    report["receipt"] = digest(encoded(report))
    if with_context:
        return report, head, (pose, raw, seat, state, files, spec)
    return report, head, result["meshes"], (native, step, base, base_step)


def study(support, req):
    report, head, meshes, _ = calculate(support, req)
    return {**report, "head": head, "meshes": meshes}


def package(support, form):
    report, _, _, bodies = calculate(support, form.request)
    if report["receipt"] != form.receipt:
        raise Conflict("方案或核查结论已变，请重新核查")
    if report["state"] != "pass":
        raise ValueError("尺寸链或几何依据未通过，不能导出")
    files = dict(zip(["carrier.sc", "carrier.step", "base.sc", "base.step"], bodies, strict=True))
    files.update(
        {
            "review.json": encoded(report),
            "base-seed.json": encoded(base_seed()),
            "carrier-seed.json": encoded(seed_script()),
        }
    )
    return carrier.register(
        support,
        report,
        files,
        form.request.basis.parent.request.review.id,
        report["source"]["pose"]["base"],
    )


def reopen(support, raw):
    report, review_id = carrier.registered(support, raw, FORMAT)
    req = Verify.model_validate(report["request"])
    if req.basis.parent.request.review.id != review_id:
        raise Conflict("安装件原评估与登记不一致")
    data, head, meshes, _ = calculate(support, req, historical=True)
    if report != data or data["state"] != "pass":
        raise Conflict("原尺寸链不能复现")
    return {**report, "head": head, "meshes": meshes}
