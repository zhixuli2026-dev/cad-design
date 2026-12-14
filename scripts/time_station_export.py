"""Time the real first-edition export in an isolated service with synthetic inputs."""

import argparse
import itertools
from contextlib import ExitStack
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server import fence_check, fence_model, retainer_check, retainer_model, retainer_records
from server.api import create_app

from .check_station import ROOT, load
from .check_station import package as audit_package
from .station_cases import BRIEF, approval, design, edit, send
from .workpiece_cases import emit, package

STAGES = (
    (retainer_records, "verify"),
    (fence_model, "build"),
    (fence_check, "prove"),
    (retainer_model, "jaw"),
    (retainer_model, "screw"),
    (retainer_check, "prove"),
)


def measure(api, edition):
    # One client and one export per context. Every measured call executes the
    # original function. Fail if the stages overlap or a stage is skipped.
    parts = {}

    def timed(label, fn):
        @wraps(fn)
        def invoke(*args, **kwargs):
            assert label not in parts
            start = perf_counter()
            result = fn(*args, **kwargs)
            parts[label] = (start, perf_counter())
            return result

        return invoke

    with ExitStack() as context:
        for module, key in STAGES:
            label = f"{module.__name__.split('.')[-1]}.{key}"
            context.enter_context(patch.object(module, key, timed(label, getattr(module, key))))
        start = perf_counter()
        data = package(api, edition)
        total = perf_counter() - start
    intervals = sorted(parts.values())
    assert len(parts) == len(STAGES)
    assert all(t[1] <= u[0] for t, u in itertools.pairwise(intervals))
    times = {label: end - begin for label, (begin, end) in parts.items()}
    times["other"] = total - sum(times.values())
    times["total"] = total
    return data, {k: round(v, 5) for k, v in times.items()}


def collect():
    find_cli()
    raw = (ROOT / "C.step").read_bytes()
    known = load(ROOT / "chain.json")
    reference = load(ROOT / "independent.json")["archives"]["C"]
    samples = []
    with (
        TemporaryDirectory(prefix="cad-station-time-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers={"X-Cad-Intent": "local-workbench"}) as api,
    ):
        initial = design(api, raw)["report"]
        proof = design(api, raw, BRIEF, edit(initial, "L4", reach=17.2))
        assert proof == known["cases"]["final"]
        edition = send(api, raw, approval(proof), "create").raise_for_status().json()["record"]
        assert edition["report"] == known["versions"][0]["report"]
        for i in range(3):
            data, seconds = measure(api, edition)
            archive = Path(tmp) / f"export-{i}.zip"
            archive.write_bytes(data)
            doc = audit_package(archive, edition, raw)
            assert all(
                doc[key] == reference[key] for key in ("jaw", "screw", "parent", "neighborGap")
            )
            print(seconds, flush=True)
            samples.append(
                {
                    "seconds": seconds,
                    "jaw": doc["jaw"],
                    "screw": doc["screw"],
                    "parent": doc["parent"],
                }
            )
    return {"design": proof["fingerprint"], "runs": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    emit(out, "timing.json", collect())
