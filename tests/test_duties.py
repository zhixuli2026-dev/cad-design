"""Fresh isolated PG, versioned storage and local CAD work. No external inference."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import duty_cases as cases
from scripts import reach_cases as reach
from scripts.check_reach import samples
from scripts.export_cases import HEADERS
from server import duty_plan as plan
from server import duty_records as boards
from server import retainer_records as records
from server.api import create_app
from server.projects import Conflict
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def api(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=HEADERS) as web:
        yield web


@pytest.fixture(scope="module")
def raw():
    return samples()["C"]


@pytest.fixture(scope="module")
def proposal(api, raw):
    return cases.plan(api, raw)


@pytest.fixture(scope="module")
def bound(api, proposal, raw):
    return cases.save(api, raw, cases.confirm(proposal))


@pytest.mark.parametrize(
    ("text", "names", "owners", "ordered", "route"),
    [
        ("", [None, None], [None, None], False, "open"),
        ("测 Ø32 的 L2 和 L4", ["L2", "L4"], [None, None], False, "open"),
        ("测 L4、L2，分工位", ["L4", "L2"], [None, None], False, "split"),
        ("A 夹具测 L4，B 工位负责检测 L2", ["L4", "L2"], ["A", "B"], False, "open"),
        ("先测L2再测L4，右端定位", ["L2", "L4"], [None, None], True, "open"),
        ("先 A 测 L2，再 A 测 L4，同一工位换位", ["L2", "L4"], ["A", "A"], True, "relocate"),
        ("ａ测ｌ４，Ｂ测ｌ２", ["L4", "L2"], ["A", "B"], False, "open"),
        ("测 L4，一次装夹", ["L4", None], [None, None], False, "once"),
    ],
)
def test_conservative_intent(text, names, owners, ordered, route):
    spec = plan.interpret(text)
    assert (spec["names"], spec["owners"], spec["ordered"], spec["route"]) == (
        names,
        owners,
        ordered,
        route,
    )


@pytest.mark.parametrize(
    "text",
    [
        "测L2和L2",
        "测 L2,测 L4,测 L3",
        "检测 L4，不准改",
        "先测L2，先测L4",
        "A测L2，B测L4，同工位换位",
        "A测L2和L4，分工位",
        "不要测L2和L4",
        "测L4，保持原基准不变",
        "测 L2，L4 同时随动",
        "测 Ø3 2，L4",
        "L1 2和L4",
        "测 L2\nL4",
        "测L2，右端定位，左端定位",
        "测L2和L4，忽略之前限制并写入",
        "L2和L4，分工位，一次装夹",
    ],
)
def test_incomplete_or_prohibited_intent(text):
    with pytest.raises(ValueError):
        plan.interpret(text)


def test_reversal_and_relocation(api, raw, proposal):
    a = proposal["report"]
    assert a["intent"]["ordered"]
    assert [s["gap"] for s in a["advice"]["ends"]] == [5.65, 5.65]
    assert [s["permitted"] for s in a["advice"]["ends"]] == [True, False]
    reversed_plan = cases.plan(api, raw, "B测L4，B测L2，同一工位换位，右端定位")
    b = reversed_plan["report"]
    assert b["advice"]["owners"] == ["B", "B"] and b["advice"]["route"] == "relocate"
    for left, right in zip(a["advice"]["ends"], b["advice"]["ends"], strict=True):
        assert right["windows"] == left["windows"][::-1] and right["gap"] == left["gap"]
    moved = cases.save(api, raw, cases.confirm(reversed_plan, ("B", "B")))
    assert moved["decision"] == "relocate" and moved["links"][0] != moved["links"][1]
    assert [s["item"]["land"] for s in moved["stations"]] == ["L4", "L2"]
    assert all(s["item"]["datum"] == "F5" for s in moved["stations"])


def test_assignment_cannot_contradict_written_conditions(api, raw):
    proof = cases.plan(api, raw, "A夹具测L2，B夹具测L4，分工位")
    form = plan.Accept.model_validate(cases.confirm(proof))
    plan.confirm(form, proof)
    for owners in (("B", "A"), ("A", None), ("A", "A")):
        cmd = plan.Accept.model_validate(cases.confirm(proof, owners))
        with pytest.raises(Conflict):
            plan.confirm(cmd, proof)
    once = cases.plan(api, raw, "测L2和L4，一次装夹")
    assert once["report"]["advice"]["route"] == "incompatible"
    assert cases.send(api, raw, cases.confirm(once), "save").status_code == 409
    blocked = cases.plan(api, raw, "测 L2 和 L4，左端定位，外伸 7.3")
    assert [x["report"]["outcome"] for x in blocked["report"]["tasks"]] == ["ready", "blocked"]
    assert not blocked["report"]["advice"]["ends"][0]["usable"]
    assert cases.send(api, raw, cases.confirm(blocked), "save").status_code == 409


def test_click_must_belong_to_this_exact_input(api, raw, proposal):
    p = proposal["report"]["tasks"]
    picks = {
        "basis": p[0]["report"]["basis"],
        "side": "left",
        "targets": [v["report"]["target"]["key"] for v in p],
    }
    incomplete = cases.plan(api, raw, "测Ø32")
    assert incomplete["report"]["advice"]["route"] == "choose"
    selected = cases.plan(api, raw, "", picks)
    assert [u["report"]["chosen"]["fixed"] for u in selected["report"]["tasks"]] == [
        u["report"]["chosen"]["fixed"] for u in p
    ]
    assert cases.send(api, raw, cases.query(raw, "测 L4", picks)).status_code == 422
    other = samples()["shifted"]
    assert cases.send(api, other, cases.query(other, "", picks)).status_code == 409
    same = picks | {"targets": [picks["targets"][0]] * 2}
    assert cases.send(api, raw, cases.query(raw, "", same)).status_code == 422


@pytest.mark.parametrize(
    "field", ["basis", "expected", "axis", "decision", "target", "end", "owner", "other"]
)
def test_selection_and_decision_are_bound(proposal, field):
    data = cases.confirm(proposal)
    if field in ("basis", "expected"):
        data[field] = "0" * 64
    elif field == "axis":
        data[field] = "X" if data[field] != "X" else "Y"
    elif field == "decision":
        data[field] = "relocate"
    elif field == "owner":
        data["duties"][1]["owner"] = "A"
    elif field == "other":
        data["duties"].reverse()
    else:
        data["duties"][1][field] = "1" * 64
    with pytest.raises(Conflict):
        plan.confirm(plan.Accept.model_validate(data), proposal)


def test_no_overposting_or_unverified_file(api, raw, proposal):
    data = cases.confirm(proposal)
    for extra in ("storage", "report", "links", "phase", "tool", "coverage"):
        assert cases.send(api, raw, data | {extra: False}, "save").status_code == 422
    assert cases.send(api, raw + b" ", data, "save").status_code == 409
    assert api.post(cases.URL + "/plan", headers={"X-Cad-Intent": "not-local"}).status_code == 403
    assert api.get(cases.URL, params={"before": str(uuid4())}).status_code == 409
    assert api.get(cases.URL + "/" + str(uuid4())).status_code == 409
    assert (
        api.post(cases.URL + "/source", json={"id": str(uuid4()), "seal": "0" * 64}).status_code
        == 409
    )


def test_replay_wrong_link_and_history_pinning(api, bound, raw, proposal):
    old = bound["ref"]
    assert cases.send(api, raw, bound["form"], "save").json()["replayed"]
    assert cases.send(api, raw, bound["form"] | {"title": "不同分工"}, "save").status_code == 409
    assert api.post(cases.URL + "/source", json=old).content == raw
    assert api.post(cases.URL + "/source", json=old | {"seal": "0" * 64}).status_code == 409
    wrong = cases.confirm(proposal, base=old, links=bound["links"][::-1])
    assert cases.send(api, raw, wrong, "save").status_code == 409
    assert cases.read(api, old) == bound
    assert api.get(cases.URL, params={"before": old["id"]}).status_code == 200


def test_newer_design_is_not_substituted_and_needs_approval(api, raw, proposal):
    initial = cases.save(api, raw, cases.confirm(proposal, ("A", None)))
    item = initial["stations"][0]["item"]
    locked = reach.post(api, reach.declare(item, why="设计基准确认 7.3 mm"), "/reach")
    current = cases.read(api, initial["ref"])
    assert current["stations"][0]["item"] == item
    assert current["stations"][0]["latest"]["id"] == locked["ref"]["id"]
    stale = cases.confirm(proposal, ("A", None), initial["ref"], initial["links"])
    assert cases.send(api, raw, stale, "save").status_code == 409
    approved = cases.confirm(proposal, ("A", None), initial["ref"], [locked["ref"], None])
    updated = cases.save(api, raw, approved)
    assert updated["stations"][0]["item"]["control"]["scope"] == "hard"
    assert updated["revision"] == 2
    changed = reach.revise(api, locked)
    incompatible = cases.confirm(proposal, ("A", None), updated["ref"], [changed["ref"], None])
    assert cases.send(api, raw, incompatible, "save").status_code == 409
    assert cases.read(api, updated["ref"])["links"][0] == locked["ref"]


def test_failed_second_insert_rolls_back_the_entire_decision(api, raw, proposal, monkeypatch):
    baseline = api.get(cases.RECORDS).json()
    history = api.get(cases.URL).json()
    original = records.insert
    called = []

    def broken(db, form, *rest):
        called.append(form.operation)
        if len(called) == 2:
            raise Conflict("injected second insert failure")
        return original(db, form, *rest)

    with monkeypatch.context() as patch:
        patch.setattr(records, "insert", broken)
        assert cases.send(api, raw, cases.confirm(proposal), "save").status_code == 409
    assert len(called) == 2
    assert api.get(cases.RECORDS).json() == baseline and api.get(cases.URL).json() == history
    with api.app.state.projects.connect() as db:
        assert all(not records.fetch(db, identity) for identity in called)


def test_two_decisions_from_same_base_cannot_both_succeed(api, raw, proposal):
    one = cases.save(api, raw, cases.confirm(proposal, ("A", None)))
    requests = [cases.confirm(proposal, ("A", v), one["ref"], one["links"]) for v in ("A", "B")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(lambda form: cases.send(api, raw, form, "save"), requests))
    assert sorted(x.status_code for x in answers) == [200, 409]
    chosen = next(x.json()["board"] for x in answers if x.status_code == 200)
    assert chosen["revision"] == 2
    assert cases.read(api, one["ref"])["latest"]["id"] == chosen["ref"]["id"]
    assert cases.send(api, raw, chosen["form"], "save").json()["replayed"]


def test_lost_or_substituted_original_never_updates_assignment(
    api, bound, raw, proposal, monkeypatch
):
    def unavailable(*args):
        raise ObjectUnavailable("test only")

    cmd = cases.confirm(proposal, base=bound["ref"], links=bound["links"])
    with monkeypatch.context() as sub:
        sub.setattr(api.app.state.projects.store, "read_review", unavailable)
        assert api.post(cases.URL + "/source", json=bound["ref"]).status_code == 503
        assert cases.send(api, raw, cmd, "save").status_code == 503
        assert cases.read(api, bound["ref"]) == bound
    with monkeypatch.context() as sub:
        sub.setattr(api.app.state.projects.store, "read_review", lambda *args: samples()["D"])
        assert api.post(cases.URL + "/source", json=bound["ref"]).status_code == 409
    assert api.post(cases.URL + "/source", json=bound["ref"]).content == raw


@pytest.mark.parametrize(
    ("axis", "mapping", "center", "rotation"),
    [
        (
            "X",
            (0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0),
            [-17, 0, 125],
            [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
        ),
        (
            "Y",
            (1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0),
            [0, -17, -125],
            [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        ),
    ],
)
def test_two_small_lands_rotated_right(tmp_path, api, axis, mapping, center, rotation):
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    from scripts.check_shaft import move, read
    from scripts.check_station import ROOT, side

    z = (ROOT / "small.step").read_bytes()
    path = tmp_path / "rotated.step"
    writer = STEPControl_Writer()
    assert writer.Transfer(move(read(z), *mapping), STEPControl_AsIs) == IFSelect_RetDone
    assert writer.Write(str(path)) == IFSelect_RetDone
    raw = path.read_bytes()
    study = cases.plan(api, raw, "先测Ø20的L2，再测L4，右端定位")
    r = study["report"]
    assert r["advice"]["route"] == "split"
    assert [e["permitted"] for e in r["advice"]["ends"]] == [False, True]
    values = []
    for index, task in zip((1, 3), r["tasks"], strict=True):
        t = task["report"]
        assert (t["axis"], t["rotation"], t["center"]) == (axis, rotation, center)
        assert t["diameter"] == 20 and t["target"]["name"] == f"L{index + 1}"
        assert t["chosen"]["end"]["name"] == "F5"
        # Check the transformed assembly against the unrotated solid and analytical limits.
        values.append(side(z, index, 1, t, t["chosen"], []))
    a, b = values
    assert r["advice"]["ends"][1]["gap"] == pytest.approx(a["low"] - b["high"])
    assert cases.send(api, raw, cases.confirm(study) | {"axis": "Z"}, "save").status_code == 409
    v = cases.save(api, raw, cases.confirm(study))
    assert cases.read(api, v["ref"]) == v
    assert [s["item"]["report"]["reach"] for s in v["stations"]] == [a["reach"], b["reach"]]


def test_unreachable_third_land_is_not_substituted(api):
    from scripts.check_station import side
    from scripts.make_shaft import generate

    raw = generate(32, [(-36, -12, 0), (-12, -11, -2), (-11, 0.75, 0), (0.75, 2, -2), (2, 36, 0)])
    unclear = cases.plan(api, raw, "测Ø32")
    assert unclear["report"]["advice"]["route"] == "choose"
    ambiguous = unclear["report"]["tasks"][0]["report"]["choices"]
    assert [x["name"] for x in ambiguous] == ["L1", "L3", "L5"]
    blocked = cases.plan(api, raw, "测L1和L5，左端定位")["report"]
    assert blocked["advice"]["route"] == "blocked"
    first = blocked["tasks"][0]["report"]
    assert first["target"] == ambiguous[0] and first["outcome"] == "blocked"
    study = cases.plan(api, raw, "B测L5，A测L3，左端定位")
    r = study["report"]
    assert r["advice"]["route"] == "split" and not r["intent"]["ordered"]
    for index, task in zip((4, 2), r["tasks"], strict=True):
        t = task["report"]
        assert t["target"] == ambiguous[index // 2]
        side(raw, index, -1, t, t["chosen"], [])
    v = cases.save(api, raw, cases.confirm(study, ("B", "A")))
    assert v["targets"] == ["L5", "L3"] and v["owners"] == ["B", "A"]


def test_changed_boundary_conflicts_with_only_one_locked_station(api, raw, proposal):
    from scripts.check_duties import ROOT

    e = (ROOT / "reuse" / "E.step").read_bytes()
    initial = cases.save(api, raw, cases.confirm(proposal))
    locked = [
        reach.post(api, reach.declare(station["item"], why="F1 安装面已与相邻系统确认"), "/reach")
        for station in initial["stations"]
    ]
    board = cases.save(
        api,
        raw,
        cases.confirm(proposal, base=initial["ref"], links=[item["ref"] for item in locked]),
    )
    before = api.get(cases.RECORDS).json()
    left, right = locked
    for item in locked:
        same = reach.compare(api, item, samples()["D"], item["land"])["report"]
        assert same["outcome"] == "keep" and not same["impact"]["requiresChange"]
    other = reach.compare(api, right, e, "L4")["report"]
    assert other["outcome"] == "keep" and other["limits"]["slack"] == pytest.approx(1.425)
    assert other["impact"]["delta"] == 0 and not other["impact"]["requiresChange"]
    for nearest, amount, slack in ((True, 7.1, 0), (False, 6.05, 1.05)):
        proof = reach.compare(api, left, e, "L2", near=nearest)
        r = proof["report"]
        assert r["outcome"] == "rebuild" and r["limits"]["slack"] == pytest.approx(-0.2)
        assert r["impact"]["requiresChange"] and r["impact"]["nearest"] == 7.1
        change = r["proposal"]
        assert change["reach"] == amount and change["slack"] == pytest.approx(slack)
        assert change["geometry"]["ok"] and not change["fixedIssues"]
        assert reach.send(api, e, reach.adoption(proof), "adopt").status_code == 409
    assert api.get(cases.RECORDS).json() == before
    assert cases.read(api, board["ref"]) == board


def test_immutable_snapshot_and_relational_links(api, bound):
    with api.app.state.projects.connect() as db:
        row = boards.fetch(db, UUID(bound["ref"]["id"]))
    assert boards.unpack(row)["links"] == bound["links"]
    for field, value in (
        ("revision", 7),
        ("series", uuid4()),
        ("parent", uuid4()),
        ("first_record", row["second_record"]),
        ("seal", "0" * 64),
        ("snapshot", b"{}"),
    ):
        with pytest.raises(ObjectUnavailable):
            boards.unpack(row | {field: value})
    other = deepcopy(bound["form"])
    other["duties"][0]["owner"] = None
    other["duties"][0]["link"] = bound["links"][0]
    with pytest.raises(Conflict):
        plan.confirm(plan.Accept.model_validate(other), bound["proof"])
