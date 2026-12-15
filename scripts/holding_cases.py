"""Exercise a two-batch workpiece hold in an isolated PG and versioned store."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.engine import digest

from . import mounting_cases as m

HEADERS = m.c.pair.HEADERS
URL = "/api/practice/holds/"


def upstream(web, kind="common"):
    mech, review = m.upstream(web, kind)
    initial, _ = m.open_at(web, mech)
    parent = m.save(web, m.command(initial))
    return parent, mech, review


def post(web, path, data):
    return web.post(URL + path, json=data)


def read(web, path, cmd):
    res = post(web, path, cmd).raise_for_status().json()
    proof = res.pop("preview")
    views = proof.pop("views")
    assert set(views) == {"20", "32"}
    for nodes in views.values():
        assert {
            "shaft",
            "base",
            "yoke",
            "frame",
            "anchor0",
            "anchor1",
            "head",
            "seat",
            "jaw",
        } <= nodes.keys()
        assert len(nodes) in (23, 28, 30)
    return proof, res, proof.pop("reused")


def opening(web, source, record=None):
    p, r, _ = read(
        web, "open", {"mount": source["ref"], "identity": record["ref"]["id"] if record else None}
    )
    assert r["parent"]["ref"] == source["ref"]
    assert r["mechanical"]["ref"] == source["form"]["spec"]["mechanism"]
    if record:
        assert r["record"]["ref"] == record["ref"]
    return p, r["record"]


def trial(web, p, base=None, **values):
    spec = p["report"]["spec"] | values
    preview, r, reused = read(web, "preview", {"base": base["ref"] if base else None, "spec": spec})
    assert preview["report"]["spec"] == spec and r["record"] == base
    return preview, reused


def command(p, base=None, note="端面保持、上方防抬，取件前移走桥板。载荷、压痕与防松待复核。"):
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
    reuse = {}

    def mark(key):
        seconds[key] = round(perf_counter() - start, 4)
        print(key, seconds[key], flush=True)

    source, mech, review = upstream(web)
    mark("mount")
    p, none = opening(web, source)
    assert none is None and not p["report"]["issues"]
    mark("opening")
    cmd = command(p)
    a = save(web, cmd)
    assert post(web, "save", cmd).json()["replayed"]
    mark("save")
    tests = {}
    for key, edits, issues in [
        ("short", {"release20": 3}, ["end"]),
        ("tangent", {"release20": 6}, ["margin"]),
        ("margin", {"release20": 6.4}, ["margin"]),
        ("limit", {"release20": 6.5}, []),
        ("secondOnly", {"release32": 3}, ["end"]),
        ("upper", {"bar": "loosen"}, ["bridge"]),
        ("top", {"style": "top"}, ["axial"]),
        ("end", {"style": "end"}, ["lift"]),
        ("tool", {"driver": 14}, ["driver"]),
        ("changed", {"size": 6, "release20": 9, "draw": 7}, []),
    ]:
        trial_p, keep = trial(web, p, a, **edits)
        assert trial_p["report"]["issues"] == issues, (key, trial_p["report"]["issues"])
        tests[key] = trial_p
        reuse[key] = keep
        mark(key)
        if key in ("short", "upper", "tool"):
            assert post(web, "save", command(trial_p, a)).status_code == 409
            mark("blocked-" + key)
    b = save(web, command(tests["changed"], a))
    mark("second")
    assert post(web, "save", command(p, a)).status_code == 409
    old, keep = trial(web, p, b)
    assert old == p
    reuse["back"] = keep
    mark("back")
    c = save(web, command(old, b))
    mark("third")
    before, previous = opening(web, source, a)
    assert before == p and previous["latest"]["id"] == c["ref"]["id"]
    for key, item in [("first", a), ("second", b), ("third", c)]:
        (out / (key + ".zip")).write_bytes(download(web, item))
        mark(key + "-zip")
    assert opening(web, source) == (p, c)
    m.c.emit(
        out,
        "journal.json",
        {
            "parent": source,
            "mechanical": mech,
            "review": review,
            "initial": p,
            "first": a,
            "second": b,
            "third": c,
            "tests": tests,
            "previous": previous,
            "stale": 409,
            "replayed": True,
            "seconds": seconds,
            "reuse": reuse,
        },
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    dest = cli.parse_args().out
    dest.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-hold-") as tmp,
        isolated(Path(tmp), temporary=True) as opts,
        TestClient(create_app(opts), headers=HEADERS) as web,
    ):
        collect(web, dest)
