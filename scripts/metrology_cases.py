"""Start at saved M12 hardware, issue range requests and compare downloaded editions."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.engine import digest

from . import holding_cases as h

HEADERS = h.HEADERS
URL = "/api/practice/metrology/"


def upstream(web, kind="common"):
    mount, mech, review = h.upstream(web, kind)
    initial, _ = h.opening(web, mount)
    if kind == "right":
        initial, _ = h.trial(web, initial, step32=True)
    return h.save(web, h.command(initial)), mount, mech, review


def post(web, key, data):
    return web.post(URL + key, json=data)


def opening(web, parent, record=None):
    response = (
        post(
            web,
            "open",
            {"hold": parent["ref"], "identity": record["ref"]["id"] if record else None},
        )
        .raise_for_status()
        .json()
    )
    assert response["parent"]["ref"] == parent["ref"]
    return response["preview"], response["record"]


def trial(web, p, base=None, intent="", **changes):
    spec = p["report"]["spec"] | changes
    response = (
        post(
            web, "preview", {"spec": spec, "base": base["ref"] if base else None, "intent": intent}
        )
        .raise_for_status()
        .json()
    )
    assert response["record"] == base
    return response["preview"], response["advice"]


def command(p, base=None, note="协调两条测线，原测头位置保持。请量测组确认方法、精度和判废依据。"):
    return {
        "operation": str(uuid4()),
        "base": base["ref"] if base else None,
        "spec": p["report"]["spec"],
        "expected": p["fingerprint"],
        "note": note,
    }


def save(web, cmd):
    reply = post(web, "save", cmd).raise_for_status().json()
    assert not reply["replayed"] and reply["record"]["form"] == cmd
    return reply["record"]


def download(web, rec):
    data = post(web, "handover", rec["ref"]).raise_for_status().content
    assert digest(data) == rec["sha256"]
    return data


def collect(web, out):
    start = perf_counter()
    seconds = {}

    def mark(key):
        seconds[key] = round(perf_counter() - start, 4)
        print(key, seconds[key], flush=True)

    parent, mount, mech, review = upstream(web)
    mark("holding")
    p, none = opening(web, parent)
    assert none is None and not p["report"]["distanceOnly"]
    mark("opening")
    cmd = command(p, note="保留原上限不够用的分析，请复核传感器选型。")
    a = save(web, cmd)
    assert post(web, "save", cmd).json()["replayed"]
    mark("save")
    samples = {}
    for code, line in [
        ("nominal", "试名义量程"),
        ("shift", "只平移量程"),
        ("one", "P01 远端改到 12.5 mm"),
        ("height", "大轴交线总偏差 ±32 μm"),
        ("range", "按两批反求量程"),
        ("reserve", "两批各留 0.2 mm"),
        ("move", "测头前移 5 mm"),
        ("missing", "改到 12.5"),
        ("sign", "直接放行"),
    ]:
        proof, advice = trial(web, p, a, line)
        samples[code] = {"intent": line, "advice": advice, "proof": proof}
        mark(code)
    for code, num in [("outside", 12.644012), ("edge", 12.644014), ("clear", 12.644016)]:
        proof, adv = trial(web, p, a, p01={"near": 3, "far": num}, p02={"near": 6, "far": 12.645})
        samples[code] = {"proof": proof, "advice": adv}
        mark(code)
    for name in ("move", "missing", "sign"):
        assert samples[name]["proof"] == p
    changed = samples["reserve"]["proof"]
    assert changed["report"]["distanceOnly"]
    b = save(web, command(changed, a))
    mark("second")
    assert post(web, "save", command(p, a)).status_code == 409
    old, _ = trial(web, changed, b, "恢复上游条件")
    assert p == old
    c = save(web, command(old, b))
    mark("third")
    same, previous = opening(web, parent, a)
    assert same == p and previous["latest"]["id"] == c["ref"]["id"]
    for key, item in [("first", a), ("second", b), ("third", c)]:
        (out / (key + ".zip")).write_bytes(download(web, item))
        mark(key + "-zip")
    assert opening(web, parent) == (p, c)
    h.m.c.emit(
        out,
        "journal.json",
        {
            "parent": parent,
            "mount": mount,
            "mechanical": mech,
            "review": review,
            "initial": p,
            "first": a,
            "second": b,
            "third": c,
            "tests": samples,
            "previous": previous,
            "stale": 409,
            "replayed": True,
            "seconds": seconds,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    dest = parser.parse_args().out
    dest.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-meter-") as tmp,
        isolated(Path(tmp), temporary=True) as opts,
        TestClient(create_app(opts), headers=HEADERS) as web,
    ):
        collect(web, dest)
