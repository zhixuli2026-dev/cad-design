"""M12 revision isolation, real kernel counts and preemption between two working positions."""

import asyncio
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from dev import find_cli
from scripts import mechanism_cases as c
from scripts.check_shaft import move, read
from scripts.continuous_cases import follow
from server import engine, mechanism, shaft
from server import mechanism_run as flow
from server.api import create_app
from server.mechanism_memo import Memo
from server.projects import Conflict
from server.storage import ObjectUnavailable


def test_memo_is_bounded_by_bytes_scope_time_and_count():
    clock = [10]
    memo = Memo("52", clock=lambda: clock[0], limit=3, ttl=5, capacity=24)
    original = memo.begin("A", False)
    b = memo.begin("B", False)
    x = {"one": [1]}
    memo.publish("A", original, {1: (10, x), 2: (10, "B")})
    x["one"].append(2)
    assert memo.get("B", b, 1) is None
    result = memo.get("A", original, 1)
    assert result == {"one": [1]}
    result["one"].clear()
    assert memo.get("A", original, 1) == {"one": [1]}
    memo.publish("A", original, {3: (10, "C"), 4: (10, "D")})
    assert memo.get("A", original, 2) is None and len(memo.entries) == 3
    memo.publish("B", b, {9: (10, "1" * 21), 10: (10, "1" * 25)})
    assert list(memo.entries) == [("B", 9)]
    clock[0] = 14
    assert memo.get("B", b, 9)
    clock[0] = 15
    assert memo.get("B", b, 9) is None
    memo.publish("B", b, {1: (10, "expired")})
    assert not memo.entries
    memo.begin("C", False)
    memo.begin("D", False)
    with pytest.raises(Conflict):
        memo.publish("A", original, {})


def test_refresh_fences_late_publishers_only_in_same_review():
    memo = Memo("52")
    a = memo.begin("A", False)
    b = memo.begin("B", False)
    assert a is memo.begin("A", False)
    sample = {1: (memo.clock(), "value")}
    memo.publish("A", a, sample)
    newer = memo.begin("A", True)
    with pytest.raises(Conflict):
        memo.get("A", a, 1)
    with pytest.raises(Conflict):
        memo.publish("A", a, sample)
    memo.publish("B", b, sample)
    assert memo.get("B", b, 1) == "value"
    assert memo.get("A", newer, 1) is None


def test_bad_bytes_reject_the_whole_cached_scope():
    memo = Memo("52")
    a = memo.begin("A", False)
    memo.publish("A", a, {1: (memo.clock(), 1), 2: (memo.clock(), 2)})
    expiry, token, _ = memo.entries["A", 1]
    memo.entries["A", 1] = expiry, token, b"2"
    with pytest.raises(Conflict):
        memo.get("A", a, 1)
    assert not memo.entries


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.pair.HEADERS) as client:
        yield client


@pytest.fixture(scope="module")
def parent(web):
    return c.parent(web, split=True, reverse=True, extension=5.645)


def opening(parent):
    return {"review": parent["ref"], "identity": None}


def edit(parent, r=16.75):
    return {"spec": c.spec(parent, {"20": r, "32": 6.675}), "base": None}


@pytest.mark.parametrize(
    "bad",
    [
        {"fresh": 1},
        {"fresh": None},
        {"fresh": "yes"},
        {"attempt": "A"},
        {"save": True},
        {"request": {}},
        {"request": {"review": None, "identity": None}},
        {"request": {"spec": {}, "base": None}},
    ],
)
def test_reject_bad_stream_request(web, parent, bad):
    valid = {"attempt": str(uuid4()), "request": opening(parent), "fresh": False}
    assert c.send(web, "progress", valid | bad).status_code == 422


def test_recompute_only_the_affected_position(web, parent, monkeypatch):
    calls = []
    actual = mechanism.build_state

    def count(q, report, row, *args, **kwargs):
        calls.append((row["diameter"], q.tool))
        return actual(q, report, row, *args, **kwargs)

    monkeypatch.setattr(mechanism, "build_state", count)
    cold = {"20": False, "32": False}
    hot = {"20": True, "32": True}
    original = follow(web, opening(parent), fresh=True)
    assert not original["plan"] and original["reused"] == cold
    assert calls == [(32, 13), (20, 13)]
    calls.clear()
    changed = follow(web, edit(parent))
    assert changed["plan"] and changed["reused"] == {"32": True, "20": False}
    assert calls == [(20, 13)]
    assert changed["proof"]["report"]["states"][0] == original["proof"]["report"]["states"][0]
    assert follow(web, edit(parent))["reused"] == hot
    assert follow(web, opening(parent))["proof"] == original["proof"]
    assert calls == [(20, 13)]
    tool = edit(parent)
    tool["spec"].update(tool=11.5, mode="together")
    assert follow(web, tool)["reused"] == cold and calls[-2:] == [(32, 11.5), (20, 11.5)]
    tool["spec"]["tool"] = 13
    for _ in range(2):
        blocked = follow(web, tool)
        assert blocked["reused"] == cold and blocked["proof"]["report"]["mechanical"] == "blocked"
    assert follow(web, opening(parent))["reused"] == hot
    check = follow(web, edit(parent), fresh=True)
    assert check["reused"] == cold and check["proof"] == changed["proof"]


def test_common_endpoints_and_review_scope(web):
    a = c.parent(web, declined=True)
    b = c.parent(web, declined=True)
    assert a["proof"] == b["proof"] and a["ref"] != b["ref"]
    for record in (a, b):
        first = follow(web, opening(record))
        assert not first["plan"] and not any(first["reused"].values())
    for value, d in [(5, 20), (8.35, 32)]:
        obj = {"spec": c.spec(a, {"common": value}), "base": None}
        after = follow(web, obj)
        assert not any(after["reused"].values())
        selected = next(r for r in after["proof"]["report"]["states"] if r["diameter"] == d)
        assert selected["axial"]["slack"] == 0
        assert after["proof"]["report"]["head"]["outcome"] == "range"
    follow(web, {"spec": c.spec(a, {"common": 8.351}), "base": None}, fail="input")


def test_named_source_and_coordinate_frame_are_private(web, tmp_path):
    raw = c.pair.files()
    shape = move(read(raw[0]), 0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0)
    path = tmp_path / "supplier.step"
    writer = STEPControl_Writer()
    assert writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
    assert writer.Write(str(path)) == IFSelect_RetDone
    raw[0] = path.read_bytes()
    f = c.pair.plan(web, raw, c.pair.query(raw))
    a = c.pair.save(web, raw, c.pair.command(f))
    s = f["report"]["states"][0]
    assert s["basis"] not in shaft.CATALOG and s["axis"] == "X"
    follow(web, opening(a))
    changed = follow(web, {"spec": c.spec(a, {"common": 7}), "base": None})
    assert changed["plan"] and not any(changed["reused"].values())
    assert (
        changed["proof"]["report"]["states"][0]["axial"]["request"]["trial"]["basis"] == s["basis"]
    )
    assert s["basis"] not in shaft.CATALOG


def test_hard_failure_in_second_position_discards_pair(web, parent, monkeypatch):
    projects = web.app.state.projects
    actual = mechanism.build_state
    calls = []

    def fail_second(q, r, row, *args, **kw):
        calls.append(row["diameter"])
        if len(calls) == 2:
            raise engine.EngineError("internal detail")
        return actual(q, r, row, *args, **kw)

    monkeypatch.setattr(mechanism, "build_state", fail_second)
    follow(web, opening(parent), fresh=True, fail="unavailable")
    assert calls == [32, 20]
    assert all(key[0] != parent["ref"]["id"] for key in projects.assembly_memo.entries)
    cold = follow(web, opening(parent))
    assert not cold["plan"] and not any(cold["reused"].values())
    assert calls == [32, 20, 32, 20]


def test_warm_hit_still_requires_receipts_source_and_engine(web, parent, monkeypatch, tmp_path):
    projects = web.app.state.projects
    follow(web, opening(parent))
    assert all(follow(web, opening(parent))["reused"].values())
    wrong = {"review": {**parent["ref"], "seal": "1" * 64}, "identity": None}
    follow(web, wrong, fail="changed")

    def broken(*a):
        raise ObjectUnavailable("internal detail")

    with monkeypatch.context() as p:
        p.setattr(projects.store, "read_review", broken)
        follow(web, opening(parent), fail="unavailable")
    with monkeypatch.context() as p:
        p.setattr(engine, "executable", lambda: str(tmp_path / "missing.exe"))
        follow(web, opening(parent), fail="unavailable")
        response = c.send(web, "open", opening(parent))
        assert response.status_code == 422 and "missing" not in response.text
    work = flow.Run(projects, mechanism.Open.model_validate(opening(parent)))
    work.begin()
    assert work.plan()["reused"] and work.advance()["reused"]
    with pytest.raises(Conflict):
        work.finish()
    assert work.advance()["reused"]
    with monkeypatch.context() as p:
        p.setattr(projects.assembly_memo, "version", "different")
        with pytest.raises(Conflict):
            work.finish()
        other = flow.Run(projects, mechanism.Open.model_validate(opening(parent)))
        other.begin()
        assert not other.plan()["reused"]
        assert not other.advance()["reused"]
    with monkeypatch.context() as p:
        p.setattr(projects.store, "read_review", broken)
        with pytest.raises(ObjectUnavailable):
            work.finish()
    assert work.finish()["record"] is None


def test_deadline_for_real_geometry(web, parent, monkeypatch):
    clock = [0]
    projects = web.app.state.projects
    monkeypatch.setattr(projects, "assembly_memo", Memo("52", clock=lambda: clock[0]))
    a = follow(web, opening(parent))
    clock[0] = 299.99
    b = follow(web, opening(parent))
    assert b["plan"] and all(b["reused"].values())
    clock[0] = 300
    renewed = follow(web, opening(parent))
    assert a == renewed and not renewed["plan"] and not any(renewed["reused"].values())


@pytest.mark.parametrize("stop", range(1, 6))
def test_disconnect_never_starts_next_stage(web, parent, monkeypatch, stop):
    projects = web.app.state.projects
    attempt = str(uuid4())
    message = flow.Follow.model_validate(
        {"attempt": attempt, "request": opening(parent), "fresh": True}
    )

    class Peer:
        count = 0

        async def is_disconnected(self):
            self.count += 1
            return self.count == stop

    peer = Peer()
    calls = []
    build = mechanism.build_state

    def track(*args, **kw):
        calls.append(args[2]["diameter"])
        return build(*args, **kw)

    monkeypatch.setattr(mechanism, "build_state", track)

    async def read_stream():
        response = await flow.stream(peer, projects, message)
        return [json.loads(row) async for row in response.body_iterator]

    rows = asyncio.run(read_stream())
    assert [r["type"] for r in rows] == ["source", "plan", "position", "position"][: stop - 1]
    assert peer.count == stop and all(r["attempt"] == attempt for r in rows)
    assert calls == [32, 20][: max(0, stop - 3)]
    assert all(key[0] != parent["ref"]["id"] for key in projects.assembly_memo.entries)


def test_save_during_work_invalidates_trial_and_never_delivers_from_memory(web, monkeypatch):
    record = c.parent(web, split=True, reverse=True, extension=5.645)
    projects = web.app.state.projects
    proof = follow(web, edit(record))["proof"]
    in_flight = flow.Run(projects, flow.Edit.model_validate(edit(record)))
    in_flight.begin()
    assert in_flight.plan()["reused"]
    assert in_flight.advance()["reused"]
    assert in_flight.advance()["reused"]
    calls = []
    calculate = mechanism.build_state

    def track(*args, **kw):
        calls.append((args[2]["diameter"], kw["display"], kw["export"]))
        return calculate(*args, **kw)

    monkeypatch.setattr(mechanism, "build_state", track)
    command = c.command(proof)
    result = c.save(web, command)
    assert calls == [(32, False, True), (20, False, True)]
    assert c.send(web, "save", command).json()["replayed"]
    with pytest.raises(Conflict):
        in_flight.finish()
    follow(web, edit(record), fail="changed")
    again = follow(web, {**edit(record), "base": result["ref"]})
    assert again["proof"] == proof and again["record"] == result
    assert all(again["reused"].values()) and len(calls) == 2
    assert c.get(web, result).startswith(b"PK")
    assert calls[2:] == [(32, False, False), (20, False, False)]

    def broken(*args):
        raise ObjectUnavailable("internal detail")

    monkeypatch.setattr(projects.store, "read_export", broken)
    follow(web, opening(record), fail="unavailable")
