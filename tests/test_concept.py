"""Commission, physical alternatives and the irreversible boundary of a first edition."""

from copy import deepcopy
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import concept_cases as c
from server import concept, concept_records
from server.api import create_app
from server.concept_intent import Request, interpret
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.b.HEADERS) as client:
        yield client


@pytest.fixture(scope="module")
def files():
    return c.b.files()


@pytest.fixture(scope="module")
def proposal(web, files):
    return c.post(web, files, c.request(files))


def analyze(files, brief=c.BRIEF, **changes):
    req = Request.model_validate(c.request(files, brief, **changes))
    terms = interpret(req)
    return terms, concept.compare(req.facts, terms, [20, 32])


def test_only_common_110_is_a_physical_option(proposal):
    r = proposal["record"]
    p = proposal["preview"]
    assert r["ready"] and not r["issues"] and r["model"] == "local-rules"
    assert r["review"] == p["fingerprint"] and r["study"]["common"] == [110]
    assert len(r["functions"]) == 6 and r["study"]["bound"] == 6 and r["study"]["excluded"]
    assert [e["lands"] for e in r["inputs"]] == [["L1", "L3"], ["L2", "L4"]]
    assert [o["height"] for o in r["study"]["options"] if o["possible"]] == [47.79, 40.47, 41.52]
    d = p["report"]["decision"]
    assert d["stop"] == "shared" and d["shared"] == 6.675 and d["outcome"] == "range"
    assert d["range"]["required"] == pytest.approx(5.644013937, abs=1e-9)
    for s in p["report"]["states"]:
        row = next(
            o for o in r["study"]["options"] if o["angle"] == 110 and o["diameter"] == s["diameter"]
        )
        assert row["height"] == s["cut"]["height"]
        assert [s["cut"][k] for k in ("zMin", "zMax")] == pytest.approx(row["extremes"], abs=1e-9)
        assert s["geometry"]["ok"] and s["terms"]["side"] == "left"


@pytest.mark.parametrize(
    "text",
    [
        "不看轴心，改用上母线",
        "不是中心线，是上切线",
        "上母线",
        "外圆最高点",
        "不要用轴线，请按顶母线",
    ],
)
def test_upper_generatrix_correlates_radius_and_changes_principle(files, text):
    it, study = analyze(files, "轴件检测允许换型停机。" + text)
    assert it["target"] == "top" and study["bound"] == 12
    assert study["recommendation"] == "investigate" and not study["common"]
    row = next(o for o in study["options"] if o["diameter"] == 20 and o["angle"] == 110)
    assert row["interval"][0] > row["interval"][1] and row["height"] is None
    # A looser drawing can admit top control, never attach it to an axis assembly.
    _, wider = analyze(files, "检测工位，允许停机，上母线", tolerance=0.2)
    assert wider["common"] and any(o["possible"] for o in wider["options"])


@pytest.mark.parametrize(
    "suffix",
    [
        "移动基座",
        "把头往上移",
        "改动检测头",
        "给基座打孔",
        "更换测头",
        "只读",
        "不要建模",
        "共用一个固定V座",
        "必须用同一支承座",
        "顶部压紧",
        "两件同时",
        "测头扩程",
        "基座孔距改到别处",
        "把定位高度改为62mm",
        "轴心60±0.20mm",
        "轴心60±0.1英寸",
        "轴心和上母线同时控制",
    ],
)
def test_hard_boundary_or_unrepresented_condition(files, suffix):
    it, study = analyze(files, c.BRIEF + suffix)
    assert it["issues"] and study["recommendation"] != "exchange"


@pytest.mark.parametrize("name", ["height", "tolerance", "diameterTolerance", "microns", "pitch"])
def test_unknown_is_never_a_catalogue_default(files, name):
    it, study = analyze(files, **{name: None})
    assert it["issues"] and study["recommendation"] == "clarify"
    assert bool(study["options"]) == (name == "pitch")


def test_ambiguous_and_corrected_inputs(files):
    it, _ = analyze(files, "检测工位，允许停机，上方要让开")
    assert it["target"] == "missing" and it["issues"]
    it, _ = analyze(files, "检测工位，允许停机，上母线还是轴心")
    assert it["target"] == "missing"
    it, study = analyze(files, "检测工位，允许停机，上母线", target="axis")
    assert it["corrected"] and it["target"] == "axis" and study["recommendation"] == "exchange"
    it, study = analyze(files, "检测工位，轴心，不允许换型停机")
    assert it["cycle"] == "continuous" and study["recommendation"] == "investigate"
    for text in ("不停机", "不允许停机"):
        it, _ = analyze(files, c.BRIEF + text, cycle="batch")
        assert it["issues"]
    it, study = analyze(files, "轴心，允许停机换座，测头和基座不动")
    assert not it["issues"] and study["recommendation"] == "exchange"


def test_split_only_and_grid(files):
    it, study = analyze(files, microns=32)
    assert not it["issues"] and study["split"] and study["angle"] is None
    options = {(r["diameter"], r["angle"]): r for r in study["options"]}
    assert options[32, 110]["grid"] == 0 and options[32, 110]["interval"] == pytest.approx(
        [40.465402, 40.469776], abs=1e-6
    )
    assert options[32, 120]["grid"] == 2 and options[32, 120]["height"] == 41.52
    assert not options[20, 120]["flank"]


def test_originals_and_permissions(web, files, proposal):
    query = c.request(files)
    assert c.send(web, files[::-1], query).status_code == 409
    assert c.send(web, files, query | {"extension": 6}).status_code == 422
    assert c.send(web, files, c.request(files, protected=1)).status_code == 422
    cmd = c.command(proposal)
    assert c.send(web, files, cmd | {"choice": "fixed"}).status_code == 422
    assert (
        c.send(web, files, cmd | {"request": c.request(files, protected=False)}).status_code == 409
    )
    assert c.send(web, files, cmd | {"request": c.request(files, microns=32)}).status_code == 409
    assert (
        c.send(
            web, files, cmd | {"request": c.request(files, brief=c.BRIEF + "先只读")}
        ).status_code
        == 409
    )
    assert c.send(web, files, cmd | {"confirm": cmd["confirm"][::-1]}).status_code == 409
    assert c.send(web, files, cmd | {"expected": "0" * 64}).status_code == 409
    assert web.get(c.b.URL + "/" + cmd["operation"]).status_code == 409
    assert web.get(c.URL + "/" + cmd["operation"]).status_code == 409


def test_missing_datum_no_guess_and_common_stop(web, files):
    query = c.request(files)
    query["parts"][0]["brief"] = "测 L1"
    value = c.post(web, files, query)
    assert not value["record"]["ready"] and "定位端" in value["record"]["issues"][0]
    assert c.send(web, files, c.command(value)).status_code == 409
    query = c.request(files, oneStop=True)
    query["parts"][0]["brief"] = "测 L1，右端定位"
    value = c.post(web, files, query)
    assert (
        not value["record"]["ready"]
        and value["preview"]["report"]["decision"]["outcome"] == "blocked"
    )


def test_atomicity_replay_and_source_loss(web, files, proposal, monkeypatch):
    cmd = c.command(proposal)
    key = cmd["operation"]

    def missing(*args, **kwargs):
        raise ObjectUnavailable("test")

    with monkeypatch.context() as ctx:
        ctx.setattr(concept_records, "unpack", missing)
        assert c.send(web, files, cmd).status_code == 503
    # Fail after both inserts, both roll back.
    assert (
        web.get(c.b.URL + "/" + key).status_code == 409
        and web.get(c.URL + "/" + key).status_code == 409
    )
    first = c.post(web, files, cmd)["edition"]
    assert c.post(web, files, cmd)["replayed"]
    assert c.send(web, files, cmd | {"title": "另一任务"}).status_code == 409
    assert web.get(c.URL).json()["items"][0]["ref"] == first["ref"]
    assert web.get(c.URL + "?before=" + str(uuid4())).status_code == 409
    assert c.open_project(web, key)["record"] == proposal["record"]
    blob = c.archive(web, first["ref"])
    with ZipFile(BytesIO(blob)) as z:
        assert set(z.namelist()) == {"concept.json", "sha256.txt", "review.zip", "readme.txt"}
        assert z.read("review.zip") == c.b.handover(web, first["ref"])
        assert b"bucket" not in z.read("concept.json")
    ref = first["ref"] | {"seal": "2" * 64}
    assert web.post(c.URL + "/handover", json=ref).status_code == 409
    with web.app.state.projects.connect() as db:
        row = concept_records.fetch(db, key)
        with pytest.raises(ObjectUnavailable):
            concept_records.unpack(row | {"seal": "7" * 64}, first)
        broken = deepcopy(first)
        broken["proof"]["fingerprint"] = "3" * 64
        with pytest.raises(ObjectUnavailable):
            concept_records.unpack(row, broken)
    monkeypatch.setattr(web.app.state.projects.store, "read_review", missing)
    assert web.get(c.URL + "/" + key).status_code == 503
    assert web.post(c.URL + "/handover", json=first["ref"]).status_code == 503
