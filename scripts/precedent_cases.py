"""Collect a second change, the decision it cites, and all four actual deliveries."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from . import goal_cases as g

c, p = g.c, g.p
TEXT = "B 保持不变，A 定位余量至少 0.5 mm"


def seed(client, first):
    old = c.installed(client)
    study = g.evaluate(client, old, first)
    board = c.save(client, c.parts()[first], c.adopt(study, g.MODES))
    return old, board


def open_file(client, board, raw):
    r = c.send(client, raw, c.query(board, raw))
    assert r.status_code == 200, (r.status_code, r.text[:120])
    return r.json()


def cite(draft, text=TEXT):
    basis = draft["precedent"]["basis"]
    assert draft["precedent"]["status"] == "available"
    return g.ask(c.pick(draft), text, basis["index"]) | {"precedent": basis["source"]}


def follow(client, board, name):
    raw = c.parts()[name]
    draft = open_file(client, board, raw)
    print("history", draft["precedent"]["status"], flush=True)
    study = g.read(client, raw, cite(draft))
    assert study["report"]["comparison"]["basis"] == draft["precedent"]["basis"]
    return draft["precedent"], study


def deliver(web, out, prior, board, *, keep=False):
    pairs = p.tasks(prior, board)
    p.submit(web, [item for _, item in pairs])
    p.pickup(web, out, pairs)
    proof = p.study(web, board, True)
    p.check_lines(proof, [["same"] * 3 if keep else ["changed", "same", "changed"], ["same"] * 3])
    assert proof["report"]["comparison"] == board["change"]["review"]["report"]["comparison"]
    (out / "handover.zip").write_bytes(p.handover(web, proof))
    return proof


def collect(web, out):
    times = {}
    start = perf_counter()

    def mark(k):
        times[k] = round(perf_counter() - start, 4)
        print(k, times[k], flush=True)

    old, prior = seed(web, "D")
    mark("original")
    raw = c.parts()["E"]
    draft = open_file(web, prior, raw)
    note = draft["precedent"]
    mark("recalled")
    q = cite(draft)
    study = g.read(web, raw, q)
    comparison = study["report"]["comparison"]
    assert comparison["basis"] == note["basis"] and comparison["atCurrent"] == 0
    assert comparison["result"] == "adjust" and study["report"]["objective"]["reach"] == 6.6
    mark("solved")
    updated = g.read(web, raw, cite(draft, TEXT.replace("0.5", "0.8")))
    assert updated["report"]["objective"]["reach"] == 6.3
    ignored = c.review(web, raw, c.pick(draft))
    assert "objective" not in ignored["report"] and "comparison" not in ignored["report"]
    cmd = c.adopt(study, g.MODES)
    stale = c.send(web, raw, cmd | {"query": updated["report"]["query"]})
    assert stale.status_code == 409
    mark("alternate")
    board = c.save(web, raw, cmd)
    assert c.send(web, raw, cmd).json()["replayed"]
    assert c.send(web, raw, cmd | {"operation": str(uuid4())}).status_code == 409
    assert c.boards.read(web, board["ref"]) == board
    history = c.boards.read(web, prior["ref"])
    mark("reopened")
    checked = deliver(web, out, prior, board)
    mark("checked")
    c.emit(
        out,
        "journal.json",
        {
            "old": old,
            "prior": prior,
            "board": board,
            "history": history,
            "notice": note,
            "checked": checked,
            "changed": updated,
            "ignored": ignored,
            "stale": 409,
            "seconds": times,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-precedent-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=p.jobs.HEADERS) as web,
    ):
        collect(web, out)


if __name__ == "__main__":
    main()
