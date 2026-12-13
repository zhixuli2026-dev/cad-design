"""Exercise the editable files from a trusted bracket package without a live server."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from dev import find_cli
from scripts.verify_handoff import require, verify
from server.bracket import seed_script
from server.engine import InspectionError, encoded, inspect_saved, invoke, rebuild


def reopen(data, target):
    with TemporaryDirectory(prefix="cad-reopen-") as directory:
        path = Path(directory)
        (path / "part.sc").write_bytes(data)
        return inspect_saved(path, target)


def negative(depth):
    with TemporaryDirectory(prefix="cad-counterexample-") as directory:
        path = Path(directory)
        (path / "original.json").write_bytes(encoded(seed_script(legacy=True)))
        invoke(path, "run", "original.json", "--save", "old.sc", "--quiet")
        invoke(
            path,
            "run",
            "old.sc",
            "--param",
            f"thickness={depth} mm",
            "--save",
            "part.sc",
            "--quiet",
        )
        try:
            inspect_saved(path, depth)
        except InspectionError as failure:
            result = failure.report
            require(result["samples"] == [6] * 3 and not result["ok"], "未能重现错误驱动")
            require(
                all(h["through"] == (depth == 8) for h in result["holes"]), "反例孔贯通状态不符"
            )
            return result
        raise ValueError("只改切深的反例被错误接受")


def run(path):
    find_cli()
    info = verify(path, [8])
    require(info["project"] == "bracket", "需要单支架的 8 mm 交接包")
    with ZipFile(path) as archive:
        six = archive.read("baseline/single/design.sc")
        eight = archive.read("current/single/design.sc")
    result = [("baseline", reopen(six, 6).report), ("adopted", reopen(eight, 8).report)]
    for size in [7, 9, 4, 12, 6.75]:
        # All branches start from the exact same unmodified bytes.
        part = rebuild(eight, size)
        require(part.report["samples"] == [size] * 3 and part.report["ok"], "独立改型失败")
        result.append((f"branch_from_8_to_{size}", part.report))
    restored = reopen(six, 6)
    require(restored.native == six, "原版已改变")
    result.append(("restored", restored.report))
    result.extend([(f"legacy_depth_{n}", negative(n)) for n in [8, 4]])
    for name, report in result:
        holes = report["holes"]
        yield {
            "case": name,
            "accepted": report["ok"],
            "requested_mm": report["requested"],
            "samples_mm": "|".join(map(str, report["samples"])),
            "mount_z_mm": "|".join(map(str, report["mountZ"])),
            "hole_1_xy_mm": "|".join(map(str, holes[0]["center"])),
            "hole_2_xy_mm": "|".join(map(str, holes[1]["center"])),
            "diameters_mm": "|".join(str(h["diameter"]) for h in holes),
            "depths_mm": "|".join(str(h["depth"]) for h in holes),
            "open_count": sum(h["through"] for h in holes),
            "clear_rays": sum(h["clearRays"] for h in holes),
            "volume_mm3": report["volume"],
            "driver_found": report["checks"]["history"],
            "native_sha256": report["nativeSha256"],
            "step_sha256": report["stepSha256"],
        }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(
        description="仅用于自行生成的可信支架交接包。会用 SolidCraft 读取并重建原生文件。"
    )
    cli.add_argument("--trusted-package", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    rows = list(run(args.trusted_package))
    with args.output.open("x", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} cases checked")
