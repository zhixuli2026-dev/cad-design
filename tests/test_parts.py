"""Exercise revision pins and state transitions against isolated PG and versioned objects."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import duty_change_cases as changes
from scripts import export_cases as jobs
from scripts import parts_cases as c
from scripts import reach_cases as reach
from scripts.check_duties import ROOT as C
from scripts.check_duty_change import ROOT as E
from scripts.workpiece_cases import baseline
from server import part_list, retainer_worker
from server.api import create_app
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=jobs.HEADERS) as api:
        yield api


@pytest.fixture(scope="module")
def pair(web):
    return c.install(web)


@pytest.mark.parametrize(
    "patch",
    [
        {"kind": "source"},
        {"kind": "export"},
        {"before": None},
        {"source": "a" * 64},
        {"owner": "A"},
        {"check": False},
        {"path": "L2.zip"},
        {"after": None},
        {"revision": 3},
        {"links": []},
    ],
)
def test_only_exact_saved_scope(web, pair, patch):
    q = c.query(pair[1]) | patch
    assert web.post(c.URL, json=q).status_code == 422


def test_first_revision_missing_or_wrong_identity(web, pair):
    old, b = pair
    q = c.query(b)
    assert web.post(c.URL, json=q, headers={"X-Cad-Intent": "other"}).status_code == 403
    assert web.post(c.URL, json=q | {"base": b["ref"] | {"seal": "0" * 64}}).status_code == 409
    assert web.post(c.URL, json=q | {"kind": "records"}).status_code == 409
    assert web.post(c.URL, json=c.query(old)).status_code == 409
    assert web.post(c.URL, json=q | {"base": b["ref"] | {"id": str(uuid4())}}).status_code == 409
    assert web.post(c.URL + "/download", json=q).status_code == 422
    entry = old["stations"][0]["item"]
    init = web.get("/api/practice/records/" + entry["base"]["id"]).raise_for_status().json()
    first = c.study(web, init, True)
    assert first["report"]["previous"] is None and not first["report"]["complete"]
    assert [r["plan"] for r in first["report"]["stations"][0]["lines"]] == ["initial"] * 3
    assert not jobs.check(web, entry)["job"]


def test_no_automatic_submission_and_partial_list(web, pair):
    _, b = pair
    before = web.get(jobs.URL).json()
    first = c.study(web, b)
    proof = c.study(web, b, True)
    assert not proof["report"]["complete"]
    for s in proof["report"]["stations"]:
        assert all(s[k]["state"] == "missing" for k in ("before", "after"))
        assert all(l["result"] == "unknown" and l["same"] is None for l in s["lines"])
    assert web.post(c.URL + "/download", json=c.request(first)).status_code == 409
    assert c.handover(web, proof) == c.handover(web, proof)
    assert before == web.get(jobs.URL).json()


def test_held_initial_and_independent_design(web):
    old, b = c.install(web, modes=("defer", "keep"))
    first = c.study(web, b, True)["report"]
    skipped = first["stations"][0]
    assert skipped["before"]["ref"] == old["links"][0] and skipped["after"] is None
    assert all(l["result"] == "defer" for l in skipped["lines"])
    d = changes.parts()["D"]
    another = changes.save(web, d, changes.adopt(changes.study(web, b, d), ("defer", "keep")))
    absent = c.study(web, another, True)["report"]["stations"][0]
    assert absent["before"] is absent["after"] is None
    assert all(l["plan"] == "defer" for l in absent["lines"])
    base = changes.installed(web, hard=False)
    new = changes.save(web, d, changes.adopt(changes.study(web, base, d), ("new", "keep")))
    a = c.study(web, new, True)["report"]["stations"][0]
    assert a["before"]["series"] != a["after"]["series"] and not a["after"]["base"]
    assert all(l["plan"] == "independent" for l in a["lines"])
    fork = reach.post(web, reach.copy_command(a_item := new["stations"][0]["item"]))
    child = c.study(web, fork, True)["report"]["stations"][0]
    assert child["decision"] == "fork" and child["before"]["ref"] == a_item["ref"]


def test_blocked_is_not_an_empty_or_reusable_package(web):
    item = baseline(web, blocked=True)
    r = c.study(web, item, True)["report"]
    assert not r["complete"]
    s = r["stations"][0]
    assert s["after"]["issues"] and s["after"]["state"] == "blocked"
    assert [x["result"] for x in s["lines"]] == ["blocked"] * 3


def test_cancel_failure_and_retry(web, pair, monkeypatch):
    entry = reach.post(web, reach.copy_command(pair[0]["stations"][0]["item"]))
    locked = Event()
    release = Event()

    def wait_for_cancel(value, raw, advance, stopping):
        locked.set()
        release.wait(70)
        advance("fence")
        raise ValueError("deliberate error")

    monkeypatch.setattr(retainer_worker, "isolated", wait_for_cancel)
    try:
        c.submit(web, [entry])
        assert locked.wait(45)
        running = c.study(web, entry, True)
        row = running["report"]["stations"][0]["after"]
        assert not row["evidence"] and row["job"]["phase"] == "original"
        web.post(jobs.URL + "/cancel", json=jobs.target(jobs.check(web, entry))).raise_for_status()
    finally:
        release.set()
    prior = c.study(web, entry, True)
    old = prior["report"]["stations"][0]["after"]
    assert old["state"] == "cancelled"
    web.post(jobs.URL, json=jobs.start(entry, old["job"]["id"])).raise_for_status()
    status = jobs.wait(web, entry, ("failed",))
    assert c.study(web, entry, True)["report"]["stations"][0]["after"]["state"] == "failed"
    assert web.post(c.URL + "/download", json=c.request(prior)).status_code == 409

    def fixture(value, raw, advance, stopping):
        for step in ("fence", "parts", "checking"):
            advance(step)
        return (C / "service" / "L2.zip").read_bytes()

    monkeypatch.setattr(retainer_worker, "isolated", fixture)
    web.post(jobs.URL, json=jobs.start(entry, status["job"]["id"])).raise_for_status()
    jobs.wait(web, entry)
    row = c.study(web, entry, True)["report"]["stations"][0]
    assert row["after"]["state"] == "verified" and row["after"]["job"]["attempt"] == 3
    assert row["before"]["state"] == "missing" and all(l["same"] is None for l in row["lines"])


def test_side_specific_outage_tampering_and_concurrent_replacement(web, pair, monkeypatch):
    # Substitute only the long CLI operation. These archives have the same exact study.
    old, b = pair
    before, after = (v["stations"][0]["item"] for v in pair)

    def model(value, raw, advance, stopping):
        for step in ("fence", "parts", "checking"):
            advance(step)
        return ((C if value["revision"] == 2 else E) / "service" / "L2.zip").read_bytes()

    monkeypatch.setattr(retainer_worker, "isolated", model)
    c.submit(web, [before, after])
    for item in (before, after):
        jobs.wait(web, item)
    ok = c.study(web, after, True)
    c.check_lines(ok, [["changed", "same", "changed"]])
    store = web.app.state.projects.store
    read = store.read_export
    for failure in ("unavailable", "invalid", "source"):

        def unavailable(*args):
            raise ObjectUnavailable("isolated test")

        def altered(record, *args, kind=failure):
            if str(record) == after["ref"]["id"]:
                return (
                    unavailable()
                    if kind == "unavailable"
                    else (C / "service" / "L2.zip").read_bytes()
                )
            return read(record, *args)

        with monkeypatch.context() as sub:
            if failure == "source":
                sub.setattr(store, "read_review", unavailable)
            else:
                sub.setattr(store, "read_export", altered)
            r = c.study(web, after, True)["report"]
            s = r["stations"][0]
            assert (
                not r["complete"] and s["after"]["state"] == failure and not s["after"]["evidence"]
            )
            assert all(l["result"] == "unknown" for l in s["lines"])
            if failure != "source":
                assert s["before"]["state"] == "verified"
            assert web.post(c.URL + "/download", json=c.request(ok)).status_code == 409
        assert jobs.check(web, after)["job"]["phase"] == "ready"
    with ThreadPoolExecutor(max_workers=2) as pool:
        checks = list(pool.map(lambda _: c.study(web, after, True), range(2)))
    assert checks == [ok, ok]
    original = part_list.inspect
    changed = []

    def advance(projects, x):
        original(projects, x)
        if not changed:
            changed.append(reach.revise(web, after))

    with monkeypatch.context() as sub:
        sub.setattr(part_list, "inspect", advance)
        assert web.post(c.URL + "/check", json=c.query(after)).status_code == 409
    assert changed[0]["base"] == after["ref"]
    assert web.post(c.URL + "/download", json=c.request(ok)).status_code == 409
    history = c.study(web, b, True)["report"]["stations"][0]
    assert history["after"]["ref"] == b["links"][0] and history["after"]["latest"]["revision"] == 4
    assert history["before"]["ref"] == old["links"][0]


@pytest.mark.parametrize("part", part_list.PARTS)
def test_equal_dimensions_can_move_or_need_review(part):
    old = {
        "sign": -1,
        "reach": 7.3,
        "setup": {"length": 11},
        "issues": [],
        "evidence": {"parts": {part: {"step": "a", "document": "b", "value": 7.3, "poses": [1]}}},
    }
    after = deepcopy(old)
    after["sign"] = 1
    s = {"before": old, "after": after, "decision": "append"}
    after["evidence"]["parts"][part]["poses"] = [2]
    assert part_list.line(s, part)["result"] == "moved"
    after["evidence"]["parts"][part]["step"] = "c"
    assert part_list.line(s, part)["result"] == "review"
