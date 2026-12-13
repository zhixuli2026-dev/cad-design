"""Trusted local support exports. No executable content from a package is evaluated."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import stop
from .boundary import evidence, read_release
from .engine import VERSION, digest, encoded
from .seat import seat_script
from .seat_check import ORIGIN
from .section import BASE, analyze

LEGACY_FORMAT = "cad-design/0.2-support"
BOUNDARY_FORMAT = "cad-design/0.3-support"
ROUTE_FORMAT = "cad-design/0.4-support"
AXIAL_FORMAT = "cad-design/0.5-support"
STOP_FORMAT = "cad-design/0.6-support"
BRIEF_FORMAT = "cad-design/0.7-support"
ALLOWANCE_FORMAT = "cad-design/0.8-support"
FORMAT = "cad-design/0.9-support"
FILES = ("design.sc", "design.step", "report.json", "profile.json")
GUIDE = """## 设计依据与交接范围

公开合成委托 blueprint24 与 RULE-0006 规定 Y 为轴向，Y=0 检测截面，Z 向上。工件直径各 ±0.10 mm。
目标轴高 60±0.10 mm，接触横距 5.50 至 12.00 mm，半角 ±0.020°，交线高步距 0.01 mm。
刚性、自重、正圆、双斜面对称。交线偏差已经包含重复装入。工件与头、基座均受保护。

两种座按批次停机互换，同一时间只安装一件。优先保留合格件和共用刀具。共角不满足时须先解除共角限制才可分角。
固定一件 V 座无法同时满足两个直径的轴高。校准式调节座可备选，未提供校准与锁紧能力。
本次同时换掉整个座，避免可换斜面垫片引入另一层装配误差。初拟钢坯铣削、精磨安装面和两斜面，槽底留退刀空隙。
重量通过两条接触线传到基座。承压、磨损、材料牌号和热处理按实际载荷与寿命选定后复核。

以下尺寸属于演练假设。零件坐标轴与总装同向，原点平移 (0,14,30) mm。底面贴合 Z=30。
两个 Ø6.6 通孔在总装 X=±23、Y=0，仅作为紧固通道。紧固件与精定位键尚未设计，不能用间隙孔保证复装精度。
轴向止挡、抗转、夹紧、装卸抓手、识别错装的件号及互锁待确认。机械组负责换型，量测组负责检测头与判废，控制组负责互锁。

轴长 72 mm、底座和检测头均为合成边界。检测头以同阶段 boundary.json 内采用版为准。
report.json 记录制件时针对旧方盒的部件试验，里面的头部间隙不能作为总装结论。
H01 的局部 (x,y,z) 放到总装 (25−y,x,60+z)，单位 mm。BOX 是早期工作区沿用的总装方盒。
装卸受阻时只记录上游边界，不能按该路径作业。即使离散位姿分离，连续运动仍待核。
boundary.json 保留直上路径的离散检查。若含 route.json，Ø32 已采用其 detour 分段平移并沿原路装回。
逐段检查名义轴件对头、座、基座的扫掠，首次离座和最后落座允许与座从接触过渡。
目标净空为本演练输入。转折点为相对落座的 [ΔY, ΔZ]，单位 mm。抓具、管线与动态余量均待验证。
若含 axial.json，按总装 +Y 从轴端到折边核对上提时的功能间隙。缺少该文件表示未采用轴向结论。
中心定位计入半个长度偏差，直接定位 +Y 端面不再计入长度。只查折边处，未核完整三维动态公差。
若含 brief.json，路径、端面尺寸链和止挡在同一次预案中采用。choice 为实际选项，best 为按偏好排序的首选，rows 保留同版对照。
若含 task，名称、版本、工位基版及任务摘要绑定已采用的条件和试算。未采用任务与其他任务的内容不在包内。
若含 impact，按 context.amendment 保留原始条件和变更。original 只比较同一原动作通过折边的轴向极限。项目条件未核验签署。
若含 stop.json，S01 为 +Y 端面定位的几何预案。guide.step 和 pin.step 使用各自局部坐标，按 parts.translation 平移到总装。
先沿 +Y 退销，再完成四段取轴。回装逆序，落座后才伸销。定位公差沿用 axial.json 的 locate 环，仅计一次。
底脚两孔为接口提案，基座未开孔。驱动、紧固、互锁、刚度与重复精度尚无依据。不要把几何预案作为现场指令。
obstacle 是单独的干涉反例，默认工位不含它。
轴件和紧固件移开后，座升高 4 mm 再沿 −Y 抽出。换座只测离散位姿。整机连续运动、真实接口、工艺能力与检测节拍待检。
几何更改、边界或偏差变更均使旧结果失效。未满足项不能按合格件发布。

## 接手

baseline 为 V01，current 为本次采用版。各规格目录有原生 .sc、STEP、几何复核和 SolidCraft 重建脚本。
manifest.json 保留驱动和摘要。更改夹角与交线高后，由本项目生成新的二维轮廓再重建，不能把这两个值当作 .sc 内的自由参数。
在匹配的源码环境执行 python -m scripts.verify_support 包路径 --rebuild。不要执行来源不明的设计脚本。
"""


def package(store, revision, versions, states):
    data = {}
    meta = {
        "format": FORMAT,
        "engine": VERSION,
        "revision": revision,
        "translation": ORIGIN,
        "unit": "mm",
        "versions": {},
    }
    note = [
        f"# 两规格工位 · 已采用 V{revision:02d}",
        "",
        "| 状态 | 工艺偏差 | 共角锁定 | 轴件 | 内夹角 | 交线高 | 轴高极值 mm |",
        "|---|---|---|---|---|---|---|",
    ]
    status = []
    for stage, version in versions.items():
        boundary = evidence(states[stage]["boundary"])
        route = states[stage]["route"]
        if route:
            data[f"{stage}/route.json"] = encoded(route)
            status.append(
                f"{stage} Ø32 已采用绕让，首抬 {route['lift']:g} mm，向 −Y 让位 {route['offset']:g} mm，再抬至 +64 mm 后回中。直上仍受阻。"
            )
        chain = states[stage]["axial"]
        if chain:
            data[f"{stage}/axial.json"] = encoded(chain)
            datum = "中心" if chain["inputs"]["datum"] == "center" else "+Y 端面"
            status.append(
                f"{stage} Ø32 轴向{datum}定位 · 折边处间隙 {chain['minimum']:g} 至 {chain['maximum']:g} mm · 仅本尺寸链。"
            )
            for term in chain["inputs"]["links"]:
                if term["source"] == "project":
                    status.append(
                        f"{stage} 项目输入 {term['key']} · {term['low']:g} 至 {term['high']:g} mm · {term['owner']} · {term['reference']}。"
                    )
        brief = states[stage]["brief"]
        if brief:
            data[f"{stage}/brief.json"] = encoded(brief)
            status.append(
                f"{stage} 联合预案来自 V{brief['context']['base']:02d}，选择 {brief['choice']}，计算首选 {brief['best']}。"
            )
            if task := brief.get("task"):
                status.append(
                    f"{stage} 采用任务 {task['title']} 第 {task['version']} 版，工位基版 V{task['base']:02d}。"
                )
            if original := brief.get("impact", {}).get("original"):
                status.append(
                    f"{stage} 原动作让位 {original['offset']:g} mm，折边极限 {original['before']['gap']:g} → {original['after']['gap']:g} mm，对新目标余量 {original['remaining']:g} mm。"
                )
        concept = states[stage]["stop"]
        if concept:
            data[f"{stage}/stop.json"] = encoded(stop.evidence(concept))
            for key, raw in stop.exchange(concept).items():
                data[f"{stage}/{key}.step"] = raw
            status.append(
                f"{stage} Ø32 端面止挡预案 · 先退销 {concept['spec']['stroke']:g} mm · 安装和驱动待确认。"
            )
        pin = boundary["pin"]
        raw = read_release(pin)
        if raw:
            data[f"{stage}/head.step"] = raw
        data[f"{stage}/boundary.json"] = encoded(boundary)
        status.append(
            f"{stage} 检测头 {pin['revision']} · 直上与换座 · "
            + (
                "装卸受阻，禁止按原路径放行"
                if boundary["blocked"]
                else "已查位姿分离，连续路径待检"
            )
        )
        spec = version["spec"]
        dev = version["dev"]
        locked = version["locked"]
        study = analyze(spec, dev, locked)
        meta["versions"][stage] = {
            "brief": version.get("brief", {}).get("digest"),
            "task": version.get("brief", {}).get("task"),
            "stop": version.get("stop"),
            "axial": version.get("axial"),
            "route": version.get("route"),
            "boundary": pin,
            "lastHeadAdoption": version.get("headReview"),
            "spec": spec,
            "dev": dev,
            "locked": locked,
            "definitions": {k: v["id"] for k, v in version["parts"].items()},
        }
        data[f"{stage}/limits.json"] = encoded(study)
        for k in BASE:
            prefix = f"{stage}/{k}/"
            for name in FILES[:-1]:
                data[prefix + name] = store.get("support", version["parts"][k], name)
            data[prefix + "profile.json"] = encoded(seat_script(**spec[k]))
            r = study["current"][k]
            note.append(
                f"| {stage} | ±{dev:.3f} | {'是' if locked else '否'} | Ø{k} | {r['angle']}° | {r['height']:.2f} | {r['zMin']:.6f} 至 {r['zMax']:.6f} |"
            )
    note.extend(["", *status])
    data["README.md"] = ("\n".join(note) + "\n\n" + GUIDE).encode()
    meta["sha256"] = {k: digest(v) for k, v in data.items()}
    data["manifest.json"] = encoded(meta)
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, body in sorted(data.items()):
            archive.writestr(ZipInfo(name), body, compress_type=ZIP_DEFLATED)
    return output.getvalue()
