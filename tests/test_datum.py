"""Actual workbench inputs. Anchors remain subordinate to the station and the local STEP."""

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from test_passage import DATA, PATH, A, B, initial, ok, run, start, survey

from server import datum
from server.engine import digest, encoded

ROOT = DATA.parent / "v030"
FRAME = (ROOT / "frame.step").read_bytes()
DELTA = (ROOT / "delta.step").read_bytes()
SYM = (ROOT / "symmetric.step").read_bytes()
PLAIN = (ROOT / "plain.step").read_bytes()


def links(t):
    return [{"base": b, "part": i, "rule": rule} for i, b, rule in t]


LEDGE = links([(1, 5, "反向偏置 10.35 mm"), (3, 2, "反向偏置 -10.65 mm"), (5, 6, "同向偏置 1 mm")])
ELBOW = links([(4, 5, "反向偏置 10.35 mm"), (1, 2, "反向偏置 -17 mm"), (6, 6, "同向偏置 -10 mm")])


def discover(web, q, raw, ref=None, path=PATH):
    header = {"source": q["source"], "pose": q["pose"], "reference": ref}
    return survey(web, header, raw, path + "/datum")


def solve(web, q, data, pairs, path=PATH):
    payload = {"source": q["source"], "basis": data["basis"], "seed": q["pose"], "pairs": pairs}
    return web.post(path + "/solve", json=payload)


def accept(q, s, ref=None):
    proof = {**s["selection"], "basis": s["basis"], "solution": s["solution"], "confirmed": True}
    return {**q, "pose": {**q["pose"], **s["pose"]}, "alignment": proof, "reference": ref}


def test_fit(web, tmp_path):
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    seed = initial(web)
    data = {}
    times = {}

    def measure(name, fn):
        t = perf_counter()
        result = ok(fn())
        times[name] = round(perf_counter() - t, 5)
        return result

    def component(raw, edition):
        return dict(
            seed,
            edition=edition,
            pose=dict(seed["pose"], sha256=digest(raw), x=70, y=24, z=31, rz=0),
        )

    def final(key, q, raw, s, ref=None):
        aligned = accept(q, s, ref)
        p = measure(key + "Preview", lambda: survey(web, aligned, raw))
        assert p["registration"]["result"] == s
        result = measure(key + "Build", lambda: survey(web, dict(aligned, run=run(p)), raw))
        assert result["passage"]["review"]["registration"] == p["registration"]
        payload = base64.b64decode(result["archive"])
        assert digest(payload) == result["sha256"]
        with ZipFile(BytesIO(payload)) as z:
            assert len(z.namelist()) == 17 and z.read("reopen.json").decode() == result["ticket"]
            assert all(z.read(name) != raw for name in z.namelist())
        (out / (key + ".zip")).write_bytes(payload)
        return result, p

    def reopen(ticket):
        return web.post(
            PATH + "/open", json={"ticket": ticket, "parent": start()["parent"], "confirmed": True}
        )

    b = component(B, "R2")
    base = measure("elbowRead", lambda: discover(web, b, B))
    assert base["history"] is None
    single = measure("single", lambda: solve(web, b, base, ELBOW[:1]))
    double = measure("double", lambda: solve(web, b, base, ELBOW[:2]))
    full = measure("triple", lambda: solve(web, b, base, ELBOW))
    assert [r["free"] for r in (single, double, full)] == [3, 1, 0]
    assert full["pose"] == {"x": 48.2, "y": 7, "z": 30, "rx": 0, "ry": 0, "rz": 90}
    data.update(single=single, double=double, full=full)
    out1, preview = final("elbow", b, B, full)
    assert preview["after"]["minimum"] == 0.9
    old = measure("resume", lambda: reopen(out1["ticket"]))
    ref = old["datum"]["reference"]
    assert "passage" not in old and ref == out1["passage"]["receipt"]
    same = ok(discover(web, b, B, ref))
    assert same["history"]["state"] == "same"
    c = component(FRAME, "R3")
    changed = measure("frameRead", lambda: discover(web, c, FRAME, ref))
    history = changed["history"]
    assert history["state"] == "frame" and len(history["options"]) == 1
    resolved = measure("remap", lambda: solve(web, c, changed, history["options"][0]["pairs"]))
    assert resolved["pose"] == {"x": 36.2, "y": 12, "z": 28, "rx": 0, "ry": 0, "rz": 0}
    out2, second = final("frame", c, FRAME, resolved, ref)
    assert second["after"] == preview["after"]
    assert second["boundary"]["bounds"] == preview["boundary"]["bounds"]
    assert second["registration"]["history"] == history
    assert ok(reopen(out2["ticket"]))["datum"]["selection"]["solution"] == resolved["solution"]
    for name, raw in (("delta", DELTA), ("plain", PLAIN)):
        other = ok(discover(web, component(raw, "R4"), raw, ref))
        assert other["history"]["state"] == "changed" and not other["history"]["options"]
        data[name] = other["history"]

    a = component(A, "R1")
    part = measure("ledgeRead", lambda: discover(web, a, A))
    fit = ok(solve(web, a, part, LEDGE))
    assert fit["pose"]["x"] == 47
    wrong = ok(survey(web, a, A))
    assert wrong["before"]["state"] == "clear"
    data["wrong"] = {k: v for k, v in wrong.items() if k != "mesh"}
    ledge, first = final("ledge", a, A, fit)
    assert first["advice"] == "resize" and first["after"]["width"] == 26.3
    note = ok(reopen(ledge["ticket"]))
    moved = ok(discover(web, component(SYM, "R5"), SYM, note["reference"]))
    data["symmetric"] = moved["history"]
    assert moved["history"]["state"] == "ambiguous" and len(moved["history"]["options"]) == 4
    assert survey(web, accept(b, single), B).status_code == 422
    assert survey(web, accept(b, double), B).status_code == 422
    bound = accept(b, full)
    for mismatch in [
        dict(bound, pose=b["pose"]),
        dict(bound, alignment=dict(bound["alignment"], confirmed=False)),
        dict(bound, alignment=dict(bound["alignment"], solution="f" * 64)),
        dict(bound, alignment=dict(bound["alignment"], pairs=LEDGE)),
    ]:
        assert survey(web, mismatch, B).status_code == 422
    assert survey(web, dict(accept(c, resolved, ref), run=run(preview)), FRAME).status_code == 409
    assert discover(web, b, A).status_code == 422
    assert (
        discover(web, a, A, path="/api/projects/support/incoming/joint/passage").status_code == 409
    )
    assert solve(web, b, part, ELBOW).status_code == 422
    assert solve(web, b, base, links([(4, 5, "移动所有其他零件")])).status_code == 422
    assert solve(web, b, base, links([(4, 7, "反向贴合")])).status_code == 422
    assert solve(web, b, base, links([(4, 5, "反向偏置 1 0 mm")])).status_code == 422
    for name, items in [
        ("direction", ELBOW[:2] + links([(6, 6, "反向偏置 -10")])),
        ("offset", ELBOW + links([(4, 5, "反向贴合")])),
        ("repeat", ELBOW + ELBOW[:1]),
    ]:
        value = ok(solve(web, b, base, items))
        data[name] = value
        if name == "repeat":
            assert value["rows"][-1]["role"] == "redundant"
        else:
            assert value["state"] == "conflict"
            assert survey(web, accept(b, value), B).status_code == 422
    lost = json.loads(out1["ticket"])
    lost["datum"]["binding"]["pairs"][0]["rule"] = "反向贴合"
    assert reopen(json.dumps(lost)).status_code == 409
    datum._cache.clear()
    assert solve(web, b, base, ELBOW).status_code == 409
    assert survey(web, bound, B).status_code == 409
    (out / "cases.json").write_bytes(encoded(data))
    (out / "times.json").write_bytes(encoded(times))
