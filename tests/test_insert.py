"""Pilot 2. Protect the commissioned station, a human edit and the signed handover."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from dev import find_cli
from scripts import check_insert as audit
from scripts import insert_cases as c
from server import rebuild as app
from server.api import create_app
from server.projects import Conflict
from server.storage import ObjectUnavailable


def source():
    path = audit.ROOT / "service"
    return json.loads((path / "journal.json").read_bytes())


@pytest.mark.parametrize(
    "patch",
    [
        {"authorization": "yes"},
        {"height": 41.525},
        {"height": "41.52"},
        {"height": False},
        {"obstacle": 1},
        {"production": True},
        {"changeSmall": True},
        {"angle": 110},
    ],
)
def test_scope_is_typed(patch):
    with pytest.raises(ValidationError):
        app.Trial.model_validate(source()["records"][0]["form"]["trial"] | patch)


def test_authorization_and_manual_change():
    j = source()
    form = app.Save.model_validate(j["records"][1]["form"])
    q = form.trial
    src = {"policy": j["policy"]}
    app.allowed(src, q)
    app.require_current(j["records"][0], q)
    for decision in ["common", "inspect"]:
        with pytest.raises(Conflict):
            app.allowed(src, q.model_copy(update={"authorization": decision}))
    with pytest.raises(Conflict):
        app.allowed({"policy": j["policy"] | {"common": True}}, q)
    with pytest.raises(Conflict):
        app.allowed(src, q.model_copy(update={"height": 41.54}))
    with pytest.raises(Conflict):
        app.require_current(j["records"][1], q)
    wrong = deepcopy(j["records"][0])
    wrong["form"]["trial"]["notice"] = j["context"]["locked"]["ref"]
    with pytest.raises(Conflict):
        app.require_current(wrong, q)


def test_offline_evidence():
    assert audit.audit(audit.ROOT) == json.loads((audit.ROOT / "independent.json").read_bytes())


def test_reject_changed_measurement_and_unauthorized_copy():
    raw = (audit.ROOT / "service" / "first.zip").read_bytes()
    f = audit.m.unpack(raw, audit.m.sha(raw))
    doc = json.loads(f["rebuild.json"])
    modified = deepcopy(doc["proof"]["report"]["geometry"])
    modified["chain"]["heights"][1] -= 0.005
    with pytest.raises(AssertionError):
        audit.grid(modified)
    doc["save"]["trial"]["authorization"] = "inspect"
    proof = doc["proof"]
    proof["report"]["trial"] = doc["save"]["trial"]
    proof["fingerprint"] = doc["save"]["expected"] = audit.m.signed(proof["report"])
    with pytest.raises(AssertionError):
        audit.lineage(f, doc)


def test_missing_archives_and_parent_race(isolated_settings, monkeypatch):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.HEADERS) as web:
        project = web.app.state.projects

        def fail(*_args, **_kwargs):
            raise ObjectUnavailable("故意缺失的试验包")

        ctx = c.new_station(web)
        notice = ctx["notice"]
        assert c.post(web, "preview", c.trial(ctx["locked"])).status_code == 409
        assert c.post(web, "preview", c.trial(notice, height=41.525)).status_code == 422
        assert c.post(web, "preview", c.trial(notice, authorization="inspect")).status_code == 409
        q = c.trial(notice)
        candidate = c.preview(web, q)
        cmd = c.command(candidate)
        for patch in [{"confirm": False}, {"expected": "0" * 64}]:
            assert c.post(web, "save", cmd | patch).status_code == 409
        with monkeypatch.context() as patch:
            patch.setattr(project.store, "save_export", fail)
            assert c.post(web, "save", cmd).status_code == 503
        assert c.opening(web, notice)["history"] == []
        first = c.save(web, cmd)
        assert c.send(web, "save", cmd)["replayed"]
        assert c.post(web, "save", cmd | {"note": "changed"}).status_code == 409
        assert c.post(web, "handover", first["ref"] | {"seal": "0" * 64}).status_code == 409
        with project.connect() as db:
            row = app.fetch(db, cmd["operation"])
            for change in (
                {"id": uuid4()},
                {"seal": "0" * 64},
                {"meter_id": uuid4()},
                {"notice_id": uuid4()},
                {"revision": 5},
                {"snapshot": bytes(row["snapshot"])[:-1]},
            ):
                with pytest.raises(ObjectUnavailable):
                    app.unpack(row | change)
        read = project.store.read_export

        def no_insert(key, *a, **kw):
            if str(key).startswith("inserts/"):
                fail()
            return read(key, *a, **kw)

        next_trial = c.trial(notice, first, 41.53)
        with monkeypatch.context() as patch:
            patch.setattr(project.store, "read_export", no_insert)
            assert c.post(web, "handover", first["ref"]).status_code == 503
            assert c.post(web, "preview", next_trial).status_code == 503
            assert (
                c.post(web, "open", {"notice": notice["ref"], "identity": None}).status_code == 503
            )
        before = c.download(web, first)
        manual = c.command(c.preview(web, next_trial), "人工决定用 41.53 mm")
        store = project.store.save_export
        adopted = []

        def interleave(key, operation, data):
            receipt = store(key, operation, data)
            if str(operation) != manual["operation"]:
                adopted.append(c.save(web, manual))
            return receipt

        with monkeypatch.context() as patch:
            patch.setattr(project.store, "save_export", interleave)
            late = manual | {"operation": str(uuid4()), "note": "迟到的另一个试案"}
            assert c.post(web, "save", late).status_code == 409
        current = c.opening(web, notice)
        assert current["history"] == [adopted[0], first]
        assert current["record"] == adopted[0]
        assert c.download(web, first) == before
