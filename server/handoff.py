"""Export a bounded snapshot. No project credentials, storage locations, or dialogue."""

from __future__ import annotations

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .assembly import PLACEMENTS
from .engine import VERSION, digest, encoded

FORMAT = "cad-design/0.1-bracket"
OBJECTS = ("design.sc", "design.step", "report.json")


def package(store, project, revision, versions):
    content = {}
    manifest = {
        "format": FORMAT,
        "engine": VERSION,
        "project": project,
        "revision": revision,
        "unit": "mm",
        "versions": {},
    }
    note = [
        "# CAD Design 支架交接记录",
        "",
        f"工程 {project} · 已采用 V{revision:02d} · SolidCraft {VERSION} · mm",
        "",
        "两个目录分别保留原始版和所选修订。零件轴向与装配一致，按下表的原点平移。",
        "相同定义编号代表复用同一零件。请按工程、版本和实例名定位使用位置。形状相同不代表共享。",
        "",
        "| 版本 | 实例 | 定义编号 | 原点 XYZ | 板厚 |",
        "|---|---|---|---|---|",
    ]
    for stage, parts in versions.items():
        snapshot = {}
        for slot, part in parts.items():
            report = store.load(project, part)["report"]
            hashes = {}
            for name in OBJECTS:
                data = store.get(project, part, name)
                content[f"{stage}/{slot}/{name}"] = data
                hashes[name] = digest(data)
            position = PLACEMENTS[slot]
            value = report["requested"]
            snapshot[slot] = {
                "definition": part["id"],
                "translation": position,
                "thickness": value,
                "sha256": hashes,
            }
            note.append(f"| {stage} | {slot} | {part['id']} | {position} | {value:g} |")
        manifest["versions"][stage] = snapshot
    note.extend(
        [
            "",
            "## 接手",
            "",
            "- baseline 为原始 V01，current 为选中的已采用版。两个目录均为局部坐标。单件在 single 下，双件按 left、right 区分。每件有原生 design.sc、交换几何 design.step 和独立量测 report.json。",
            "- 目标为修改底板厚度，保留安装面 Z = 0、立板及两个 Ø8 通孔。零件局部孔心为 (25, −15)、(25, −45)。底板向 −Z 变化。",
            "- 在信任来源的前提下用 SolidCraft 0.62.0 打开 design.sc。修改 base_thickness，范围 4 至 12 mm，步距 0.01 mm。每次另存副本，重开并独立复核。",
            "- 在配好依赖的 CAD Design 代码根目录使用 `python -m scripts.verify_handoff 文件路径` 可离线校验哈希和 STEP 几何。清单未签名，核对文件一致性不能证明来源可信。",
            "- 保留条件只覆盖本样件的名义几何。合成拆出检查、装配授权、工艺、公差、载荷与强度不在交付结果中。双件按清单定位，没有原生总装特征树。",
            "",
        ]
    )
    content["README.md"] = "\n".join(note).encode()
    manifest["readmeSha256"] = digest(content["README.md"])
    content["manifest.json"] = encoded(manifest)
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for path, data in sorted(content.items()):
            archive.writestr(ZipInfo(path), data, compress_type=ZIP_DEFLATED)
    return output.getvalue()
