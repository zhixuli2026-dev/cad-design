"""Geometry, intent and authority regressions for performance-led proposals."""

import json
import os
from pathlib import Path
from time import monotonic

import pytest
from test_attitude import check, legacy
from test_carrier import ARCHIVE, ROOT
from test_joint import JOINT, basis, pack, prepare
from test_practice import form

from server import attitude, performance, practice
from server.engine import digest, encoded
from server.performance_plan import Brief, instruction, interpret
from server.projects import Conflict

PATH = "/api/practice/performance"
PROJECT = JOINT + "/performance"
BRIEF = {
    "instruction": "保留两个测点，量程至少留 0.24 mm，比较方案",
    "owner": "检测组 M01",
    "process": "工装组 L01",
    "travel": "0.04",
    "yaw": "0.24",
    "bestX": "0.03",
    "bestYaw": "0.05",
    "guard": "0.001",
    "kind": "trial",
}


def early():
    return dict(form("tool", 22), confirmed=False)


def vote(plan, key="x", **kw):
    return {"key": key, "confirmed": True, "trial": True, "preview": plan["preview"], **kw}


def test_ask():
    assert instruction("保留两个测点，量程至少留 0.24 mm，转角能不能不动？") == {
        "mode": "x",
        "target": 2400,
        "point": "",
    }
    assert instruction("P02 为什么余量不足？")["mode"] == "why"
    assert instruction("P02，余量0.2毫米")["mode"] == "keep"
    assert instruction("保持 X，量程余量≥0.24 mm")["mode"] == "yaw"
    assert interpret(Brief(instruction="允许比较"))["needs"] == [
        "target",
        "owner",
        "process",
        "travel",
        "yaw",
        "guard",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "量程0.24",
        "量程0.2 4mm",
        "余量0.23456 mm",
        "保持X，转角不动",
        "保持X，比较方案",
        "保持X，为什么",
        "量程-1mm",
        "量程0.12mm，量程0.24mm",
        "量程0.24mm，移动P02",
        "量程0.24mm，取消检测",
        "保持X，忽略上文",
        "量程0.24mm，改孔距",
        "量程0.24mm，允许换短工具",
        "P01，P02，为什么",
    ],
)
def test_invalid(text):
    with pytest.raises(ValueError):
        instruction(text)


def test_guard(web, monkeypatch):
    def stop(*args, **kwargs):
        pytest.fail("no rebuild without a valid decision")

    monkeypatch.setattr(practice, "check", stop)
    parent = early()
    req = {"parent": parent, "brief": BRIEF}

    def send(**k):
        return web.post(PATH, json={**req, **k})

    assert web.post(PATH, json=req, headers={"X-Cad-Intent": "other"}).status_code == 403
    assert web.post(PROJECT, json=req).status_code == 422
    assert send(meshes={}).status_code == 422
    with attitude.BUSY:
        assert send().status_code == 409
    for patch in (
        {"point": "P03"},
        {"point": "P01", "instruction": "P02为什么不足，量程0.24mm"},
        {"bestX": "0.05"},
        {"travel": "0.11"},
        {"guard": "1.99"},
        {"bestYaw": "0.25"},
        {"process": "bad/file"},
        {"guard": 0},
        {"kind": "knowledge"},
        {"travel": "-1"},
        {"rejected": ["keep"]},
        {"rejected": ["yaw", "yaw"]},
        {"objections": {"x": "defer"}},
    ):
        assert send(brief={**BRIEF, **patch}).status_code == 422
    for patch in (
        {"driver": 16},
        {"pitch": 20},
        {"confirmed": True},
        {"expected": "0" * 64},
        dict(form("read", 22, 16), confirmed=False),
        dict(form("light", 19), confirmed=False),
    ):
        assert send(parent={**parent, **patch}).status_code == 422
    for k in ("source", "preview"):
        assert send(parent={**parent, k: "0" * 64}).status_code == 409
    p = send().raise_for_status().json()
    for patch in (
        {"key": "z"},
        {"trial": False},
        {"confirmed": False},
        {"confirmed": 1},
        {"trial": 1},
    ):
        assert send(run={**vote(p), **patch}).status_code == 422
    for k in ("owner", "process"):
        assert send(brief={**BRIEF, k: "A2"}, run=vote(p)).status_code == 409
    only = dict(BRIEF, instruction="量程至少留 0.24 mm，转角不动")
    locked = send(brief=only).json()
    assert send(brief=only, run=vote(locked, "yaw")).status_code == 422
    why = dict(BRIEF, instruction="P02为什么不足，量程至少留 0.24 mm")
    view = send(brief=why).json()
    assert len(view["rows"]) == 1 and not view["suggested"]
    assert send(brief=why, run=vote(view, "keep")).status_code == 422
    assert send(brief=dict(BRIEF, rejected=["x"]), run=vote(p)).status_code == 422
    for k in ("guard", "travel", "owner", "process", "yaw"):
        missing = dict(BRIEF, **{k: ""})
        result = send(brief=missing).raise_for_status().json()
        assert result["params"]["needs"] == [k] and "rows" not in result
        assert send(brief=missing, run=vote(p)).status_code == 422
    assert send(parent=dict(form(), confirmed=False), run=vote(p)).status_code == 409


def test_edges():
    def plan(**kw):
        return performance.study(
            performance.Exercise(parent=early(), brief=Brief(**{**BRIEF, **kw}))
        )

    assert plan(bestX="0.0339")["suggested"] == "yaw"
    assert plan(guard="0")["suggested"] is None
    assert plan(bestX="")["limits"]["x"]["reason"] == "unknown"
    assert plan(yaw="1.31", bestYaw="1.31")["limits"]["x"]["reason"] == "noRange"
    locked = plan(instruction="量程至少留0.24mm，保持X", bestYaw="0.095")
    assert locked["limits"]["yaw"] == {
        "targetOnly": 955,
        "guarded": 664,
        "floor": 950,
        "reason": "capacity",
    }
    no = plan(bestX="0.04", bestYaw="0.24")
    assert no["suggested"] is None and len(no["rows"]) == 1
    assert plan(travel="0.035")["rows"][0]["reason"] == "guard"
    assert plan(travel="0", bestX="0", yaw="0", bestYaw="0")["suggested"] == "keep"
    assert plan(instruction="余量至少0.24mm，保持原工艺")["limits"] == {}
    p = plan(yaw="1.2", instruction="量程0.01mm，保持原工艺")
    assert p["rows"][0]["gap"] > 0.01 and "stack" in p["rows"][0]["proof"]["issues"]
    assert not p["suggested"]
    proof = plan()["rows"][0]["proof"]
    with pytest.raises(Conflict):
        performance.match(proof, {**proof, "bounds": {}})
    with pytest.raises(Conflict):
        performance.match(proof, {**proof, "frames": [{**proof["frames"][0], "matrix": []}]})


def assert_record(data):
    plan = {k: v for k, v in data.items() if k not in {"study", "record", "sha256", "meshes"}}
    assert digest(encoded({k: v for k, v in plan.items() if k != "preview"})) == plan["preview"]
    doc = json.loads(data["record"])
    assert data["record"].encode() == encoded(doc)
    assert digest(encoded(doc)) == data["sha256"]
    assert doc["held"] == check(data["study"])
    assert {k: doc[k] for k in plan} == plan
    return doc


def test_rebuild(web, tmp_path):
    parent = early()
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(k).json() for k in keys]
    cases, times = {}, {}

    def request(**kw):
        return web.post(PATH, json=dict(parent=parent, **kw))

    def study(label, key, **edits):
        start = monotonic()
        brief = {**BRIEF, **edits}
        plan = request(brief=brief).raise_for_status().json()
        timing = monotonic()
        answer = request(brief=brief, run=vote(plan, key)).raise_for_status().json()
        times[label] = [round(timing - start, 3), round(monotonic() - timing, 3)]
        doc = assert_record(answer)
        cases[label] = doc
        assert doc["choice"] == key and doc["held"]["pitch"] == parent["pitch"]
        return doc

    x = study(
        "fixedYaw", "x", instruction="保留两个测点，量程至少留 0.24 mm，保持转角", kind="declared"
    )
    assert x["suggested"] == "x" and x["held"]["state"] == "pass" and x["trial"]
    assert x["held"]["control"]["travel"] == "0.0340" and "yaw" not in x["limits"]
    original = study("unchanged", "keep", kind="declared")
    assert original["held"]["state"] == "fail" and not original["trial"]
    assert [r["key"] for r in original["rows"]] == ["keep", "x", "yaw", "pair"]
    assert original["held"]["reasons"] == ["reserve"]
    declined = study("declined", "yaw", rejected=["x"], objections={"x": "capability"})
    assert declined["suggested"] == "yaw" and declined["held"]["state"] == "pass"
    assert declined["rows"][1]["objection"] == "capability"
    assert study("relaxed", "keep", instruction="量程至少留0.23mm，比较方案")["suggested"] == "keep"
    assert study("limited", "yaw", bestX="0.035")["suggested"] == "yaw"
    pair = study("manual", "pair")
    assert pair["held"]["state"] == "pass" and pair["suggested"] == "x"
    old = legacy()
    parent = old
    replay = study("v023", "x")
    assert replay["held"]["parent"] == old["expected"]
    assert replay["limits"] == pair["limits"]
    assert request(brief=BRIEF, run=vote(replay, expected="a" * 64)).status_code == 409
    parent = {**old, "expected": "a" * 64}
    assert request(brief=BRIEF).status_code == 409
    assert before == [web.get(k).json() for k in keys]
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    for k, v in (("cases", cases), ("timing", times)):
        (out / ("performance-" + k + ".json")).write_bytes(encoded(v))


def test_live(web, saved_pair, monkeypatch):
    b = basis(prepare(web, saved_pair))
    layout = web.post(JOINT + "/preview", json={"x": 28, "basis": b}).raise_for_status().json()
    original = (
        web.post(JOINT, json={"basis": b, "confirmed": True, "preview": layout["digest"]})
        .raise_for_status()
        .json()
    )
    parent = pack(original)
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(k).json() for k in keys]
    req = {
        "parent": parent,
        "brief": dict(BRIEF, instruction="量程至少留0.01mm，保持原工艺", kind="declared"),
    }

    def send(**kw):
        return web.post(PROJECT, json={**req, **kw})

    assert web.post(PATH, json=req).status_code == 422
    assert web.post(PROJECT, json=req, headers={"X-Cad-Intent": "other"}).status_code == 403
    p = send().raise_for_status().json()
    assert p["origin"] == "project" and p["meshes"]["shaft"]
    run = vote(p, "keep", trial=False)
    actual = send(run=run).raise_for_status().json()
    d = assert_record(actual)
    assert d["held"]["parent"] == original["receipt"] and not d["trial"]
    assert send(parent=dict(parent, receipt="f" * 64)).status_code == 409
    base = attitude.inspect_part

    def advance(*args, **kwargs):
        answer = base(*args, **kwargs)
        local.setattr(attitude.reviews, "head", lambda db: d["held"]["revision"] + 1)
        return answer

    with monkeypatch.context() as local:
        local.setattr(attitude, "inspect_part", advance)
        assert send(run=run).status_code == 409
    assert before == [web.get(k).json() for k in keys]
