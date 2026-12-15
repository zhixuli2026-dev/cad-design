"""Real handoff from a two-land drawing to the two independently usable fixed studies."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from . import export_cases as jobs
from .check_reach import samples
from .check_station import package
from .check_workpiece import sha
from .workpiece_cases import emit

URL = "/api/practice/duties"
RECORDS = "/api/practice/records"
BRIEF = "先测 Ø32 的 L2，再测 L4，左端定位"
TITLE = "主轴 · 两段外圆"
REASON = "检测任务 Q17，按计量组分工复核"


def query(raw, brief=BRIEF, picks=None):
    return {"brief": brief, "sha256": sha(raw), "size": len(raw), "picks": picks}


def send(client, raw, body, action="plan"):
    return client.post(
        URL + "/" + action,
        headers={
            "content-type": "application/octet-stream",
            "X-Cad-Placement": json.dumps(body, ensure_ascii=True, separators=(",", ":")),
        },
        content=raw,
        timeout=180,
    )


def plan(client, raw, brief=BRIEF, picks=None):
    q = query(raw, brief, picks)
    result = send(client, raw, q).raise_for_status().json()
    assert result["report"]["query"] == q
    assert result["workpiece"]["sha256"] == q["sha256"]
    return {k: result[k] for k in ("report", "fingerprint")}


def confirm(proof, owners=("A", "B"), base=None, links=(None, None), reason=REASON):
    report = proof["report"]
    a, b = [r["report"] for r in report["tasks"]]
    return {
        "query": report["query"],
        "expected": proof["fingerprint"],
        "operation": str(uuid4()),
        "axis": a["axis"],
        "basis": a["basis"],
        "title": TITLE,
        "reason": reason,
        "base": base,
        "decision": "partial"
        if not all(owners)
        else "relocate"
        if owners[0] == owners[1]
        else "split",
        "duties": [
            {
                "target": task["target"]["key"],
                "end": task["chosen"]["end"]["key"],
                "owner": owner,
                "link": link,
            }
            for task, owner, link in zip((a, b), owners, links, strict=True)
        ],
    }


def save(client, raw, cmd):
    state = send(client, raw, cmd, "save").raise_for_status().json()
    assert state["board"]["form"] == cmd
    return state["board"]


def read(client, ref):
    board = client.get(URL + "/" + ref["id"]).raise_for_status().json()
    assert board["ref"] == ref
    return board


def outputs(out, board, raw):
    return {
        entry["item"]["land"]: package(out / (entry["item"]["land"] + ".zip"), entry["item"], raw)
        for entry in board["stations"]
    }


def collect(client, out):
    c, d = (samples()[k] for k in ("C", "D"))
    times = {}
    init = perf_counter()

    def mark(name):
        times[name] = round(perf_counter() - init, 4)
        print(name, times[name], flush=True)

    proofs = {"brief": plan(client, c)}
    mark("preview")
    for case, brief in (
        ("unclear", "测量 Ø32"),
        ("once", "测 L2 和 L4，一次装夹"),
        ("occupied", "测 L2 和 L4，左端定位，外伸 7.3"),
        ("swap", "A夹具测 L4，A夹具测 L2，右端定位，同工位换位"),
    ):
        proofs[case] = plan(client, c, brief)
    assert [p["report"]["advice"]["route"] for p in proofs.values()] == [
        "split",
        "choose",
        "incompatible",
        "blocked",
        "relocate",
    ]
    refused = {}
    for label, brief in (("duplicate", "测 L4 和 L4"), ("negative", "不要测 L2，改成 L4")):
        refused[label] = send(client, c, query(c, brief)).status_code
    assert not client.get(RECORDS).json()["items"] and not client.get(URL).json()["items"]
    first = confirm(proofs["brief"], ("A", None))
    one = save(client, c, first)
    assert one["stations"][1] is None
    assert send(client, c, first, "save").json()["replayed"]
    mark("partial")
    assert len(client.get(RECORDS).json()["items"]) == 1
    second = confirm(
        proofs["brief"], base=one["ref"], links=one["links"], reason="补齐工位 B，L2 沿用已确认首版"
    )
    two = save(client, c, second)
    mark("split")
    assert two["links"][0] == one["links"][0]
    assert client.post(URL + "/source", json=two["ref"]).raise_for_status().content == c
    items = [s["item"] for s in two["stations"]]
    for item in items:
        client.post(jobs.URL, json=jobs.start(item)).raise_for_status()
    mark("submitted")
    refused["stale"] = send(client, c, second | {"operation": str(uuid4())}, "save").status_code
    third = confirm(
        proofs["brief"], ("B", "A"), two["ref"], two["links"], "Q18 交换分工，保留原有设计"
    )
    three = save(client, c, third)
    assert three["links"] == two["links"] and len(client.get(RECORDS).json()["items"]) == 2
    proofs["change"] = plan(client, d)
    bad = confirm(proofs["change"], base=three["ref"], links=three["links"])
    refused["wrongPart"] = send(client, d, bad, "save").status_code
    fourth = confirm(
        proofs["change"], ("B", "A"), three["ref"], reason="来件 D，两个工位根据新轮廓重新设计"
    )
    four = save(client, d, fourth)
    assert len(client.get(RECORDS).json()["items"]) == 4
    mark("change")
    states = [jobs.wait(client, item) for item in items]
    for item, state in zip(items, states, strict=True):
        (out / (item["land"] + ".zip")).write_bytes(jobs.download(client, state))
    mark("download")
    refused["mixed"] = client.post(
        jobs.URL + "/download", json=jobs.ticket(states[0]) | {"base": four["links"][0]}
    ).status_code
    assert refused == {
        "duplicate": 422,
        "negative": 422,
        "stale": 409,
        "wrongPart": 409,
        "mixed": 409,
    }
    boards = [read(client, b["ref"]) for b in (one, two, three, four)]
    assert all(jobs.check(client, s["item"])["job"] is None for s in boards[-1]["stations"])
    return {
        "proofs": proofs,
        "boards": boards,
        "archives": outputs(out, two, c),
        "status": states,
        "refused": refused,
        "history": client.get(URL).json(),
        "seconds": times,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    folder = parser.parse_args().out
    folder.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-duties-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=jobs.HEADERS) as client,
    ):
        result = collect(client, folder)
    emit(folder, "journal.json", result)
