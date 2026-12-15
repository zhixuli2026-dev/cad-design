"""An isolated M12 transfer including alternative locators, tooling and a mid-stroke clash."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.engine import digest

from . import mechanism_cases as c

URL = "/api/practice/mounts/"


def upstream(web, kind="common"):
    options = {
        "common": {"declined": True},
        "split": {"split": True, "reverse": True, "extension": 5.645},
        "mixed": {
            "text": ["测 L1，右端定位", "测 L2，左端定位"],
            "oneStop": False,
            "extension": 5.645,
        },
        "right": {
            "text": ["测 L1，右端定位", "测 L2，右端定位"],
            "oneStop": True,
            "pitch": 21,
            "extension": 5.645,
        },
    }
    original = c.parent(web, **options[kind])
    p = c.compact(c.opening(web, original)["preview"])
    return c.save(web, c.command(p)), original


def post(web, path, data):
    return web.post(URL + path, json=data)


def read(web, path, request):
    answer = post(web, path, request).raise_for_status().json()
    p = answer["preview"]
    assert set(p.pop("views")) == {"20", "32"}
    items = p.pop("items")
    assert len(items) in (13, 14) and all(
        key in items for key in ("yoke", "shoe0", "driver3", "bolt2")
    )
    return p, answer["record"], answer["parent"]


def open_at(web, parent, edition=None):
    result, record, up = read(
        web,
        "open",
        {"mechanism": parent["ref"], "identity": edition["ref"]["id"] if edition else None},
    )
    assert up["ref"] == parent["ref"] and up["sha256"] == result["report"]["sourceSha256"]
    if edition:
        assert (
            record["ref"] == edition["ref"] and result["fingerprint"] == edition["form"]["expected"]
        )
    return result, record


def trial(web, p, base=None, **edits):
    spec = p["report"]["spec"] | edits
    test, record, _ = read(web, "preview", {"spec": spec, "base": base["ref"] if base else None})
    assert record == base and test["report"]["spec"] == spec
    return test


def command(p, base=None, note="保留原安装面，复核两批支承换型与压紧，重复性待实测。"):
    return {
        "spec": p["report"]["spec"],
        "base": base["ref"] if base else None,
        "operation": str(uuid4()),
        "expected": p["fingerprint"],
        "note": note,
    }


def save(web, cmd):
    result = post(web, "save", cmd).raise_for_status().json()
    assert not result["replayed"] and result["record"]["form"] == cmd
    return result["record"]


def download(web, item):
    data = post(web, "handover", item["ref"]).raise_for_status().content
    assert digest(data) == item["sha256"]
    return data


def collect(web, out):
    start = perf_counter()
    stamps = {}

    def mark(name):
        stamps[name] = round(perf_counter() - start, 4)
        print(name, stamps[name], flush=True)

    parent, review = upstream(web)
    mark("mechanism")
    first, none = open_at(web, parent)
    assert not none and not first["report"]["issues"]
    mark("open")
    cmd = command(first)
    a = save(web, cmd)
    mark("first")
    assert post(web, "save", cmd).json()["replayed"]
    evidence = {}
    for name, changes, issues in [
        ("low", {"lift": 12}, ["seat"]),
        ("high", {"lift": 20}, ["head"]),
        ("tangent", {"lift": 14}, ["seat"]),
        ("thin", {"lift": 14.4}, ["seat"]),
        ("limit", {"lift": 14.5}, []),
        ("full", {"thickness": 10}, ["head", "work"]),
        ("single", {"locators": "single"}, ["yaw"]),
        ("rounds", {"locators": "rounds"}, ["redundant", "pitch"]),
        ("pitch", {"error": 0.095}, ["pitch"]),
        ("both", {"drive": "paired"}, ["drivers"]),
        ("changed", {"thickness": 6, "lift": 16, "drive": "paired", "handle": 44}, []),
    ]:
        p = trial(web, first, a, **changes)
        assert p["report"]["issues"] == issues, (name, p["report"]["issues"])
        if name in ("low", "rounds", "both"):
            assert post(web, "save", command(p, a)).status_code == 409
        evidence[name] = p
        mark(name)
    b = save(web, command(evidence["changed"], a))
    mark("second")
    stale = post(web, "save", command(first, a)).status_code
    assert stale == 409
    back = trial(web, evidence["changed"], b, thickness=5, drive="sequential", handle=48)
    assert back == first
    last = save(web, command(back, b))
    mark("restored")
    earlier, old = open_at(web, parent, a)
    assert earlier == first and old["latest"]["id"] == last["ref"]["id"]
    for key, item in (("first", a), ("second", b), ("third", last)):
        (out / (key + ".zip")).write_bytes(download(web, item))
        mark(key + "-zip")
    assert open_at(web, parent) == (first, last)
    c.emit(
        out,
        "journal.json",
        {
            "parent": parent,
            "review": review,
            "first": a,
            "second": b,
            "third": last,
            "initial": first,
            "previous": old,
            "tests": evidence,
            "stale": stale,
            "replayed": True,
            "seconds": stamps,
        },
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("out", type=Path)
    dest = args.parse_args().out
    dest.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-mount-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=c.pair.HEADERS) as client,
    ):
        collect(client, dest)
