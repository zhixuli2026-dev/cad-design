"""Controlled package for two exclusive configurations of the same mechanical system."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import batch_plan, fence_check, mechanism, practice, shaft
from .engine import digest, encoded
from .projects import Conflict


def interfaces(pitch):
    task, raw = practice.load(practice.SOURCE)
    items = {k + ".step": raw[k + ".step"] for k in ("head", "neighbor")}
    items["seat-32.step"] = raw["seat.step"]
    for target, label in (
        ("seat-20", "20-seat"),
        ("base", f"{pitch}-base"),
        ("carrier", f"{pitch}-carrier"),
    ):
        filename = "fence-" + label + ".step"
        body = (shaft.ROOT / filename).read_bytes()
        if digest(body) != fence_check.PINS[filename]:
            raise Conflict("装配边界已变")
        items[target + ".step"] = body
    return {"frame/" + name: data for name, data in items.items()}, {
        "base": {"x": -36, "y": -24, "z": 20},
        "carrier": {"rz": 180, "x": 39.75, "y": -13 if pitch == 21 else -14, "z": 30},
        "head": task["pose"],
        "neighbor": task["neighbors"][0]["pose"],
        "seat": {"x": 0, "y": 14, "z": 30},
    }


def pack(form, no, source, body, proof, files):
    raw = batch_plan.Query.model_validate(source["proof"]["report"]["query"])
    fixed, frame = interfaces(raw.pitch)
    files.update(fixed)
    files.update(mechanism.seeds())
    summary = {
        "review": form.spec.review.model_dump(mode="json"),
        **{k: source[k] for k in ("series", "revision", "form", "proof")},
    }
    files["review.json"] = encoded(summary)
    report = proof["report"]
    q = report["spec"]
    head = report["head"]
    meter = head["range"]
    desc = [
        f"M12 机械装配 · 评审第 {source['revision']} 版 · 机械第 {no} 版",
        f"本版编号 {form.operation}。接手事项　{form.note}",
        "仅供机械设计接续，禁止据此放行生产或承诺检测精度。单位 mm，角度 deg。",
        "assembly-20.step 与 assembly-32.step 依次上件，每份只含一个工作位置，不能叠装。两份均为九实体快照。",
        "基座、安装架、检测头与邻件不动。框架件用 frame 的位姿，依次绕固定 X、Y、Z 旋转再平移。省略值为零。",
        "工件按 review.json 的局部中点归零再旋转，移动到各行 nominalCenter。保留自转，靠紧和防离挡仍需另行设计。",
        "先按规格换支承，重力经两接触面传至基座。止挡承受端面靠紧力。底部两螺钉经下唇压向基座，未算抗滑、变形和预紧。",
        "stop-*/blank 为底孔加工阶段，jaw 为成品名义包络。两者随 reach 重建，不能同时装入。每只止挡配两颗同定义的螺钉。",
        "止挡候选为机加工钢件，先建轮廓、铣夹口、做底孔，再核螺纹和磨削基准面。钢种、热处理、牙型、孔深与刀具可达性待工艺确认。",
        "螺纹仅等径圆柱。先预装两螺钉，从外侧滑入，套筒沿下方进退，紧固后撤出工具再上件。拆卸先移件再逆序退回。",
        f"工具 Ø{q['tool']}，操作 {q['mode']}。固定用螺钉，接合长度、扭矩、防松、支承固定与完整换型路径仍待核实。",
        f"量测组未确认。评审为 {head['outcome']}，决定 {meter['status']}，仅试扩远端 {raw.extension:g}，最小量程余量 {meter['currentMargin']:.9f}。",
        "未校验节拍、测量精度、标定和控制互锁。详情与余量见 assembly.json，原件和评审依据见 review.json。",
    ]
    poses = {}
    for row, original, file in zip(
        report["states"],
        source["proof"]["report"]["states"],
        batch_plan.split(raw, body),
        strict=True,
    ):
        d = row["diameter"]
        files[f"shaft-{d}.step"] = file
        joint = row["joint"]
        group = row["group"]
        axial = row["axial"]
        loc = row["checks"]["pilot"]["placement"]
        poses[str(d)] = {
            "stop": "stop-" + group,
            "seat": f"seat-{d}",
            "nominalCenter": [0, axial["position"], axial["poses"][0]["z"]],
            "stopPlacement": loc,
            "screwPositions": [s["xyz"] for s in row["checks"]["installed"]["screws"]],
        }
        desc.append(
            f"Ø{d}　{joint['land']} · {joint['datum']}，止挡 {group} 外伸 {joint['reach']}，中点 Y {axial['position']}，定位余量 {axial['slack']}。"
        )
        if original["source"] != digest(file) or d != original["diameter"]:
            raise Conflict("工件和装配序号不一致")
    files["assembly.json"] = encoded(
        {
            "revision": no,
            "save": form.model_dump(mode="json"),
            "proof": proof,
            "frame": frame,
            "configurations": poses,
        }
    )
    files["readme.txt"] = ("\n".join(desc) + "\n").encode()
    files["sha256.txt"] = "".join(f"{digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 0
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    return out.getvalue()
