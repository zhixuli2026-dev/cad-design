"""Fresh readback and permission boundaries of the joined setting tool."""

import base64
import copy
import json
import os
from io import BytesIO
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

import pytest
from test_carrier import ARCHIVE, ROOT
from test_changes import OLD, URL, legacy, old, start
from test_joint import JOINT

from server import attitude, changes, performance, saddle, saddle_model, saddle_plan
from server.engine import digest, encoded
from server.incoming_check import read_part
from server.projects import Conflict
from server.saddle_check import profile

ENDPOINT = "/api/practice/saddle"
DESIGN = {"owner": "工装 T21"}
PRIOR = OLD.parent / "v027"


def revised():
    with ZipFile(PRIOR / "web-next.zip") as z:
        return json.loads(z.read("change.json"))


def run(plan):
    return {"confirmed": True, "trial": True, "grip": True, "preview": plan["preview"]}


def cases(report=None, **kwargs):
    return saddle_plan.plan(
        "a" * 64,
        report or old(),
        {"land": 6, "spacing": 20},
        {"gap": 0, "lockLand": False, "lockSpacing": False},
        saddle_plan.Design(**{**DESIGN, **kwargs}),
    )


def test_limits():
    p = cases()
    assert p["minWidth"] == 25.2 and p["width"] == 26 and p["volume"] == 1224
    assert p["rear"] == 57.05 and p["withdrawn"] == 54.05 and p["edge"] == 0.9
    assert cases(width="25.2", side="12.7", top="52.1")["issues"] == []
    assert cases(width="25.1")["issues"] == ["wing"]
    assert cases(depth="5.4")["reserve"] == 0.05
    assert cases(depth="5.5")["issues"] == ["travel"]
    assert cases(depth="3")["bearing"] == 12
    assert cases(width="16")["bearing"] == 0
    assert cases(owner="")["issues"] == ["authority"]
    assert cases(owner="  ")["issues"] == ["authority"]
    p = old()
    p["plan"]["spacing"] = 11.1
    assert "stem" in cases(p)["issues"]
    p["plan"]["setup"]["permission"] = "modify"
    with pytest.raises(Conflict):
        cases(p)


@pytest.mark.parametrize(
    "patch",
    [
        {"width": "25.21"},
        {"depth": "nan"},
        {"top": "-50"},
        {"side": "18mm"},
        {"width": 26},
        {"space": "99"},
        {"owner": "x/y"},
    ],
)
def test_bad(patch):
    with pytest.raises(ValueError):
        cases(**patch)


def readback(r):
    raw = base64.b64decode(r["archive"], validate=True)
    assert digest(raw) == r["sha256"]
    with ZipFile(BytesIO(raw)) as z:
        files = {n: z.read(n) for n in z.namelist()}
        assert len(files) == len(z.namelist()) == 15
    assert json.loads(files.pop("manifest.json")) == {k: digest(v) for k, v in files.items()}
    assert json.loads(files["saddle.json"]) == {
        k: v for k, v in r.items() if k not in {"meshes", "archive", "sha256"}
    }
    assert r["setting"] == digest(files["setting.json"])
    assert r["plan"]["source"] == digest(files["change.json"])
    assert r["step"] == digest(files["saddle.step"])
    return files


def test_study(web, tmp_path, monkeypatch):
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(parents=True, exist_ok=True)
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    initial = [web.get(k).json() for k in keys]
    metrics = {}

    def call(name, payload, url=ENDPOINT):
        t = monotonic()
        r = web.post(url, json=payload)
        metrics[name] = round(monotonic() - t, 4)
        assert r.status_code == 200, r.text[:180]
        return r.json()

    prev = call("open", start(legacy()), URL + "/open")
    body = {"source": prev["source"], "design": DESIGN}
    assert web.post(JOINT + "/saddle", json=body).status_code == 409
    assert web.post(ENDPOINT, json={**body, "source": "0" * 64}).status_code == 409
    assert web.post(ENDPOINT, json=body, headers={"X-Cad-Intent": "off"}).status_code == 403

    def fail(*args, **kw):
        pytest.fail("unnecessary rebuild")

    rejects = []

    def block(key, source, patch):
        req = {"source": source, "design": {**DESIGN, **patch}}
        p = call(key, req)
        assert key in p["issues"] and "archive" not in p
        assert web.post(ENDPOINT, json={**req, "run": run(p)}).status_code == 422
        rejects.append(p)
        return p

    with monkeypatch.context() as m:
        m.setattr(performance, "calculate", fail)
        m.setattr(saddle_model, "build", fail)
        p = call("preview", body)
        assert not p["issues"] and "archive" not in p
        for k, patch in [
            ("top", {"top": "52"}),
            ("side", {"side": "13"}),
            ("authority", {"owner": ""}),
        ]:
            block(k, body["source"], patch)
        denied = block("travel", body["source"], {"depth": "6"})
        assert denied["seat"] == 47.55 and denied["withdrawn"] == 55.55
        for k in ("confirmed", "trial", "grip"):
            assert web.post(ENDPOINT, json={**body, "run": {**run(p), k: False}}).status_code == 422
        assert (
            web.post(
                ENDPOINT, json={**body, "design": {**DESIGN, "depth": "4"}, "run": run(p)}
            ).status_code
            == 409
        )
        with attitude.BUSY:
            assert web.post(ENDPOINT, json={**body, "run": run(p)}).status_code == 409

    def check(name, body, plan):
        r = call(name, {**body, "run": run(plan)})
        files = readback(r)
        assert r["state"] == "conditional" and r["plan"] == plan
        assert {"preloadForce", "jawForce", "handoff", "manufacturing"} <= set(r["pending"])
        assert set(r["meshes"]) == {"saddle", "jaw0", "jaw1", "stop"}
        assert set(r["proof"]["channels"]) == {"P01", "P02"}
        assert all(v["area"] == plan["bearing"] for v in r["proof"]["joints"].values())
        (out / (name + ".zip")).write_bytes(base64.b64decode(r["archive"]))
        return r, files

    a, files = check("initial", body, p)
    assert a["proof"]["bounds"] == pytest.approx([41.25, -13, 18, 45.75, 13, 50])
    proof = json.loads(files["setting.json"])["proof"]
    for path, key in [
        ("checks", "driver0"),
        ("channels", "P02"),
        ("grip", "jaw0"),
        ("joints", "setting1"),
    ]:
        bad = copy.deepcopy(a["proof"])
        del bad[path][key]
        with pytest.raises(Conflict):
            saddle.verdict(p, bad, proof)
    second = call("reopen", start(revised()), URL + "/open")
    changed = {**body, "source": second["source"]}
    denied = block("wing", second["source"], {"width": "26"})
    assert denied["edge"] == 0.4
    fresh = call("compare", changed)
    assert fresh["control"]["lockSpacing"] and fresh["spacing"] == 21 and fresh["land"] == 5.4
    assert fresh["width"] == 27 and fresh["initial"]["nominalWidth"] == 26
    assert fresh["initial"]["remaining"] == 0.4
    b, after = check("revised", changed, fresh)
    assert b["proof"]["volume"] == 1242
    assert b["upstream"]["base"] == a["upstream"]["base"]
    assert b["upstream"]["carrier"] == a["upstream"]["carrier"]
    assert after["saddle.step"] != files["saddle.step"]
    assert [web.get(k).json() for k in keys] == initial
    (out / "blocked.json").write_bytes(encoded(rejects) + b"\n")
    native = after["saddle.sc"]
    for i, (w, d) in enumerate(((29, 3.5), (26, 4.5))):
        t = monotonic()
        native, step = saddle_model.resize(native, w, d)
        path = tmp_path / f"edit{i}.step"
        path.write_bytes(step)
        shape, n = read_part(path, step)
        assert n == 10
        profile(shape, w, d)
        metrics[f"edit{i}"] = round(monotonic() - t, 4)
    (out / "times.json").write_bytes(encoded(metrics) + b"\n")
    with monkeypatch.context() as m:
        m.setattr(changes, "_RECENT", {})
        assert web.post(ENDPOINT, json=body).status_code == 409
