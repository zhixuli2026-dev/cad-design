"""Drive constraints, actual hardware and the isolation of two mechanical lineages."""

import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from dev import find_cli
from scripts import mechanism_cases as case
from server import mechanism as m
from server import mechanism_records as records
from server import retainer_plan as rp
from server import shaft
from server.api import create_app
from server.engine import digest
from server.projects import Conflict
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=case.pair.HEADERS) as client:
        yield client


@pytest.fixture(scope="module")
def original(web):
    return case.parent(web, declined=True)


def previous(which):
    path = Path("docs/evidence/data/v050/service") / (which + ".zip")
    with ZipFile(path) as archive:
        return json.loads(archive.read("review.json"))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("unknown", 1),
        ("mode", "both"),
        ("tool", 11),
        ("tool", "13"),
        ("tool", True),
        ("drives", {"common": 5.0001}),
        ("drives", {"common": "6"}),
        ("drives", {"20": True}),
        ("drives", {"common": -1}),
        ("drives", {"32": 21}),
        ("drives", {"A": 7}),
        ("drives", {"common": float("nan")}),
        ("origin", {}),
        ("pitch", 21),
        ("screen", False),
    ],
)
def test_spec_is_not_another_station_editor(key, value):
    with pytest.raises(ValidationError):
        m.Spec.model_validate(case.spec(previous("first")) | {key: value})


@pytest.mark.parametrize(
    ("name", "values", "error"),
    [
        ("first", {"20": 6.675, "32": 6.675}, Conflict),
        ("second", {"common": 8.351}, ValueError),
        ("first", {"common": 4.999}, ValueError),
        ("third", {"20": 16}, Conflict),
        ("third", {"common": 6.675}, Conflict),
        ("third", {"20": 14.249, "32": 7}, ValueError),
        ("third", {"20": 16.925, "32": 8.351}, ValueError),
    ],
)
def test_binding_keys_and_intervals(name, values, error):
    with pytest.raises(error):
        m.drivers(previous(name)["proof"]["report"], values)


@pytest.mark.parametrize("value", [5, 6.675, 8.35])
def test_shared_programmable_limits(value):
    source = previous("first")["proof"]["report"]
    group = m.drivers(source, {"common": value})["common"]
    assert group["uses"] == [20, 32] and group["start"] == 6.675 and group["value"] == value


@pytest.mark.parametrize(
    "drive,tool,actual,slack",
    [("separate", 13, 0.881198, 0.381198), ("together", 13, -1, -1.5), ("together", 11.5, 0.5, 0)],
)
def test_critical_envelopes(drive, tool, actual, slack):
    setup = rp.Setup(
        diameter=tool,
        drive=drive,
        length=11,
        setback=12,
        drop=33,
        advance=3,
        spread=200,
        relief=0.6,
        thread=True,
    )
    rows, _ = rp.margins(setup)
    neighbor = next(row for row in rows if row["id"] == "adjacent")
    assert neighbor["actual"] == pytest.approx(actual, abs=1e-6)
    assert neighbor["slack"] == pytest.approx(slack, abs=1e-6)


def test_meter_problem_does_not_change_into_approval(web, original):
    x = case.opening(web, original)
    assert x["record"] is None
    r = x["preview"]["report"]
    assert r["mechanical"] == "checked" and not r["production"]
    assert r["head"] == original["proof"]["report"]["decision"]
    assert r["head"]["range"]["status"] == "declined"
    assert [s["axial"]["issues"] for s in r["states"]] == [["range"], []]
    assert all(s["checks"]["installed"]["basePatches"] == [216, 240] for s in r["states"])
    # The public single-station gate still rejects a missing measurement range.
    with pytest.raises(ValueError), shaft.record_session():
        for raw in case.pair.files():
            shaft.discover(raw)
        rp.solve(rp.Ask.model_validate(r["states"][0]["joint"]["request"]))


def test_two_arms_cannot_be_issued_when_the_tools_collide(web, original):
    x = case.preview(web, case.spec(original, mode="together"))
    row = x["report"]["states"][0]
    assert row["joint"]["issues"] == ["adjacent"]
    assert row["checks"]["tools"]["volume"] == pytest.approx(40.318195, abs=1e-5)
    assert row["checks"]["installed"] is None
    with pytest.raises(Conflict):
        records.validate(m.Save.model_validate(case.command(x)), x)


def test_predecessor_controls_the_lock(web):
    item = case.parent(web, text=["测 L1，左端定位，固定外伸 7", "L2"])
    record = case.preview(web, case.spec(item))
    assert record["report"]["groups"]["common"]["frozen"]
    assert case.send(web, "preview", case.spec(item, {"common": 6.675})).status_code == 422


@pytest.mark.parametrize(
    "conditions", [{"screen": True}, {"microns": 32}, {"oneStop": True, "split": True}]
)
def test_blocked_source_cannot_be_laundered_as_a_mechanical_fit(web, conditions):
    item = case.parent(web, extension=7, **conditions)
    assert item["outcome"] == "blocked"
    assert case.send(web, "open", {"review": item["ref"], "identity": None}).status_code == 409


def test_replay_and_bad_receipts(web, original, monkeypatch):
    initial = case.preview(web, case.spec(original, {"common": 7}))
    changed = case.command(initial)
    assert case.send(web, "save", changed | {"expected": "0" * 64}).status_code == 409
    for bad in ({"note": " "}, {"note": "line\nbreak"}, {"note": "x" * 161}, {"approve": True}):
        assert case.send(web, "save", changed | bad).status_code == 422
    first = case.save(web, changed)
    assert case.send(web, "save", changed).json()["replayed"]
    assert case.send(web, "save", changed | {"note": "换人"}).status_code == 409
    assert case.send(web, "save", changed | {"operation": str(uuid4())}).status_code == 409
    assert case.send(web, "handover", first["ref"] | {"seal": "0" * 64}).status_code == 409
    raw = case.get(web, first)
    assert first["sha256"] == digest(raw)
    with ZipFile(BytesIO(raw)) as z:
        assert z.read("shaft-20.step") == case.pair.files()[0]
        data = json.loads(z.read("assembly.json"))
        assert data["proof"] == initial
        assert len(z.namelist()) == 23 and not z.testzip()
        assert b"bucket" not in z.read("review.json")
    child = case.parent(web, original["ref"], split=True, extension=5.645)
    assert (
        case.send(web, "open", {"review": child["ref"], "identity": first["ref"]["id"]}).status_code
        == 409
    )
    assert (
        case.send(
            web, "save", case.command(initial, first) | {"spec": case.spec(child)}
        ).status_code
        == 409
    )
    query = case.spec(original)
    assert (
        case.send(
            web, "preview", query | {"review": query["review"] | {"seal": "0" * 64}}
        ).status_code
        == 409
    )
    assert case.opening(web, original)["record"] == first
    project = web.app.state.projects
    with project.connect() as db:
        row = records.get(db, first["ref"]["id"])
        with pytest.raises(ObjectUnavailable):
            records.unpack(row | {"seal": "0" * 64})
        with pytest.raises(ObjectUnavailable):
            records.unpack(row | {"revision": 2})
        _, entry = records.unpack(row)
        assert entry["version"] != "null"

    def lost(*args):
        raise ObjectUnavailable("未找到转交版本")

    with monkeypatch.context() as ctx:
        ctx.setattr(project.store, "read_export", lost)
        assert (
            case.send(web, "open", {"review": original["ref"], "identity": None}).status_code == 503
        )
    with monkeypatch.context() as ctx:
        ctx.setattr(project.store, "read_review", lost)
        assert case.send(web, "handover", first["ref"]).status_code == 503
    assert case.get(web, first) == raw


def test_save_failure_does_not_publish_partial_versions(web, monkeypatch):
    review = case.parent(web, split=True, extension=5.645)
    p = case.preview(web, case.spec(review, {"20": 16.75, "32": 6.675}))
    cmd = case.command(p)

    def fail(*args):
        raise ObjectUnavailable("试验注入")

    projects = web.app.state.projects
    with monkeypatch.context() as ctx:
        ctx.setattr(projects.store, "save_export", fail)
        assert case.send(web, "save", cmd).status_code == 503
    with projects.connect() as db:
        assert not records.latest(db, review["ref"]["id"])
    first = case.save(web, cmd)
    assert first["revision"] == 1
    with ZipFile(BytesIO(case.get(web, first))) as z:
        assert len(z.namelist()) == 27 and "stop-common/jaw.step" not in z.namelist()
        assert z.read("stop-20/jaw.step") != z.read("stop-32/jaw.step")


@pytest.mark.parametrize(("same_end", "pitch"), [(True, 21), (False, 22)])
def test_end_hand_and_base_propagate_to_both_working_positions(web, same_end, pitch):
    original = case.parent(
        web,
        text=["测 L1，右端定位", "测 L2，右端定位" if same_end else "测 L2，左端定位"],
        oneStop=same_end,
        pitch=pitch,
        extension=5.645,
    )
    x = case.compact(case.opening(web, original)["preview"])
    assert x["report"]["head"]["stop"] == ("shared" if same_end else "separate")
    record = case.save(web, case.command(x))
    with ZipFile(BytesIO(case.get(web, record))) as archive:
        p = json.loads(archive.read("assembly.json"))
        assert p["frame"]["carrier"]["y"] == (-13 if pitch == 21 else -14)
        for part in ("carrier", "base"):
            assert (
                archive.read(f"frame/{part}.step")
                == (shaft.ROOT / f"fence-{pitch}-{part}.step").read_bytes()
            )
        for d, row in zip((20, 32), x["report"]["states"], strict=True):
            right = d == 20 or same_end
            sign = 1 if right else -1
            state = p["configurations"][str(d)]
            assert row["joint"]["sign"] == sign
            assert row["axial"]["request"]["trial"]["pitch"] == pitch
            assert state["stopPlacement"] == {
                "rotateZ": 0 if right else 180,
                "translate": [-12 * sign, 15 * sign, 11],
            }
            assert state["nominalCenter"][1] == pytest.approx(sign * (row["joint"]["reach"] - 12))
            assert state["screwPositions"] == [[-6, 19.5 * sign, 9], [6, 19.5 * sign, 9]]
            assert state["stop"] == ("stop-common" if same_end else f"stop-{d}")


def test_review_with_wrong_installation_pitch_is_not_eligible(web):
    raw = case.pair.files()
    q = case.pair.query(raw, extension=7, pitch=21)
    q["parts"][1]["requiredPitch"] = 22
    original = case.pair.save(web, raw, case.pair.command(case.pair.plan(web, raw, q)))
    assert original["proof"]["report"]["decision"]["first"]["stage"] == "interface"
    assert case.send(web, "preview", case.spec(original)).status_code == 409


def test_revision_wins_between_object_storage_and_sql_commit(web, monkeypatch):
    """Reproduce a specific interleaving without racing two kernel calls."""
    original = case.parent(web, extension=7)
    proof = case.compact(case.opening(web, original)["preview"])
    early = case.command(proof, note="先开始计算的版本")
    other = case.command(proof, note="先完成保存的版本")
    projects = web.app.state.projects
    write = projects.store.save_export

    def interleave(scope, operation, raw):
        entry = write(scope, operation, raw)
        if str(operation) == early["operation"]:
            records.save(projects, m.Save.model_validate(other))
        return entry

    with monkeypatch.context() as ctx:
        ctx.setattr(projects.store, "save_export", interleave)
        assert case.send(web, "save", early).status_code == 409
    record = case.opening(web, original)["record"]
    assert record["form"] == other and record["revision"] == 1
    assert digest(case.get(web, record)) == record["sha256"]
    with projects.connect() as db, pytest.raises(Conflict):
        records.get(db, early["operation"])
