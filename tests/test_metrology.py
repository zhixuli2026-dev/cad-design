"""Distance windows are hypotheses, not an authorization or a new support."""

import json
from io import BytesIO
from itertools import product
from math import cos, radians, sqrt, tan
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from dev import find_cli
from scripts import metrology_cases as c
from server import holding
from server import holding_records as holds
from server import metrology as m
from server import metrology_plan as planner
from server import metrology_records as records
from server import metrology_source as sources
from server.api import create_app
from server.projects import Conflict
from server.storage import ObjectUnavailable


def fixture(folder="service", key="first"):
    base = Path(__file__).resolve().parents[1] / "docs/evidence/data/v054" / folder
    j = json.loads((base / "journal.json").read_bytes())
    return (base / (key + ".zip")).read_bytes(), j[key], j["parent"], j["mechanical"], j["review"]


RAW, PARENT, MOUNT, MECH, REVIEW = fixture()
SOURCE = sources.extract(RAW, PARENT, MOUNT, MECH, REVIEW)
Q = m.initial(m.Ref.model_validate(PARENT["ref"]), SOURCE)


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.HEADERS) as client:
        yield client


@pytest.mark.parametrize(
    "folder,sides",
    [("service", [1, 1]), ("gl", [-1, 1]), ("step/web", [-1, -1]), ("transfer", [1, 1])],
)
def test_transferred_sources_are_not_inferred_from_side_or_land(folder, sides):
    src = sources.extract(*fixture(folder))
    p = m.compute(m.initial(m.Ref.model_validate(src["hold"]), src), src)["report"]
    assert p["axisOk"] and p["distanceOnly"] == (folder != "service")
    assert [s["side"] for s in p["states"]] == sides
    assert not p["production"] and not p["qualified"]
    assert all(s["chain"] == s["original"] for s in p["states"])
    assert all(r["span"] == [a, 12.645] for r, a in zip(p["recommend"], (3, 6), strict=True))
    assert p["shift"] == pytest.approx([5.64401393716, 0.11449420456])
    assert not p["shiftFits"]


@pytest.mark.parametrize("delta", [10, 20, 29, 30, 31, 32, 60])
def test_samples_bound_intermediate_states_and_share_radius(delta):
    for s in SOURCE["states"]:
        limits = m.chain(s, delta)
        xs = []
        for dr, db, dh, de in product((-1, 0, 1), repeat=4):
            r = s["diameter"] / 2 + dr * 0.05
            a = radians(55 + db * 0.02)
            z = s["height"] + dh * delta / 1000 + r * sqrt(1 + 1 / tan(a) ** 2)
            x = r * cos(a)
            assert 5.5 < x < 12
            xs.append(22 - sqrt((r + 63 - z) * (r - 63 + z)) + de * 0.1)
        assert limits["interval"] == pytest.approx([min(xs), max(xs)], abs=1e-10)
        assert limits["corners"] == 16
        assert limits["axisOk"] == (delta <= limits["limitUm"])
        for k in ("near", "far"):
            t = limits["poses"][k]
            assert t["contributions"][3] == pytest.approx(t["offset"])
            assert sum(t["contributions"]) == pytest.approx(
                t["reading"] - limits["poses"]["nominal"]["reading"]
            )


@pytest.mark.parametrize(
    "line,case,touched",
    [
        ("试名义量程", "nominal", 4),
        ("只平移量程", "translate", 4),
        ("两批各留 0.2 毫米", "plan", 4),
        ("P01 远端改为 12.5 mm", "window", 2),
        ("大轴交线总偏差改为 ±32 μm", "root", 2),
        ("φ20交线高度偏差±20微米", "root", 2),
        ("只改P02近端 = 6.1 mm", "window", 2),
        ("把测头前移 5 mm", "guard", 0),
        ("放行", "guard", 0),
        ("基座移 1 mm", "guard", 0),
        ("小轴改成 30", "clarify", 0),
        ("P02改为7", "clarify", 0),
        ("P02远端改到4 mm", "clarify", 0),
        ("请改两条线", "clarify", 0),
        ("小轴交线总偏差±7μm", "clarify", 0),
        ("两条线各留0.6mm", "clarify", 0),
        ("P02远端7 mm同时移动测头", "guard", 0),
        ("两批各留 0.2 mm 并放行", "guard", 0),
    ],
)
def test_request_scope(line, case, touched):
    p, a = planner.plan(Q, SOURCE, line)
    assert a["kind"] == case and len(a["affected"]) == touched
    if not touched:
        assert p == m.compute(Q, SOURCE)
    if case == "window":
        assert all(line.lower().find(t[-3:].lower()) != -1 for t in a["affected"])
    if case == "root":
        assert len(p["report"]["modified"]) == 1
    if case == "nominal":
        assert all(
            l["candidate"]["nominal"]["state"] == "inside"
            for s in p["report"]["states"]
            for l in s["lines"]
        )
        assert p["report"]["margin"] == pytest.approx(-0.144013937)
    if case == "translate":
        assert p["report"]["selected"] == {
            "diameter": 32,
            "code": "P02",
            "pose": "near",
            "kind": "distance",
        }


def test_extra_room_does_not_relax_support():
    q = planner.propose(planner.patch(Q, reserve=0.2), SOURCE)
    p = m.compute(q, SOURCE)["report"]
    assert q.p01.pair() == [3, 12.845] and q.p02.pair() == [5.914, 12.845]
    assert p["margin"] == pytest.approx(0.00049420456565) and p["distanceOnly"]
    above, advice = planner.plan(q, SOURCE, "大轴交线偏差±32微米")
    r = above["report"]
    assert advice["affected"] == ["32-P01", "32-P02"]
    assert not r["distanceOnly"] and r["coverage"] == "inside" and r["originalFits"]
    assert r["states"][0] == p["states"][0]
    assert r["states"][1]["chain"]["heights"][1] > 60.1 and r["states"][1]["chain"]["limitUm"] == 31
    assert planner.plan(m.Spec.model_validate(r["spec"]), SOURCE, "恢复交线偏差")[0]["report"] == p


@pytest.mark.parametrize(
    "n,outcome",
    [(12.644012, "outside"), (12.644013, "edge"), (12.644014, "edge"), (12.644015, "inside")],
)
def test_precision(n, outcome):
    q = planner.patch(Q, p01={"near": 3, "far": n}, p02={"near": 6, "far": 12.645})
    r = m.compute(q, SOURCE)["report"]
    assert r["coverage"] == outcome and r["distanceOnly"] == (outcome == "inside")


@pytest.mark.parametrize(
    "patch",
    [
        {"root20": True},
        {"root32": 32.1},
        {"root32": 61},
        {"reserve": -1},
        {"reserve": 0.0001},
        {"reserve": float("nan")},
        {"qualified": True},
        {"production": True},
        {"offset": 0.01},
        {"p01": {"near": 6, "far": 5}},
        {"p02": {"near": 0, "far": 30.01}},
        {"p01": {"near": 2, "far": 12.1234567}},
    ],
)
def test_reject_nonrepresentable_inputs(patch):
    with pytest.raises(ValidationError):
        m.Spec.model_validate(Q.model_dump() | patch)


def test_wrong_assembly_and_source():
    for args in [
        (RAW[:-1], PARENT, MOUNT, MECH, REVIEW),
        (RAW, PARENT, MOUNT, MECH, fixture("gl")[4]),
        (RAW, PARENT, fixture("gl")[2], MECH, REVIEW),
        (RAW, PARENT | {"revision": 5}, MOUNT, MECH, REVIEW),
    ]:
        with pytest.raises(Conflict):
            sources.extract(*args)
    with pytest.raises(Conflict):
        m.compute(Q, SOURCE | {"hold": MECH["ref"]})


def test_right_step_lost_versions_and_upload(web, monkeypatch):
    parent, *_ = c.upstream(web, "right")
    p, _ = c.opening(web, parent)
    assert [s["side"] for s in p["report"]["states"]] == [-1, -1]
    q, _ = c.trial(web, p, intent="恢复原量程")
    assert not q["report"]["distanceOnly"]
    cmd = c.command(q)
    assert c.post(web, "save", cmd | {"note": " "}).status_code == 422
    assert c.post(web, "save", cmd | {"expected": p["fingerprint"]}).status_code == 409
    assert (
        c.post(web, "preview", {"base": None, "spec": cmd["spec"], "production": True}).status_code
        == 422
    )

    def fail(*args):
        raise ObjectUnavailable("故意缺件")

    project = web.app.state.projects
    with monkeypatch.context() as ctx:
        ctx.setattr(project.store, "save_export", fail)
        assert c.post(web, "save", cmd).status_code == 503
    with project.connect() as db:
        assert records.last(db, parent["ref"]["id"]) is None
    first = c.save(web, cmd)
    assert c.post(web, "save", cmd).json() == {"record": first, "replayed": True}
    assert c.post(web, "save", cmd | {"note": "变更"}).status_code == 409
    assert c.post(web, "handover", first["ref"] | {"seal": "0" * 64}).status_code == 409
    with project.connect() as db:
        row = records.find(db, first["ref"]["id"])
        for edit in [
            {"revision": 7},
            {"seal": "0" * 64},
            {"holding_id": uuid4()},
            {"parent": uuid4()},
        ]:
            with pytest.raises(ObjectUnavailable):
                records.unpack(row | edit)
        assert records.unpack(row)[1]["version"] not in ("", "null", None)
    for method in ("read_review", "read_export"):
        with monkeypatch.context() as ctx:
            ctx.setattr(project.store, method, fail)
            assert c.post(web, "open", {"hold": parent["ref"], "identity": None}).status_code == 503
            assert c.post(web, "handover", first["ref"]).status_code == 503
    with ZipFile(BytesIO(c.download(web, first))) as z:
        assert json.loads(z.read("metrology.json"))["proof"] == q
        assert z.read("holding.zip") == c.h.download(web, parent)


@pytest.mark.parametrize("parent_wins", [False, True])
def test_interleaved_writer(web, monkeypatch, parent_wins):
    parent, *_ = c.upstream(web)
    p, _ = c.opening(web, parent)
    first = c.save(web, c.command(p))
    before = c.download(web, first)
    plan, _ = c.trial(web, p, first, "按两批反求量程")
    early = c.command(plan, first)
    rival = c.command(p, first, note="保留失效分析")
    newer = parent["form"] | {
        "operation": str(uuid4()),
        "base": parent["ref"],
        "note": "另存保持版",
    }
    project = web.app.state.projects
    write = project.store.save_export

    def race(scope, op, raw):
        entry = write(scope, op, raw)
        if str(op) == early["operation"]:
            if parent_wins:
                holds.save(project, holding.Save.model_validate(newer))
            else:
                records.save(project, m.Save.model_validate(rival))
        return entry

    with monkeypatch.context() as ctx:
        ctx.setattr(project.store, "save_export", race)
        assert c.post(web, "save", early).status_code == 409
    with project.connect() as db, pytest.raises(Conflict):
        records.find(db, early["operation"])
    assert c.post(web, "preview", {"spec": early["spec"], "base": first["ref"]}).status_code == 409
    response = (
        c.post(web, "open", {"hold": parent["ref"], "identity": None}).raise_for_status().json()
    )
    assert response["outdated"] == parent_wins
    assert response["record"]["form"] == (first["form"] if parent_wins else rival)
    assert c.download(web, first) == before


def test_libm_last_bit_does_not_change_saved_report(monkeypatch):
    from math import inf, nextafter

    # The sine and cosine below are perturbed in opposite directions to
    # exercise the full payload, not just the visible six-place readout.
    original_sin, original_cos = m.sin, m.cos
    inputs = [planner.patch(Q, root20=um, root32=70 - um) for um in range(10, 61)]
    before = [m.compute(q, SOURCE) for q in inputs]
    for sign in (-1, 1):

        def shift(value, sign=sign):
            return nextafter(nextafter(value, sign * inf), sign * inf)

        monkeypatch.setattr(m, "cos", lambda a, f=shift: f(original_cos(a)))
        monkeypatch.setattr(m, "sin", lambda a, f=shift: -f(-original_sin(a)))
        assert [m.compute(q, SOURCE) for q in inputs] == before
    assert m.compute(planner.patch(Q, root20=31), SOURCE) != m.compute(Q, SOURCE)
