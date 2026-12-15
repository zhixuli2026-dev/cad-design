"""Reproduce a registered two-tool station and its four workpiece variants on isolated services."""

import argparse
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep
from uuid import uuid4

import httpx
import uvicorn

from dev import find_cli, isolated, unused_port
from server import retainer_plan as rp
from server.api import create_app
from server.engine import digest, encoded

from .retainer_cases import job

URL = "/api/practice/records"


def baseline(web, d=32, right=False, blocked=False):
    req = job(d, right, drive="together")

    def store(req, prev):
        data = {
            "operation": str(uuid4()),
            "base": prev,
            "mode": "append" if prev else "new",
            "title": f"Ø{d} 端面定位 · 工具试装",
            "reason": "同时操作，保留受阻算例" if not prev else "保留孔距，试用小套筒",
            "todo": "核实接杆与实际工具外径",
            "view": {"index": 6, "reverse": False, "mode": 1, "picked": "toolA"},
            "job": {"request": req.model_dump(), "expected": digest(encoded(rp.solve(req)[0]))},
        }
        return web.post(URL, json=data).raise_for_status().json()["record"]

    first = store(req, None)
    if blocked:
        return first
    setup = req.setup.model_copy(update={"diameter": 11.5})
    return store(req.model_copy(update={"setup": setup}), first["ref"])


def compare(web, base, sample="revision", pick=None):
    query = {"base": base["ref"], "sample": sample, "selection": pick}
    return web.post(URL + "/compare", json=query).raise_for_status().json()


def select(item, label):
    r = item["report"]
    land = next(x["land"] for x in r["choices"] if x["land"]["name"] == label)
    return {"basis": r["new"]["basis"], "target": land["key"], "end": r["current"]["end"]["key"]}


def adoption(item):
    return {
        "query": item["report"]["query"],
        "operation": str(uuid4()),
        "expected": item["fingerprint"],
        "decision": "adopt",
        "title": "换件核对",
        "reason": "工位任务指定所选测量段，保留定位侧",
        "todo": "复核新版端面接触与接杆",
    }


def package(web, rec):
    data = {
        "base": rec["ref"],
        "job": {"request": rec["report"]["request"], "expected": rec["fingerprint"]},
    }
    a = web.post(URL + "/generate", json=data, timeout=240).raise_for_status().json()
    buf = base64.b64decode(a["archive"])
    assert digest(buf) == a["sha256"]
    return buf


def emit(out: Path, filename, data):
    with (out / filename).open("xb") as f:
        f.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def collect(web, out):
    origin = baseline(web)
    assert origin["location"]["midY"] == 4.575
    (out / "original.zip").write_bytes(package(web, origin))
    cases = {}
    for sample, targets in (
        ("groove", ()),
        ("translated", ("L1",)),
        ("revision", ("L2", "L4")),
        ("narrow", ("L2",)),
        ("shoulder", ("L2",)),
    ):
        first = compare(web, origin, sample)
        cases[sample] = {k: first[k] for k in ("report", "fingerprint")}
        for target in targets:
            assessment = compare(web, origin, sample, select(first, target))
            cases[sample + "-" + target] = {k: assessment[k] for k in ("report", "fingerprint")}
        print(sample, flush=True)
    emit(out, "cases.json", cases)
    saved = (
        web.post(URL + "/adopt", json=adoption(cases["revision-L2"]))
        .raise_for_status()
        .json()["record"]
    )
    assert saved["report"]["reach"] == origin["report"]["reach"] and saved["revision"] == 3
    (out / "retained.zip").write_bytes(package(web, saved))
    assert web.get(URL + "/" + origin["ref"]["id"]).json() == origin
    emit(out, "retained.json", {"original": origin, "derived": saved})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    find_cli()
    args.out.mkdir(exist_ok=False, parents=True)
    with (
        TemporaryDirectory(prefix="cad-workpiece-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
    ):
        port = unused_port()
        service = uvicorn.Server(
            uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
        )
        thread = Thread(target=service.run, daemon=True)
        thread.start()
        try:
            for _ in range(360):
                if service.started or not thread.is_alive():
                    break
                sleep(0.25)
            assert service.started
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                headers={"X-Cad-Intent": "local-workbench"},
                trust_env=False,
                timeout=120,
            ) as client:
                collect(client, args.out)
        finally:
            service.should_exit = True
            thread.join(30)
