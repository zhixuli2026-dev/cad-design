"""Isolated SolidCraft executions and independent readback. Only trusted project files enter here."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from .bracket import normalized_thickness, seed_script
from .inspection import display_mesh, measure, read_shape

VERSION = "0.62.0"
geometry_lock = Lock()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(data: object) -> bytes:
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


class EngineError(RuntimeError):
    pass


class InspectionError(EngineError):
    def __init__(self, report):
        self.report = report
        super().__init__("独立复核未通过，已阻止采用")


@dataclass(frozen=True)
class Part:
    native: bytes
    step: bytes
    mesh: dict
    report: dict

    def objects(self) -> dict[str, bytes]:
        return {
            "design.sc": self.native,
            "design.step": self.step,
            "mesh.json": encoded(self.mesh),
            "report.json": encoded(self.report),
        }


@lru_cache(maxsize=1)
def executable() -> str:
    configured = os.environ.get("CAD_SOLIDCRAFT_CLI") or shutil.which("solidcraft-cli")
    if not configured or not Path(configured).is_file():
        raise EngineError("请配置 CAD_SOLIDCRAFT_CLI 指向 SolidCraft 0.62.0")
    program = str(Path(configured).resolve())
    result = subprocess.run([program, "--version"], check=False, capture_output=True, timeout=12)
    if result.stdout.decode().strip() != f"solidcraft-cli {VERSION}":
        raise EngineError("此样件只验证过 SolidCraft 0.62.0")
    return program


def invoke(folder: Path, *args: str):
    # A CAD subprocess does not need storage, database or model credentials.
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "LANG", "LD_LIBRARY_PATH"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR"):
        env[key] = str(folder)
    try:
        result = subprocess.run(
            [executable(), *args],
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise EngineError("CAD 运算超时，原版本未变更") from exc
    if result.returncode:
        # Do not expose paths / script material in a public error.
        raise EngineError(f"SolidCraft {args[0]} 未成功，原版未改动。退出码 {result.returncode}")


def inspect_saved(folder: Path, requested: float) -> Part:
    """Always measure an export from a newly opened native revision."""
    invoke(folder, "run", "part.sc", "--out", "part.step", "--quiet")
    invoke(folder, "script", "part.sc", "--out", "history.json")
    commands = json.loads((folder / "history.json").read_bytes())["commands"]
    params = {
        p["name"]: p["expression"]
        for c in commands
        if c["command"] == "parameters.add"
        for p in [c["params"]]
    }
    features = [c["params"]["feature"] for c in commands if c["command"] == "timeline.add"]
    live_sketch = any(
        row.get("feature", {}).get("type") == "sketch"
        and any(
            d.get("expression") == "base_thickness"
            for d in row.get("params", [])
            if isinstance(d, dict)
        )
        for row in (cmd["params"] for cmd in commands)
    )
    live_cut = any(f.get("operation") == "cut" and f["extent"].get("through_all") for f in features)
    native = (folder / "part.sc").read_bytes()
    step = (folder / "part.step").read_bytes()
    with geometry_lock:
        shape = read_shape(folder / "part.step")
        report = measure(shape, requested)
        report["checks"]["history"] = "base_thickness" in params and live_sketch and bool(live_cut)
        report["ok"] = all(report["checks"].values())
        report.update(
            nativeSha256=digest(native),
            stepSha256=digest(step),
            driver=params.get("base_thickness"),
            featureCount=len(features),
            engine=VERSION,
        )
        if not report["ok"]:
            raise InspectionError(report)
        mesh = display_mesh(shape)
    return Part(native, step, mesh, report)


def rebuild(parent: bytes | None = None, thickness: float = 6.0) -> Part:
    """The first revision creates a real model. Every later one edits its own parent .sc."""
    target = normalized_thickness(thickness)
    with TemporaryDirectory(prefix="cad-part-") as tmp:
        directory = Path(tmp)
        if parent is None:
            if target != 6:
                raise ValueError("初始样件必须为 6 mm")
            (directory / "seed.json").write_bytes(encoded(seed_script()))
            args = ["seed.json"]
        else:
            (directory / "source.sc").write_bytes(parent)
            args = ["source.sc", "--param", f"base_thickness={target:g} mm"]
        invoke(directory, "run", *args, "--quiet", "--save", "part.sc")
        return inspect_saved(directory, target)
