"""Check the ordered position stream and exact closing bytes in an isolated workflow."""

import json
from hashlib import sha256
from uuid import uuid4

from . import mechanism_cases as case


def follow(web, request, *, fresh=False, fail=None):
    message = {"attempt": str(uuid4()), "request": request, "fresh": fresh}
    r = case.send(web, "progress", message)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.headers["content-type"].startswith("application/x-ndjson")
    raw = r.content.splitlines(keepends=True)
    assert raw and all(line.endswith(b"\n") for line in raw)
    packets = [json.loads(line) for line in raw]
    assert all(e["attempt"] == message["attempt"] for e in packets)
    sequence = [e["type"] for e in packets]
    phases = ["source", "plan", "position", "position", "result", "done"]
    if fail:
        assert sequence == phases[: len(sequence) - 1] + ["error"] and len(sequence) <= 5
        assert packets[-1] == {"type": "error", "attempt": message["attempt"], "reason": fail}
        return None
    assert sequence == phases, sequence
    assert sha256(raw[4]).hexdigest() == packets[5]["sha256"]
    output = packets[4]
    report = output["preview"]["report"]
    assert report["origin"] == packets[0]["origin"]
    assert (output["record"]["ref"] if output["record"] else None) == packets[0]["record"]
    assert packets[1]["order"] == [p["diameter"] for p in report["states"]]
    assert type(packets[1]["reused"]) is bool
    reused = {}
    for event, row in zip(packets[2:4], report["states"], strict=True):
        d = row["diameter"]
        assert event["diameter"] == d and event["reach"] == row["axial"]["reach"]
        assert type(event["reused"]) is bool
        reused[str(d)] = event["reused"]
    return {
        "proof": case.compact(output["preview"]),
        "record": output["record"],
        "reused": reused,
        "plan": packets[1]["reused"],
    }
