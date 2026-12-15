"""Portable, read-only parts evidence. Fixed paths, no embedded models or storage coordinates."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from fastapi import Response

from .engine import digest, encoded
from .part_list import Query, build
from .projects import Conflict

NAMES = {"jaw": "成品止挡 × 1", "screw": "螺钉 × 2", "fence": "原挡块 → 止挡（加工阶段，不另计）"}
PLANS = {
    "keep": "拟沿用",
    "adjust": "拟调整",
    "move": "拟换位",
    "defer": "暂缓",
    "initial": "无前版",
    "independent": "独立设计",
    "blocked": "受阻",
}
RESULTS = {
    "same": "模型与位置相同",
    "changed": "尺寸与实体改变",
    "moved": "模型相同，位置改变",
    "unknown": "资料待补",
    "defer": "暂缓，无新工位",
    "initial": "仅核对本版",
    "blocked": "受阻",
    "independent": "独立设计，另行决定",
    "review": "文件有差异，需复核",
}
STATES = {
    "missing": "未出件",
    "verified": "原件与实包已核对",
    "blocked": "受阻",
    "source": "原件或依据不可用",
    "unavailable": "出件对象不可读",
    "invalid": "出件文件核对失败",
    "receipt": "凭据异常",
    "failed": "出件失败",
    "cancelled": "已取消",
}


def describe(label, item):
    if not item:
        return [label + "　无对应工位"]
    ref = item["ref"]
    tool = item["setup"]
    data = [
        label
        + f"　第 {item['revision']} 版　{item['title']}　{item['land']} / {item['datum']}　{STATES.get(item['state'], '出件进行中')}",
        f"  工位 {ref['id']}　系列 {item['series']}　当前最新第 {item['latest']['revision']} 版",
        f"  工件 SHA-256 {item['source']}",
        f"  外伸 {item['reach']}　定位面 Y {item['datumY']}　中点 Y {item['location']['midY']}　定位余量 {item['location']['slack']}",
        f"  螺钉轴线 XY {item['axes']}　杆长 {tool['length']}　套筒 Ø{tool['diameter']}　装卸 {tool['drive']}",
        "  设计依据　" + item["reason"],
    ]
    c = item["control"]
    if c:
        data.append(
            "  "
            + ("项目硬点" if c["scope"] == "hard" else "优先保留")
            + f"　{c['reach']}　{c['reason']}"
        )
    job = item["job"]
    if job:
        data.append(f"  任务 {job['id']}　尝试 {job['attempt']}　{job['phase']}")
        if job["file"]:
            data.append("  交付 SHA-256 " + job["file"]["sha256"])
    if item["evidence"]:
        for name, model in item["evidence"]["parts"].items():
            data.append(f"  {name}.step　{model['step']}")
    return data


def text_report(receipt):
    r = receipt["report"]
    rows = [
        "M12 工装改动清单　总装坐标系 · mm",
        f"{r['title']}　第 {r['revision']} 版　" + r["query"]["base"]["id"],
        "换件或设计依据　" + r["reason"],
        "两侧交付已核对" if r["complete"] else "资料不全。没有双侧证据的项不得据此确认沿用。",
        "数量按每项布置列示。同一工位换位时先核对共用件，不能直接累加。",
        "原挡块是止挡的加工阶段。返修余量、材料、热处理、螺纹、实物状态与计量能力待现场核实。",
        "本清单不批准加工或采购。最新状态请在工作台重新核对。",
    ]
    if goal := r.get("objective"):
        rows.extend(
            [
                "本次定位委托　" + r["instruction"],
                f"工位 {goal['owner']} · {goal['land']} 定位余量 ≥ {goal['minimum']} mm　外伸 {goal['reach']} mm　工位 {goal['protected']} 保持原挡",
                f"中点 Y 区间 {goal['allowedY']} mm　最坏测线 {goal['worst']['ray']} 边距 {goal['worst']['distance']} mm",
            ]
        )
    if entry := r.get("comparison"):
        old = entry["basis"]
        motion = "保留原挡" if entry["result"] == "keep" else "重新调整"
        rows.extend(
            [
                f"参考分工第 {old['revision']} 版　{old['source']['id']}　{old['source']['seal']}",
                f"当时定位余量要求 ≥ {old['minimum']} mm　实得 {old['achieved']} mm　外伸 {old['before']} → {old['after']} mm",
                f"本次原位余量 {entry['atCurrent']} mm　{motion}　参考的是已采用设计，实物待核",
            ]
        )
    for s in r["stations"]:
        rows += ["", f"{s['owner'] or '单项或未落实'} · {s['target']}"]
        for line in s["lines"]:
            rows.append(
                "  "
                + NAMES[line["part"]]
                + "　"
                + PLANS[line["plan"]]
                + "　"
                + RESULTS[line["result"]]
            )
        rows += describe("原版", s["before"]) + describe("本版", s["after"])
    rows += [
        "",
        "完整依据及逐项坐标见 parts.json。请按 sha256.txt 检查两个文件。",
        "核对摘要　" + receipt["fingerprint"],
    ]
    return ("\n".join(rows) + "\n").encode("utf-8-sig")


def download(projects, form):
    q = Query(kind=form.kind, base=form.base)
    receipt = build(projects, q, check=True)
    if receipt["fingerprint"] != form.expected:
        raise Conflict("核对结果已变化，请先刷新清单，确认后再导出")
    joined = BytesIO()
    items = {"change-list.txt": text_report(receipt), "parts.json": encoded(receipt)}
    items["sha256.txt"] = "".join(f"{digest(v)}  {k}\n" for k, v in items.items()).encode()
    with ZipFile(joined, "w") as archive:
        for name, body in items.items():
            archive.writestr(ZipInfo(name), body, compress_type=ZIP_DEFLATED)
    data = joined.getvalue()
    suffix = "checked" if receipt["report"]["complete"] else "partial"
    filename = f"m12-{str(form.base.id)[:8]}-parts-{suffix}.zip"
    return Response(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Cad-Parts": form.expected,
            "X-Cad-Sha256": digest(data),
            "Cache-Control": "no-store",
        },
    )
