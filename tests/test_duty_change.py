"""Confirm and reject installed two-stop changes through the local service."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import duty_cases as boards
from scripts import duty_change_cases as cases
from scripts import export_cases as jobs
from scripts import reach_cases as reach
from scripts.make_shaft import generate
from server import duty_change as changes
from server import duty_records, retainer_records
from server.api import create_app
from server.projects import Conflict
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def api(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=jobs.HEADERS) as web:
        yield web


@pytest.fixture(scope="module")
def data():
    return cases.parts()


@pytest.fixture(scope="module")
def original(api):
    return cases.installed(api)


@pytest.fixture(scope="module")
def study(api, original, data):
    return cases.study(api, original, data["E"])


def test_directional_edge_and_options(study):
    left, right = study["report"]["slots"]
    assert left["check"]["report"]["limits"]["window"] == [4.9, 7]
    assert left["worst"] == {
        "index": 1,
        "ray": "P02",
        "edge": "high",
        "distance": 0.3,
        "direction": -1,
        "nominal": 0.95,
        "reserve": 0.5,
        "rayY": 2.05,
        "edgeY": 2.35,
        "hit": "reserve",
    }
    assert right["worst"]["ray"] == "P01" and right["worst"]["edge"] == "low"
    assert right["worst"]["distance"] == 1.925 and not right["near"]
    for alt, amount, slack in (("check", 6.05, 1.05), ("near", 7.1, 0)):
        report = left[alt]["report"]
        assert report["outcome"] == "rebuild" and report["impact"]["requiresChange"]
        assert report["proposal"]["slack"] == slack and report["proposal"]["reach"] == amount
        assert report["proposal"]["geometry"]["ok"]
    assert right["check"]["report"]["outcome"] == "keep"


@pytest.mark.parametrize(
    "key",
    [
        "expected",
        "target",
        "end",
        "prior",
        "before",
        "after",
        "rule",
        "missing",
        "move",
        "replace",
        "reach",
        "switch",
        "unexpected",
        "adjust-kept",
        "both-deferred",
        "query",
    ],
)
def test_refuse_wrong_intent_even_with_valid_keys(study, key):
    payload = deepcopy(cases.adopt(study))
    first, second = payload["actions"]
    match key:
        case "expected":
            payload["expected"] = "0" * 64
        case "target":
            first[key] = second[key]
        case "end":
            first[key] = "1" * 64
        case "prior":
            first[key] = second[key]
        case "before" | "after":
            first["amendment"][key] = 7.1
        case "rule":
            first["amendment"]["rule"] = str(uuid4())
        case "missing":
            first["amendment"] = None
        case "move":
            first["decision"] = "keep"
        case "replace":
            first["decision"] = "new"
            first["amendment"] = None
        case "reach":
            first[key] = 7.1
        case "switch":
            payload["actions"].reverse()
        case "unexpected":
            second["amendment"] = first["amendment"]
        case "adjust-kept":
            second["decision"] = "margin"
        case "both-deferred":
            payload = cases.adopt(study, ("defer", "defer"))
        case "query":
            payload["query"]["selection"]["axis"] = "Y"
    with pytest.raises((Conflict, ValueError)):
        changes.resolved(changes.Adopt.model_validate(payload), study)


@pytest.mark.parametrize(
    "case",
    ["duplicate", "axis", "basis", "wrong", "unpicked", "extra", "empty", "secret", "hash", "size"],
)
def test_bad_input_never_saves(api, study, data, case):
    form = deepcopy(cases.adopt(study))
    q = form["query"]
    sel = q["selection"]
    status = 422
    match case:
        case "duplicate":
            sel["targets"].reverse()
            sel["targets"][0] = sel["targets"][1]
        case "axis" | "basis":
            sel[case] = "X" if case == "axis" else "0" * 64
            status = 409
        case "wrong":
            sel["targets"][0] = "1" * 64
            status = 409
        case "unpicked":
            q["selection"] = None
        case "extra":
            form["jobs"] = []
        case "empty":
            form["actions"][0]["amendment"]["reason"] = " "
        case "secret":
            form["actions"][0]["object"] = {"path": "injected"}
        case "hash":
            q["sha256"] = "2" * 64
            status = 409
        case "size":
            q["size"] += 1
            status = 409
    before = api.get(boards.URL).json()
    assert cases.send(api, data["E"], form).status_code == status
    assert api.get(boards.URL).json() == before


def test_wrong_land_new_spec_missing_source_and_same_bytes(api, original, data, monkeypatch):
    e = data["E"]
    draft = cases.review(api, e, cases.query(original, e))
    assert all(not row["target"] and not row["worst"] for row in draft["report"]["slots"])
    wrong = cases.review(api, e, cases.pick(draft, ("L4", "L2")))
    assert all(slot["overlap"] == 0 for slot in wrong["report"]["slots"])
    assert cases.send(api, e, cases.adopt(wrong, ("defer", "defer"))).status_code == 409
    for raw, status in (
        (data["C"], 409),
        (generate(20, [(-36, 0, 0), (0, 3, -1), (3, 36, 0)]), 409),
        (generate(32, [(-36, 0, 0), (0, 36, -1)]), 422),
    ):
        assert cases.send(api, raw, cases.query(original, raw)).status_code == status
    assert api.post(boards.URL + "/review", headers={"X-Cad-Intent": "invalid"}).status_code == 403

    def absent(*args):
        raise ObjectUnavailable("test")

    with monkeypatch.context() as sub:
        sub.setattr(api.app.state.projects.store, "read_review", absent)
        assert cases.send(api, e, cases.query(original, e)).status_code == 503
    assert boards.read(api, original["ref"]) == original


def test_both_new_records_roll_back_on_second_failure(api, original, study, data, monkeypatch):
    baseline = api.get(boards.RECORDS).json()
    history = api.get(boards.URL).json()
    insert = retainer_records.insert
    called = []

    def fail(db, item, *args):
        called.append(item.operation)
        if len(called) == 2:
            raise Conflict("fault injection")
        return insert(db, item, *args)

    with monkeypatch.context() as patch:
        patch.setattr(retainer_records, "insert", fail)
        assert cases.send(api, data["E"], cases.adopt(study)).status_code == 409
    assert len(called) == 2
    assert api.get(boards.RECORDS).json() == baseline and api.get(boards.URL).json() == history
    assert boards.read(api, original["ref"]) == original


def test_minimal_without_policy_reopen_and_edit(api, data):
    base = cases.installed(api, hard=False)
    proof = cases.study(api, base, data["E"])
    cmd = cases.adopt(proof, ("nearest", "keep"))
    new = cases.save(api, data["E"], cmd)
    left, right = [s["item"] for s in new["stations"]]
    assert (
        left["report"]["reach"] == 7.1 and left["location"]["slack"] == 0 and "control" not in left
    )
    assert right["report"]["reach"] == 17.425 and "control" not in right
    assert api.post(boards.URL + "/source", json=new["ref"]).content == data["E"]
    assert cases.send(api, data["E"], cmd).json() == {"board": new, "replayed": True}
    assert cases.send(api, data["E"], cmd | {"reason": "other"}).status_code == 409
    for s in (left, right):
        reach.reopen(api, s)
    changed = reach.revise(api, right)
    assert changed["report"]["request"]["setup"]["length"] == 10.5
    assert boards.read(api, new["ref"])["stations"][1]["latest"]["id"] == changed["ref"]["id"]
    assert cases.send(api, data["D"], cases.query(new, data["D"])).status_code == 409
    assert cases.send(api, data["E"], cmd).json()["replayed"]


def test_shifted_same_shape_renumbered_segment_and_editable_links(api, data):
    original = cases.installed(api)
    src = data["shifted"]
    proof = cases.study(api, original, src)
    assert all(s["check"]["report"]["changes"] == [] for s in proof["report"]["slots"])
    both = cases.save(api, src, cases.adopt(proof, ("keep", "keep")))
    for a, b in zip(original["stations"], both["stations"], strict=True):
        assert b["item"]["control"] == a["item"]["control"]
        assert b["item"]["base"] == a["item"]["ref"]
    raw = generate(32, [(-36, -24, -1), (-24, -12, -2), (-12, 0.75, 0), (0.75, 2, -1), (2, 36, 0)])
    moved = cases.study(api, both, raw, ("L3", "L5"))
    next_version = cases.save(api, raw, cases.adopt(moved, ("keep", "keep")))
    assert next_version["targets"] == ["L3", "L5"]
    assert next_version["proof"]["report"]["intent"]["ordered"]
    proposal = boards.send(api, raw, next_version["form"]["query"]).raise_for_status().json()
    approved = boards.confirm(
        {"report": proposal["report"], "fingerprint": proposal["fingerprint"]},
        ("B", "A"),
        next_version["ref"],
        next_version["links"],
    )
    exchanged = boards.save(api, raw, approved)
    assert exchanged["links"] == next_version["links"] and exchanged["owners"] == ["B", "A"]


def test_one_blocked_can_defer_but_cannot_create(api):
    base = cases.installed(api)
    raw = generate(32, [(-36, -2, -2), (-2, 0, 0), (0, 2, -1), (2, 36, 0)])
    proof = cases.study(api, base, raw)
    left = proof["report"]["slots"][0]
    assert left["check"]["report"]["outcome"] == "blocked"
    wrong = cases.adopt(proof, ("keep", "keep"))
    assert cases.send(api, raw, wrong).status_code == 409
    partial = cases.save(api, raw, cases.adopt(proof, ("defer", "keep")))
    assert partial["owners"] == [None, "B"] and partial["stations"][0] is None
    assert partial["stations"][1]["item"]["control"] == base["stations"][1]["item"]["control"]
    assert boards.read(api, base["ref"])["stations"][0]["latest"]["id"] == base["links"][0]["id"]
    assert api.post(boards.URL + "/source", json=partial["ref"]).content == raw


def test_only_new_design_gets_a_different_series(api, data):
    base = cases.installed(api, hard=False)
    proof = cases.study(api, base, data["D"])
    new = cases.save(api, data["D"], cases.adopt(proof, ("new", "keep")))
    left, right = [x["item"] for x in new["stations"]]
    assert left["report"]["reach"] == 6.3 and left["revision"] == 1 and not left["base"]
    assert right["report"]["reach"] == 17.425 and right["base"] == base["links"][1]
    assert new["stations"][0]["item"]["series"] != base["stations"][0]["item"]["series"]
    assert boards.read(api, new["ref"]) == new


def test_competing_adjustments_and_exact_replay(api, data):
    base = cases.installed(api)
    e = data["E"]
    proof = cases.study(api, base, e)
    options = [cases.adopt(proof, (kind, "keep")) for kind in ("nearest", "margin")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(lambda req: cases.send(api, e, req), options))
    assert sorted(r.status_code for r in answers) == [200, 409]
    ix = next(i for i, x in enumerate(answers) if x.status_code == 200)
    new = answers[ix].json()["board"]
    assert new["revision"] == 3 and [s["item"]["revision"] for s in new["stations"]] == [3, 3]
    assert cases.send(api, e, options[ix]).json()["replayed"]
    assert cases.send(api, e, options[1 - ix]).status_code == 409
    with api.app.state.projects.connect() as db:
        row = duty_records.fetch(db, UUID(new["ref"]["id"]))
    assert duty_records.unpack(row)["change"] == new["change"]
    with pytest.raises(ObjectUnavailable):
        duty_records.unpack(row | {"second_record": row["first_record"]})


def test_deferred_is_not_an_installation_on_next_change(api, data):
    old = cases.installed(api)
    e, d = data["E"], data["D"]
    partial = cases.save(api, e, cases.adopt(cases.study(api, old, e), ("defer", "keep")))
    assert partial["owners"] == [None, "B"] and partial["links"][0] is None
    second = cases.study(api, partial, d)
    left, right = second["report"]["slots"]
    assert left["prior"] is left["check"] is left["worst"] is None
    assert right["prior"] == partial["links"][1] and right["check"]["report"]["outcome"] == "keep"
    assert cases.send(api, d, cases.adopt(second, ("new", "keep"))).status_code == 409
    updated = cases.save(api, d, cases.adopt(second, ("defer", "keep")))
    assert updated["owners"] == partial["owners"] and updated["stations"][0] is None
    assert updated["stations"][1]["item"]["base"] == partial["links"][1]
    assert (
        updated["revision"] == 4
        and boards.read(api, old["ref"])["stations"][0]["latest"]["revision"] == 2
    )


def test_in_flight_update_of_deferred_design_invalidates_confirmation(api, data, monkeypatch):
    old = cases.installed(api, hard=False)
    d = data["D"]
    cmd = cases.adopt(cases.study(api, old, d), ("keep", "defer"))
    previous = changes.prepare
    revised = []

    def change_during_review(*args):
        prepared = previous(*args)
        revised.append(reach.revise(api, old["stations"][1]["item"]))
        return prepared

    monkeypatch.setattr(changes, "prepare", change_during_review)
    assert cases.send(api, d, cmd).status_code == 409
    history = boards.read(api, old["ref"])
    assert len(revised) == 1 and history["latest"]["id"] == old["ref"]["id"]
    assert history["stations"][0]["latest"]["id"] == old["links"][0]["id"]
    assert history["stations"][1]["latest"]["id"] == revised[0]["ref"]["id"]
    assert cases.send(api, d, cmd).status_code == 409 and len(revised) == 1
