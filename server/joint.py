"""Provenance, fresh geometry verification and project-bound joint archives."""

from . import carrier, chain, reviews
from .engine import digest, encoded
from .incoming import inspect_part
from .joint_model import build
from .joint_plan import Verify, solve
from .projects import Conflict

FORMAT = "cad-design/mount-joint-1"


def calculate(support, req, *, historical=False, with_context=False):
    if not req.confirmed:
        raise ValueError("需先确认开孔、加宽及底部装配许可")
    b = req.basis
    parent, _, ctx = chain.calculate(
        support, b.parent.request, historical=historical, with_context=True
    )
    if parent["receipt"] != b.parent.receipt:
        raise Conflict("原尺寸链回执不符，请从正式结果重新进入")
    if parent["state"] != "pass":
        raise ValueError("须先通过原工位尺寸链和测量核查")
    pose, raw, seat, state, fixed, spec = ctx
    layout = solve(b, pose.x)
    if layout["digest"] != req.preview:
        raise Conflict("条件或许可与分析时不一致，请重新分析")
    if layout["blocked"]:
        raise ValueError("开孔条件或许可不满足，不能生成连接")
    files = build(spec["values"], parent["plan"]["face"], layout)
    spec["joint"] = {**layout, "depth": float(b.depth), "radial": float(b.radial)}
    result = inspect_part(
        pose, raw, seat, state, chain=(spec, files["carrier.step"], files["base.step"]), fixed=fixed
    )
    files["F2.step"] = result["fastener"]
    proof = result["proof"]
    missing = [k for k, check in proof["certificates"].items() if not check["safe"]]
    missing.extend("ray-" + r["code"] for r in proof["rays"] if r["status"] != "clear")
    failed = []
    for key in layout["misses"]:
        # An upper bound exceeding the requirement cannot prove a physical failure.
        (missing if key == "turn" else failed).append(key)
    with support.connect() as db:
        head = reviews.head(db)
    if head != pose.base and not historical:
        raise Conflict("工位已变更，原方案只能按历史复核")
    data = {
        "format": FORMAT,
        "engine": parent["engine"],
        "request": req.model_dump(mode="json"),
        "source": parent,
        "layout": layout,
        "proof": proof,
        "failed": failed,
        "unproven": missing,
        "state": "fail" if failed else "review" if missing else "pass",
        "pending": [
            "fixture",
            "threads",
            "preload",
            "strength",
            "machining",
            "otherAxes",
            "headJoint",
            "fullBase",
            "installation",
            "metrology",
            "travel",
        ],
    }
    data["receipt"] = digest(encoded(data))
    if with_context:
        return data, ctx, files
    return data, head, result["meshes"], files


def study(support, req):
    data, head, meshes, _ = calculate(support, req)
    return {**data, "head": head, "meshes": meshes}


def package(support, form):
    data, _, _, files = calculate(support, form.request)
    if data["receipt"] != form.receipt:
        raise Conflict("连接核查回执不符")
    if data["state"] != "pass":
        raise ValueError("连接未通过，不能导出")
    files["review.json"] = encoded(data)
    origin = form.request.basis.parent.request.basis.parent.request.review
    return carrier.register(
        support, data, files, origin.id, data["source"]["source"]["pose"]["base"]
    )


def reopen(support, raw):
    previous, ref = carrier.registered(support, raw, FORMAT)
    req = Verify.model_validate(previous["request"])
    if req.basis.parent.request.basis.parent.request.review.id != ref:
        raise Conflict("原项目评估与登记不符")
    data, head, meshes, _ = calculate(support, req, historical=True)
    if data != previous or data["state"] != "pass":
        raise Conflict("连接方案不再能按原始工位复现")
    return {**data, "head": head, "meshes": meshes}
