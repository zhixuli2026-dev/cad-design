"""Capture an isolated station, two impact notes and a separate range hypothesis."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.engine import digest

from . import metrology_cases as m

HEADERS = m.HEADERS
URL = "/api/practice/takeover"
ROOT = "量测组说先别换头，工艺刚把大轴交线偏差改成 ±32 μm。帮我找依据、查影响，先别改数模。"
LINE = "如果共享的 P01 远端只能到 12.5 mm，哪些读数会受影响？"
HARDWARE = "如果沿用原测头，这两条线还能测吗？"


def upstream(web, kind="common"):
    parent, mount, mech, review = m.upstream(web, kind)
    p, _ = m.opening(web, parent)
    candidate, _ = m.trial(web, p, intent="两批各留 0.2 mm")
    record = m.save(web, m.command(candidate))
    return {"parent": parent, "mount": mount, "mechanical": mech, "review": review, "first": record}


def post(web, key, data):
    return web.post(URL + "/" + key, json=data)


def opening(web, item, note=None, fresh=False):
    payload = {
        "identity": item["ref"]["id"],
        "seal": item["ref"]["seal"],
        "note": note["ref"] if note else None,
        "fresh": fresh,
    }
    r = post(web, "open", payload).raise_for_status().json()
    assert r["data"]["record"]["ref"] == item["ref"]
    return r


def query(item, intent, target=20, line="P01"):
    return {"meter": item["ref"], "target": target, "line": line, "intent": intent}


def ask(web, question):
    reply = post(web, "analyze", question).raise_for_status().json()
    if reply["analysis"]:
        assert reply["analysis"]["report"]["query"] == question
    return reply


def command(reply):
    r = reply["analysis"]
    return {"query": r["report"]["query"], "expected": r["fingerprint"], "operation": str(uuid4())}


def save(web, form):
    r = post(web, "save", form).raise_for_status().json()
    assert not r["replayed"] and r["note"]["form"] == form
    return r["note"]


def download(web, note):
    data = post(web, "handover", note["ref"]).raise_for_status().content
    assert digest(data) == note["sha256"]
    return data


def collect(web, out):
    start = perf_counter()
    seconds = {}

    def mark(k):
        seconds[k] = round(perf_counter() - start, 4)
        print(k, seconds[k], flush=True)

    context = upstream(web)
    first = context["first"]
    mark("parent")
    initial = opening(web, first)
    assert initial["assembly"]["reused"] == []
    mark("cold")
    hot = opening(web, first)
    assert hot["assembly"]["reused"] == [20, 32] and initial["data"] == hot["data"]
    mark("warm")
    result = {k: v for k, v in initial.items() if k != "assembly"}
    result["assembly"] = {k: v for k, v in initial["assembly"].items() if k != "views"}
    result["counts"] = {k: len(v) for k, v in initial["assembly"]["views"].items()}
    records = web.get(URL).raise_for_status().json()
    assert len(records["items"]) == 1 and records["items"][0]["ref"] == first["ref"]
    mark("index")
    cases = {}
    for k, s in [
        ("root", ROOT),
        ("keep", HARDWARE),
        ("line", LINE),
        ("right", "这根轴的交线总偏差变为 ±0.032 mm，保持共角。"),
        ("both", "两批交线总偏差都按 32 微米复核"),
        ("reserve", "两端预留 0.25 mm 可以吗"),
        ("ambiguous", "交线公差变成 32 微米"),
        ("missing", "P01 远端改为 12.5"),
        ("two", "P01 上限 12 mm，P02 下限 6 mm"),
        ("sign", "请直接放行"),
        ("move", "把测头前移 5 mm"),
        ("facts", "为什么定位在这里，有哪些硬点？"),
    ]:
        cases[k] = ask(web, query(first, s, 32 if k == "right" else 20))
        mark(k)
    assert all(
        cases[k]["analysis"] is None for k in ("move", "missing", "ambiguous", "two", "sign")
    )
    assert all(
        cases[k]["analysis"] for k in ("root", "keep", "line", "right", "both", "reserve", "facts")
    )
    assert not opening(web, first)["notes"]
    command_a = command(cases["root"])
    a = save(web, command_a)
    assert post(web, "save", command_a).json()["replayed"]
    b = save(web, command(cases["line"]))
    assert opening(web, first, a)["selected"] == cases["root"]
    assert m.opening(web, context["parent"])[1] == first
    mark("notes")
    changed = cases["line"]["analysis"]["report"]["after"]
    second = m.save(web, m.command(changed, first, note="仅试 P01 远端，保留不足结论。"))
    old = opening(web, first, a)
    assert old["project"]["locked"] and old["selected"] == cases["root"]
    assert post(web, "save", command(cases["root"])).status_code == 409
    assert post(web, "analyze", query(first, ROOT)).status_code == 409
    assert not opening(web, second)["project"]["locked"]
    mark("branch")
    for k, note in (("root", a), ("line", b)):
        (out / (k + ".zip")).write_bytes(download(web, note))
    (out / "second.zip").write_bytes(m.download(web, second))
    mark("files")
    m.h.m.c.emit(
        out,
        "journal.json",
        context
        | {
            "second": second,
            "root": a,
            "line": b,
            "initial": result,
            "cases": cases,
            "list": records,
            "replayed": True,
            "stale": 409,
            "seconds": seconds,
            "warm": hot["assembly"]["reused"],
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    dest = parser.parse_args().out
    dest.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-take-") as tmp,
        isolated(Path(tmp), temporary=True) as opts,
        TestClient(create_app(opts), headers=HEADERS) as web,
    ):
        collect(web, dest)
