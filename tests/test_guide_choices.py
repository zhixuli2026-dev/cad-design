"""Compare permitted variants and replay one against real synthetic station solids."""

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from test_guide import BASE, PIN, SHIFTED, URL, args, ok, read, revised, start, survey

from server.engine import digest, encoded

PATH = BASE + "/compare"
AXES = ["+X", "-X", "+Y", "-Y"]


def instruction(policy="方向可选", material="必要时只许缩短手柄"):
    return f"沿用原孔，优先不改料，{policy}，{material}"


def job(source, raw=PIN):
    return {
        **args(source, raw),
        "instruction": instruction(),
        "directions": AXES,
        "axial": {
            "drawing": "轴向 T1",
            "stroke": "行程 S3",
            "pinMin": 7.9,
            "pinMax": 8.1,
            "plateMin": 9.8,
            "plateMax": 10.2,
            "travelMin": 11.5,
            "travelMax": 12.5,
            "recess": 1.5,
        },
        "grip": {
            "owner": "工具 G1",
            "bite": 2,
            "width": 4,
            "drop": 1.5,
            "overhang": 0.4,
            "window": [23, -16, 45, -6],
        },
    }


def rows(study):
    return {r["axis"]: r for r in study["rows"]}


def accept(study, pick, veto=()):
    return {
        "pick": pick,
        "witness": rows(study)[pick]["witness"],
        "preview": study["preview"],
        "confirmed": True,
        "remove": True,
        "trial": True,
        "veto": list(veto),
    }


def test_choose(web, tmp_path):
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    seed = start(revised())
    times = {}

    def clock(name, fn):
        begin = perf_counter()
        reply = ok(fn())
        times[name] = round(perf_counter() - begin, 5)
        return reply

    session = clock("station", lambda: web.post(URL + "/open", json=seed))
    q = job(session["source"])

    def compare(key, q, pin=PIN):
        data = clock(key, lambda: survey(web, q, pin, PATH))
        assert set(data["models"]) == set(q["directions"])
        return data["comparison"]

    study = compare("first", q)
    (out / "first.json").write_bytes(encoded(study))
    a = rows(study)
    assert study["recommended"] == "-X" and study["discuss"] is None
    assert a["-X"]["removed"] == 0 and a["-X"]["margin"] == 1.8
    assert a["+X"]["review"]["after"]["reach"] == 4.4
    assert a["+X"]["adjacent"]["gaps"]["tool"] == 0.1
    assert a["+X"]["grip"]["beam"]["lower"] == 0.2
    assert a["+X"]["review"]["after"]["rail"]["path"]["lower"] == 0.6
    assert a["+X"]["removed"] == 43.2
    assert a["+Y"]["adjacent"]["gaps"]["window"] == 0.1
    assert a["-Y"]["review"]["after"]["reach"] == 4.4

    def formal(key, current, pick, rejected=()):
        task = {**current["request"], "run": accept(current, pick, rejected)}
        data = clock(key, lambda: survey(web, task, PIN, PATH))
        full = data["report"]
        raw = base64.b64decode(data["archive"])
        assert digest(raw) == data["sha256"]
        with ZipFile(BytesIO(raw)) as z:
            assert json.loads(z.read("guide.json")) == full
            assert z.read("reopen.json") == data["ticket"].encode()
        assert full["comparison"] == current
        assert full["proof"]["choice"] == task["run"]["witness"]
        assert set(full["proof"]["checks"]) == {"sweep", "beam", "grip"}
        assert len(full["proof"]["checks"]["grip"]) == 10
        assert not full["review"]["after"]["issues"]
        (out / (key + ".zip")).write_bytes(raw)
        return data["ticket"]

    ticket = formal("kept", study, "-X")
    formal("alternate", study, "+X", ["-X"])
    opened = clock(
        "reopen",
        lambda: web.post(
            BASE + "/open", json={"parent": seed["parent"], "ticket": ticket, "confirmed": True}
        ),
    )
    assert (
        "report" not in opened and opened["last"] == "-X" and opened["request"] == study["request"]
    )
    moved = job(opened["session"]["source"], SHIFTED)
    mapped = ok(read(web, moved, SHIFTED, opened["reference"]))
    assert mapped["history"]["state"] == "matched"
    moved["links"] = mapped["history"]["links"]
    moved["edition"] = "T02"
    remap = compare("remap", moved, SHIFTED)
    assert remap["order"] == study["order"]
    assert rows(remap)["-X"]["review"]["after"] == a["-X"]["review"]["after"]
    assert rows(remap)["-X"]["grip"] == a["-X"]["grip"]
    (out / "remap.json").write_bytes(encoded(remap))
    (out / "times.json").write_bytes(encoded(times))
