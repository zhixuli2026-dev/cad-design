"""Per-version checks with real test objects. No reuse of user geometry or business data."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import parts_cases as c
from server import part_files, part_list, part_memo, part_stream, retainer_records, shaft
from server import retainer_exports as exports
from server.api import create_app
from server.engine import digest, encoded
from server.storage import ObjectUnavailable

URL = c.URL + "/progress"


def test_bounded_positive_memo_and_clock():
    now = [0]
    m = part_memo.VerifiedModels("unit", clock=lambda: now[0], limit=2, lifetime=120)
    generation = m.start()
    model = {"v": 5}
    m.publish(generation, {"A": ("one", model, 0), "B": ("two", model, 0)})
    model["v"] = 6
    assert m.get("A", "new") is None
    assert json.loads(m.get("A", "one")) == {"v": 5}
    m.publish(generation, {"C": ("three", model, 0)})
    assert m.get("B", "two") is None
    now[0] = 119.99
    assert m.get("A", "one") and m.get("C", "three")
    now[0] = 120
    assert not m.get("A", "one") and not m.entries
    m.publish(generation, {"A": ("old", model, 0), "C": ("large", {"v": "0" * 65537}, 120)})
    assert not m.entries
    generation = m.start()
    fresh = m.start(["A"])
    m.publish(generation, {"A": ("old", model, 120)})
    assert not m.entries
    m.publish(fresh, {"A": ("new", model, 120)})
    assert not m.get("A", "old") and m.get("A", "new")
    assert not part_memo.VerifiedModels("unit").get("A", "new")


@pytest.fixture(scope="module")
def pair(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.jobs.HEADERS) as web:
        old, board = c.install(web)
        items = [item for _, item in c.tasks(old, board)]
        c.submit(web, items)
        for item in items:
            c.jobs.wait(web, item, deadline=420)
        yield web, board


def follow(web, board, *, fresh=False):
    r = web.post(URL, json=c.query(board) | {"fresh": fresh})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    assert r.headers["cache-control"] == "no-store" and r.headers["x-accel-buffering"] == "no"
    frames = [json.loads(row) for row in r.iter_lines()]
    assert frames[0]["type"] == "start" and frames[0]["fresh"] == fresh
    assert not frames[0]["proof"]["report"]["checked"]
    assert all(v["type"] == "side" for v in frames[1:-1])
    return frames


def modes(frames):
    return [f["mode"] for f in frames if f["type"] == "side"]


def test_read_counts_and_force(pair, monkeypatch):
    web, board = pair
    p = web.app.state.projects
    calls = []

    def watch(module, method):
        original = getattr(module, method)

        def wrapped(*args, **kwargs):
            calls.append(method)
            return original(*args, **kwargs)

        monkeypatch.setattr(module, method, wrapped)

    for target, name in [
        (p.store, "read_review"),
        (p.store, "read_export"),
        (shaft, "inspect"),
        (part_files, "verify"),
        (retainer_records, "calculate"),
    ]:
        watch(target, name)

    def counts(n):
        assert calls.count("read_review") == calls.count("read_export") == 4
        assert (
            calls.count("inspect") == n
            and calls.count("verify") == calls.count("calculate") == 2 * n
        )
        calls.clear()

    frames = follow(web, board, fresh=True)
    counts(2)
    assert modes(frames) == ["computed"] * 4
    assert [(x["index"], x["when"]) for x in frames[1:-1]] == [
        (i, s) for i in range(2) for s in ("before", "after")
    ]
    assert all(x["state"] == "verified" for x in frames[1:-1])
    proof = frames[-1]["proof"]
    assert frames[-1]["type"] == "done"
    c.check_lines(proof, [["changed", "same", "changed"], ["same"] * 3])
    for i, s in enumerate(proof["report"]["stations"]):
        for j, k in enumerate(("before", "after")):
            assert frames[1 + i * 2 + j]["evidence"] == s[k]["evidence"]
        assert frames[2 + i * 2]["lines"] == s["lines"]
    repeat = follow(web, board)
    assert modes(repeat) == ["retained"] * 4 and repeat[-1] == frames[-1]
    counts(0)
    assert c.study(web, board, True) == proof
    counts(0)
    c.handover(web, proof)
    counts(0)
    assert follow(web, board, fresh=True) == frames
    counts(2)
    assert len(web.get(c.jobs.URL).json()["items"]) == 4


@pytest.mark.parametrize(
    "payload", [{}, {"fresh": "false"}, {"fresh": 1}, {"fresh": None}, {"fresh": False, "after": 1}]
)
def test_strict_request(pair, payload):
    web, board = pair
    assert web.post(URL, json=c.query(board) | payload).status_code == 422


def test_bad_origin(pair):
    web, board = pair
    q = c.query(board) | {"fresh": False}
    assert web.post(URL, json=q, headers={"X-Cad-Intent": "wrong"}).status_code == 403
    assert web.post(URL, json=q | {"base": board["ref"] | {"seal": "0" * 64}}).status_code == 409


@pytest.mark.parametrize(
    "target,failed",
    [("source", "source"), ("corrupt", "invalid"), ("offline", "unavailable"), ("pins", "source")],
)
def test_every_read_is_pinned(pair, monkeypatch, target, failed):
    web, board = pair
    checked = c.study(web, board, True)
    assert checked["report"]["complete"]
    store = web.app.state.projects.store

    def inject(module, name):
        original = getattr(module, name)
        hits = []

        def once(*args, **kwargs):
            if not hits:
                hits.append(True)
                if target == "offline":
                    raise ObjectUnavailable("test only")
                if target == "pins":
                    return {}
                return original(*args, **kwargs) + b"!"
            return original(*args, **kwargs)

        monkeypatch.setattr(module, name, once)

    if target == "pins":
        inject(retainer_records, "dependencies")
    else:
        inject(store, "read_review" if target == "source" else "read_export")
    frames = follow(web, board)
    assert modes(frames) == ["incomplete"] + ["retained"] * 3
    assert frames[1]["state"] == failed and frames[1]["evidence"] is None
    report = frames[-1]["proof"]["report"]
    assert not report["complete"]
    assert all(x["result"] == "unknown" for x in report["stations"][0]["lines"])
    assert frames[-1]["proof"] != checked
    recovered = follow(web, board)
    assert modes(recovered) == ["computed"] + ["retained"] * 3
    assert recovered[-1]["proof"] == checked


def test_same_package_different_pinned_version(pair):
    web, board = pair
    p = web.app.state.projects
    proof = c.study(web, board, True)
    ref = UUID(proof["report"]["stations"][0]["before"]["ref"]["id"])
    with p.connect() as db:
        job = exports.latest(db, ref)
    entry = exports.artifact(job)
    data = p.store.read_export(ref, job["id"], entry, exports.LIMIT)
    replacement = p.store.save_export(ref, job["id"], data)
    assert replacement["version"] != entry["version"] and replacement["sha256"] == entry["sha256"]
    assert modes(follow(web, board)) == ["retained"] * 4

    def pin(raw):
        with p.connect() as db:
            db.execute(
                "UPDATE cad_retainer_exports SET receipt=%s,checksum=%s WHERE id=%s",
                (raw, digest(raw), job["id"]),
            )

    try:
        pin(encoded(exports.binding(job) | {"file": replacement}))
        frames = follow(web, board)
        assert modes(frames) == ["computed"] + ["retained"] * 3
        other = frames[-1]["proof"]
        assert other["fingerprint"] != proof["fingerprint"]
        assert (
            other["report"]["stations"][0]["before"]["evidence"]
            == proof["report"]["stations"][0]["before"]["evidence"]
        )
        assert web.post(c.URL + "/download", json=c.request(proof)).status_code == 409
    finally:
        pin(bytes(job["receipt"]))
    assert c.study(web, board, True) == proof


def test_terminate_and_skipped_steps(pair, monkeypatch):
    web, board = pair
    p = web.app.state.projects
    query = part_stream.Follow(**c.query(board), fresh=True)

    # End the connection after the first side. It must not warm a future request.
    class Client:
        n = 0

        async def is_disconnected(self):
            self.n += 1
            return self.n > 1

    async def run():
        r = await part_stream.follow(Client(), p, query)
        return [json.loads(row) async for row in r.body_iterator]

    assert [e["type"] for e in asyncio.run(run())] == ["start", "side"]
    assert not p.verified_models.entries
    calls = []
    original = part_list.inspect

    def lost(work, item):
        if calls:
            raise RuntimeError("internal-only")
        calls.append(1)
        return original(work, item)

    monkeypatch.setattr(part_list, "inspect", lost)
    frames = follow(web, board)
    assert frames[-1] == {"type": "error", "reason": "unavailable"} and len(frames) == 3
    assert not p.verified_models.entries


def test_revision_change_during_review(pair, monkeypatch):
    web, board = pair
    checked = c.study(web, board, True)
    original = part_list.inspect
    changed = []

    def newer(work, item):
        result = original(work, item)
        if not changed:
            changed.append(c.reach.revise(web, board["stations"][1]["item"]))
        return result

    monkeypatch.setattr(part_list, "inspect", newer)
    frames = follow(web, board)
    assert frames[-1] == {"type": "error", "reason": "changed"}
    assert not any(x["type"] == "done" for x in frames)
    assert web.post(c.URL + "/download", json=c.request(checked)).status_code == 409
    done = follow(web, board)[-1]["proof"]["report"]
    assert done["complete"]
    assert done["stations"][1]["after"]["latest"]["id"] == changed[0]["ref"]["id"]
    assert done["stations"][1]["after"]["ref"] == board["links"][1]


def test_simultaneous_checks_and_new_client(pair, isolated_settings):
    web, board = pair
    proof = c.study(web, board, True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        warm = list(pool.map(lambda _: follow(web, board), range(2)))
    assert warm[0] == warm[1] and modes(warm[0]) == ["retained"] * 4
    with TestClient(create_app(isolated_settings), headers=c.jobs.HEADERS) as new:
        fresh = follow(new, board)
        assert modes(fresh) == ["computed"] * 4
        assert fresh[-1]["proof"] == proof


def test_cache_is_specific_to_context(pair):
    web, board = pair
    c.study(web, board, True)
    entry = board["stations"][0]["item"]
    assert modes(follow(web, entry)) == ["computed"] * 2
    assert modes(follow(web, entry)) == ["retained"] * 2
    assert modes(follow(web, board)) == ["computed"] * 2 + ["retained"] * 2
    memo = web.app.state.projects.verified_models
    memo.version += "/alternate"
    try:
        assert modes(follow(web, board)) == ["computed"] * 4
    finally:
        memo.version = memo.version.removesuffix("/alternate")
