"""Use only the commissioned handover file as the input to a new, isolated receiver."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.engine import digest

from .workpiece_cases import emit

ROOT = "/api/practice/receipts"
HEADERS = {"X-Cad-Intent": "local-workbench"}
INPUT = Path(__file__).resolve().parents[1] / "docs/evidence/data/v058/transfer/manual.zip"
PIN = "aae1c2d776d22f6951d8664a8541267c939ca9cd010cfba309a8e6dabbd63c79"


def checked(response):
    assert response.status_code == 200, (response.status_code, response.text[:170])
    return response.json()


def upload(web, raw, expected, confirm=None):
    params = {"sha256": expected}
    if confirm:
        params["confirm"] = confirm
    return web.post(
        ROOT + ("/accept" if confirm else "/check"),
        params=params,
        headers={"Content-Type": "application/zip"},
        content=raw,
    )


def post(web, ctx, name, value):
    return web.post(ROOT + "/" + ctx["workspace"] + "/" + name, json=value)


def opening(web, ctx, item=None):
    query = {"notice": ctx["summary"]["notice"], "identity": item["ref"]["id"] if item else None}
    return checked(post(web, ctx, "open", query))


def trial(ctx, base, height, *, blocked=False):
    return {
        "notice": ctx["summary"]["notice"],
        "base": base["ref"],
        "authorization": "allow-split",
        "height": height,
        "obstacle": blocked,
    }


def preview(web, ctx, q):
    p = checked(post(web, ctx, "preview", q))
    assert p["report"]["trial"] == q
    assert len(p.pop("view")) == 24 + int(q["obstacle"])
    return p


def change(preview, note):
    return {
        "trial": preview["report"]["trial"],
        "expected": preview["fingerprint"],
        "confirm": True,
        "note": note,
        "operation": str(uuid4()),
    }


def download(web, ctx, item):
    response = post(web, ctx, "handover", item["ref"])
    assert response.status_code == 200 and digest(response.content) == item["sha256"]
    return response.content


def fresh(web):
    for name in ("receipts", "concepts", "batches", "takeover"):
        assert checked(web.get("/api/practice/" + name))["items"] == []


def adopt(web, raw, sha):
    fresh(web)
    candidate = checked(upload(web, raw, sha))["summary"]
    assert not candidate["production"] and candidate["oldMargin"] < 0 < candidate["previousMargin"]
    assert candidate["fixedMargin"] < 0 and candidate["height"] in [41.52, 41.53]
    assert checked(web.get(ROOT))["items"] == []
    ctx = checked(upload(web, raw, sha, candidate["operation"]))
    assert not ctx["replayed"] and ctx["summary"] == candidate
    data = opening(web, ctx)
    assert data["record"] == ctx["source"] == data["latest"] and len(data["history"]) == 1
    assert download(web, ctx, ctx["source"]) == raw and len(data["preview"]["view"]) == 24
    return ctx, data


def exercise(web, out):
    start = perf_counter()
    times = {}

    def mark(label):
        times[label] = round(perf_counter() - start, 3)
        print(label, times[label], flush=True)

    raw = INPUT.read_bytes()
    fresh(web)
    assert upload(web, raw, "0" * 64).status_code == 409
    ctx, data = adopt(web, raw, PIN)
    first = ctx["source"]
    assert ctx["summary"]["height"] == 41.53
    mark("received")
    q = trial(ctx, first, 41.52)
    blocked = preview(web, ctx, q | {"obstacle": True})
    assert blocked["report"]["geometry"]["issues"] == ["exit"]
    assert post(web, ctx, "save", change(blocked, "不能采用的邻件试验")).status_code == 409
    assert post(web, ctx, "preview", q | {"authorization": "common"}).status_code == 409
    mark("blocked")
    draft = preview(web, ctx, q)
    assert draft["report"]["geometry"]["chain"]["axisMargin"] > ctx["summary"]["axisMargin"]
    form = change(draft, "保留接口和小轴，41.52 mm 的极限余量更大。")
    assert post(web, ctx, "save", form | {"confirm": False}).status_code == 409
    second = checked(post(web, ctx, "save", form))["record"]
    changed = download(web, ctx, second)
    (out / "changed.zip").write_bytes(changed)
    mark("changed")
    assert checked(post(web, ctx, "save", form))["replayed"]
    assert post(web, ctx, "save", change(draft, "迟到的候选")).status_code == 409
    assert post(web, ctx, "save", form | {"note": "换用相同的操作号"}).status_code == 409
    assert checked(upload(web, raw, PIN, ctx["summary"]["operation"]))["replayed"]
    assert opening(web, ctx)["record"] == second
    mark("reopened")
    back = preview(web, ctx, trial(ctx, second, 41.53))
    assert back["report"]["geometry"] == data["preview"]["report"]["geometry"]
    third = checked(post(web, ctx, "save", change(back, "恢复交接时的人工决定 41.53 mm。")))[
        "record"
    ]
    (out / "restored.zip").write_bytes(download(web, ctx, third))
    assert opening(web, ctx, second)["record"] == second
    assert download(web, ctx, first) == raw and download(web, ctx, second) == changed
    assert opening(web, ctx)["history"] == [third, second, first]
    mark("restored")
    emit(
        out,
        "journal.json",
        {
            "intake": ctx,
            "records": [first, second, third],
            "seconds": times,
            "sourceUnchanged": True,
            "stale": 409,
            "reimportPreserved": True,
            "obstacle": blocked["report"]["geometry"]["obstacle"],
            "empty": True,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-receive-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=HEADERS) as web,
    ):
        exercise(web, out)


if __name__ == "__main__":
    main()
