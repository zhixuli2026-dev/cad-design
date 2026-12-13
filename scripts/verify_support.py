"""Verify a local support handoff, without extracting paths or executing supplied scripts."""

import argparse
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from server import axial, brief, stop
from server.boundary import assess, evidence, validate
from server.engine import VERSION, digest, encoded
from server.inspection import read_shape
from server.route import adopted
from server.seat import build_seat, seat_script
from server.seat_check import ORIGIN, measure_seat
from server.section import BASE, analyze
from server.support import confirmed
from server.support_delivery import (
    ALLOWANCE_FORMAT,
    AXIAL_FORMAT,
    BOUNDARY_FORMAT,
    BRIEF_FORMAT,
    FILES,
    FORMAT,
    LEGACY_FORMAT,
    ROUTE_FORMAT,
    STOP_FORMAT,
)


def require(value):
    if not value:
        raise ValueError("交接包缺件、摘要或几何不匹配，停止接手")


def same_result(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same_result(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same_result(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, float):
        return isclose(a, b, rel_tol=0, abs_tol=1e-9)
    return a == b


FORMATS = (
    LEGACY_FORMAT,
    BOUNDARY_FORMAT,
    ROUTE_FORMAT,
    AXIAL_FORMAT,
    STOP_FORMAT,
    BRIEF_FORMAT,
    ALLOWANCE_FORMAT,
    FORMAT,
)


def verify(source, rebuild=False):
    stages = ("baseline", "current")
    expected = (
        {"README.md", "manifest.json"}
        | {f"{s}/limits.json" for s in stages}
        | {f"{s}/{d}/{f}" for s in stages for d in BASE for f in FILES}
    )
    with ZipFile(source) as z:
        require(sum(i.file_size for i in z.infolist()) < 16 * 1024**2)
        require(z.namelist().count("manifest.json") == 1)
        meta = json.loads(z.read("manifest.json"))
        require(meta["format"] in FORMATS)
        version = FORMATS.index(meta["format"]) + 2
        if version >= 3:
            for stage in stages:
                pin = meta["versions"][stage]["boundary"]
                if version >= 9 and meta["versions"][stage]["task"] is not None:
                    require(meta["versions"][stage]["brief"] is not None)
                expected.add(f"{stage}/boundary.json")
                if version >= 7 and meta["versions"][stage]["brief"] is not None:
                    require(meta["versions"][stage]["stop"] is not None)
                    expected.add(f"{stage}/brief.json")
                if version >= 6 and meta["versions"][stage]["stop"] is not None:
                    require(meta["versions"][stage]["axial"] is not None)
                    expected.update(f"{stage}/{n}" for n in ("guide.step", "pin.step", "stop.json"))
                if version >= 5 and meta["versions"][stage]["axial"] is not None:
                    require(meta["versions"][stage]["route"] is not None)
                    expected.add(f"{stage}/axial.json")
                if version >= 4 and meta["versions"][stage]["route"] is not None:
                    expected.add(f"{stage}/route.json")
                if pin["revision"] != "BOX":
                    expected.add(f"{stage}/head.step")
        require(len(z.namelist()) == len(expected) and set(z.namelist()) == expected)
        data = {k: z.read(k) for k in expected - {"manifest.json"}}
    require(
        meta["engine"] == VERSION and meta["unit"] == "mm" and meta["translation"] == list(ORIGIN)
    )
    require(meta["sha256"] == {k: digest(v) for k, v in data.items()})
    require(
        meta["versions"]["baseline"]["spec"] == BASE and meta["versions"]["baseline"]["dev"] == 0.03
    )
    checks = []
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "seat.step"
        for stage in stages:
            v = meta["versions"][stage]
            spec = v["spec"]
            rows = confirmed(spec, v["dev"], v["locked"])
            require(
                json.loads(data[f"{stage}/limits.json"]) == analyze(spec, v["dev"], v["locked"])
            )
            items = {}
            if version >= 3:
                pin = v["boundary"]
                raw = data.get(f"{stage}/head.step", b"")
                validate(pin, raw)
            for k, s in spec.items():
                prefix = f"{stage}/{k}/"
                r = json.loads(data[prefix + "report.json"])
                path.write_bytes(data[prefix + "design.step"])
                require(
                    r["stepSha256"] == digest(path.read_bytes())
                    and r["nativeSha256"] == digest(data[prefix + "design.sc"])
                )
                script = encoded(seat_script(**s))
                require(
                    script == data[prefix + "profile.json"] and digest(script) == r["scriptSha256"]
                )
                measured = measure_seat(read_shape(path), int(k), s["angle"], s["height"])
                require(measured["ok"] and r["ok"] and r["checks"] == measured["checks"])
                require(
                    r["angle"] == measured["angle"]
                    and r["height"] == measured["height"]
                    and r["diameter"] == int(k)
                )
                require(same_result(r["study"], measured["study"]))
                items[k] = {
                    "id": v["definitions"][k],
                    "step": path.read_bytes(),
                    "shaftZ": measured["study"]["shaftZ"],
                }
                if rebuild and stage == "current":
                    new = build_seat(int(k), **s).report
                    require(
                        new["ok"] and new["angle"] == r["angle"] and new["height"] == r["height"]
                    )
                checks.append((stage, k, r["angle"], r["height"], rows[k]["margin"]))
            if meta["format"] in (BOUNDARY_FORMAT, ROUTE_FORMAT, AXIAL_FORMAT, STOP_FORMAT, FORMAT):
                actual = evidence(assess(pin, raw, items))
                require(same_result(json.loads(data[f"{stage}/boundary.json"]), actual))
                if version >= 4 and v["route"] is not None:
                    result = adopted(
                        v["route"], actual, items["32"], spec["32"]["angle"], v["dev"], v["locked"]
                    )
                    require(same_result(json.loads(data[f"{stage}/route.json"]), result))
                    if version >= 5 and v["axial"] is not None:
                        chain = axial.recover(v["axial"], result)
                        if version < 8:
                            require(all(r["source"] != "project" for r in chain["inputs"]["links"]))
                        require(same_result(json.loads(data[f"{stage}/axial.json"]), chain))
                        if version >= 6 and v["stop"] is not None:
                            concept = stop.recover(v["stop"], result, chain, items)
                            require(
                                same_result(
                                    json.loads(data[f"{stage}/stop.json"]), stop.evidence(concept)
                                )
                            )
                            stop.verify_exchange(
                                concept, {k: data[f"{stage}/{k}.step"] for k in ("guide", "pin")}
                            )
                            if version >= 7 and v["brief"] is not None:
                                record = json.loads(data[f"{stage}/brief.json"])
                                require(v["brief"] == record["digest"])
                                if version < 9:
                                    require("task" not in record)
                                else:
                                    require(v["task"] == record.get("task"))
                                if version < 8:
                                    require("amendment" not in record["context"])
                                scope = (
                                    actual,
                                    items["32"],
                                    spec["32"]["angle"],
                                    v["dev"],
                                    v["locked"],
                                )
                                brief.recover(record, scope, items, result, chain, concept)
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    try:
        for stage, d, angle, h, m in verify(args.source, args.rebuild):
            print(f"{stage} Ø{d} · {angle:g}° · h={h:.2f} mm · 轴高余量 {m * 1000:.3f} μm")
        with ZipFile(args.source) as archive:
            if "current/boundary.json" in archive.namelist():
                report = json.loads(archive.read("current/boundary.json"))
                label = "直上或换座受阻" if report["blocked"] else "仅离散位姿分离"
                print(f"检测头 {report['pin']['revision']} · {label}")
                for k, cfg in report["configs"].items():
                    for pos in cfg["shaft"]:
                        if pos["status"] != "separate":
                            print(f"Ø{k} 抬高 {pos['lift']} mm · 交叠 {pos['volume']} mm³")
            if "current/route.json" in archive.namelist():
                route = json.loads(archive.read("current/route.json"))
                print(
                    f"Ø32 已采用绕让 · 目标 {route['clearance']:g} mm · 公称扫掠复核 · 单程 {route['detour']['length']:g} mm"
                )
                for i, s in enumerate(route["detour"]["segments"], 1):
                    print(f"第 {i} 段 · {s['critical']} · 最小工作间隙 {s['focus']['gap']:.6f} mm")
            if "current/axial.json" in archive.namelist():
                chain = json.loads(archive.read("current/axial.json"))
                print(
                    f"Ø32 折边处 +Y 轴向间隙 {chain['minimum']:g} 至 {chain['maximum']:g} mm · 目标 {chain['target']:g} mm · 仅轴向"
                )
            if "current/stop.json" in archive.namelist():
                concept = json.loads(archive.read("current/stop.json"))
                print(
                    f"S01 止挡预案 · 两件 STEP 已重建核对 · 退销 {concept['spec']['stroke']:g} mm · 安装与驱动待定"
                )
            if "current/brief.json" in archive.namelist():
                record = json.loads(archive.read("current/brief.json"))
                print(
                    f"联合预案 · {len(record['rows'])} 项已复算 · 计算首选 {record['best']} · 实际选择 {record['choice']}"
                )
                if task := record.get("task"):
                    print(
                        f"设计任务 · {task['title']} · 第 {task['version']} 版 · 工位基版 V{task['base']:02d}"
                    )
                original = record.get("impact", {}).get("original")
                if original:
                    print(
                        f"原动作折边 · {original['before']['gap']:g} → {original['after']['gap']:g} mm · 对当前目标余量 {original['remaining']:g} mm"
                    )
                for row in record["context"]["inputs"]["links"]:
                    if row["source"] == "project":
                        print(f"{row['key']} · {row['owner']} · {row['reference']} · 录入值未签署")
    except (BadZipFile, KeyError, ValueError, TypeError, RuntimeError, OSError) as exc:
        raise SystemExit("核验失败，停止接手。请取得完整的原交接包。") from exc


if __name__ == "__main__":
    main()
