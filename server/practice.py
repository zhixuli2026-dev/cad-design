"""Closed synthetic design exercise. No project, bucket, model call or client CAD input."""

import base64
import json
import re
from io import BytesIO
from pathlib import Path
from threading import Lock
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import Field

from . import base_model, carrier_model, chain_plan, joint_model, joint_plan, reviews
from .engine import VERSION, digest, encoded
from .incoming import Placement, inspect_part
from .projects import Conflict

ROOT = Path(__file__).with_name("lessons")
FILES = ("seat.step", "head.step", "neighbor.step", "task.json", "workcell.json", "previews.json")
SOURCE = "1cfd60d38e6b757c2ca15b7a5ee11d16dca3d6e7727cf4724286b1c02172db7f"
FORMAT = "cad-design/practice-M12-1"
BUSY = Lock()
INTENTS = {
    "read": "只检查装入",
    "tool": "保持孔距，只换短工具",
    "light": "允许换短工具，尽量减料",
}


class Ask(chain_plan.Input):
    source: str = Field(pattern=reviews.HEX)
    instruction: str = Field(min_length=1, max_length=90)


class Check(Ask):
    preview: str = Field(pattern=reviews.HEX)
    pitch: int = Field(strict=True, ge=19, le=22)
    driver: int = Field(strict=True)
    confirmed: bool = Field(strict=True)
    expected: str | None = Field(default=None, pattern=reviews.HEX)


def load(source):
    if source != SOURCE:
        raise Conflict("练习来源已变，请重新进入工作台")
    try:
        files = {key: (ROOT / key).read_bytes() for key in FILES}
    except OSError as exc:
        raise Conflict("练习原件不可用") from exc
    if digest(encoded({name: digest(data) for name, data in files.items()})) != SOURCE:
        raise Conflict("原件或任务单已变，不能继续")
    return json.loads(files["task.json"]), files


def stack(task):
    basis = joint_plan.Basis.model_validate(task["basis"])
    parent = basis.parent.request
    plan = chain_plan.solve(parent.basis, task["pose"]["x"])
    if plan["digest"] != parent.preview or basis.parent.receipt != task["original"]["chain"]:
        raise Conflict("练习尺寸链依据已失效")
    return plan


def start():
    task, files = load(SOURCE)
    plan = stack(task)
    return {
        "source": SOURCE,
        "original": task["original"],
        "intents": INTENTS,
        "rays": task["rays"],
        "values": plan["proposal"],
        "mount": plan["inputs"]["mount"],
        "meshes": json.loads(files["workcell.json"]),
        **json.loads(files["previews.json"]),
    }


def intent(text):
    # No partial matches. An extra clause may withdraw an apparent permission.
    text = re.sub(r"\s+", "", text).replace(",", "，").removesuffix("。")
    for prefix in ("双测点不动，", "保留两个测点，", "保持双测点，"):
        text = text.removeprefix(prefix)
    if text in ("只检查装入", "只查装入", "只检查能否装入", "检查装入", "不改件，只检查装入"):
        return "read"
    text = text.removeprefix("检查装入，")
    if re.fullmatch(r"(?:(?:保持孔距|孔距不变)，)?只(?:允许)?换短工具", text):
        return "tool"
    if re.fullmatch(r"允许换短工具，(?:尽量减料|尽量减重|允许缩小孔距)", text):
        return "light"
    raise ValueError("无法确认授权。测点、现场净深和转角限值锁定，请选择下方一种委托再分析。")


def option(task, pitch, driver):
    b = joint_plan.Basis.model_validate({**task["basis"], "pitch": str(pitch)})
    return joint_plan.solve(b, task["pose"]["x"], driver=driver)


def propose(req, task):
    mode = intent(req.instruction)
    values = stack(task)["proposal"]
    rows = []
    for pitch in range(22, 18, -1) if mode == "light" else [22]:
        for length in [16] if mode == "read" else [16, 13]:
            layout = option(task, pitch, length)
            if layout["blocked"]:
                raise Conflict("候选违反原始孔组或开孔许可")
            saved = (
                (task["original"]["layout"]["span"] - layout["span"])
                * values["wall"]
                * (46 + values["toe"])
            )
            rows.append(
                {
                    **{
                        k: layout[k]
                        for k in (
                            "pitch",
                            "span",
                            "axis",
                            "fit",
                            "play",
                            "room",
                            "misses",
                            "digest",
                        )
                    },
                    "driver": length,
                    "saved": round(saved, 6),
                }
            )
    eligible = [r for r in rows if not r["misses"]]
    best = min(eligible, key=lambda r: (-r["saved"], r["play"])) if eligible else None
    data = {"source": SOURCE, "mode": mode, "rows": rows, "suggested": best}
    return {**data, "preview": digest(encoded(data))}


def plan(req):
    return propose(req, load(req.source)[0])


def check(req, *, with_context=False):
    task, files = load(req.source)
    p = propose(req, task)
    if req.preview != p["preview"]:
        raise Conflict("委托或来源已变，请重新分析")
    if not req.confirmed or p["mode"] == "read":
        raise ValueError("本次未授权重建")
    row = next((r for r in p["rows"] if (r["pitch"], r["driver"]) == (req.pitch, req.driver)), None)
    if row is None:
        raise ValueError("工具或孔距超出本次委托")
    if not BUSY.acquire(blocking=False):
        raise Conflict("上一项几何复核仍在运行，完成后可再试")
    try:
        return rebuild(req, task, files, row, p["mode"], with_context=with_context)
    finally:
        BUSY.release()


def complete(proof, *, parent):
    # Missing evidence is not clearance. This fixed station has one +Z retrieval leg.
    obstacles = {"seat", "shaft", "leg-0", "neighbor"}
    keys = {"carrier-" + k for k in obstacles}
    if parent:
        keys |= {"head-" + k for k in obstacles}
        keys |= {"base-head", "base-leg-0", "base-neighbor", "land-shaft"}
        cases = proof["cases"]
        if [c["name"] for c in cases] != ["nominal", "seat", "bearing", "outside"]:
            return False
    else:
        keys |= {f"driver{i}-" + k for i in (0, 1) for k in obstacles | {"head"}}
        cases = [proof]
    return keys == proof["certificates"].keys() and all(
        [r["code"] for r in c["rays"]] == ["P01", "P02"] for c in cases
    )


def rebuild(req, task, files, row, mode, *, with_context=False):
    plan = stack(task)
    value = plan["proposal"]
    pose = Placement.model_validate(task["pose"])
    basis = task["basis"]
    state = task["station"]
    spec = {
        "values": value,
        "inputs": plan["inputs"],
        "neighbors": task["neighbors"],
        "target": state["target"],
        "rays": task["rays"],
    }

    def verify(plate, base):
        return inspect_part(
            pose,
            files["head.step"],
            files["seat.step"],
            state,
            chain=(spec, plate, base),
            fixed=[files["neighbor.step"]],
        )

    _, plate = carrier_model.build(value["wall"], value["toe"])
    _, base = base_model.build_base(value["extra"])
    parent = verify(plate, base)["proof"]
    if (
        value["limits"]
        or value["reserveMiss"]
        or not complete(parent, parent=True)
        or not all(c["safe"] for c in parent["certificates"].values())
        or not all(
            len(case["rays"]) == 2 and all(r["status"] == "pass" for r in case["rays"])
            for case in parent["cases"]
        )
    ):
        raise Conflict("原尺寸链或测量通道复核未通过")
    layout = option(task, req.pitch, req.driver)
    parts = joint_model.build(value, plan["face"], layout)
    spec["joint"] = {**layout, "depth": float(basis["depth"]), "radial": float(basis["radial"])}
    result = verify(parts["carrier.step"], parts["base.step"])
    proof = result["proof"]
    if not complete(proof, parent=False):
        raise Conflict("连接核查缺少测点或边界证据")
    pending = [k for k, c in proof["certificates"].items() if not c["safe"]]
    pending.extend(r["code"] for r in proof["rays"] if r["status"] != "clear")
    if "turn" in layout["misses"]:
        pending.append("turn")
    failed = [k for k in layout["misses"] if k != "turn"]
    if [p["origin"] for p in proof["positions"]] != [
        [layout["axis"], y, 20] for y in (-req.pitch / 2, req.pitch / 2)
    ] or any(
        p["floor"]["status"] != "separate" or p["floor"]["exactGap"] < 0.5 - 1e-6
        for p in proof["positions"]
    ):
        failed.append("floor")
    saved = round(task["original"]["volume"] - proof["plateVolume"], 6)
    if abs(saved - row["saved"]) > 1e-5:
        raise Conflict("重建体积与减料估算不一致")
    report = {
        "format": FORMAT,
        "version": VERSION,
        "source": SOURCE,
        "mode": mode,
        "instruction": INTENTS[mode],
        "choice": row,
        "values": value,
        "chain": parent,
        "layout": layout,
        "proof": proof,
        "saved": saved,
        "state": "fail" if failed else "review" if pending else "pass",
        "failed": failed,
        "unproven": pending,
        "pending": [
            "driverAvailability",
            "torque",
            "threads",
            "strength",
            "preload",
            "fabrication",
            "metrology",
            "otherAxes",
            "completeStation",
        ],
    }
    receipt = digest(encoded(report))
    if req.expected is not None and (req.expected != receipt or report["state"] != "pass"):
        raise Conflict("本次结果与原包不一致，不能恢复")
    if with_context:
        context = (
            pose,
            files["head.step"],
            files["seat.step"],
            state,
            [files["neighbor.step"]],
            spec,
        )
        return {**report, "receipt": receipt}, context, parts
    response = {**report, "receipt": receipt, "meshes": result["meshes"]}
    if report["state"] == "pass":
        parts["F2.step"] = result["fastener"]
        parts["task.json"] = files["task.json"]
        parts["review.json"] = encoded({**report, "receipt": receipt})
        parts["manifest.json"] = encoded({k: digest(v) for k, v in parts.items()})
        buf = BytesIO()
        with ZipFile(buf, "w", ZIP_DEFLATED) as z:
            for name, raw in parts.items():
                z.writestr(name, raw)
        response["archive"] = base64.b64encode(buf.getvalue()).decode("ascii")
        response["sha256"] = digest(buf.getvalue())
    return response
