"""Verify a local support handoff, without extracting paths or executing supplied scripts."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from server.engine import VERSION, digest, encoded
from server.inspection import read_shape
from server.seat import build_seat, seat_script
from server.seat_check import ORIGIN, measure_seat
from server.section import BASE, analyze
from server.support import confirmed
from server.support_delivery import FILES, FORMAT


def require(value):
    if not value:
        raise ValueError("交接包缺件、摘要或几何不匹配，停止接手")


def verify(source, rebuild=False):
    stages = ("baseline", "current")
    expected = (
        {"README.md", "manifest.json"}
        | {f"{s}/limits.json" for s in stages}
        | {f"{s}/{d}/{f}" for s in stages for d in BASE for f in FILES}
    )
    with ZipFile(source) as z:
        require(len(z.namelist()) == len(expected) and set(z.namelist()) == expected)
        require(sum(i.file_size for i in z.infolist()) < 16 * 1024**2)
        data = {k: z.read(k) for k in expected}
    meta = json.loads(data.pop("manifest.json"))
    require(
        meta["format"] == FORMAT
        and meta["engine"] == VERSION
        and meta["unit"] == "mm"
        and meta["translation"] == list(ORIGIN)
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
                require(r["study"] == measured["study"])
                if rebuild and stage == "current":
                    new = build_seat(int(k), **s).report
                    require(
                        new["ok"] and new["angle"] == r["angle"] and new["height"] == r["height"]
                    )
                checks.append((stage, k, r["angle"], r["height"], rows[k]["margin"]))
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    try:
        for stage, d, angle, h, m in verify(args.source, args.rebuild):
            print(f"{stage} Ø{d} · {angle:g}° · h={h:.2f} mm · 轴高余量 {m * 1000:.3f} μm")
    except (BadZipFile, KeyError, ValueError, TypeError, RuntimeError, OSError) as exc:
        raise SystemExit("核验失败，停止接手。请取得完整的原交接包。") from exc


if __name__ == "__main__":
    main()
