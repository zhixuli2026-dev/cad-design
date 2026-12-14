"""Read-only import bridge. The service never opens a client path or parses a new STEP."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from pydantic import BaseModel, ConfigDict, Field

from .engine import digest, encoded

MAX_BYTES = 2 * 1024 * 1024
MAX_REPLY = 8 * 1024 * 1024
TIMEOUT = 24
_slot = BoundedSemaphore(1)


class Placement(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    base: int = Field(gt=0, lt=2**31)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    x: float = Field(ge=-1000, le=1000)
    y: float = Field(ge=-1000, le=1000)
    z: float = Field(ge=-1000, le=1000)
    rx: float = Field(ge=-360, le=360)
    ry: float = Field(ge=-360, le=360)
    rz: float = Field(ge=-360, le=360)


def environment(folder):
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    env.update({key: str(folder) for key in ("TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE")})
    return env


def request_data(placement, seat, station, other=None, comparison=None):
    job = {"pose": placement.model_dump(), "station": station, "seat": digest(seat)}
    if other is not None:
        job.update(comparison=comparison, after=digest(other))
    return job


def launch(root, job):
    (root / "job.json").write_bytes(encoded(job))
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(Path(__file__).with_name("incoming_worker.py").resolve()),
        ],
        cwd=root,
        env=environment(root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=TIMEOUT,
        check=False,
    )
    out = root / "result.json"
    if completed.returncode or not out.is_file() or not 0 < out.stat().st_size <= MAX_REPLY:
        raise ValueError("独立复核未完成或超出资源限制，不能判定")
    data = json.loads(out.read_bytes())
    if "error" in data:
        raise ValueError(data["error"])
    if data["basis"] != digest(encoded(job)):
        raise ValueError("试查依据已改变，不能使用此结果")
    return data


def inspect_boundary(raw, inquiry=None, *, guide=None, shaft=None):
    if not _slot.acquire(blocking=False):
        raise ValueError("已有来件正在复核，请稍后重试")
    try:
        with TemporaryDirectory(prefix="cad-passage-") as folder:
            root = Path(folder).resolve()
            if guide is not None:
                (root / "tool.step").write_bytes(raw)
                return launch(root, {"guide": guide})
            (root / "boundary.step").write_bytes(raw)
            if shaft is not None:
                return launch(root, {"shaft": shaft})
            job = {"datum": digest(raw)} if inquiry is None else {"passage": inquiry}
            return launch(root, job)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("边界核查超时，不能判定") from exc
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("未能读回完整的边界结果") from exc
    finally:
        _slot.release()


def inspect_part(
    placement,
    raw,
    seat,
    station,
    *,
    other=None,
    comparison=None,
    adjustment=None,
    carrier=None,
    chain=None,
    setting=None,
    saddle=None,
    guide=None,
    fixed=(),
):
    attachment = chain or carrier
    specs = (adjustment or (attachment[0] if attachment else {})).get("neighbors", [])
    if (
        len(fixed) != len(specs)
        or len(fixed) > 1
        or any(
            not 0 < len(data) <= MAX_BYTES or digest(data) != item["pose"]["sha256"]
            for data, item in zip(fixed, specs, strict=True)
        )
    ):
        raise ValueError("固定邻件的原件数量、长度或摘要不符")
    if other is not None and not 0 < len(other) <= MAX_BYTES:
        raise ValueError("新件输入不符合单件限制")
    if not 0 < len(raw) <= MAX_BYTES or digest(raw) != placement.sha256:
        raise ValueError("文件为空、过大或摘要已变，请重新选择原件")
    if not _slot.acquire(blocking=False):
        raise ValueError("已有外来件正在复核，请稍后重试")
    try:
        with TemporaryDirectory(prefix="cad-incoming-") as folder:
            root = Path(folder).resolve()
            job = request_data(placement, seat, station, other, comparison)
            if adjustment is not None:
                job["adjustment"] = adjustment
            if carrier is not None:
                spec, step = carrier
                (root / "carrier.step").write_bytes(step)
                job["carrier"] = {**spec, "stepSha": digest(step)}
            if chain is not None:
                spec, mount, base = chain
                (root / "carrier.step").write_bytes(mount)
                (root / "base.step").write_bytes(base)
                job["chain"] = {**spec, "mountSha": digest(mount), "baseSha": digest(base)}
            if setting is not None:
                (root / "block.step").write_bytes(setting)
                job["chain"]["blockSha"] = digest(setting)
            if guide is not None:
                (root / "tool.step").write_bytes(guide["raw"])
                job["chain"]["guide"] = guide["spec"]
            if saddle is not None:
                raw_saddle = saddle["step"]
                (root / "saddle.step").write_bytes(raw_saddle)
                job["chain"].update(saddle=saddle["plan"], saddleSha=digest(raw_saddle))
                if passage := saddle.get("passage"):
                    (root / "boundary.step").write_bytes(passage["raw"])
                    job["chain"]["passage"] = passage["inquiry"]
            if fixed:
                for i, data in enumerate(fixed):
                    (root / f"fixed-{i}.step").write_bytes(data)
            if other is not None:
                (root / "after.step").write_bytes(other)
            (root / "part.step").write_bytes(raw)
            (root / "seat.step").write_bytes(seat)
            data = launch(root, job)
            if guide is not None:
                path = root / "fitted.step"
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or not 0 < path.stat().st_size <= MAX_BYTES
                ):
                    raise ValueError("导向销结果文件未返回")
                data["guideStep"] = path.read_bytes()
            if chain is not None and "joint" in chain[0] and setting is None:
                step = root / "F2.step"
                if (
                    step.is_symlink()
                    or not step.is_file()
                    or not 0 < step.stat().st_size <= MAX_BYTES
                ):
                    raise ValueError("紧固件占位模型不可用")
                data["fastener"] = step.read_bytes()
            return data
    except subprocess.TimeoutExpired as exc:
        raise ValueError("外来件复核超时。请简化几何后重试") from exc
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("外来件复核未完成，工位未改") from exc
    finally:
        _slot.release()
