"""Synthetic first station from a file, without any sample edition or directory registration."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep
from uuid import uuid4

import httpx
import uvicorn

from dev import find_cli, isolated, unused_port
from server.api import create_app
from server.engine import digest

from .local_shaft_cases import accept, check, send
from .make_shaft import generate
from .workpiece_cases import URL, emit, package, select

PROFILE = [(-36, -12, -4), (-12, 0.75, 0), (0.75, 2, -3), (2, 36, 0)]
OFFSET = (116, 45, -91)
BRIEF = "测 Ø32，左端定位，两把套筒同时操作"
TITLE = "主轴外圆检测 · 首版"
REASON = "图样指定 L4，左端贴靠，保持双工具空间"


def samples():
    return {
        "C": generate(32, PROFILE, OFFSET),
        "shifted": generate(32, PROFILE, (-34, -104, 165)),
        "small": generate(20, PROFILE, (0, 125, -17)),
        "short": generate(32, [(-36, -1, -2), (-1, 1, 0), (1, 36, -2)], OFFSET),
        "clash": generate(32, [(-36, -8, 2), (-8, 0, 0), (0, 36, -3)], OFFSET),
        "D": generate(
            32, [(-36, -15, -3), (-15, -1.25, 0), (-1.25, 2.75, -1), (2.75, 36, 0)], (102, 36, 75)
        ),
    }


def task(raw, brief=BRIEF, locks=None):
    return {"sha256": digest(raw), "size": len(raw), "brief": brief, "locks": locks}


def edit(report, name=None, **overrides):
    return {
        "basis": report["basis"],
        "target": next((v["key"] for v in report["choices"] if v["name"] == name), None),
        "side": None,
        "drive": None,
        "tool": None,
        "reach": None,
    } | overrides


def design(web, raw, brief=BRIEF, locks=None):
    result = send(web, raw, task(raw, brief, locks), "plan").raise_for_status().json()
    return {k: result[k] for k in ("report", "fingerprint")}


def approval(proof):
    r = proof["report"]
    return {
        "query": r["query"],
        "operation": str(uuid4()),
        "decision": "create",
        "title": TITLE,
        "reason": REASON,
        "todo": "核实工件靠紧与量具重复性",
        "axis": r["axis"],
        "expected": proof["fingerprint"],
        "confirm": {
            "basis": r["basis"],
            "target": r["target"]["key"],
            "end": r["chosen"]["end"]["key"],
        },
    }


def collect(web, out):
    raw = samples()
    for k, b in raw.items():
        with (out / (k + ".step")).open("xb") as f:
            f.write(b)
    assert web.get(URL).json()["items"] == []
    proofs = {}
    times = {}

    def measure(k, fn, *args):
        start = perf_counter()
        val = fn(*args)
        times[k] = round(perf_counter() - start, 4)
        print(k, times[k], flush=True)
        return val

    def plan(k, name, *args):
        val = measure(k, design, web, raw[name], *args)
        proofs[k] = val
        return val["report"]

    first = plan("choose", "C")
    plan("twoEnds", "C", "检测 Ø32 的 L2，依次操作")
    plan("right", "C", "测L4，右端定位")
    plan("blockedSide", "C", "测L4，左端定位，仅从右侧安装")
    plan("tools", "C", BRIEF, edit(first, "L4", tool=13))
    plan("locked", "C", BRIEF, edit(first, "L4", reach=7))
    plan("short", "short", "测Ø32")
    plan("clash", "clash", "测量直径32")
    plan("shifted", "shifted", "测L4，左端定位，双套筒同时操作")
    plan("small", "small", "测L2，右端定位")
    plan("proposal", "C", BRIEF, edit(first, "L4"))
    plan("final", "C", BRIEF, edit(first, "L4", reach=17.2))
    assert web.get(URL).json()["items"] == []
    cmd = approval(proofs["final"])
    v1 = measure("create", send, web, raw["C"], cmd, "create").raise_for_status().json()["record"]
    assert send(web, raw["C"], cmd, "create").raise_for_status().json() == {
        "record": v1,
        "replayed": True,
    }
    assert len(web.get(URL).json()["items"]) == 1
    initial = measure("replace", check, web, v1, raw["D"])
    revised = measure("confirm", check, web, v1, raw["D"], select(initial, "L2"))
    v2 = measure("adopt", accept, web, raw["D"], revised)
    assert v2["base"] == v1["ref"] and v2["revision"] == 2
    for name, v in [("C", v1), ("D", v2)]:
        state = web.post(URL + "/reopen", json=v["ref"], timeout=120).raise_for_status().json()
        assert state["record"] == v and state["design"]["report"] == v["report"]
        with (out / (name + ".zip")).open("xb") as f:
            f.write(measure("download" + name, package, web, v))
    emit(out, "chain.json", {"cases": proofs, "versions": [v1, v2], "change": revised})
    emit(out, "seconds.json", times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--samples-only", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    if args.samples_only:
        for name, data in samples().items():
            (args.out / (name + ".step")).write_bytes(data)
        return
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-start-local-") as tmp,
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


if __name__ == "__main__":
    main()
