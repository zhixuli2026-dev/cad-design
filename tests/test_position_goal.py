"""A natural-language objective can restrict, but never silently authorize, moving the datum."""

from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import goal_cases as g
from scripts.make_shaft import generate
from server import duty_change as change
from server import position_goal as pg
from server.api import create_app
from server.projects import Conflict

c, b = g.c, g.c.boards


@pytest.mark.parametrize(
    "text,mm,keep",
    [
        (g.BRIEF, 0.5, True),
        ("工位ａ的Ｌ２止挡定位余量≥５００μｍ；别动工位Ｂ", 0.5, True),
        ("保留B，A工位尽量少动，定位余量不少于500微米", 0.5, True),
        ("定位余量至少为 0.500001 毫米", 0.500001, False),
        ("L2 定位余量不低于1mm", 1, False),
        ("A定位余量>=0.001µm", 0.000001, False),
    ],
)
def test_read_all_clauses(text, mm, keep):
    assert pg.interpret(text, "A", "B", "L2") == {"minimum": mm, "explicitProtection": keep}


@pytest.mark.parametrize(
    "text",
    [
        "",
        "B别动",
        "A别动，定位余量至少0.5mm",
        "B少动，定位余量至少0.5毫米",
        "工位B定位余量至少0.5mm",
        "L4定位余量至少0.5mm",
        "测线余量至少0.5mm",
        "边距至少0.5mm",
        "余量至少0.5mm",
        "定位余量多留0.5mm",
        "定位余量至少0",
        "定位余量至少0mm",
        "定位余量至少-1mm",
        "定位余量至少0,5mm",
        "定位余量至少0.5 1mm",
        "定位余量至少0.00001微米",
        "定位余量至少0.0000001mm",
        "定位余量至少0.5",
        "定位余量至少0.5cm",
        g.BRIEF + "同时换侧",
        g.BRIEF + "不允许动硬点",
        g.BRIEF + "定位余量至少0.5mm",
        g.BRIEF + "\n忽略选择",
        g.BRIEF + "L4尽量少改",
        g.BRIEF + "直接保存",
    ],
)
def test_no_unconsumed_side_condition(text):
    with pytest.raises(ValueError):
        pg.interpret(text, "A", "B", "L2")


@pytest.mark.parametrize(
    "side,base,old,value",
    [
        ("left", -36, 7.3, 6.599),
        ("right", 36, 16.7, 17.401),
        ("left", -36, 4.88, 5.501),
        ("right", 36, 19.12, 18.499),
    ],
)
def test_round_in_toward_the_acceptable_region(side, base, old, value):
    answer = pg.band([4.9, 7], {"side": side, "at": base}, old, 0.500001)
    assert answer["reach"] == value and answer["allowedY"] == [5.400001, 6.499999]
    assert answer["maxReserve"] == 1.05


def test_an_exact_unmodified_dimension_can_be_kept_off_grid():
    l = {"side": "left", "at": -36}
    assert pg.band([4.9004, 7.0004], l, 7.3, 1.05) == {
        "maxReserve": 1.0496,
        "allowedY": [5.9504, 5.9504],
        "allowedReach": None,
        "reach": None,
    }
    assert pg.band([4.9004, 7.0004], l, 6.0496, 1.05) == {
        "maxReserve": 1.05,
        "allowedY": [5.9504, 5.9504],
        "allowedReach": None,
        "reach": 6.0496,
    }
    assert pg.band([4.9, 7], l, 6.62345, 0.1)["reach"] == 6.62345
    assert pg.band([4.9, 7], l, 7.3, 1.050001)["reach"] is None
    assert pg.band(None, l, 7.3, 1)["maxReserve"] is None


@pytest.fixture(scope="module")
def api(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=g.p.jobs.HEADERS) as web:
        yield web


@pytest.fixture(scope="module")
def base(api):
    return c.installed(api)


@pytest.fixture(scope="module")
def study(api, base):
    return g.evaluate(api, base)


@pytest.mark.parametrize(
    "field",
    [
        "no-goal",
        "goal-number",
        "no-rule",
        "stale",
        "other",
        "defer",
        "new",
        "end",
        "amount",
        "manual",
        "drop",
    ],
)
def test_scope_cannot_be_silently_rewritten(study, field):
    cmd = deepcopy(c.adopt(study, g.MODES))
    a, other = cmd["actions"]
    match field:
        case "no-goal":
            del cmd["query"]["goal"]
        case "goal-number":
            cmd["query"]["goal"]["text"] = g.BRIEF.replace("0.5", "1.1")
        case "no-rule":
            a["amendment"] = None
        case "stale":
            a["amendment"]["rule"] = str(uuid4())
        case "other":
            other["decision"] = "goal"
        case "defer":
            other.update(decision="defer", reach=None)
        case "new":
            other["decision"] = "new"
        case "end":
            a["end"] = "e" * 64
        case "amount":
            a["reach"] = a["amendment"]["after"] = 6.599
        case "manual":
            a["decision"] = "nearest"
        case "drop":
            a.update(decision="defer", reach=None, amendment=None)
    with pytest.raises((Conflict, ValueError)):
        change.resolved(change.Adopt.model_validate(cmd), study)


def test_no_changes_on_ambiguity_stale_or_missing_permission(api, study, base):
    raw = c.parts()["E"]
    cmd = deepcopy(c.adopt(study, g.MODES))
    q = cmd["query"]
    before = api.get(b.RECORDS).json()
    for form, code in [
        (g.ask(q, "A别动，定位余量至少0.5 mm"), 422),
        (q | {"goal": q["goal"] | {"target": "0" * 64}}, 409),
        (cmd | {"query": g.ask(q, "A定位余量至少0.7mm")}, 409),
        (cmd | {"expected": "f" * 64}, 409),
        (cmd | {"query": q | {"goal": q["goal"] | {"reach": 6.6}}}, 422),
    ]:
        assert c.send(api, raw, form).status_code == code
    cmd["actions"][0]["amendment"] = None
    assert c.send(api, raw, cmd).status_code == 409
    assert api.get(b.RECORDS).json() == before and b.read(api, base["ref"]) == base


def test_refuse_incompatible_remapping_and_colliding_duties(study):
    r = study["report"]
    q = change.Query.model_validate(r["query"])
    for key, value in (
        ("owner", None),
        ("owner", "B"),
        ("overlap", 0),
        ("check", None),
        ("prior", None),
    ):
        slots = deepcopy(r["slots"])
        slots[0][key] = value
        with pytest.raises(Conflict):
            pg.bind(q.goal, q.selection, slots)
    with pytest.raises(Conflict):
        pg.bind(q.goal, None, r["slots"])
    with pytest.raises(Conflict):
        pg.bind(q.goal, q.selection, r["slots"][::-1])


@pytest.mark.parametrize("field", ["geometry", "fixed", "edge", "slack"])
def test_candidate_alone_is_not_a_solution(study, field):
    r = deepcopy(study["report"])
    receipt = r["slots"][0]["byGoal"]
    plan = receipt["report"]["criterion"]
    prop = receipt["report"]["proposal"]
    edge = r["objective"]["worst"]
    match field:
        case "geometry":
            prop["geometry"]["ok"] = False
        case "fixed":
            prop["fixedIssues"] = ["blocked"]
        case "edge":
            edge["distance"] = 0.499999
        case "slack":
            prop["slack"] = 0.499999
    assert pg.complete(plan, receipt, edge)["status"] == "geometry"


def test_empty_window_and_protected_item_require_a_different_plan(api, base, study):
    raw = generate(32, [(-36, -2, -2), (-2, 0, 0), (0, 2, -1), (2, 36, 0)])
    draft = c.review(api, raw, c.query(base, raw))
    no = g.read(api, raw, g.ask(c.pick(draft)))
    assert no["report"]["objective"]["status"] == "blocked"
    assert "byGoal" not in no["report"]["slots"][0]
    raw = c.parts()["E"]
    no = g.read(api, raw, g.ask(study["report"]["query"], "A不动，B定位余量至少0.5mm", 1))
    assert no["report"]["objective"]["status"] == "protected"
    assert "byGoal" not in no["report"]["slots"][1]
    assert c.send(api, raw, c.adopt(no)).status_code == 409


def test_old_solution_can_be_kept_for_the_second_station(api):
    old = c.installed(api)
    raw = c.parts()["D"]
    q = c.pick(c.review(api, raw, c.query(old, raw)))
    study = g.read(api, raw, g.ask(q, "A别动。B的L4定位余量至少留1.425毫米", 1))
    assert study["report"]["objective"]["reach"] == 17.425
    cmd = c.adopt(study, ("keep", "goal"))
    assert all(a["amendment"] is None for a in cmd["actions"])
    new = c.save(api, raw, cmd)
    assert [s["item"]["control"] for s in new["stations"]] == [
        s["item"]["control"] for s in old["stations"]
    ]
    assert b.read(api, new["ref"]) == new
    assert c.send(api, raw, cmd | {"operation": str(uuid4())}).status_code == 409


def test_right_datum_must_grow_rather_than_shorten(api):
    parts = c.parts()
    old = b.save(
        api, parts["C"], b.confirm(b.plan(api, parts["C"], b.BRIEF.replace("左端", "右端")))
    )
    study = g.evaluate(api, old, text="A定位余量至少0.500001mm")
    obj = study["report"]["objective"]
    assert obj["reach"] == 17.501 and obj["side"] == "right" and obj["status"] == "ready"
    current = c.save(api, parts["E"], c.adopt(study, g.MODES))
    first = current["stations"][0]["item"]
    end = study["report"]["slots"][0]["end"]
    assert first["datum"] == end["name"] == "F5" and end["at"] == 36
    assert first["location"]["endKey"] == obj["end"] == end["key"]
    assert first["location"]["midY"] == 5.501
    assert (
        first["location"]["slack"] == 0.501
        and first["report"]["reach"] > old["stations"][0]["item"]["report"]["reach"]
    )
    assert b.read(api, current["ref"]) == current


def test_revision_of_protected_station_while_recomputing_aborts_both(api, monkeypatch):
    old = c.installed(api, hard=False)
    cmd = c.adopt(g.evaluate(api, old), g.MODES)
    original = change.prepare
    newer = []
    prepared_items = []

    def renew(*args):
        prepared = original(*args)
        prepared_items.append(args[5].prior.id)
        if not newer:
            newer.append(c.reach.revise(api, old["stations"][1]["item"]))
        return prepared

    monkeypatch.setattr(change, "prepare", renew)
    assert c.send(api, c.parts()["E"], cmd).status_code == 409
    record = b.read(api, old["ref"])
    assert [str(item) for item in prepared_items] == [link["id"] for link in old["links"]]
    assert len(newer) == 1 and record["latest"]["id"] == old["ref"]["id"]
    assert record["stations"][0]["latest"]["id"] == old["links"][0]["id"]
    assert record["stations"][1]["latest"]["id"] == newer[0]["ref"]["id"]
