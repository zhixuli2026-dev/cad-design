"""A review with the original head followed by a conditional, independently saved study."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.engine import digest
from server.shaft import example

from .export_cases import HEADERS
from .workpiece_cases import emit

URL = "/api/practice/batches"
TITLE = "两批外圆 · 共用工位"
TEXT = ["测 Ø20 的 L1，左端定位", "测 Ø32 的 L2，左端定位"]


def files():
    return [example(20, "groove"), example(32, "revision")]


def query(raw, terms=TEXT, **kw):
    return {
        "parts": [
            {"sha256": digest(f), "size": len(f), "brief": t, "pick": None, "requiredPitch": None}
            for f, t in zip(raw, terms, strict=True)
        ],
        "oneStop": False,
        "pitch": 22,
        "microns": 30,
        "screen": False,
        "extension": 0,
        "declined": False,
    } | kw


def send(web, raw, payload):
    return web.post(
        URL + ("/save" if "operation" in payload else "/plan"),
        headers={
            "content-type": "application/octet-stream",
            "X-Cad-Placement": json.dumps(payload, ensure_ascii=True, separators=(",", ":")),
        },
        content=b"".join(raw),
        timeout=180,
    )


def plan(web, raw, q):
    res = send(web, raw, q)
    assert res.status_code == 200, (res.status_code, res.text[:132])
    p = res.json()
    assert p["report"]["query"] == q
    assert [v["part"]["sha256"] for v in p["views"]] == [digest(f) for f in raw]
    return {k: p[k] for k in ("report", "fingerprint", "confirm")}


def command(p, base=None):
    return {
        "operation": str(uuid4()),
        "base": base,
        "title": TITLE,
        "query": p["report"]["query"],
        "expected": p["fingerprint"],
        "confirm": p["confirm"],
        "decision": "study",
    }


def save(web, raw, cmd):
    r = send(web, raw, cmd)
    assert r.status_code == 200, (r.status_code, r.text[:146])
    assert not r.json()["replayed"]
    return r.json()["record"]


def read(web, ref):
    return web.get(URL + "/" + ref["id"]).raise_for_status().json()


def original(web, ref):
    return web.post(URL + "/source", json=ref).raise_for_status().content


def handover(web, ref):
    return web.post(URL + "/handover", json=ref, timeout=180).raise_for_status().content


def collect(web, out):
    times = {}
    t = perf_counter()

    def mark(key):
        times[key] = round(perf_counter() - t, 4)
        print(key, times[key], flush=True)

    raw = files()
    q = query(raw)
    p = plan(web, raw, q)
    mark("first")
    dec = p["report"]["decision"]
    assert dec["outcome"] == "range" and dec["shared"] == 6.675
    first = save(web, raw, command(p))
    mark("saved")
    more = dec["range"]["suggestion"]
    assert more == 5.645
    runs = {}
    for name, opts in [
        ("declined", {"declined": True}),
        ("short", {"extension": 5.64401}),
        ("edge", {"extension": 5.644014}),
        ("height", {"microns": 32, "extension": more}),
        ("screen", {"screen": True, "extension": more}),
        ("trial", {"extension": more}),
    ]:
        runs[name] = plan(web, raw, q | opts)
        mark(name)
    trial = runs["trial"]
    assert trial["report"]["decision"]["outcome"] == "conditional"
    cmd = command(trial, first["ref"])
    stale = send(web, raw, cmd | {"expected": p["fingerprint"]})
    assert stale.status_code == 409
    second = save(web, raw, cmd)
    assert send(web, raw, cmd).json()["replayed"]
    mark("second")
    alt = [example(20, "revision"), raw[1]]
    altq = query(alt, ["测 L4，左端定位", TEXT[1]], extension=more)
    changed = plan(web, alt, altq)
    assert changed["report"]["decision"]["stop"] == "separate"
    third = save(web, alt, command(changed, second["ref"]))
    mark("third")
    assert send(web, raw, cmd | {"operation": str(uuid4())}).status_code == 409
    for name, record, pair in [
        ("first", first, raw),
        ("second", second, raw),
        ("third", third, alt),
    ]:
        assert original(web, record["ref"]) == b"".join(pair)
        (out / (name + ".zip")).write_bytes(handover(web, record["ref"]))
    mark("delivery")
    prior = read(web, first["ref"])
    assert prior["latest"]["id"] == third["ref"]["id"]
    emit(
        out,
        "journal.json",
        {
            "first": first,
            "second": second,
            "third": third,
            "prior": prior,
            "studies": runs,
            "seconds": times,
            "replayed": True,
            "stale": 409,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-batch-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=HEADERS) as web,
    ):
        collect(web, out)


if __name__ == "__main__":
    main()
