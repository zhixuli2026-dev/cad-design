"""An approved precedent can inform a new review but cannot replace evidence or approval."""

from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import precedent_cases as h
from scripts.make_shaft import generate
from server import duty_change as changes
from server import precedent
from server.api import create_app
from server.projects import Conflict
from server.storage import ObjectUnavailable

c, g, b = h.c, h.g, h.c.boards


@pytest.fixture(scope="module")
def api(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=h.p.jobs.HEADERS) as web:
        yield web


@pytest.fixture(scope="module")
def duty(api):
    return h.seed(api, "D")


@pytest.fixture(scope="module")
def preview(api, duty):
    return h.open_file(api, duty[1], c.parts()["E"])


@pytest.fixture(scope="module")
def study(api, preview):
    return g.read(api, c.parts()["E"], h.cite(preview))


def reconfirm(api, prior, *, owners=("A", "B"), links=None):
    raw = c.parts()["D"]
    task = b.send(api, raw, prior["form"]["query"]).raise_for_status().json()
    return b.save(api, raw, b.confirm(task, owners, prior["ref"], links or prior["links"]))


def test_recall_is_optional_and_has_a_traceable_reason(api, duty, preview, study):
    old, prior = duty
    n = preview["precedent"]
    a = n["basis"]
    assert n["status"] == "available" and "comparison" not in preview["report"]
    assert a["source"] == prior["ref"] and a["links"] == prior["links"]
    assert a["series"] == old["series"] == prior["series"] and a["revision"] == 3
    assert (a["lower"], a["upper"], a["window"]) == ("P02", "entry", [4.4, 7])
    assert (a["before"], a["after"], a["minimum"], a["achieved"]) == (7.3, 7.1, 0.5, 0.5)
    assert a["amended"] and a["evidence"] == "accepted-design"
    assert not {"text", "reason", "instruction", "command", "query"} & a.keys()
    r = study["report"]
    assert r["comparison"] == {
        "basis": a,
        "atCurrent": 0,
        "result": "adjust",
        "changedGoal": False,
        "currentWindow": [4.9, 7],
    }
    assert r["slots"][0]["check"]["report"]["outcome"] == "keep"
    assert r["objective"]["reach"] == 6.6 and r["objective"]["worst"]["distance"] == 1
    assert r["objective"]["target"] != a["target"]
    assert b.read(api, prior["ref"]) == prior


def test_no_history_other_boards_and_invalid_references(api, duty, preview):
    raw = c.parts()["E"]
    other = c.installed(api, hard=False)
    independent = h.open_file(api, other, raw)
    assert "precedent" not in independent
    own = g.read(api, raw, g.ask(c.pick(independent)))
    assert own["report"]["objective"]["reach"] == 6.6
    assert "comparison" not in own["report"]
    q = h.cite(preview)
    old, prior = duty
    for source in (other["ref"], old["ref"], prior["ref"] | {"seal": "0" * 64}):
        assert c.send(api, raw, q | {"precedent": source}).status_code == 409
    assert c.send(api, raw, q | {"base": other["ref"]}).status_code == 409
    assert c.send(api, raw, c.pick(preview) | {"precedent": prior["ref"]}).status_code == 409
    assert c.send(api, raw, q | {"selection": None}).status_code == 409
    assert c.send(api, raw, q | {"precedent": prior["ref"] | {"minimum": 0.1}}).status_code == 422


def test_no_transfer_on_same_diameter_wrong_place_or_unclear_split(api, duty, preview):
    e = c.parts()["E"]
    swapped = g.ask(c.pick(preview, ("L4", "L2")), h.TEXT) | {"precedent": duty[1]["ref"]}
    assert c.send(api, e, swapped).status_code == 409
    raw = generate(
        32, [(-36, -15, -2), (-15, -10, 0), (-10, -9, -1), (-9, -1.5, 0), (-1.5, 3, -1), (3, 36, 0)]
    )
    reply = h.open_file(api, duty[1], raw)
    note = reply["precedent"]
    assert note["status"] == "ambiguous" and note["clarify"] == 0
    manual = c.pick(reply, ("L4", "L6"))
    q = g.ask(manual, h.TEXT) | {"precedent": duty[1]["ref"]}
    assert c.send(api, raw, q).status_code == 409
    assert "comparison" not in c.review(api, raw, manual)["report"]


def test_segment_number_change_requires_new_selection(api, duty):
    raw = generate(
        32, [(-36, -24, -1), (-24, -15, -2), (-15, -1.75, 0), (-1.75, 2.75, -1), (2.75, 36, 0)]
    )
    reply = h.open_file(api, duty[1], raw)
    assert reply["precedent"]["status"] == "available"
    q = g.ask(c.pick(reply, ("L3", "L5")), h.TEXT) | {"precedent": duty[1]["ref"]}
    r = g.read(api, raw, q)["report"]
    assert r["comparison"]["basis"]["land"] == "L2" and r["objective"]["land"] == "L3"
    assert r["objective"]["reach"] == 6.6 and r["objective"]["status"] == "ready"


@pytest.mark.parametrize(
    "key",
    [
        "missing",
        "reach",
        "stale",
        "manual",
        "new",
        "protected",
        "defer",
        "skip",
        "query",
        "swapped",
        "different",
        "old-rule",
    ],
)
def test_no_authorization_may_be_inherited(study, key):
    cmd = deepcopy(c.adopt(study, g.MODES))
    q = cmd["query"]
    first, second = cmd["actions"]
    match key:
        case "missing":
            first["amendment"] = None
        case "reach":
            first["reach"] = 7.1
        case "stale":
            cmd["expected"] = "0" * 64
        case "manual":
            first["decision"] = "keep"
        case "new":
            first["decision"] = "new"
        case "protected":
            second["decision"] = "goal"
        case "defer":
            second.update(decision="defer", reach=None)
        case "skip":
            del q["precedent"]
        case "query":
            q["goal"]["text"] = h.TEXT.replace("0.5", "0.8")
        case "swapped":
            q["goal"]["target"] = q["selection"]["targets"][1]
        case "different":
            q["precedent"]["id"] = str(uuid4())
        case "old-rule":
            first["amendment"]["rule"] = str(uuid4())
    with pytest.raises((Conflict, ValueError)):
        changes.resolved(changes.Adopt.model_validate(cmd), study)


@pytest.mark.parametrize(
    "key",
    [
        "goal",
        "position",
        "window",
        "basis",
        "links",
        "evidence",
        "workpiece",
        "target",
        "axis",
        "trace",
        "result",
    ],
)
def test_reject_inconsistent_saved_decisions_after_resealing(study, key):
    evidence = deepcopy(study)
    r = evidence["report"]
    entry = r["comparison"]
    a = entry["basis"]
    match key:
        case "goal":
            entry["changedGoal"] = True
        case "position":
            entry["atCurrent"] = 0.5
        case "window":
            entry["currentWindow"] = [4.4, 7]
        case "basis":
            a["source"]["seal"] = "2" * 64
        case "links":
            a["links"].reverse()
        case "evidence":
            a["evidence"] = "manufactured"
        case "workpiece":
            a["workpiece"] = "1" * 64
        case "target":
            a["target"] = r["objective"]["target"]
        case "axis":
            a["axis"] = "X"
        case "trace":
            del r["comparison"]
        case "result":
            entry["result"] = "keep"
    evidence["fingerprint"] = h.p.signed(r)
    with pytest.raises(Conflict):
        changes.resolved(changes.Adopt.model_validate(c.adopt(evidence, g.MODES)), evidence)


def test_reassignment_and_manual_edit_even_if_returned_to_same_owner(api):
    _, prior = h.seed(api, "D")
    e = c.parts()["E"]
    switched = reconfirm(api, prior, owners=("B", "A"))
    restored = reconfirm(api, switched)
    draft = h.open_file(api, restored, e)
    note = draft["precedent"]
    assert note["status"] == "reassigned" and note["basis"]["source"] == prior["ref"]
    form = g.ask(c.pick(draft), h.TEXT) | {"precedent": prior["ref"]}
    assert c.send(api, e, form).status_code == 409


def test_human_releases_existing_hard_point(api):
    _, prior = h.seed(api, "D")
    e = c.parts()["E"]
    first = prior["stations"][0]["item"]
    edit = c.reach.post(
        api, c.reach.declare(first, scope="prefer", why="Q49 合成安装条件已另行确认"), "/reach"
    )
    assert c.send(api, e, c.query(prior, e)).status_code == 409
    changed = reconfirm(api, prior, links=[edit["ref"], prior["links"][1]])
    draft = h.open_file(api, changed, e)
    assert draft["precedent"]["status"] == "edited"
    form = g.ask(c.pick(draft), h.TEXT) | {"precedent": prior["ref"]}
    assert c.send(api, e, form).status_code == 409
    assert (
        g.read(api, e, g.ask(c.pick(draft), h.TEXT))["report"]["slots"][0]["check"]["report"][
            "control"
        ]["scope"]
        == "prefer"
    )


def test_unavailable_history_cannot_silently_attach(api, monkeypatch):
    _, prior = h.seed(api, "D")
    current = reconfirm(api, prior)
    raw = c.parts()["E"]
    draft = h.open_file(api, current, raw)
    assert draft["precedent"]["basis"]["source"] == prior["ref"]
    original = precedent.boards.unpack

    def missing(row):
        if str(row["id"]) == prior["ref"]["id"]:
            raise ObjectUnavailable("unavailable-test")
        return original(row)

    monkeypatch.setattr(precedent.boards, "unpack", missing)
    assert h.open_file(api, current, raw)["precedent"] == {"status": "unavailable"}
    assert c.send(api, raw, h.cite(draft)).status_code == 409
    assert "comparison" not in c.review(api, raw, c.pick(draft))["report"]


def test_deferred_source_loss_between_review_and_transaction(api, study, duty, monkeypatch):
    prior = duty[1]
    cmd = c.adopt(study, g.MODES)
    original = precedent.discover
    calls = []

    def changed(*args, lock=False):
        calls.append(lock)
        return {"status": "unavailable"} if lock else original(*args)

    monkeypatch.setattr(precedent, "discover", changed)
    assert c.send(api, c.parts()["E"], cmd).status_code == 409
    assert calls == [False, True]
    assert b.read(api, prior["ref"]) == prior


def test_modified_goal_and_following_history(api):
    _, prior = h.seed(api, "E")
    raw = c.parts()["D"]
    draft = h.open_file(api, prior, raw)
    keep = g.read(api, raw, h.cite(draft))
    assert keep["report"]["comparison"]["result"] == "keep"
    assert keep["report"]["comparison"]["atCurrent"] == 1
    revised = g.read(api, raw, h.cite(draft, h.TEXT.replace("0.5", "1.1")))
    assert (
        revised["report"]["comparison"]["changedGoal"]
        and revised["report"]["objective"]["reach"] == 6.5
    )
    cmd = c.adopt(revised, g.MODES)
    assert c.send(api, raw, cmd | {"expected": keep["fingerprint"]}).status_code == 409
    accepted = c.save(api, raw, cmd)
    assert b.read(api, accepted["ref"]) == accepted
    assert c.send(api, raw, cmd).json()["replayed"]
    note = h.open_file(api, accepted, c.parts()["E"])["precedent"]
    assert note["basis"]["source"] == accepted["ref"] and note["basis"]["minimum"] == 1.1
    assert c.send(api, raw, cmd | {"operation": str(uuid4())}).status_code == 409
