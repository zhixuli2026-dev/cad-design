"""Exercise the handoff from reviews, retaining every result needed to reproduce the decisions."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.shaft import example

from . import batch_cases as pair
from .workpiece_cases import emit

URL = "/api/practice/mechanisms"
NOTE = "按原评审保留量程待办，核查两套支承换型及止挡装卸。"


def parent(web, base=None, *, split=False, reverse=False, text=None, **kw):
    raw = pair.files()
    brief = text or pair.TEXT
    if split:
        raw[0] = example(20, "revision")
        brief = ["测 L4，左端定位", pair.TEXT[1]]
    if reverse:
        raw = raw[::-1]
        brief = brief[::-1]
    q = pair.query(raw, brief, **kw)
    return pair.save(web, raw, pair.command(pair.plan(web, raw, q), base))


def send(web, path, data):
    return web.post(URL + "/" + path, json=data, timeout=240)


def spec(review, values=None, mode="separate", tool=13):
    return {"review": review["ref"], "drives": values or {}, "mode": mode, "tool": tool}


def opening(web, review, record=None):
    return (
        send(
            web,
            "open",
            {"review": review["ref"], "identity": record["ref"]["id"] if record else None},
        )
        .raise_for_status()
        .json()
    )


def preview(web, q):
    result = send(web, "preview", q).raise_for_status().json()
    assert result["report"]["spec"] == q
    return compact(result)


def compact(data):
    assert len(data["views"]) == 2 and all(
        item["shaft"] and item["meshes"]["jaw"] for item in data["views"]
    )
    return {name: data[name] for name in ("report", "fingerprint")}


def command(proof, base=None, note=NOTE):
    return {
        "operation": str(uuid4()),
        "spec": proof["report"]["spec"],
        "expected": proof["fingerprint"],
        "note": note,
        "base": base["ref"] if base else None,
    }


def save(web, cmd):
    payload = send(web, "save", cmd).raise_for_status().json()
    assert not payload["replayed"] and payload["record"]["form"] == cmd
    return payload["record"]


def get(web, record):
    return send(web, "handover", record["ref"]).raise_for_status().content


def collect(web, out):
    t = perf_counter()
    seconds = {}

    def mark(k):
        seconds[k] = round(perf_counter() - t, 4)
        print(k, seconds[k], flush=True)

    original = parent(web, declined=True)
    mark("review")
    initial = opening(web, original)
    assert initial["record"] is None
    first = compact(initial["preview"])
    mark("default")
    assert first["report"]["head"]["range"]["status"] == "declined"
    a = save(web, command(first))
    mark("saved")
    blocked = preview(web, spec(original, mode="together"))
    assert blocked["report"]["mechanical"] == "blocked"
    assert send(web, "save", command(blocked, a)).status_code == 409
    mark("conflict")
    limit = preview(web, spec(original, mode="together", tool=11.5))
    assert limit["report"]["states"][0]["checks"]["tools"]["gap"] == 0.5
    mark("limit")
    altered = preview(web, spec(original, {"common": 7}))
    cmd = command(altered, a, "共用外伸试改到 7 mm，复核两套轴向余量。")
    b = save(web, cmd)
    mark("changed")
    assert send(web, "save", cmd).json()["replayed"]
    assert send(web, "save", cmd | {"operation": str(uuid4())}).status_code == 409
    before = opening(web, original, a)
    assert before["record"]["latest"]["id"] == b["ref"]["id"]
    assert compact(before["preview"]) == first
    reset = preview(web, spec(original))
    assert reset == first
    restored = save(web, command(reset, b, "恢复共用外伸 6.675 mm。"))
    mark("restored")
    separate = parent(web, original["ref"], split=True, reverse=True, extension=5.645)
    split = preview(web, spec(separate))
    edited = preview(web, spec(separate, {"20": 16.75, "32": 6.675}))
    assert split["report"]["states"][0] == edited["report"]["states"][0]
    alone = save(web, command(edited))
    assert opening(web, original)["record"] == restored
    mark("separate")
    for name, record in [("first", a), ("second", b), ("third", restored), ("split", alone)]:
        (out / (name + ".zip")).write_bytes(get(web, record))
        mark(name + "-zip")
    emit(
        out,
        "journal.json",
        {
            "first": a,
            "second": b,
            "third": restored,
            "split": alone,
            "previous": before["record"],
            "original": original,
            "replacement": separate,
            "blocked": blocked,
            "limit": limit,
            "separate": split,
            "seconds": seconds,
            "replayed": True,
            "stale": 409,
            "identical": True,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-detail-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=pair.HEADERS) as web,
    ):
        collect(web, out)


if __name__ == "__main__":
    main()
