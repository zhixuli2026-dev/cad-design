"""Check a trusted V0.1 handoff offline. Does not invoke the native CAD executable."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from server.assembly import PLACEMENTS
from server.bracket import normalized_thickness
from server.engine import VERSION, digest
from server.handoff import FORMAT, OBJECTS
from server.inspection import measure, read_shape


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(source, expected=None):
    with ZipFile(source) as archive, TemporaryDirectory(prefix="cad-check-") as tmp:
        entries = archive.infolist()
        names = {item.filename for item in entries}
        require(len(entries) == len(names) <= 14, "条目重复或过多")
        require(sum(item.file_size for item in entries) <= 5_000_000, "超出样件包容量")
        manifest = json.loads(archive.read("manifest.json"))
        require(
            manifest["format"] == FORMAT
            and manifest["unit"] == "mm"
            and manifest["engine"] == VERSION,
            "版本或单位不受支持",
        )
        require(type(manifest["revision"]) is int and manifest["revision"] >= 1, "版本号无效")
        require(manifest["readmeSha256"] == digest(archive.read("README.md")), "交接说明损坏")
        slots = {"bracket": ("single",), "pair": ("left", "right")}[manifest["project"]]
        versions = manifest["versions"]
        require(set(versions) == {"baseline", "current"}, "缺少基线或交付版本")
        require(
            names
            == {"manifest.json", "README.md"}
            | {
                f"{stage}/{slot}/{name}" for stage in versions for slot in slots for name in OBJECTS
            },
            "缺失文件或未知条目",
        )
        measurements = {}
        definitions = {}
        for stage in ["baseline", "current"]:
            require(set(versions[stage]) == set(slots), "实例清单不符")
            values = []
            for slot in slots:
                part = versions[stage][slot]
                require(part["translation"] == list(PLACEMENTS[slot]), "装配原点不符")
                target = normalized_thickness(part["thickness"])
                if stage == "baseline":
                    require(target == 6, "应以 6 mm 为基线")
                body = {name: archive.read(f"{stage}/{slot}/{name}") for name in OBJECTS}
                hashes = {name: digest(data) for name, data in body.items()}
                require(hashes == part["sha256"], "文件摘要与清单不符")
                key = part["definition"]
                require(
                    re.fullmatch("[0-9a-f]{32}", key)
                    and definitions.setdefault(key, hashes) == hashes,
                    "定义编号与内容冲突",
                )
                record = json.loads(body["report.json"])
                require(
                    record["nativeSha256"] == hashes["design.sc"]
                    and record["stepSha256"] == hashes["design.step"],
                    "文件与校核报告不匹配",
                )
                require(
                    record["ok"]
                    and all(record["checks"].values())
                    and record["checks"]["history"]
                    and record["driver"] == f"{target:g} mm",
                    "原校核不合格",
                )
                # Do not extract user-controlled names or execute the embedded native file.
                path = Path(tmp) / "probe.step"
                path.write_bytes(body["design.step"])
                report = measure(read_shape(path), target)
                require(report["ok"], "独立 STEP 量测未通过")
                require(
                    all(
                        report[k] == record[k]
                        for k in ("mountZ", "holes", "samples", "bounds", "requested")
                    ),
                    "实测与报告不符",
                )
                require(abs(record["volume"] - report["volume"]) < 0.001, "体积与报告不符")
                values.append(report["samples"][0])
            measurements[stage] = values
        if expected is not None:
            require(measurements["current"] == list(expected), "交付板厚与指定目标不符")
        return {
            "project": manifest["project"],
            "revision": manifest["revision"],
            "slots": list(slots),
            "thickness_mm": measurements,
        }


def main():
    parser = argparse.ArgumentParser(
        description="在本机复核可信来源的支架交接包，按 single 或 left right 顺序提供目标厚度。"
    )
    parser.add_argument("zip", type=Path)
    parser.add_argument("--expect", type=float, nargs="+")
    args = parser.parse_args()
    try:
        checked = verify(args.zip, args.expect)
    except (OSError, BadZipFile, KeyError, ValueError, TypeError, RuntimeError, OverflowError):
        parser.exit(1, "校核未通过。请核对交接包、几何和目标厚度。\n")
    print(json.dumps(checked, indent=2))


if __name__ == "__main__":
    main()
