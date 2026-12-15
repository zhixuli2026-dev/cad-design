"""Two batches must fit a common machine, including failures downstream of a valid seat."""

from copy import deepcopy
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile, ZipInfo

import pytest
from fastapi.testclient import TestClient
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from dev import find_cli
from scripts import batch_cases as c
from scripts.check_shaft import move, read
from scripts.make_shaft import generate
from server.api import create_app
from server.batch_records import fetch, scope, unpack
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def api(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.HEADERS) as web:
        yield web


@pytest.fixture(scope="module")
def raw():
    return c.files()


@pytest.fixture(scope="module")
def first(api, raw):
    return c.plan(api, raw, c.query(raw))


def test_original_pair_is_not_two_single_workflows(api, raw, first):
    r = first["report"]
    d = r["decision"]
    assert r["provisional"] and d["outcome"] == "range"
    assert d["first"] == {
        "diameter": 20,
        "item": "head",
        "ray": "P01",
        "stage": "range",
        "code": "outside",
    }
    assert d["shared"] == 6.675 and d["heightDifference"] == 7.32 and d["intersection"] == [5, 8.35]
    assert d["range"]["suggestion"] == 5.645
    assert d["range"]["required"] == pytest.approx(5.644013937, abs=1e-9)
    assert d["range"]["shift"][1] < d["range"]["required"]
    assert [s["limits"] for s in r["states"]] == [[5, 9.85], [5, 8.35]]
    for row in r["states"]:
        assert row["geometry"]["ok"] and row["geometry"]["area"] > 1
        assert row["reach"] == 6.675 and row["midY"] == 5.325
        assert all(t["hits"] == ["target"] * 2 for t in row["extremes"][:3])
        assert row["beams"][0]["trial"] == [3, 7]
    assert api.get(c.URL).json()["items"] == []


def test_input_permutation(api, raw, first):
    pair = raw[::-1]
    r = c.plan(api, pair, c.query(pair, c.TEXT[::-1]))["report"]
    assert r["decision"] == first["report"]["decision"]
    assert r["states"] == first["report"]["states"][::-1]


@pytest.mark.parametrize(
    ("delta", "outcome", "status"),
    [
        (5.5, "range", "outside"),
        (5.64401, "range", "outside"),
        (5.644014, "range", "edge"),
        (5.645, "conditional", "inside"),
        (7, "conditional", "inside"),
    ],
)
def test_envelope_including_numerical_review(api, raw, delta, outcome, status):
    r = c.plan(api, raw, c.query(raw, extension=delta))["report"]
    d = r["decision"]
    assert d["outcome"] == outcome and r["states"][0]["beams"][0]["coverage"]["state"] == status
    assert d["range"]["currentMargin"] == pytest.approx(
        min(delta - 5.644013937, 0.1144942046), abs=1e-9
    )
    if delta == 7:
        assert r["states"][1]["beams"][1]["coverage"] == {
            "margin": d["range"]["currentMargin"],
            "side": "near",
            "state": "inside",
        }
    assert d["range"]["status"] == "trial" and d["pending"]


@pytest.mark.parametrize(
    ("opts", "why"),
    [
        ({"screen": True}, "screen"),
        ({"microns": 32}, "height"),
        ({"screen": True, "microns": 32}, "height"),
        ({"pitch": 21}, "interface"),
    ],
)
def test_longer_range_does_not_clear_higher_priority_constraints(api, raw, opts, why):
    q = c.query(raw, extension=7, **opts)
    q["parts"][1]["requiredPitch"] = 22
    r = c.plan(api, raw, q)["report"]
    d = r["decision"]
    assert d["outcome"] == "blocked" and d["first"]["stage"] == why and not d["range"]["suggestion"]
    if opts.get("screen"):
        for row in r["states"]:
            assert [b["hit"] for b in row["beams"]] == ["target", "screen"]
            assert row["beams"][1]["length"] == 3
    if opts.get("microns"):
        assert d["first"]["diameter"] == 32 and r["states"][1]["cut"]["margin"] < 0


def test_refusal_keeps_old_head_and_gap(api, raw, first):
    r = c.plan(api, raw, c.query(raw, declined=True))["report"]
    assert r["states"] == first["report"]["states"]
    assert r["decision"]["range"]["status"] == "declined"


@pytest.mark.parametrize(
    ("a", "b", "only", "stop", "outcome"),
    [
        ("L3", "L2", False, "separate", "conditional"),
        ("L3", "L2", True, "separate", "blocked"),
        ("L1，右端定位", "L2", False, "separate", "conditional"),
        ("L1，右端定位", "L2，右端定位", True, "shared", "conditional"),
        ("L1，固定外伸7", "L2", True, "shared", "conditional"),
        ("L1，外伸7", "L2，外伸6", True, "separate", "blocked"),
        ("L1，外伸12", "L2", False, "unresolved", "blocked"),
    ],
)
def test_two_locator_intervals_and_hard_points(api, raw, a, b, only, stop, outcome):
    r = c.plan(api, raw, c.query(raw, [a, b], oneStop=only, extension=5.645))["report"]
    d = r["decision"]
    assert d["outcome"] == outcome and d["stop"] == stop
    if stop == "shared":
        assert d["shared"] == r["states"][0]["reach"] == r["states"][1]["reach"]
    if "外伸7" in a:
        assert r["states"][0]["reach"] == 7
    if "外伸12" in a:
        assert r["states"][0]["reach"] == 12 and r["states"][0]["beams"][1]["hit"] == "other"
        assert any(v["code"] == "wrong" for v in d["faults"])
    if outcome == "blocked":
        assert d["range"]["suggestion"] is None


def test_shoulder_conflict_and_short_band(api, raw):
    small = generate(20, [(-36, -1, 2), (-1, 12, 0), (12, 36, -2)])
    for data in (small, c.example(20, "narrow")):
        pair = [data, raw[1]]
        r = c.plan(api, pair, c.query(pair, ["L2", "L2"], extension=7))["report"]
        assert not r["decision"]["range"]["suggestion"]
        assert r["states"][0]["option"]["reason"] in ("support", "short")
        assert r["decision"]["outcome"] == "blocked"


def test_new_face_key_and_drawing_have_to_agree(api, raw, first):
    q = c.query(raw, ["", ""])
    p = c.plan(api, raw, q)
    assert p["report"]["decision"]["first"]["stage"] == "select"
    assert c.send(api, raw, c.command(p)).status_code == 409
    for spec, row in zip(q["parts"], first["report"]["states"], strict=True):
        spec["pick"] = {
            "basis": row["basis"],
            "target": row["land"]["key"],
            "end": row["end"]["key"],
        }
    assert c.plan(api, raw, q)["report"]["decision"] == first["report"]["decision"]
    other = deepcopy(q)
    other["parts"][0]["brief"] = "L3"
    assert c.send(api, raw, other).status_code == 422
    for key in ("target", "end", "basis"):
        diff = deepcopy(q)
        diff["parts"][0]["pick"][key] = q["parts"][1]["pick"][key]
        assert c.send(api, raw, diff).status_code == 409


@pytest.mark.parametrize(
    "opts",
    [
        {"extension": 5.645, "declined": True},
        {"extension": 7.1},
        {"extension": 1.1234567},
        {"extension": True},
        {"pitch": 23},
        {"microns": 0},
        {"oneStop": "true"},
        {"screen": 1},
        {"pose": [1, 2, 3]},
        {"parts": []},
    ],
)
def test_malformed_configuration(api, raw, opts):
    assert c.send(api, raw, c.query(raw, **opts)).status_code == 422


@pytest.mark.parametrize(
    "text", ["右端定位，左端定位", "换个窄检测头", "测Ø32", "L2", "两把套筒同时操作"]
)
def test_does_not_drop_unresolved_clauses(api, raw, text):
    assert c.send(api, raw, c.query(raw, [text, "L2"])).status_code == 422


def test_bad_pair_api(api, raw):
    assert c.send(api, raw[::-1], c.query(raw)).status_code == 409
    assert c.send(api, [raw[0], raw[1][:-1]], c.query(raw)).status_code == 409
    for pair in ([raw[1]] * 2, [b"broken", raw[1]]):
        assert c.send(api, pair, c.query(pair)).status_code == 422
    assert c.send(api, [b"a" * (4 * 1024 * 1024 + 1)], c.query(raw)).status_code == 413
    assert c.send(api, raw, c.query(raw) | {"parts": [c.query(raw)["parts"][0]]}).status_code == 422


@pytest.mark.parametrize(
    ("axis", "pose"),
    [("X", (0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0)), ("Y", (1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0))],
)
def test_changed_supplier_frame(api, raw, first, tmp_path, axis, pose):
    shape = move(read(raw[0]), *pose)
    path = tmp_path / "test.step"
    writer = STEPControl_Writer()
    assert writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
    assert writer.Write(str(path)) == IFSelect_RetDone
    pair = [path.read_bytes(), raw[1]]
    p = c.plan(api, pair, c.query(pair))
    assert p["report"]["states"][0]["axis"] == axis and p["confirm"][0] != first["confirm"][0]
    assert p["report"]["states"][1] == first["report"]["states"][1]
    assert p["report"]["decision"] == first["report"]["decision"]


def test_review_versions_replay_storage_and_zip(api, raw, first, monkeypatch):
    cmd = c.command(first)
    for patch in (
        {"confirm": cmd["confirm"][::-1]},
        {"expected": "1" * 64},
        {"query": c.query(raw, extension=6)},
    ):
        assert c.send(api, raw, cmd | patch).status_code == 409
    a = c.save(api, raw, cmd)
    assert a["proof"] == first and c.send(api, raw, cmd).json()["replayed"]
    assert c.send(api, raw, cmd | {"title": "另一方案"}).status_code == 409
    new = c.plan(api, raw, c.query(raw, extension=5.645))
    bcmd = c.command(new, a["ref"])
    b = c.save(api, raw, bcmd)
    assert b["revision"] == 2 and b["series"] == a["series"]
    assert c.send(api, raw, bcmd | {"operation": str(uuid4())}).status_code == 409
    assert c.read(api, a["ref"])["latest"]["id"] == b["ref"]["id"]
    assert api.get(c.URL + "?before=" + b["ref"]["id"]).json()["items"][0]["ref"] == a["ref"]
    assert api.get(c.URL + "?before=" + str(uuid4())).status_code == 409
    projects = api.app.state.projects
    with projects.connect() as db:
        row = fetch(db, cmd["operation"])
        ob = unpack(row)["objects"]
        assert all(obj["version"] for obj in ob)
        assert db.execute("SELECT count(*) as n FROM cad_duty_plans").fetchone()["n"] == 0
        assert db.execute("SELECT count(*) as n FROM cad_retainer_records").fetchone()["n"] == 0
        with pytest.raises(ObjectUnavailable):
            unpack(row | {"seal": "1" * 64})
    # A later version under the same key must never change either read or delivery.
    projects.store.save_review(scope(cmd["operation"]), ob[0]["sha256"], b"newer unrelated input")
    assert c.original(api, a["ref"]) == b"".join(raw)
    original = c.handover(api, a["ref"])

    def unix_header(name):
        info = ZipInfo(name)
        info.create_system = 3
        return info

    with monkeypatch.context() as ctx:
        ctx.setattr("server.batch_records.ZipInfo", unix_header)
        assert c.handover(api, a["ref"]) == original
    with ZipFile(BytesIO(original)) as z:
        assert all(info.create_system == 0 for info in z.infolist())
        for d, f in zip((20, 32), raw, strict=True):
            assert z.read(f"shaft-{d}.step") == f
        assert b"bucket" not in z.read("review.json")
    assert api.post(c.URL + "/source", json=a["ref"] | {"seal": "0" * 64}).status_code == 409


def test_missing_original_and_partial_store_failure(api, raw, first, monkeypatch):
    store = api.app.state.projects.store
    cmd = c.command(first)

    def fail(*args, **kwargs):
        raise ObjectUnavailable("test")

    save = store.save_review

    def second(*args):
        if args[-1] == raw[1]:
            fail()
        return save(*args)

    with monkeypatch.context() as ctx:
        ctx.setattr(store, "save_review", second)
        assert c.send(api, raw, cmd).status_code == 503
        assert api.get(c.URL + "/" + cmd["operation"]).status_code == 409
    a = c.save(api, raw, cmd)
    monkeypatch.setattr(store, "read_review", fail)
    for op in ("source", "handover"):
        assert api.post(c.URL + "/" + op, json=a["ref"]).status_code == 503
    assert c.read(api, a["ref"])["proof"] == first
