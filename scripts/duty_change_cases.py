"""Exercise the change of a two-duty job using only checked-in synthetic inputs."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from . import duty_cases as boards
from . import export_cases as jobs
from . import reach_cases as reach
from .check_duties import ROOT as PREVIOUS
from .check_reach import samples
from .check_workpiece import sha
from .workpiece_cases import emit


def parts():
    return samples() | {"E": (PREVIOUS / "reuse" / "E.step").read_bytes()}


def installed(web, *, hard=True):
    c = parts()["C"]
    proof = boards.plan(web, c)
    original = boards.save(web, c, boards.confirm(proof))
    if not hard:
        return original
    locked = [
        reach.post(web, reach.declare(s["item"], why="Q21 装配定位端已由现场核准"), "/reach")
        for s in original["stations"]
    ]
    return boards.save(
        web,
        c,
        boards.confirm(
            proof,
            base=original["ref"],
            links=[s["ref"] for s in locked],
            reason="Q21 按确认的两侧接口复核",
        ),
    )


def query(b, raw):
    return {"base": b["ref"], "size": len(raw), "sha256": sha(raw), "selection": None}


def send(web, raw, form):
    return boards.send(web, raw, form, "adopt" if "operation" in form else "review")


def review(web, raw, form):
    body = send(web, raw, form).raise_for_status().json()
    assert body["report"]["query"] == form and body["newPart"]["sha256"] == sha(raw)
    return {k: body[k] for k in ("report", "fingerprint")}


def pick(draft, targets=("L2", "L4")):
    r = draft["report"]
    return r["query"] | {
        "selection": {
            "axis": r["axis"],
            "basis": r["basis"],
            "targets": [
                next(o["land"]["key"] for o in slot["choices"] if o["land"]["name"] == target)
                for slot, target in zip(r["slots"], targets, strict=True)
            ],
        }
    }


def study(web, b, raw, targets=("L2", "L4")):
    return review(web, raw, pick(review(web, raw, query(b, raw)), targets))


def adopt(study, modes=("margin", "keep")):
    r = study["report"]
    actions = []
    for slot, mode in zip(r["slots"], modes, strict=True):
        check = slot["byGoal" if mode == "goal" else "near" if mode == "nearest" else "check"]
        x = check and check["report"]
        p = slot["independent"] if mode == "new" else x and x["proposal"]
        value = p and p["reach"] if mode != "defer" else None
        step = None
        if mode not in ("new", "defer") and x.get("impact", {}).get("requiresChange"):
            step = {
                "rule": x["control"]["updated"],
                "before": x["reach"],
                "after": value,
                "reason": "Q22 接口协调后核准止挡外伸调整",
            }
        actions.append(
            {
                "prior": slot["prior"],
                "target": slot["target"]["key"],
                "end": slot["end"]["key"],
                "decision": mode,
                "reach": value,
                "amendment": step,
            }
        )
    return {
        "operation": str(uuid4()),
        "expected": study["fingerprint"],
        "query": r["query"],
        "reason": "Q22 按新件逐项复核止挡与测量职责",
        "actions": actions,
    }


def save(web, raw, cmd):
    response = send(web, raw, cmd)
    if response.status_code != 200:
        raise AssertionError((response.status_code, response.json()))
    return response.json()["board"]


def deliver(web, board, raw, out):
    items = [s["item"] for s in board["stations"]]
    for item in items:
        web.post(jobs.URL, json=jobs.start(item)).raise_for_status()
    states = [jobs.wait(web, item) for item in items]
    for item, state in zip(items, states, strict=True):
        (out / (item["land"] + ".zip")).write_bytes(jobs.download(web, state))
    return states, boards.outputs(out, board, raw)


def collect(web, out):
    times = {}
    begin = perf_counter()

    def mark(k):
        times[k] = round(perf_counter() - begin, 4)
        print(k, times[k], flush=True)

    inputs = parts()
    d, e = inputs["D"], inputs["E"]
    base = installed(web)
    mark("ready")
    before = web.get(boards.RECORDS).json()
    dproof = study(web, base, d)
    assert [v["check"]["report"]["outcome"] for v in dproof["report"]["slots"]] == ["keep", "keep"]
    mark("D")
    draft = review(web, e, query(base, e))
    wrong = review(web, e, pick(draft, ("L4", "L2")))
    proof = review(web, e, pick(draft))
    x, y = proof["report"]["slots"]
    assert x["worst"]["distance"] == 0.3 and x["worst"]["ray"] == "P02"
    assert (
        x["near"]["report"]["proposal"]["reach"] == 7.1
        and y["check"]["report"]["outcome"] == "keep"
    )
    mark("E")
    action = adopt(proof)
    bad = adopt(proof)
    bad["actions"][0]["amendment"] = None
    refused = {
        "missing": send(web, e, bad).status_code,
        "wrong": send(web, e, adopt(wrong, ("defer", "defer"))).status_code,
        "same": send(web, inputs["C"], query(base, inputs["C"])).status_code,
    }
    assert web.get(boards.RECORDS).json() == before
    new = save(web, e, action)
    mark("saved")
    assert send(web, e, action).json()["replayed"]
    refused["stale"] = send(web, d, adopt(dproof, ("keep", "keep"))).status_code
    assert [s["item"]["report"]["reach"] for s in new["stations"]] == [6.05, 17.425]
    assert boards.read(web, new["ref"]) == new
    for s in new["stations"]:
        reach.reopen(web, s["item"])
    mark("reopened")
    states, archives = deliver(web, new, e, out)
    refused["mixed"] = web.post(
        jobs.URL + "/download", json=jobs.ticket(states[1]) | {"base": base["links"][1]}
    ).status_code
    assert all(x == 409 for x in refused.values())
    previous = boards.read(web, base["ref"])
    assert previous["links"] == base["links"] and previous["latest"]["id"] == new["ref"]["id"]
    assert all(jobs.check(web, s["item"])["job"] is None for s in previous["stations"])
    mark("download")
    return {
        "before": base,
        "D": dproof,
        "wrong": wrong,
        "board": new,
        "history": previous,
        "status": states,
        "archives": archives,
        "seconds": times,
        "refused": refused,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    folder = parser.parse_args().out
    folder.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-two-change-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=jobs.HEADERS) as client,
    ):
        result = collect(client, folder)
    emit(folder, "journal.json", result)
