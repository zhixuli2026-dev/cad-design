"""Measure check and download on four real synthetic exports, without altering return values."""

import argparse
from contextlib import ExitStack
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server import part_files, part_list, retainer_records, shaft
from server.api import create_app

from . import parts_cases as cases


def timed(web, board, name, receipt=None):
    timings = {}

    def watch(stack, target, method, key):
        original = getattr(target, method)
        samples = timings[key] = []

        @wraps(original)
        def call(*args, **kwargs):
            start = perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                samples.append(round(perf_counter() - start, 6))

        stack.enter_context(patch.object(target, method, call))

    with ExitStack() as stack:
        watch(stack, part_list, "snapshot", "snapshot")
        watch(stack, retainer_records, "material", "record")
        watch(stack, shaft, "inspect", "source")
        watch(stack, retainer_records, "calculate", "calculate")
        watch(stack, type(web.app.state.projects.store), "read_export", "readExport")
        watch(stack, part_files, "verify", "model")
        watch(stack, part_files.fence_check, "prove", "blankWithinModel")
        watch(stack, part_files.retainer_check, "prove", "fixedWithinModel")
        t = perf_counter()
        if receipt:
            cases.handover(web, receipt)
            proof = receipt
        else:
            proof = cases.study(web, board, check=name != "preview")
        elapsed = round(perf_counter() - t, 6)
    for key, samples in timings.items():
        if key == "snapshot":
            expected = 1 if name == "preview" else 2
        elif key in ("record", "readExport"):
            expected = 0 if name == "preview" else 4
        elif name != "check":
            expected = 0
        else:
            expected = 2 if key == "source" else 4
        assert len(samples) == expected, (key, len(samples))
    assert proof["report"]["complete"] == (name != "preview")
    print(name, elapsed, flush=True)
    return proof, {
        "name": name,
        "seconds": elapsed,
        "callsSeconds": timings,
        "receipt": proof["fingerprint"],
    }


def measure(web):
    old, board = cases.install(web)
    items = [item for _, item in cases.tasks(old, board)]
    cases.submit(web, items)
    for item in items:
        cases.jobs.wait(web, item, deadline=420)
    _, preview = timed(web, board, "preview")
    result, check = timed(web, board, "check")
    again, repeat = timed(web, board, "repeat")
    assert result == again
    cases.check_lines(result, [["changed", "same", "changed"], ["same"] * 3])
    _, download = timed(web, board, "download", result)
    assert len(web.get(cases.jobs.URL).json()["items"]) == 4
    return {"case": "C-E", "packages": 4, "measurements": [preview, check, repeat, download]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-part-timing-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=cases.jobs.HEADERS) as web,
    ):
        data = measure(web)
    cases.emit(out, "timing.json", data)


if __name__ == "__main__":
    main()
