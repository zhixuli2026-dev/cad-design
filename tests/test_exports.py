"""Queue contract at the HTTP, database, pinned storage and worker boundaries.

The synthetic STEP comes from V0.41. For races, replace only the slow computation with
the exact checked package of that same input. Full native runs live in the platform
test, export_cases and profile_exports. No live application storage is used.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient

from dev import find_cli
from scripts.export_cases import (
    HEADERS,
    PRIOR,
    URL,
    check,
    download,
    prepare,
    start,
    target,
    ticket,
    wait,
)
from scripts.reach_cases import copy_command, post
from scripts.workpiece_cases import baseline
from server import retainer_exports as jobs
from server import retainer_worker as worker
from server.api import create_app
from server.engine import digest, encoded
from server.projects import Projects
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def source(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=HEADERS) as web:
        saved, _ = prepare(web)
        return saved


@pytest.fixture
def web(isolated_settings, source):
    with TestClient(create_app(isolated_settings), headers=HEADERS) as api:
        yield api


@pytest.fixture
def item(web, source):
    return post(web, copy_command(source))


@pytest.fixture
def valid(monkeypatch):
    payload = (PRIOR / "shifted.zip").read_bytes()

    def model(value, raw, advance, stopping):
        for stage in ("fence", "parts", "checking"):
            advance(stage)
        return payload

    monkeypatch.setattr(worker, "isolated", model)
    return payload


@pytest.mark.parametrize(
    "patch",
    [
        {"previous": "none"},
        {"operation": "not-a-uuid"},
        {"title": "client edit"},
        {"job": {}},
        {"phase": "ready"},
        {"sha256": "0" * 64},
        {"key": "elsewhere"},
        {"reach": 7.6},
    ],
)
def test_cannot_supply_a_model_or_storage_path(web, source, patch):
    assert web.post(URL, json=start(source) | patch).status_code == 422
    assert check(web, source)["job"] is None


def test_blocked_stale_missing_and_guard(web, source):
    blocked = baseline(web, blocked=True)
    assert web.post(URL, json=start(blocked)).status_code == 409
    assert check(web, blocked)["job"] is None
    base = source["ref"]
    for patch in ({"seal": "0" * 64}, {"id": str(uuid4())}):
        assert web.post(URL, json=start(source) | {"base": base | patch}).status_code == 409
    assert web.get(URL, params={"before": str(uuid4())}).status_code == 409
    assert web.post(URL, json=start(source), headers={"X-Cad-Intent": "other"}).status_code == 403
    assert web.post(URL, json=start(source, str(uuid4()))).status_code == 409
    assert check(web, source)["job"] is None


def test_concurrent_replay_and_two_runners(web, item, source, monkeypatch, isolated_settings):
    entered = Event()
    release = Event()

    def paused(value, raw, advance, stopping):
        entered.set()
        assert release.wait(90)
        advance("fence")
        raise AssertionError("cancelled job must not continue")

    monkeypatch.setattr(worker, "isolated", paused)
    same = start(item)
    commands = [same, same, start(item), start(item)]
    try:
        with ThreadPoolExecutor(4) as pool:
            replies = list(
                pool.map(lambda x: web.post(URL, json=x).raise_for_status().json(), commands)
            )
        assert entered.wait(30)
        ids = {r["job"]["id"] for r in replies}
        assert len(ids) == 1
        current = check(web, item)
        assert current["job"]["phase"] == "original" and current["job"]["runs"] == 1
        other = worker.Runner(Projects(isolated_settings))
        assert other.drain() is False
        with other.projects.connect() as db:
            count = db.execute(
                "SELECT count(*) n FROM cad_retainer_exports WHERE record_id=%s",
                (item["ref"]["id"],),
            ).fetchone()
            assert count["n"] == 1
            locks = db.execute(
                "SELECT a.xact_start FROM pg_stat_activity a JOIN pg_locks l ON a.pid=l.pid "
                "WHERE l.locktype='advisory' AND l.classid=%s AND l.objid=2 AND l.granted",
                (jobs.SERIAL,),
            ).fetchall()
            assert locks and all(x["xact_start"] is None for x in locks)
        assert (
            web.post(URL, json=start(source) | {"operation": current["job"]["id"]}).status_code
            == 409
        )
        assert (
            web.post(URL + "/cancel", json=target(current) | {"base": source["ref"]}).status_code
            == 409
        )
        assert (
            web.post(URL + "/download", json=target(current) | {"sha256": "f" * 64}).status_code
            == 409
        )
        for _ in range(2):
            stopped = web.post(URL + "/cancel", json=target(current)).raise_for_status().json()
            assert stopped["job"]["phase"] == "cancelled"
        assert web.post(URL, json=start(item)).status_code == 409
        assert (
            web.post(URL, json=start(item) | {"operation": current["job"]["id"]}).json() == stopped
        )
    finally:
        release.set()


def test_retry_is_a_new_attempt_and_stale_cancel_cannot_touch_it(web, item, valid, monkeypatch):
    first = start(item)
    with monkeypatch.context() as sub:
        sub.setattr(worker, "isolated", lambda *args: b"not a package")
        web.post(URL, json=first).raise_for_status()
        failed = wait(web, item, ("failed",))
    assert failed["job"]["failure"] == "compute" and failed["job"]["file"] is None
    assert (
        web.post(URL + "/download", json=target(failed) | {"sha256": "a" * 64}).status_code == 409
    )
    again = start(item, first["operation"])
    web.post(URL, json=again).raise_for_status()
    assert web.post(URL, json=first).status_code == 409
    assert web.post(URL + "/cancel", json=target(failed)).status_code == 409
    ready = wait(web, item)
    assert ready["job"]["previous"] == first["operation"] and ready["job"]["attempt"] == 2
    assert web.post(URL, json=again).json() == ready
    assert web.post(URL + "/cancel", json=target(ready)).status_code == 409
    assert web.post(URL + "/download", json=ticket(ready) | {"sha256": "c" * 64}).status_code == 409
    assert download(web, ready) == valid


def test_pinned_version_recheck_and_corruption(web, item, valid, monkeypatch):
    web.post(URL, json=start(item)).raise_for_status()
    ready = wait(web, item)
    store = web.app.state.projects.store
    assert "bucket" not in json.dumps(ready) and "versionId" not in json.dumps(ready)
    key = f"cad-retainer/v1/{item['ref']['id']}/{ready['job']['id']}/fixed.zip"
    store.client.put_object(Bucket=store.bucket, Key=key, Body=b"a different latest version")
    assert download(web, ready) == valid
    with monkeypatch.context() as sub:
        sub.setattr(store, "read_review", lambda *_: b"wrong incoming STEP")
        assert web.post(URL + "/download", json=ticket(ready)).status_code == 409
        assert check(web, item) == ready
    with monkeypatch.context() as sub:
        sub.setattr(store, "read_export", lambda *_: (PRIOR / "D.zip").read_bytes())
        assert web.post(URL + "/download", json=ticket(ready)).status_code == 503
        denied = check(web, item)
        assert denied["job"]["phase"] == "failed" and denied["job"]["failure"] == "artifact"
        assert denied["job"]["file"] is None
    assert web.post(URL + "/download", json=ticket(ready)).status_code == 409
    web.post(URL, json=start(item, ready["job"]["id"])).raise_for_status()
    assert download(web, wait(web, item)) == valid


def test_outage_preserves_ready_but_expired_version_retires_it(web, item, valid, monkeypatch):
    web.post(URL, json=start(item)).raise_for_status()
    ready = wait(web, item)
    client = web.app.state.projects.store.client
    get = client.get_object
    key = f"cad-retainer/v1/{item['ref']['id']}/{ready['job']['id']}/fixed.zip"
    versions = []

    def broken(**options):
        if options["Key"] != key:
            return get(**options)
        versions.append(options["VersionId"])
        raise problem

    for expired, problem in (
        (False, EndpointConnectionError(endpoint_url="http://127.0.0.1")),
        (False, ClientError({"Error": {"Code": "SlowDown"}}, "GetObject")),
        (True, ClientError({"Error": {"Code": "NoSuchVersion"}}, "GetObject")),
    ):
        with monkeypatch.context() as sub:
            sub.setattr(client, "get_object", broken)
            assert web.post(URL + "/download", json=ticket(ready)).status_code == 503
        if not expired:
            assert check(web, item) == ready
            assert download(web, ready) == valid
    assert len(versions) == 3 and len(set(versions)) == 1
    lost = check(web, item)
    assert lost["job"]["phase"] == "failed" and lost["job"]["failure"] == "artifact"
    assert lost["job"]["file"] is None
    assert web.post(URL + "/download", json=ticket(ready)).status_code == 409
    web.post(URL, json=start(item, ready["job"]["id"])).raise_for_status()
    assert download(web, wait(web, item)) == valid


def test_export_cursor_survives_retry_at_page_boundary(web, source):
    # Leave the queue idle. Make real forks with the same source and title.
    web.app.state.exports.stop()
    requested = []
    for _ in range(31):
        item = post(web, copy_command(source))
        job = web.post(URL, json=start(item)).raise_for_status().json()
        requested.append(job)
        web.post(URL + "/cancel", json=target(job)).raise_for_status()
    page = web.get(URL).raise_for_status().json()
    assert page["more"] and len(page["items"]) == 30
    assert [r["id"] for r in page["items"]] == [j["job"]["id"] for j in requested[:0:-1]]
    cursor = page["items"][-1]
    again = start(cursor, cursor["id"])
    repeat = web.post(URL, json=again).raise_for_status().json()
    try:
        older = web.get(URL, params={"before": cursor["id"]}).raise_for_status().json()
        assert older["items"][0]["id"] == requested[0]["job"]["id"]
        assert not {r["id"] for r in page["items"]} & {r["id"] for r in older["items"]}
        fresh = web.get(URL).raise_for_status().json()["items"]
        assert fresh[0]["id"] == again["operation"] and fresh[0]["ref"] == cursor["ref"]
        assert all(r["id"] != cursor["id"] for r in fresh)
        assert len({r["ref"]["id"] for r in fresh}) == len(fresh) == 30
    finally:
        web.post(URL + "/cancel", json=target(repeat)).raise_for_status()


def test_cancel_during_publication_is_final(web, item, valid, monkeypatch):
    entered = Event()
    release = Event()
    store = web.app.state.projects.store
    put = store.save_export

    def pause(*args):
        entry = put(*args)
        entered.set()
        assert release.wait(60)
        return entry

    monkeypatch.setattr(store, "save_export", pause)
    try:
        web.post(URL, json=start(item)).raise_for_status()
        assert entered.wait(30)
        stamp = check(web, item)
        assert stamp["job"]["phase"] == "storing"
        web.post(URL + "/cancel", json=target(stamp)).raise_for_status()
    finally:
        release.set()
    web.app.state.exports.stop()
    assert not web.app.state.exports.thread.is_alive()
    cancelled = check(web, item)
    assert cancelled["job"]["file"] is None and cancelled["job"]["phase"] == "cancelled"
    assert (
        web.post(URL + "/download", json=target(stamp) | {"sha256": digest(valid)}).status_code
        == 409
    )


def test_lost_worker_retries_bounded_and_queue_limit(web, item, source, monkeypatch):
    runner = web.app.state.exports
    runner.stop()
    monkeypatch.setattr(jobs, "CAPACITY", 1)
    req = start(item)
    web.post(URL, json=req).raise_for_status()
    assert web.post(URL, json=start(source)).status_code == 409
    assert web.post(URL, json=req).status_code == 200
    with runner.projects.connect() as db:
        db.autocommit = True
        for i in range(3):
            assert worker.claim(db)["runs"] == i + 1
        assert worker.claim(db) is None
    failed = check(web, item)["job"]
    assert failed["phase"] == "failed" and failed["failure"] == "interrupted"
    queued = web.post(URL, json=start(item, req["operation"])).raise_for_status().json()
    assert queued["job"]["attempt"] == 2
    assert web.post(URL + "/cancel", json=target(queued)).json()["job"]["phase"] == "cancelled"


def test_fail_closed_on_early_failure(web, item, monkeypatch):
    for why in ("space", "source", "timeout", "storage"):
        with monkeypatch.context() as sub:
            prev = check(web, item)["job"]
            if why == "space":
                sub.setattr(worker, "MIN_FREE", 10**21)
            if why == "source":
                sub.setattr(web.app.state.projects.store, "read_review", lambda *_: b"bad")
            if why == "timeout":

                def timeout(*args):
                    raise TimeoutError

                sub.setattr(worker, "isolated", timeout)
            if why == "storage":

                def missing(*args):
                    raise ObjectUnavailable("test only")

                sub.setattr(worker, "isolated", lambda *_: (PRIOR / "shifted.zip").read_bytes())
                sub.setattr(web.app.state.projects.store, "save_export", missing)
            web.post(URL, json=start(item, prev["id"] if prev else None)).raise_for_status()
            state = wait(web, item, ("failed",))
            assert state["job"]["failure"] == why and state["job"]["file"] is None


def test_receipt_is_bound_even_after_rehash(web, item, valid):
    web.post(URL, json=start(item)).raise_for_status()
    state = wait(web, item)
    with web.app.state.projects.connect() as db:
        job = jobs.latest(db, UUID(item["ref"]["id"]))
    assert jobs.artifact(job)["sha256"] == state["job"]["file"]["sha256"] == digest(valid)
    original = json.loads(bytes(job["receipt"]))
    for field in ("record", "seal", "design", "attempt", "source", "id", "format"):
        changed = deepcopy(original)
        changed[field] = "unrelated"
        content = encoded(changed)
        with pytest.raises(ObjectUnavailable):
            jobs.artifact(job | {"receipt": content, "checksum": digest(content)})
    with pytest.raises(ObjectUnavailable):
        jobs.artifact(job | {"checksum": "a" * 64})
    assert web.get(URL).json()["items"][0]["id"] == str(job["id"])


@pytest.mark.parametrize("field", ["seal", "record_id", "design", "source_sha"])
def test_cannot_swap_record_binding(source, field):
    record = {"id": source["ref"]["id"], "seal": source["ref"]["seal"]}
    value = {
        "object": {"sha256": source["dependencies"]["files"]["workpiece.step"]},
        "save": {"job": {"expected": source["fingerprint"]}},
    }
    row = {
        "record_id": record["id"],
        "seal": record["seal"],
        "design": source["fingerprint"],
        "source_sha": value["object"]["sha256"],
    }
    jobs.bound(record, value, row)
    with pytest.raises(jobs.Conflict):
        jobs.bound(record, value, row | {field: "wrong"})
