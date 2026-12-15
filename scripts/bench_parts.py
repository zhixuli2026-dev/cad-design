"""Measure the same synthetic studies with independent cold services and immediate rereads."""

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
from server.storage import ObjectUnavailable

from . import parts_cases as cases


def observe(web, board, name, receipt=None):
    calls = {}

    def watch(stack, target, method, key, *, outage=False):
        original = getattr(target, method)
        samples = calls[key] = []

        @wraps(original)
        def call(*args, **kwargs):
            t = perf_counter()
            try:
                if outage and not samples:
                    raise ObjectUnavailable("isolated file offline")
                return original(*args, **kwargs)
            finally:
                samples.append(round(perf_counter() - t, 6))

        stack.enter_context(patch.object(target, method, call))

    with ExitStack() as stack:
        store = type(web.app.state.projects.store)
        for obj, attr in (
            (part_list, "snapshot"),
            (store, "read_review"),
            (retainer_records, "material"),
            (shaft, "inspect"),
            (retainer_records, "calculate"),
            (part_files, "verify"),
        ):
            watch(stack, obj, attr, attr)
        watch(stack, store, "read_export", "read_export", outage=name == "outage")
        t = perf_counter()
        if receipt:
            cases.handover(web, receipt)
            proof = receipt
        else:
            proof = cases.study(web, board, check=name != "preview")
        total = round(perf_counter() - t, 6)
    r = proof["report"]
    sides = [s[k] for s in r["stations"] for k in ("before", "after")]
    states = [x["state"] for x in sides]
    assert r["complete"] == (name not in ("missing", "outage", "preview"))
    if name == "outage":
        assert states == ["unavailable"] + ["verified"] * (len(sides) - 1)
    if name == "missing":
        assert states == ["missing"] * len(sides) or states == ["verified", "missing"]
    expected = (
        sum(bool(x["job"]) and x["job"]["phase"] == "ready" for x in sides)
        if name != "preview"
        else 0
    )
    assert len(calls["read_review"]) == len(calls["read_export"]) == expected
    print(name, total, states, len(calls["inspect"]), len(calls["verify"]), flush=True)
    return proof, {
        "op": name,
        "seconds": total,
        "calls": calls,
        "states": states,
        "receipt": proof["fingerprint"],
    }


def run(settings, key, out):
    def app():
        return TestClient(create_app(settings), headers=cases.jobs.HEADERS)

    with app() as web:
        old, board = cases.install(web, "D" if key == "D" else "E")
        pairs = cases.tasks(old, board)
        items = [item for _, item in pairs]
        if key == "stem":
            prior = items[-1]
            board = cases.reach.revise(web, prior)
            items = [prior, board]
            cases.submit(web, [prior])
            cases.jobs.wait(web, prior, deadline=360)
        _, pending = observe(web, board, "missing")
        todo = items[-1:] if key == "stem" else items
        cases.submit(web, todo)
        for obj in todo:
            cases.jobs.wait(web, obj, deadline=360)
        version = web.app.version
    trials = []
    first = None
    for _ in range(3):
        with app() as web:
            data = []
            for name in ("preview", "cold", "warm", "download", "outage", "restored"):
                proof, timing = observe(web, board, name, first if name == "download" else None)
                data.append(timing)
                if proof["report"]["complete"]:
                    if first is None:
                        first = proof
                    assert proof == first
            trials.append(data)
    results = (
        [["same", "changed", "same"]]
        if key == "stem"
        else [["same"] * 3 if key == "D" else ["changed", "same", "changed"], ["same"] * 3]
    )
    cases.check_lines(first, results)
    parts = [
        {"study": x["fingerprint"], "source": x["source"], "evidence": x["evidence"]}
        for s in first["report"]["stations"]
        for x in (s["before"], s["after"])
    ]
    cases.emit(
        out,
        key + ".json",
        {"version": version, "case": key, "inputs": parts, "missing": pending, "trials": trials},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-list-bench-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
    ):
        for key in ("D", "E", "stem"):
            run(settings, key, args.out)


if __name__ == "__main__":
    main()
