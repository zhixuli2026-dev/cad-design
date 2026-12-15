"""Change the incoming workpiece, never the measuring task or shared base."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import uuid4

import pytest

from scripts.shifted_shaft import control
from scripts.workpiece_cases import URL, adoption, baseline, compare, select
from server import retainer_records, shaft
from server.engine import digest, encoded
from server.projects import Projects
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def study(web):
    ref = baseline(web)
    initial = compare(web, ref)
    l2 = compare(web, ref, pick=select(initial, "L2"))
    l4 = compare(web, ref, pick=select(initial, "L4"))
    return ref, initial, l2, l4


def test_ask_first(web, study):
    base, initial, small, big = study
    r = initial["report"]
    assert r["outcome"] == "choose" and r["proposal"] is None and r["limits"] is None
    assert [(l["land"]["name"], l["hits"]) for l in r["choices"]] == [
        ("L2", ["P01", "P02"]),
        ("L4", []),
    ]
    assert [x["overlap"] for x in r["choices"]] == [14.5, 0]
    assert r["current"]["target"] is None
    assert r["original"]["center"][1] == 4.575 and r["original"]["end"]["side"] == "left"
    assert r["changes"][0] == {"y": [-31.425, -10.425], "old": 32, "new": 30}
    assert r["before"]["area"] > r["after"]["area"] > 1
    assert r["after"]["contacts"]["head"]["gap"] == 6
    assert web.post(URL + "/adopt", json=adoption(initial)).status_code == 422
    assert len(web.get(URL).json()["items"]) == 2
    assert web.get(URL + "/" + base["ref"]["id"]).json() == base
    for payload in (initial, small, big):
        assert digest(encoded(payload["report"])) == payload["fingerprint"]


def test_keep_and_rebuild(study):
    base, _, a, b = study
    r = a["report"]
    assert r["outcome"] == "keep"
    assert r["limits"]["window"] == [3.65, 7] and r["limits"]["slack"] == 0.925
    assert r["proposal"]["reach"] == base["report"]["reach"] == 7.425
    assert r["proposal"]["rebuild"] == []
    r = b["report"]
    assert r["outcome"] == "rebuild"
    assert [x["hit"] for x in r["current"]["rays"]] == ["other", "other"]
    assert r["limits"]["window"] == [-7.6, -2.25] and r["limits"]["slack"] == -6.825
    assert r["proposal"]["reach"] == 16.925 and r["proposal"]["y"] == -4.925
    assert r["proposal"]["axes"] == base["report"]["axes"] and r["proposal"]["geometry"]["ok"]
    assert all(set(p["hits"]) == {"target"} for p in r["proposal"]["extremes"][:3])
    assert b["nextStudy"]["request"]["offset"] == -4.925
    assert r["proposal"]["rebuild"] == ["jaw.sc", "jaw.step"]


@pytest.mark.parametrize(
    "sample,land,state",
    [
        ("groove", "L1", "same"),
        ("translated", "L1", "keep"),
        ("shoulder", "L2", "rebuild"),
        ("narrow", "L2", "blocked"),
    ],
)
def test_other_parts(web, study, sample, land, state):
    root = study[0]
    initial = compare(web, root, sample)
    chosen = compare(web, root, sample, select(initial, land))
    r = chosen["report"]
    assert r["outcome"] == state
    if sample in ("groove", "translated"):
        assert not r["changes"]
        assert (r["old"]["center"] == r["new"]["center"]) == (sample == "groove")
        assert r["before"] == r["after"]
    elif sample == "narrow":
        assert r["limits"]["reason"] == "short" and r["proposal"] is None
        assert r["current"]["support"]["state"] == "unsupported"
    else:
        assert r["after"]["contacts"]["seat"]["volume"] == pytest.approx(55.095316, abs=1e-5)
        assert r["proposal"]["geometry"]["contacts"]["seat"]["status"] == "contact"
        assert r["proposal"]["reach"] == 15.775
    if state in ("same", "blocked"):
        assert web.post(URL + "/adopt", json=adoption(chosen)).status_code == 422


@pytest.mark.parametrize(
    "field,value,status",
    [
        ("target", "0" * 64, 409),
        ("basis", "0" * 64, 409),
        ("end", "0" * 64, 409),
        ("datumKey", None, 422),
    ],
)
def test_selection_belongs_to_new_part(web, study, field, value, status):
    q = deepcopy(study[-1]["report"]["query"])
    q["selection"][field] = value
    assert web.post(URL + "/compare", json=q).status_code == status


def test_same_named_different_face_and_datum(web, study):
    _, initial, _, big = study
    q = deepcopy(big["report"]["query"])
    q["selection"]["target"] = initial["newPart"]["part"]["lands"][0]["key"]
    assert web.post(URL + "/compare", json=q).status_code == 422
    q = deepcopy(big["report"]["query"])
    q["selection"]["end"] = initial["newPart"]["part"]["planes"][-1]["key"]
    assert web.post(URL + "/compare", json=q).status_code == 409
    q["selection"]["end"] = initial["oldPart"]["part"]["planes"][0]["key"]
    assert web.post(URL + "/compare", json=q).status_code == 409


def test_cannot_replace_record_or_result(web, study, monkeypatch):
    root, _, small, big = study
    q = adoption(big)
    assert web.post(URL + "/adopt", json={**q, "expected": small["fingerprint"]}).status_code == 409
    assert web.post(URL + "/adopt", json={**q, "decision": "maybe"}).status_code == 422
    assert web.post(URL + "/adopt", json={**q, "setup": {}}).status_code == 422
    q["query"] = {**q["query"], "base": {**root["ref"], "seal": "0" * 64}}
    assert web.post(URL + "/adopt", json=q).status_code == 409
    with monkeypatch.context() as m:
        m.setitem(shaft.PINS, "shaft-32-revision.step", "0" * 64)
        assert web.post(URL + "/adopt", json=adoption(big)).status_code == 409
    assert web.get(URL + "/" + root["ref"]["id"]).json() == root


def test_pending_tool_problem(web):
    root = baseline(web, blocked=True)
    initial = compare(web, root)
    item = compare(web, root, pick=select(initial, "L2"))
    assert item["report"]["outcome"] == "fixing" and item["report"]["proposal"]["fixedIssues"] == [
        "adjacent"
    ]
    assert web.post(URL + "/adopt", json=adoption(item)).status_code == 422


@pytest.mark.parametrize("d", [20, 32])
def test_translation_bytes(d):
    assert control(d) == shaft.example(d, "translated")


def test_right_end_twenty(web):
    root = baseline(web, 20, True)
    d = compare(web, root)
    assert d["report"]["current"]["end"]["side"] == "right"
    item = compare(web, root, pick=select(d, "L2"))
    assert item["report"]["outcome"] == "keep"
    assert item["report"]["axes"] == [[-6, 19.5], [6, 19.5]]
    assert item["report"]["proposal"]["geometry"]["ok"]


def test_only_display_reuses_the_two_registered_reads(web, study, monkeypatch):
    root = study[0]
    old = shaft.inspect
    calls = []

    def observe(read, raw):
        calls.append(digest(raw))
        return old(read, raw)

    monkeypatch.setattr(shaft, "inspect", observe)
    preview = compare(web, root)
    choice = select(preview, "L2")
    calls.clear()
    same = compare(web, root, pick=choice)
    assert not calls and same["fingerprint"] == study[2]["fingerprint"]
    # A rejected stale receipt still has to read the actual objects.
    bad = {**adoption(same), "expected": "0" * 64}
    assert web.post(URL + "/adopt", json=bad).status_code == 409
    assert calls == [
        root["dependencies"]["files"]["shaft-32-groove.step"],
        shaft.PINS["shaft-32-revision.step"],
    ]
    calls.clear()
    shaft.CATALOG.clear()
    assert compare(web, root, pick=choice)["fingerprint"] == same["fingerprint"]
    assert shaft.PINS["shaft-32-revision.step"] in calls
    with monkeypatch.context() as m:
        m.setitem(shaft.PINS, "shaft-32-revision.step", "0" * 64)
        assert web.post(URL + "/compare", json=same["report"]["query"]).status_code == 409


def test_simultaneous_decisions_and_receipt(web, study, isolated_settings):
    root, _, a, b = study
    commands = [adoption(a), adoption(b)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        pair = list(pool.map(lambda q: web.post(URL + "/adopt", json=q), commands))
    assert sorted(r.status_code for r in pair) == [200, 409]
    index = next(i for i, v in enumerate(pair) if v.is_success)
    saved = pair[index].json()["record"]
    cmd = commands[index]
    assert (
        saved["revision"] == 3
        and saved["series"] == root["series"]
        and saved["base"] == root["ref"]
    )
    assert saved["view"]["picked"] == "shaft" and saved["change"]["fingerprint"] == cmd["expected"]
    assert saved["dependencies"]["sample"] == "shaft-32-revision.step"
    assert web.post(URL + "/adopt", json=cmd).json() == {"record": saved, "replayed": True}
    assert web.post(URL + "/adopt", json={**cmd, "reason": "另一个理由"}).status_code == 409
    assert web.post(URL + "/adopt", json={**cmd, "operation": str(uuid4())}).status_code == 409
    assert web.get(URL + "/" + root["ref"]["id"]).json() == root
    shaft.CATALOG.clear()
    assert web.post(URL + "/reopen", json=saved["ref"]).raise_for_status().json()["record"] == saved
    assert web.post(URL + "/reopen", json=root["ref"]).raise_for_status().json()["record"] == root
    projects = Projects(isolated_settings)
    with projects.connect() as db:
        row = retainer_records.fetch(db, saved["ref"]["id"])
        data = retainer_records.unpack(row)
        data["change"]["report"]["proposal"]["reach"] = 12
        raw = encoded(data)
        with pytest.raises(ObjectUnavailable):
            retainer_records.unpack({**row, "snapshot": raw, "seal": digest(raw)})


def test_returning_to_previous_workpiece_uses_last_adopted_pose(web):
    root = baseline(web)
    first = compare(web, root)
    cmd = adoption(compare(web, root, pick=select(first, "L4")))
    moved = web.post(URL + "/adopt", json=cmd).raise_for_status().json()["record"]
    shaft.CATALOG.clear()

    # The old part has returned. Its drawing revision does not reset the installed stop.
    back = compare(web, moved, "groove")
    r = back["report"]
    assert r["outcome"] == "choose" and r["current"]["target"] is None
    assert r["original"]["target"]["name"] == "L4"
    assert r["reach"] == 16.925 and r["original"]["center"][1] == -4.925
    assert r["old"] == first["report"]["new"] and r["new"] == first["report"]["old"]
    assert r["changes"][0] == {"y": [-40.925, -19.925], "old": 30, "new": 32}

    # A decision made for the same two inputs in the opposite order is stale.
    trial = compare(web, moved, "groove", select(back, "L1"))
    assert trial["report"]["outcome"] == "rebuild"
    assert trial["report"]["proposal"]["reach"] == 7.425
    undo = adoption(trial)
    stale = {**undo, "expected": cmd["expected"]}
    assert web.post(URL + "/adopt", json=stale).status_code == 409
    returned = web.post(URL + "/adopt", json=undo).raise_for_status().json()["record"]
    assert returned["revision"] == 4 and returned["base"] == moved["ref"]
    assert returned["series"] == moved["series"] == root["series"]
    assert returned["location"] == root["location"]
    assert returned["dependencies"] == root["dependencies"]
    assert returned["change"]["report"]["reach"] == 16.925

    # Retrying a lost receipt after a newer decision cannot move the series head.
    assert web.post(URL + "/adopt", json=cmd).json() == {"record": moved, "replayed": True}
    assert web.get(URL).json()["items"][0]["ref"] == returned["ref"]
    for version in (root, moved, returned):
        shaft.CATALOG.clear()
        actual = web.post(URL + "/reopen", json=version["ref"]).raise_for_status().json()
        assert actual["record"] == version and actual["design"]["report"] == version["report"]
