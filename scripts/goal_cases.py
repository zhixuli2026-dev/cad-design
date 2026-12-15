"""Capture the same two-station duty with a real, performance-driven placement."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from . import duty_change_cases as c
from . import parts_cases as p

BRIEF = "B 别动。A 尽量少改，定位余量至少留 0.5 mm。"
MODES = ("goal", "keep")


def ask(query, text=BRIEF, i=0):
    return query | {"goal": {"text": text, "target": query["selection"]["targets"][i]}}


def read(client, raw, q):
    r = c.send(client, raw, q)
    if r.status_code != 200:
        raise AssertionError((r.status_code, r.json()))
    body = r.json()
    assert body["report"]["query"] == q and p.signed(body["report"]) == body["fingerprint"]
    obj = body["report"]["objective"]
    print(obj["status"], obj["owner"], obj["minimum"], obj["maxReserve"], obj["reach"], flush=True)
    if obj["status"] == "ready":
        i = obj["index"]
        s = body["report"]["slots"][i]
        scene = body["scenes"][i]
        a = s["byGoal"]["report"]["proposal"]
        assert scene["goalStudy"]["placement"]["center"][1] == a["y"]
        assert scene["goalStop"] and a["slack"] >= obj["minimum"]
    return {k: body[k] for k in ("report", "fingerprint")}


def evaluate(client, board, name="E", text=BRIEF):
    raw = c.parts()[name]
    draft = c.review(client, raw, c.query(board, raw))
    return read(client, raw, ask(c.pick(draft), text))


def collect(web, out):
    times = {}
    start = perf_counter()

    def mark(key):
        times[key] = round(perf_counter() - start, 4)
        print(key, times[key], flush=True)

    raw = c.parts()["E"]
    old = c.installed(web)
    draft = c.review(web, raw, c.query(old, raw))
    q = c.pick(draft)
    mark("installed")
    study = read(web, raw, ask(q))
    assert study["report"]["objective"]["reach"] == 6.6
    mark("solved")
    no = read(web, raw, ask(q, BRIEF.replace("0.5", "1.1")))
    protect = read(web, raw, ask(q, "A 保持不变，B 定位余量不少于 0.5 毫米", 1))
    limit = read(web, raw, ask(q, "A 定位余量至少 1.05 mm"))
    alt = evaluate(web, old, "D")
    assert no["report"]["objective"]["status"] == "insufficient"
    assert protect["report"]["objective"]["status"] == "protected"
    assert limit["report"]["objective"]["reach"] == 6.05
    assert alt["report"]["objective"]["reach"] == 7.1
    mark("counter")
    cmd = c.adopt(study, MODES)
    board = c.save(web, raw, cmd)
    assert c.send(web, raw, cmd).json()["replayed"]
    mark("saved")
    entry = c.boards.URL + "/" + board["ref"]["id"]
    again = web.get(entry).raise_for_status().json()
    assert again["change"] == board["change"]
    assert board["change"]["review"] == study
    mark("reopened")
    pairs = p.tasks(old, board)
    p.submit(web, [item for _, item in pairs])
    p.pickup(web, out, pairs)
    mark("delivered")
    proof = p.study(web, board, check=True)
    p.check_lines(proof, [["changed", "same", "changed"], ["same"] * 3])
    (out / "handover.zip").write_bytes(p.handover(web, proof))
    mark("checked")
    c.emit(
        out,
        "journal.json",
        {
            "study": study,
            "command": cmd,
            "reopened": again["change"],
            "checked": proof,
            "protected": protect,
            "impossible": no,
            "boundary": limit,
            "D": alt,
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
        TemporaryDirectory(prefix="cad-goal-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=p.jobs.HEADERS) as web,
    ):
        collect(web, out)


if __name__ == "__main__":
    main()
