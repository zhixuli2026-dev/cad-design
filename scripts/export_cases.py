"""Exercise real background exports of two synthetic revisions during a changeover."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from .check_reach import ROOT as PRIOR
from .check_reach import samples
from .check_station import package
from .check_workpiece import load, sha
from .reach_cases import adoption, amend, compare, declare, first, post, revise, send
from .workpiece_cases import emit

URL = "/api/practice/exports"
HEADERS = {"X-Cad-Intent": "local-workbench"}


def prepare(client):
    parts = samples()
    c, s, d = (parts[k] for k in ("C", "shifted", "D"))
    initial = first(client, c)
    bound = post(client, declare(initial), "/reach")
    edited = revise(client, bound)
    proposal = compare(client, edited, s, "L4")
    old = send(client, s, adoption(proposal), "adopt").raise_for_status().json()["record"]
    assert old["control"]["reach"] == 17.2 and old["revision"] == 4
    cmd = amend(compare(client, old, d, "L2"))
    return old, cmd


def change(client, cmd):
    result = send(client, samples()["D"], cmd, "amend").raise_for_status().json()["record"]
    assert result["control"]["reach"] == 6.3 and result["revision"] == 5
    return result


def start(item, previous=None):
    return {"base": item["ref"], "operation": str(uuid4()), "previous": previous}


def check(client, item):
    status = client.get(URL + "/" + item["ref"]["id"]).raise_for_status().json()
    assert status["base"] == item["ref"] and status["design"] == item["fingerprint"]
    return status


def target(status):
    return {"base": status["base"], "id": status["job"]["id"]}


def ticket(status):
    return target(status) | {"sha256": status["job"]["file"]["sha256"]}


def wait(client, item, phases=("ready",), *, deadline=240):
    end = perf_counter() + deadline
    while perf_counter() < end:
        current = check(client, item)
        phase = current["job"]["phase"]
        if phase in phases:
            return current
        assert phase not in ("failed", "cancelled", "ready"), current["job"]
        sleep(0.25)
    raise TimeoutError("Background export did not reach expected state")


def download(client, status):
    reply = client.post(URL + "/download", json=ticket(status)).raise_for_status()
    job = status["job"]
    assert reply.headers["x-cad-export"] == job["id"]
    assert reply.headers["x-cad-record"] == status["base"]["id"]
    assert reply.headers["x-cad-seal"] == status["base"]["seal"]
    assert reply.headers["x-cad-sha256"] == sha(reply.content) == job["file"]["sha256"]
    assert job["file"]["size"] == len(reply.content)
    assert reply.headers["cache-control"] == "no-store"
    return reply.content


def verify(out, key, record):
    expected = load(PRIOR / "independent.json")["archives"][key]
    actual = package(out / (key + ".zip"), record, samples()[key])
    for field in ("jaw", "screw", "parent", "neighborGap"):
        assert actual[field] == expected[field]
    return actual


def collect(client, out):
    a, cmd = prepare(client)
    print("prepared", flush=True)
    events = {}
    init = perf_counter()

    def mark(label):
        events[label] = round(perf_counter() - init, 5)
        print(label, events[label], flush=True)

    request = start(a)
    submission = client.post(URL, json=request).raise_for_status().json()
    mark("accepted")
    assert submission["job"]["id"] == request["operation"]
    assert len(client.get("/api/practice/records").json()["items"]) == 4
    mark("list")
    first_stage = wait(client, a, ("original", "fence", "parts"))
    mark("running")
    assert client.post(URL, json=request).json()["job"]["id"] == request["operation"]
    assert (
        client.post(URL + "/download", json=target(first_stage) | {"sha256": "0" * 64}).status_code
        == 409
    )
    b = change(client, cmd)
    mark("amended")
    during = check(client, a)
    assert during["latest"]["id"] == b["ref"]["id"] and check(client, b)["job"] is None
    second = client.post(URL, json=start(b)).raise_for_status().json()
    mark("nextAccepted")
    assert second["job"]["id"] != request["operation"]
    watch = {"shifted": [], "D": []}
    end = perf_counter() + 360
    while perf_counter() < end:
        phases = []
        for key, item in (("shifted", a), ("D", b)):
            x = check(client, item)
            phase = x["job"]["phase"]
            assert phase not in ("failed", "cancelled"), x["job"]
            if not watch[key] or phase != watch[key][-1]["phase"]:
                watch[key].append({"t": round(perf_counter() - init, 5), "phase": phase})
                print(key, phase, flush=True)
            phases.append(phase)
        if phases == ["ready", "ready"]:
            break
        sleep(0.2)
    else:
        raise TimeoutError("queue did not finish")
    mark("bothReady")
    statuses = [check(client, item) for item in (a, b)]
    assert all(x["latest"]["id"] == b["ref"]["id"] for x in statuses)
    wrong = ticket(statuses[0]) | {"base": b["ref"]}
    assert client.post(URL + "/download", json=wrong).status_code == 409
    assert client.post(URL, json=request | {"base": b["ref"]}).status_code == 409
    for key, status in zip(("shifted", "D"), statuses, strict=True):
        (out / (key + ".zip")).write_bytes(download(client, status))
        mark("download" + key)
    index = client.get(URL).raise_for_status().json()
    assert [i["ref"] for i in index["items"]] == [b["ref"], a["ref"]]
    assert [v["revision"] for v in (a, b)] == [4, 5]
    checks = {k: verify(out, k, item) for k, item in (("shifted", a), ("D", b))}
    return {
        "versions": [a, b],
        "status": statuses,
        "seconds": events,
        "watch": watch,
        "during": during,
        "refusedBeforeReady": 409,
        "refusedMixed": 409,
        "refusedReuse": 409,
        "history": index,
        "archives": checks,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    dest = parser.parse_args().out
    dest.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-export-run-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=HEADERS) as client,
    ):
        trace = collect(client, dest)
    emit(dest, "journal.json", trace)
