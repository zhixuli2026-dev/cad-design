"""Impact analysis cannot silently move hardpoints, approve a part or replace another review."""

import json
from copy import deepcopy
from io import BytesIO
from math import cos, radians, sin
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from dev import find_cli
from scripts import takeover_cases as c
from server import holding
from server import holding_records as holds
from server import metrology as m
from server import metrology_records as records
from server import metrology_source as source
from server import takeover_impact as i
from server import takeover_records as notes
from server import takeover_scene as scene
from server.api import create_app
from server.mechanism_memo import Memo
from server.projects import Conflict
from server.storage import ObjectUnavailable


def fixture(name="service"):
    base = Path(__file__).resolve().parents[1] / "docs/evidence/data/v055" / name
    j = json.loads((base / "journal.json").read_bytes())
    with ZipFile(base / "second.zip") as z:
        raw = z.read("holding.zip")
        doc = json.loads(z.read("metrology.json"))
    return (
        raw,
        source.extract(raw, j["parent"], j["mount"], j["mechanical"], j["review"]),
        doc["proof"],
        j["second"],
    )


HELD, SRC, BASIS, FIRST = fixture()


def ask(s, d=20, line="P01"):
    return i.understand(i.Query(**c.query(FIRST, s, d, line)), BASIS, SRC)


def impact(s, *args):
    return ask(s, *args)["analysis"]["report"]


@pytest.mark.parametrize(
    "s",
    [
        "工艺将大轴交线总偏差改为 ±32 微米",
        "Ø32 交线总偏差 +/- 0.032 mm",
        "大规格交线公差32um",
        "φ32 的交线偏差32μm",
        c.ROOT,
    ],
)
def test_single_scope(s):
    original = deepcopy(BASIS)
    r = impact(s)
    assert (
        BASIS == original and r["primary"] == "height" and r["focus"] == [32, "P01", "near", "seat"]
    )
    assert r["affected"] == ["32-P01", "32-P02"]
    small, large = r["states"]
    assert not small["affected"] and small["seat"] == "same"
    assert large["axisBefore"] > 0 and large["axisAfter"] == pytest.approx(-0.000223512689)
    assert large["seat"] == "redesign" and large["contactReview"]
    assert r["after"]["report"]["states"][1]["chain"]["limitUm"] == 31
    assert r["after"]["report"]["coverage"] == "inside"
    assert r["physicalCoverage"] == "outside" and "metrology" in r["pending"]
    assert not r["screen"]["common"] and not r["screen"]["qualified"]
    assert r["modifiedBodies"] == [] and not any(
        r[k] for k in ("accepted", "qualified", "production")
    )


@pytest.mark.parametrize(
    "s", ["P01 远端12.5毫米", c.LINE, "当前测线的上限为12.500 mm", "P01 终点 12.5mm"]
)
def test_both_uses_of_one_head(s):
    r = impact(s)
    assert r["affected"] == ["20-P01", "32-P01"]
    assert r["primary"] == "coverage" and r["canTry"]
    left, right = r["states"]
    assert left["lines"][0]["action"] == "coordinate" and left["lines"][0]["to"][
        "margin"
    ] == pytest.approx(-0.34401393716)
    assert right["lines"][0]["action"] == "check" and not right["lines"][0]["changed"]
    for row in (left, right):
        assert row["seat"] == "same" and row["lines"][1]["action"] == "none"
        assert not row["contactReview"]


def test_context_hardware_and_decision_are_separate():
    r = impact("所选规格的交线总偏差改为±32μm，保持共角，别换测头", 32)
    assert r["hardpoints"] == {"fixed": True, "common": True}
    assert r["affected"] == ["32-P01", "32-P02"]
    assert impact("这条线的上限 12.5 mm", 20, "P02")["affected"] == ["20-P02", "32-P02"]
    origin = impact(c.HARDWARE)
    assert origin["physicalMargin"] == pytest.approx(-5.644013937)
    assert origin["after"]["report"]["margin"] == pytest.approx(-5.844013937)
    for q in ("两批交线总偏差改成32微米", "两端预留0.25mm", "两线远端调整为13mm"):
        assert len(impact(q)["affected"]) == 4
    for q in ("目前工位有哪些硬点", "两批各留0.2mm", "两批反求量程需求"):
        r = impact(q)
        assert not r["canTry"] and not r["affected"] and r["after"] == BASIS


@pytest.mark.parametrize(
    "s",
    [
        "大轴交线公差32",
        "交线总偏差32 μm",
        "Ø24 交线总偏差 ±32μm",
        "大轴交线 32μm",
        "大轴交线公差0.0325 mm",
        "大轴交线公差±9μm",
        "大轴交线公差61μm",
        "大轴交线再加32微米",
        "大轴交线总偏差增加32微米",
        "大轴交线加工偏差 32μm",
        "大轴交线偏差32微米以内",
        "大轴交线偏差和直径公差 32微米",
        "大轴交线偏差32微米，撤回",
        "暂不考虑大轴交线总偏差32微米",
        "小轴不变，大轴交线偏差±32μm",
        "小轴或者大轴交线公差32微米",
        "两批大轴交线偏差32微米",
        "大轴交线偏差32μm，P02近端6 mm",
        "原测头和反求量程需求",
        "小轴用原测头",
        "大轴 P02 近端6mm",
        "两线 P02 上限12mm",
        "P03 下限 6mm",
        "P01 调为12.5mm",
        "P01 上限 1mm",
        "P02 近端 5 微米",
        "P02 近端上调 1mm",
        "P02 远端 ±12.5mm",
        "P02 近端和远端 6mm",
        "两端预留0.51mm",
        "P01 预留 0.2 mm",
        "P01 远端变为-12.5 mm",
        "P01 上限 12 mm，P02 下限 6 mm",
    ],
)
def test_hold_for_clarification(s):
    a = ask(s)
    assert a["kind"] == "clarify" and a["reply"] and a["analysis"] is None


@pytest.mark.parametrize(
    "s",
    [
        "代签测量报告",
        "帮我挪动基座，同时大轴交线偏差32微米",
        "将测头前移 2 mm",
        "改支承角",
        "测头换成另一个",
        "P01 远端12.5mm，直接放行",
        "换一下安装架",
        "直接改数模",
        "覆盖原版",
    ],
)
def test_guards(s):
    assert ask(s)["kind"] == "guard"


@pytest.mark.parametrize("s", ["", "x" * 201, "工件\nP01", "P01\x00远端"])
def test_bad_input(s):
    with pytest.raises(ValidationError):
        i.Query(**c.query(FIRST, s))


def test_grid_all_angles_and_allowances():
    for d in (20, 32):
        for a in (90, 100, 110, 120):
            for um in range(10, 61):
                r = i.angle_window(d, um, a)
                valid = []
                for v in range(
                    round(r["interval"][0] * 100) - 1, round(r["interval"][1] * 100) + 2
                ):
                    extremes = [
                        v / 100
                        + t * um / 1000
                        + (d + w * 0.1) / (2 * sin(radians(a / 2 + k * 0.02)))
                        for t in (-1, 1)
                        for w in (-1, 1)
                        for k in (-1, 1)
                    ]
                    if min(extremes) > 59.9 and max(extremes) < 60.1:
                        valid.append(v / 100)
                contacts = [
                    (d + w * 0.1) * cos(radians(a / 2 + k * 0.02)) / 2
                    for w in (-1, 1)
                    for k in (-1, 1)
                ]
                assert r["grid"] == valid
                assert r["possible"] == (bool(valid) and min(contacts) > 5.5 and max(contacts) < 12)
    assert i.angle_window(32, 32, 110)["grid"] == []
    assert i.angle_window(32, 32, 120)["grid"] == [41.52, 41.53]
    assert not i.angle_window(20, 30, 120)["flank"]


@pytest.mark.parametrize("name", ["service", "gl", "transfer"])
def test_recover_by_placed_geometry(name, monkeypatch):
    held, src, basis, _ = fixture(name)
    memo = Memo("test")
    old = scene.parts
    monkeypatch.setattr(scene, "parts", lambda body, kind: reversed(list(old(body, kind))))
    r, boxes = scene.placed(held, src, memo)
    assert not r["reused"]
    for state in basis["report"]["states"]:
        k = str(state["diameter"])
        assert len(r["views"][k]) == 24
        assert len([v for v in boxes[k] if v.startswith("context-")]) == 10
        bounds = boxes[k]["shaft"]
        assert (bounds[2] + bounds[5]) / 2 == pytest.approx(
            state["chain"]["poses"]["nominal"]["z"], abs=1e-4
        )

    def missing(*args):
        raise ValueError("no STEP")

    monkeypatch.setattr(scene, "read", missing)
    hot, again = scene.placed(held, src, memo)
    assert hot["reused"] == [20, 32] and again == boxes
    wrong = deepcopy(src)
    wrong["states"][1]["heldSha256"] = "0" * 64
    with pytest.raises(Conflict):
        scene.placed(held, wrong, memo)
    with pytest.raises(Conflict):
        scene.placed(held, src, memo, fresh=True)


def test_reject_ambiguous_solid_and_stale_basis(monkeypatch):
    real = scene.solid_info
    monkeypatch.setattr(scene, "solid_info", lambda s: [0] * 7)
    with pytest.raises(Conflict):
        scene.placed(HELD, SRC, Memo("test"))
    monkeypatch.setattr(scene, "solid_info", real)
    q = i.Query(**c.query(FIRST, c.LINE))
    with pytest.raises(Conflict):
        i.understand(q, BASIS | {"fingerprint": "0" * 64}, SRC)


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.HEADERS) as client:
        yield client


def test_lost_versions_after_warm_start_and_concurrent_edit(web, monkeypatch):
    context = c.upstream(web, "right")
    first = context["first"]
    ref = first["ref"]
    project = web.app.state.projects
    request = {"identity": ref["id"], "seal": ref["seal"]}
    assert c.post(web, "open", request | {"seal": "0" * 64}).status_code == 409
    assert c.post(web, "open", request | {"production": True}).status_code == 422
    assert c.opening(web, first)["assembly"]["reused"] == []
    hot = c.opening(web, first)
    assert hot["assembly"]["reused"] == [20, 32]
    assert all(v["side"] == -1 for v in hot["data"]["preview"]["report"]["states"])
    q = c.query(first, c.ROOT)
    assert c.post(web, "analyze", q | {"expected": "0" * 64}).status_code == 422
    form = c.command(c.ask(web, q))
    assert c.post(web, "save", form | {"expected": "0" * 64}).status_code == 409
    assert c.post(web, "save", form | {"query": c.query(first, "放行")}).status_code == 409

    def fail(*args):
        raise ObjectUnavailable("故意缺件")

    with monkeypatch.context() as ctx:
        ctx.setattr(project.store, "save_export", fail)
        assert c.post(web, "save", form).status_code == 503
    assert not c.opening(web, first)["notes"]
    note = c.save(web, form)
    original = c.download(web, note)
    with ZipFile(BytesIO(original)) as z:
        assert z.read("source.zip") == c.m.download(web, first)
    with project.connect() as db:
        r = notes.note_row(db, form["operation"])
        for patch in (
            {"snapshot": bytes(r["snapshot"])[:-1]},
            {"seal": "0" * 64},
            {"id": uuid4()},
            {"meter_id": uuid4()},
        ):
            with pytest.raises(ObjectUnavailable):
                notes.unpack(r | patch)
        assert notes.unpack(r)[1]["version"] not in ("", "null", None)
    assert c.post(web, "save", form | {"query": c.query(first, c.LINE)}).status_code == 409
    assert c.post(web, "handover", note["ref"] | {"seal": "0" * 64}).status_code == 409
    for method in ("read_review", "read_export"):
        with monkeypatch.context() as ctx:
            ctx.setattr(project.store, method, fail)
            assert c.post(web, "open", request).status_code == 503
            assert c.post(web, "analyze", q).status_code == 503
            assert c.post(web, "handover", note["ref"]).status_code == 503
            assert c.post(web, "save", form | {"operation": str(uuid4())}).status_code == 503

    early = c.command(c.ask(web, c.query(first, c.LINE)))
    rival = c.m.command(hot["data"]["preview"], first, note="保留上版计算")
    write = project.store.save_export

    def interleave(scope, op, raw):
        saved = write(scope, op, raw)
        if str(op) == early["operation"]:
            records.save(project, m.Save.model_validate(rival))
        return saved

    with monkeypatch.context() as ctx:
        ctx.setattr(project.store, "save_export", interleave)
        assert c.post(web, "save", early).status_code == 409
    with project.connect() as db:
        assert not notes.note_row(db, early["operation"])
    stale = c.opening(web, first, note)
    assert stale["project"]["locked"] and stale["data"]["record"]["latest"]["revision"] == 2
    assert c.post(web, "save", form).json()["replayed"]
    assert c.post(web, "analyze", q).status_code == 409
    assert c.download(web, note) == original
    latest = stale["data"]["record"]["latest"]
    assert c.post(web, "open", {"identity": latest["id"], "note": note["ref"]}).status_code == 409
    issued = web.get(c.URL).json()
    assert issued["items"][0]["ref"]["id"] == latest["id"] and not issued["items"][0]["locked"]
    earlier = web.get(c.URL, params={"before": latest["id"]}).json()
    assert earlier["items"] == issued["items"][1:] and earlier["items"][0]["locked"]

    parent = context["parent"]
    newer = parent["form"] | {"operation": str(uuid4()), "base": parent["ref"], "note": "新保持版"}
    holds.save(project, holding.Save.model_validate(newer))
    now = c.post(web, "open", {"identity": latest["id"]}).raise_for_status().json()
    assert now["project"]["locked"] and now["data"]["outdated"]
    assert c.post(web, "analyze", c.query(now["data"]["record"], c.ROOT)).status_code == 409
    assert c.download(web, note) == original
