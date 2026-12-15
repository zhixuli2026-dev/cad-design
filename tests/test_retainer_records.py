"""Only the temporary database and its versioned test bucket are exercised here."""

import base64
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest

from scripts.retainer_cases import job
from server import retainer_plan as rp
from server import retainer_records as records
from server import shaft
from server.engine import digest, encoded
from server.projects import Projects
from server.storage import ObjectUnavailable

URL = "/api/practice/records"


def command(req, base=None, mode=None):
    report = rp.solve(req)[0]
    return {
        "operation": str(uuid4()),
        "base": base,
        "mode": mode or ("append" if base else "new"),
        "title": "端面工位 · 工具比较",
        "reason": "两处都要从下方接近，保留原基座和孔距",
        "todo": "核实接杆与台面边界",
        "view": {"index": 7, "reverse": False, "mode": 0, "picked": "toolA"},
        "job": {"request": report["request"], "expected": digest(encoded(report))},
    }


def put(web, data):
    return web.post(URL, json=data).raise_for_status().json()["record"]


def read(web, record):
    return web.get(URL + "/" + record["ref"]["id"]).raise_for_status().json()


def reopen(web, record):
    return web.post(URL + "/reopen", json=record["ref"])


@pytest.fixture(scope="module")
def store(isolated_settings):
    return Projects(isolated_settings)


@pytest.mark.parametrize("d,right", [(20, False), (20, True), (32, False), (32, True)])
def test_nondefault_and_blocked(web, d, right):
    original = web.get("/api/projects/support").json()
    q = command(job(d, right, drive="together", advance=2.7, spread=300))
    q["view"].update(mode=1, reverse=True, picked="toolB", index=6)
    record = put(web, q)
    assert record["issues"] == ["travel", "adjacent"]
    assert record["report"]["axes"][1] == [6, 19.5 if right else -19.5]
    assert "bucket" not in record and "object" not in record
    assert read(web, record) == record
    # Clear the process cache. Neither list nor history detail may silently repopulate it.
    shaft.CATALOG.clear()
    assert read(web, record) == record and not shaft.CATALOG
    again = reopen(web, record).raise_for_status().json()
    assert again["record"] == record
    assert again["design"]["report"] == record["report"]
    assert again["parent"]["fingerprint"] == record["report"]["request"]["parent"]["expected"]
    assert again["result"]["trial"]["conditions"]["diameter"] == d
    assert again["record"]["view"] == q["view"]
    assert web.get("/api/projects/support").json() == original
    assert (
        web.post(URL + "/generate", json={"base": record["ref"], "job": q["job"]}).status_code
        == 422
    )


def test_contested_head_and_fork(web):
    root = put(web, command(job()))
    req = command(job(length=11.5), root["ref"])
    copy_req = command(job(drop=32), root["ref"])
    with ThreadPoolExecutor(2) as pool:
        pair = list(pool.map(lambda e: web.post(URL, json=e), [req, copy_req]))
    assert sorted(r.status_code for r in pair) == [200, 409]
    winner = next(i for i, item in enumerate(pair) if item.status_code == 200)
    second = pair[winner].json()["record"]
    assert second["series"] == root["series"] and second["revision"] == 2
    other = [req, copy_req][1 - winner]
    fork = put(web, {**other, "mode": "fork", "operation": str(uuid4())})
    assert fork["series"] == fork["ref"]["id"] != root["series"]
    assert fork["revision"] == 1 and fork["base"] == root["ref"]
    for rec in (root, second, fork):
        assert read(web, rec) == rec
    assert put(web, command(job(length=10.5), second["ref"]))["revision"] == 3


def test_same_request_twice_and_changed_retry(web):
    q = command(job())
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: web.post(URL, json=q).raise_for_status().json(), range(2))
        )
    assert sorted(v["replayed"] for v in results) == [False, True]
    assert results[0]["record"] == results[1]["record"]
    assert web.post(URL, json={**q, "title": "另一个标题"}).status_code == 409
    assert (
        sum(s.get("ref", {}).get("id") == q["operation"] for s in web.get(URL).json()["items"]) == 1
    )


def test_different_geometry_cannot_be_smuggled_in(web):
    root = put(web, command(job()))
    other = command(job(20, True), root["ref"])
    assert web.post(URL, json=other).status_code == 409
    assert web.post(URL, json={**other, "mode": "fork"}).status_code == 409
    assert (
        web.post(URL + "/generate", json={"base": root["ref"], "job": other["job"]}).status_code
        == 409
    )
    assert web.post(URL + "/reopen", json={**root["ref"], "seal": "0" * 64}).status_code == 409
    assert read(web, root) == root


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "  "),
        ("reason", ""),
        ("todo", "a\nb"),
        ("mode", "append"),
        ("approved", True),
        ("view.index", 20),
        ("view.index", False),
        ("view.picked", "toolB"),
        ("view.picked", "shaft"),
        ("view.mode", 3),
        ("view.reverse", 1),
        ("job.request.setup.length", 11.0001),
    ],
)
def test_invalid(web, field, value):
    q = command(job())
    obj = q
    *parents, last = field.split(".")
    for k in parents:
        obj = obj[k]
    obj[last] = value
    assert web.post(URL, json=q).status_code == 422
    assert web.get(URL + "/" + q["operation"]).status_code == 409


def test_reject_stale_request_and_unknown_geometry(web):
    q = command(job())
    q["job"]["expected"] = "0" * 64
    assert web.post(URL, json=q).status_code == 409
    q = command(job())
    q["job"]["request"]["parent"]["request"]["trial"]["sha256"] = "a" * 64
    assert web.post(URL, json=q).status_code == 409
    assert web.get(URL + "?offset=-1").status_code == 422


def test_invalid_dependency_and_missing_object(web, monkeypatch):
    q = command(job())
    saved = put(web, q)
    with monkeypatch.context() as m:
        m.setattr(records, "VERSION", "future")
        assert reopen(web, saved).status_code == 409
        assert read(web, saved) == saved
    with monkeypatch.context() as m:
        m.setitem(records.fence_check.PINS, "fence-22-base.step", "0" * 64)
        assert reopen(web, saved).status_code == 409
    with monkeypatch.context() as m:
        m.setattr(rp, "RESERVE", 0.501)
        assert reopen(web, saved).status_code == 409
    assert reopen(web, saved).status_code == 200


def test_unavailable_storage_does_not_remove_history(web, store, monkeypatch):
    q = command(job(20, True))
    saved = put(web, q)
    # Read through an unavailable version, without deleting any object.
    unpatched = type(store.store).read_review

    def missing(self, project, identity, entry, limit):
        return unpatched(self, project, identity, {**entry, "version": str(uuid4())}, limit)

    with monkeypatch.context() as m:
        m.setattr(type(store.store), "read_review", missing)
        assert read(web, saved) == saved and reopen(web, saved).status_code == 503
        setup = q["job"]["request"]["setup"]
        assert (
            web.post(URL + "/revise", json={"base": saved["ref"], "setup": setup}).status_code
            == 503
        )
        assert (
            web.post(URL + "/generate", json={"base": saved["ref"], "job": q["job"]}).status_code
            == 503
        )
        assert web.post(URL, json=command(job(20, True), saved["ref"])).status_code == 503
    assert reopen(web, saved).status_code == 200


def test_damaged_entry_isolated(web, store):
    saved = put(web, command(job()))
    good = put(web, command(job()))
    ident = saved["ref"]["id"]
    with store.connect() as db:
        row = records.fetch(db, ident)
        raw = bytes(row["snapshot"])
        data = json.loads(raw)
        data["report"]["checks"][0]["slack"] = 999
        forged = encoded(data)
        with pytest.raises(ObjectUnavailable):
            records.unpack({**row, "snapshot": forged, "seal": digest(forged)})
        db.execute("UPDATE cad_retainer_records SET snapshot=%s WHERE id=%s", (forged, ident))
    try:
        assert web.get(URL + "/" + ident).status_code == 503
        assert reopen(web, saved).status_code == 503
        assert {"unavailable": ident} in web.get(URL).json()["items"]
        assert read(web, good) == good
    finally:
        with store.connect() as db:
            db.execute("UPDATE cad_retainer_records SET snapshot=%s WHERE id=%s", (raw, ident))
    assert read(web, saved) == saved


def test_unchanged_and_changed_step_web(web):
    q = command(job())
    root = put(web, q)

    def output(base, job):
        p = (
            web.post(URL + "/generate", json={"base": base, "job": job}, timeout=180)
            .raise_for_status()
            .json()
        )
        raw = base64.b64decode(p["archive"])
        assert digest(raw) == p["sha256"]
        with ZipFile(BytesIO(raw)) as z:
            return {k: digest(z.read(k)) for k in ("jaw.step", "screw.step")}, json.loads(
                z.read("checks.json")
            )

    start, checks = output(root["ref"], q["job"])

    def branch(base, **patch):
        setup = base["report"]["request"]["setup"] | patch
        d = (
            web.post(URL + "/revise", json={"base": base["ref"], "setup": setup})
            .raise_for_status()
            .json()
        )
        next_cmd = command(job(**setup), base["ref"])
        assert d["fingerprint"] == next_cmd["job"]["expected"]
        rec = put(web, next_cmd)
        assert rec["delta"] == d["delta"]
        return rec, output(rec["ref"], next_cmd["job"])

    small, (shapes, moved) = branch(root, drive="together", diameter=11.5)
    assert small["delta"]["affected"] == ["tool"]
    assert shapes == start and moved["screws"][0]["xyz"] == checks["screws"][0]["xyz"]
    assert moved["screws"][0]["toolToNeighbor"] == 0.5
    last, (changed, positions) = branch(small, length=11.5)
    assert last["delta"]["affected"] == ["screw.step", "screw.sc", "A", "B"]
    assert changed["jaw.step"] == start["jaw.step"] and changed["screw.step"] != start["screw.step"]
    assert positions["screws"][1]["xyz"] == [6, -19.5, 8.5]
    assert read(web, root) == root


def test_page_while_colleague_saves(web):
    q = command(job())
    head = put(web, q)
    refs = [head["ref"]]
    for n in range(2, 32):
        head = put(
            web,
            {
                **q,
                "base": refs[-1],
                "mode": "append",
                "operation": str(uuid4()),
                "reason": f"复核 {n}",
            },
        )
        refs.append(head["ref"])
    page = web.get(URL).raise_for_status().json()
    assert page["more"] and [x["ref"] for x in page["items"]] == refs[:0:-1]
    # The newest item changes the row numbers between requests.
    latest = put(web, {**q, "operation": str(uuid4())})
    assert web.get(URL).json()["items"][0]["ref"] == latest["ref"]
    # A positional page would repeat the item we have just seen.
    assert web.get(URL, params={"offset": 30}).json()["items"][0] == page["items"][-1]
    anchor = page["items"][-1]["ref"]["id"]
    older = web.get(URL, params={"before": anchor}).raise_for_status().json()
    assert older["items"][0]["ref"] == refs[0]
    assert not any(row["ref"] in refs[1:] for row in older["items"])
    assert read(web, head) == head
    assert web.get(URL, params={"before": str(uuid4())}).status_code == 409
    assert web.get(URL, params={"before": anchor, "offset": 1}).status_code == 422
