"""Generate unregistered synthetic shop inputs and replay the local STEP handover on loopback."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep

import httpx
import uvicorn

from dev import find_cli, isolated, unused_port
from server.api import create_app

from .make_shaft import generate
from .workpiece_cases import URL, adoption, baseline, compare, emit, package, select

# All dimensions in mm. These cuts are deliberately absent from the service's sample directory.
A = [(-36, -14, -3), (-14, 0, 0), (0, 3, -2), (3, 36, 0)]
B = [(-36, -16, -4), (-16, -0.75, 0), (-0.75, 1.5, -1), (1.5, 36, 0)]
C = [(-36, -1, -1), (-1, 1, 0), (1, 36, -1)]
OFFSET = (163, -93, 221)


def make_inputs(d=32):
    return {
        "A": generate(d, A, OFFSET),
        "B": generate(d, B, (-25, 39, 104)),
        "moved": generate(d, A, (-51, 111, 56)),
        "short": generate(d, C, (0, 0, 0)),
    }


def write_inputs(out):
    inputs = make_inputs()
    for label, raw in inputs.items():
        with (out / f"{label}.step").open("xb") as stream:
            stream.write(raw)
    return inputs


def query(root, raw, pick=None):
    return {
        "base": root["ref"],
        "sample": "local",
        "sha256": sha256(raw).hexdigest(),
        "size": len(raw),
        "axis": "Z" if pick else None,
        "selection": pick,
    }


def send(web, raw, body, path="compare"):
    return web.post(
        URL + "/files/" + path,
        headers={
            "content-type": "application/octet-stream",
            "X-Cad-Placement": json.dumps(body, ensure_ascii=True, separators=(",", ":")),
        },
        content=raw,
        timeout=120,
    )


def check(web, root, raw, pick=None):
    result = send(web, raw, query(root, raw, pick)).raise_for_status().json()
    return {key: result[key] for key in ("report", "fingerprint")}


def accept(web, raw, report):
    cmd = adoption(report)
    cmd["reason"] = "本次任务指定 " + report["report"]["current"]["target"]["name"]
    return send(web, raw, cmd, "adopt").raise_for_status().json()["record"]


def collect(web, out):
    data = write_inputs(out)
    start = baseline(web)
    a = data["A"]
    b = data["B"]
    history = [start]
    trials = {}
    times = {}

    def measure(key, fn, *args):
        t = perf_counter()
        r = fn(*args)
        times[key] = round(perf_counter() - t, 4)
        print(key, times[key], flush=True)
        return r

    def review(source, key, *targets):
        raw = data[key]
        first = measure(key, check, web, source, raw)
        trials[key] = first
        for label in targets:
            entry = key + "-" + label
            answer = measure(entry, check, web, source, raw, select(first, label))
            trials[entry] = answer
            report = answer["report"]
            p = report["proposal"] or {}
            print(entry, report["outcome"], report["limits"]["window"], p.get("reach"), flush=True)

    review(start, "short", "L2")
    assert send(web, data["short"], adoption(trials["short-L2"]), "adopt").status_code == 422
    review(start, "A", "L2", "L4")
    current = measure("adoptA", accept, web, a, trials["A-L4"])
    history.append(current)
    assert check(web, current, a)["report"]["outcome"] == "same"
    review(current, "moved", "L4")
    review(current, "B", "L2")
    final = measure("adoptB", accept, web, b, trials["B-L2"])
    history.append(final)
    original = compare(web, final, "groove")
    returned = compare(web, final, "groove", select(original, "L1"))
    trials["groove-L1"] = {key: returned[key] for key in ("report", "fingerprint")}
    for item in history:
        reopened = web.post(URL + "/reopen", json=item["ref"]).raise_for_status().json()
        assert reopened["record"] == item and reopened["design"]["report"] == item["report"]
    emit(out, "chain.json", {"versions": history, "cases": trials})
    for key, rec in [("A", current), ("B", final)]:
        content = measure("export" + key, package, web, rec)
        with (out / f"{key}.zip").open("xb") as stream:
            stream.write(content)
    emit(out, "service-times.json", times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--samples-only", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    if args.samples_only:
        write_inputs(args.out)
        return
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-local-study-") as tmp,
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
