"""Observe exports while an operator adopts a new stop position in an isolated service."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server import retainer
from server.api import create_app

from .check_reach import ROOT, load, samples
from .check_station import package as audit_package
from .reach_cases import URL, adoption, amend, compare, declare, first, post, revise, send
from .time_station_export import measure
from .workpiece_cases import emit, package


def run(api, temp):
    parts = samples()
    c, m, d = (parts[k] for k in ("C", "shifted", "D"))
    expected = load(ROOT / "independent.json")["archives"]
    original = first(api, c)
    locked = post(api, declare(original), "/reach")
    edited = revise(api, locked)
    holding = adoption(compare(api, edited, m, "L4"))
    previous = send(api, m, holding, "adopt").raise_for_status().json()["record"]
    cmd = amend(compare(api, previous, d, "L2"))
    assert previous["revision"] == 4 and previous["control"]["reach"] == 17.2
    events = {}
    real = retainer.generate
    started = Event()
    begin = perf_counter()

    def observed(job):
        # Signal only. No artificial delay, early return or replacement output.
        assert job.expected == previous["fingerprint"]
        events["generationStarted"] = perf_counter() - begin
        started.set()
        return real(job)

    def exporting():
        buf = package(api, previous)
        events["oldReturned"] = perf_counter() - begin
        return buf

    with patch.object(retainer, "generate", observed), ThreadPoolExecutor(1) as pool:
        pending = pool.submit(exporting)
        if not started.wait(90):
            pending.result()
            raise AssertionError("No generation after revision verification")
        events["listRequested"] = perf_counter() - begin
        assert api.get(URL).raise_for_status().json()["items"][0]["ref"] == previous["ref"]
        events["listReturned"] = perf_counter() - begin
        events["amendRequested"] = perf_counter() - begin
        next_item = send(api, d, cmd, "amend").raise_for_status().json()["record"]
        events["amendReturned"] = perf_counter() - begin
        buf = pending.result()
    assert next_item["base"] == previous["ref"] and next_item["revision"] == 5
    assert next_item["control"]["reach"] == 6.3 and next_item["control"]["scope"] == "hard"
    assert api.get(URL + "/" + previous["ref"]["id"]).json() == previous
    assert api.get(URL).json()["items"][0]["ref"] == next_item["ref"]
    assert events["amendRequested"] < events["oldReturned"]

    def audit(key, item, blob):
        p = temp / (key + ".zip")
        p.write_bytes(blob)
        info = audit_package(p, item, parts[key])
        fields = ("jaw", "screw", "parent", "neighborGap")
        assert all(info[k] == expected[key][k] for k in fields)
        return {
            "revision": item["revision"],
            "reach": item["control"]["reach"],
            "design": item["fingerprint"],
            **{k: info[k] for k in fields},
        }

    old = audit("shifted", previous, buf)
    mismatch = {
        "base": previous["ref"],
        "job": {"request": next_item["report"]["request"], "expected": next_item["fingerprint"]},
    }
    rejected = api.post(URL + "/generate", json=mismatch)
    assert rejected.status_code == 409
    runs = []
    for _ in range(2):
        data, seconds = measure(api, next_item)
        runs.append({**audit("D", next_item, data), "seconds": seconds})
    assert len(api.get(URL).json()["items"]) == 5
    return {
        "overlapSeconds": {k: round(v, 5) for k, v in events.items()},
        "old": old,
        "changed": runs,
        "mixedParent": rejected.status_code,
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("out", type=Path)
    out = args.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-reach-time-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers={"X-Cad-Intent": "local-workbench"}) as client,
    ):
        evidence = run(client, Path(tmp))
    print(evidence["overlapSeconds"], [row["seconds"] for row in evidence["changed"]])
    emit(out, "timing.json", evidence)
