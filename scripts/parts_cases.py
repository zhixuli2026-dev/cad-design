"""Collect a reproducible M12 two-station parts list from the running isolated service."""

import argparse
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from . import duty_change_cases as changes
from . import export_cases as jobs
from . import reach_cases as reach
from .check_changeover import signed
from .check_workpiece import sha
from .workpiece_cases import emit

URL = "/api/practice/parts"


def install(web, name="E", modes=None):
    old = changes.installed(web)
    raw = changes.parts()[name]
    modes = modes or (("margin", "keep") if name == "E" else ("keep", "keep"))
    proof = changes.study(web, old, raw)
    board = changes.save(web, raw, changes.adopt(proof, modes))
    return old, board


def query(item):
    return {"kind": "duties" if "stations" in item else "records", "base": item["ref"]}


def study(web, item, check=False):
    q = query(item)
    response = web.post(URL + ("/check" if check else ""), json=q)
    assert response.status_code == 200, (response.status_code, response.text[:120])
    proof = response.json()
    assert proof["report"]["query"] == q and signed(proof["report"]) == proof["fingerprint"]
    return proof


def request(proof):
    return proof["report"]["query"] | {"expected": proof["fingerprint"]}


def handover(web, proof):
    r = web.post(URL + "/download", json=request(proof)).raise_for_status()
    assert (
        r.headers["X-Cad-Sha256"] == sha(r.content)
        and r.headers["X-Cad-Parts"] == proof["fingerprint"]
    )
    with ZipFile(BytesIO(r.content)) as z:
        assert json.loads(z.read("parts.json")) == proof
        assert len(z.read("change-list.txt")) > 400
    return r.content


def submit(web, items):
    for item in items:
        web.post(jobs.URL, json=jobs.start(item)).raise_for_status()


def pickup(web, out, pairs):
    for key, item in pairs:
        state = jobs.wait(web, item, deadline=360)
        (out / (key + ".zip")).write_bytes(jobs.download(web, state))


def tasks(old, board):
    return [
        (prefix + "-" + s["item"]["land"], s["item"])
        for prefix, b in (("before", old), ("after", board))
        for s in b["stations"]
    ]


def check_lines(proof, expected):
    assert proof["report"]["complete"] and proof["report"]["checked"]
    rows = [[l["result"] for l in s["lines"]] for s in proof["report"]["stations"]]
    assert rows == expected, rows


def collect(web, out):
    started = perf_counter()
    times = {}

    def mark(name):
        times[name] = round(perf_counter() - started, 4)
        print(name, times[name], flush=True)

    old, board = install(web)
    mark("installed")
    first = study(web, board)
    missing = study(web, board, True)
    assert not first["report"]["complete"] and not missing["report"]["complete"]
    assert not web.get(jobs.URL).json()["items"]
    (out / "missing.zip").write_bytes(handover(web, missing))
    mark("missing")
    pairs = tasks(old, board)
    submit(web, [item for _, item in pairs])
    running = study(web, board)
    assert not running["report"]["complete"]
    stale = web.post(URL + "/download", json=request(missing)).status_code
    assert stale == 409
    pickup(web, out, pairs)
    mark("packages")
    check = study(web, board, True)
    mark("checked")
    check_lines(check, [["changed", "same", "changed"], ["same"] * 3])
    (out / "handover.zip").write_bytes(handover(web, check))
    mark("handover")
    after = pairs[-1][1]
    single = reach.revise(web, after)
    assert single["base"] == after["ref"]
    newer = web.post(URL + "/download", json=request(check)).status_code
    assert newer == 409
    submit(web, [single])
    pickup(web, out, [("screw", single)])
    screw = study(web, single, True)
    check_lines(screw, [["same", "changed", "same"]])
    (out / "screw-only.zip").write_bytes(handover(web, screw))
    mark("screw")
    history = study(web, board, True)
    assert history["report"]["stations"][1]["after"]["latest"]["id"] == single["ref"]["id"]
    assert history["report"]["stations"][1]["after"]["ref"] == after["ref"]
    mark("history")
    return {
        "preview": first,
        "missing": missing,
        "queued": running,
        "checked": check,
        "history": history,
        "single": screw,
        "time": times,
        "refused": {"stale": stale, "newer": newer},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-parts-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=jobs.HEADERS) as web,
    ):
        data = collect(web, out)
    emit(out, "journal.json", data)


if __name__ == "__main__":
    main()
