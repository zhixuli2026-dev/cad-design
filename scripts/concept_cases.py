"""Reproducible first commission. Only generated STEP and disposable storage."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import batch_cases as b

URL = "/api/practice/concepts"
BRIEF = "给这两个规格的轴件设计一台检测工位。来料按批切换，允许换型停机。要接到现有检测头下面，头和基座不能挪。你来做总体方案，把决定定位精度和换型的那段做到同事能继续改。工件上方装入和检测时都要让开。别动别的组负责的接口。轴心 Z 为 60±0.10 mm。"


def request(raw, brief=BRIEF, **facts):
    return {
        "brief": brief,
        "parts": b.query(raw)["parts"],
        "facts": {
            "target": "read",
            "cycle": "read",
            "height": 60,
            "tolerance": 0.1,
            "diameterTolerance": 0.1,
            "microns": 30,
            "pitch": 22,
            "oneStop": False,
            "protected": True,
        }
        | facts,
    }


def command(result):
    return {
        "choice": "exchange",
        "title": "双规格轴件检测工位",
        "operation": str(uuid4()),
        "request": result["record"]["request"],
        "expected": result["seal"],
        "confirm": result["preview"]["confirm"],
    }


def send(web, raw, payload):
    return web.post(
        URL + ("/save" if "operation" in payload else "/plan"),
        headers={
            "content-type": "application/octet-stream",
            "X-Cad-Placement": json.dumps(payload, ensure_ascii=True, separators=(",", ":")),
        },
        content=b"".join(raw),
        timeout=180,
    )


def post(web, raw, payload):
    response = send(web, raw, payload)
    assert response.status_code == 200, (response.status_code, response.text[:128])
    return response.json()


def open_project(web, identity):
    return web.get(URL + "/" + identity, timeout=180).raise_for_status().json()


def archive(web, ref):
    return web.post(URL + "/handover", json=ref, timeout=180).raise_for_status().content


def revise(web, first, raw):
    q = first["form"]["query"]
    proof = b.plan(
        web, raw, q | {"extension": first["proof"]["report"]["decision"]["range"]["suggestion"]}
    )
    second = b.save(web, raw, b.command(proof, first["ref"]))
    assert second["revision"] == 2 and second["outcome"] == "conditional"
    return second


def execute(web, out):
    raw = b.files()
    q = request(raw)
    results = {}
    for name, query in {
        "original": q,
        "top": request(raw, BRIEF.replace("轴心", "上母线")),
        "unknown": request(raw, diameterTolerance=None),
        "locked": request(raw, BRIEF + "只能用一个固定V座。"),
        "move": request(raw, BRIEF + "把检测头上移。"),
        "continuous": request(raw, BRIEF.replace("允许换型停机", "连续混流不允许停机")),
        "split": request(raw, microns=32),
    }.items():
        r = post(web, raw, query)
        assert r["record"]["ready"] == (name == "original")
        results[name] = {"record": r["record"], "seal": r["seal"]}
        if name == "original":
            cmd = command(r)
    assert not web.get(URL).json()["items"] and not web.get(b.URL).json()["items"]
    first = post(web, raw, cmd)["edition"]
    second = revise(web, first, raw)
    restored = open_project(web, cmd["operation"])
    assert restored["record"] == results["original"]["record"]
    assert restored["edition"]["latest"]["id"] == second["ref"]["id"]
    replayed = post(web, raw, cmd)["replayed"]
    assert replayed
    (out / "concept.zip").write_bytes(archive(web, first["ref"]))
    (out / "second.zip").write_bytes(b.handover(web, second["ref"]))
    b.emit(
        out,
        "journal.json",
        {"cases": results, "first": first, "second": second, "replayed": replayed},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    b.find_cli()
    with (
        TemporaryDirectory() as root,
        b.isolated(Path(root), temporary=True) as settings,
        b.TestClient(b.create_app(settings), headers=b.HEADERS) as web,
    ):
        execute(web, out)


if __name__ == "__main__":
    main()
