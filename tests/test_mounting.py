"""Mounting depends on two existing assemblies, not nominal screenshots."""

import json
from io import BytesIO
from math import pi
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from dev import find_cli
from scripts import mounting_cases as m
from server import mechanism, mechanism_records
from server import mounting as model
from server import mounting_motion as motion
from server import mounting_records as records
from server import mounting_shape as shapes
from server.api import create_app
from server.engine import digest
from server.projects import Conflict
from server.storage import ObjectUnavailable

DATA = Path("docs/evidence/data/v052/service")
PARENT = json.loads((DATA / "journal.json").read_bytes())["first"]
RAW = (DATA / "first.zip").read_bytes()
SPEC = model.initial(model.Ref.model_validate(PARENT["ref"]))


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=m.c.pair.HEADERS) as client:
        yield client


@pytest.mark.parametrize(
    "change",
    [
        {"thickness": True},
        {"thickness": "5"},
        {"thickness": 3},
        {"thickness": 11},
        {"lift": 16.02},
        {"lift": 9.9},
        {"lift": 22.1},
        {"error": 0.0005},
        {"error": -0.01},
        {"error": 0.301},
        {"error": float("nan")},
        {"error": True},
        {"error": "0.06"},
        {"drive": "none"},
        {"handle": 46},
        {"locators": "auto"},
        {"production": True},
    ],
)
def test_explicit_dimensions_only(change):
    with pytest.raises(ValidationError):
        model.Spec.model_validate(SPEC.model_dump() | change)


@pytest.mark.parametrize("note", [" ", "首件\n放行", "改" * 161])
def test_note_stays_with_the_current_edition(note):
    with pytest.raises(ValidationError):
        model.Save.model_validate(
            {"operation": uuid4(), "expected": "b" * 64, "spec": SPEC, "base": None, "note": note}
        )


def test_original_holes_are_not_a_bolt_pattern():
    proof, _ = model.geometry(SPEC, RAW, PARENT)
    r = proof["report"]
    assert not r["issues"] and not r["production"] and r["provisional"]
    for state in r["states"]:
        port = state["interface"]
        assert port["bores"] == [[-23, 0, 6.6, 30, 36], [23, 0, 6.6, 30, 36]]
        assert port["baseHoles"] == [[34, -11, 2.8, 20, 30], [34, 11, 2.8, 20, 30]]
        assert port["direct"] == pytest.approx([90 * pi, 90 * pi], abs=1e-6)
        assert len(state["work"]["contacts"]) == 18
        assert state["work"]["gaps"]["shaft"] > 3
        assert state["path"]["limits"] == [14.5, 18.5]
    assert r["location"]["alternatives"] == {
        "rounds": {"limit": 0.03, "reserve": -0.03},
        "relieved": {"limit": 0.094121, "reserve": 0.011155},
    }
    assert r["drivers"]["gap"] == -2 and not r["drivers"]["blocked"]
    assert r["drivers"]["volume"] > 220


@pytest.mark.parametrize(
    ("value", "allowed"), [(0, True), (0.03, True), (0.094, True), (0.095, False), (0.3, False)]
)
def test_corner_of_flat_pin(value, allowed):
    loc = motion.locate(
        SPEC.model_copy(update={"error": value}),
        {"bores": [[-23, 0, 6.6, 30, 36], [23, 0, 6.6, 30, 36]]},
    )
    assert (loc["alternatives"]["relieved"]["reserve"] >= 0) is allowed
    assert (loc["alternatives"]["rounds"]["reserve"] >= 0) == (value <= 0.03)
    assert loc["tipGap"] == 2 and not loc["axialFitConfirmed"]


@pytest.fixture(scope="module")
def recovered():
    r, world = shapes.recover(RAW, PARENT)
    sign = -r["states"][0]["joint"]["sign"]
    return sign, shapes.yoke(SPEC, sign), world[20][0]


@pytest.mark.parametrize(
    ("lift", "first", "contact", "volume"),
    [
        (10, "seat", 24, 80),
        (12, "seat", 24, 40),
        (14, "seat", 24, 0),
        (14.4, "seat", None, 0),
        (14.5, None, None, 0),
        (18.5, None, None, 0),
        (18.6, "head", None, 0),
        (19, "head", 32, 0),
        (20, "head", 32, 6),
        (22, "head", 32, 18),
    ],
)
def test_whole_horizontal_interval(recovered, lift, first, contact, volume):
    p = motion.passage(SPEC.model_copy(update={"lift": lift}), *recovered)
    assert p["contact"] == contact and p["first"] == first
    assert p["lowerBound"] == pytest.approx(min(1, lift - 14, 19 - lift))
    low, high = p["checks"]
    assert low["span"] == [24, 63] and high["span"] == [32, 74]
    assert low["witness"]["volume"] + high["witness"]["volume"] == pytest.approx(volume)
    if first:
        hit = low if first == "seat" else high
        assert hit["entry"]["volume"] == 0 and hit["start"]["gap"] > 0
        assert p["freeEnds"] == (first == "seat")
        assert hit["witness"]["travel"] == hit["entry"]["travel"] + 1


@pytest.mark.parametrize(
    "change", ["ref", "contents", "frame", "pose", "seat", "different", "truncated"]
)
def test_mechanical_inputs_cannot_be_swapped(change):
    other = PARENT.copy()
    raw = RAW
    if change == "ref":
        other["ref"] = PARENT["ref"] | {"seal": "0" * 64}
    elif change == "contents":
        raw += b"."
    elif change == "truncated":
        raw = raw[:600]
        other["sha256"] = digest(raw)
    else:
        with ZipFile(BytesIO(raw)) as z:
            files = {n: z.read(n) for n in z.namelist() if n != "sha256.txt"}
        doc = json.loads(files["assembly.json"])
        if change == "pose":
            doc["frame"]["base"]["z"] += 0.01
        elif change == "frame":
            files["frame/seat-20.step"] = files["frame/seat-32.step"]
        elif change == "seat":
            doc["configurations"]["20"]["seat"] = "seat-32"
        else:
            files["assembly-32.step"] = files["assembly-20.step"]
        files["assembly.json"] = json.dumps(doc).encode()
        files["sha256.txt"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
        out = BytesIO()
        with ZipFile(out, "w") as z:
            for name, value in files.items():
                z.writestr(name, value)
        raw = out.getvalue()
        other["sha256"] = digest(raw)
    with pytest.raises(Conflict):
        model.geometry(SPEC, raw, other)


@pytest.mark.parametrize(
    ("kind", "pitch", "sides"), [("right", 21, [-1, -1]), ("mixed", 22, [-1, 1])]
)
def test_never_mirror_the_base_or_guess_the_hand(web, kind, pitch, sides):
    parent, _ = m.upstream(web, kind)
    proof, none = m.open_at(web, parent)
    assert not none and not proof["report"]["issues"]
    a = m.save(web, m.command(proof))
    with ZipFile(BytesIO(m.download(web, a))) as z:
        assert ("reverse.step" in z.namelist()) == (kind == "mixed")
        assert digest(z.read("mechanism.zip")) == parent["sha256"]
        assert json.loads(z.read("mounting.json"))["proof"] == proof
    for i, state in enumerate(proof["report"]["states"]):
        assert state["path"]["sign"] == sides[i]
        assert state["interface"]["baseHoles"][1][1] == pitch / 2
        assert state["interface"]["axis"] == [-36, 24 * sides[i], 30]
        assert state["yoke"] == ("reverse" if sides[i] != sides[0] else "yoke")
    low = m.trial(web, proof, a, lift=12)
    assert all(
        s["path"]["contact"] == 24 and s["path"]["freeEnds"] for s in low["report"]["states"]
    )
    assert m.post(web, "save", m.command(low, a)).status_code == 409


def test_handover_integrity_and_read_failures(web, monkeypatch):
    parent, _ = m.upstream(web)
    p, _ = m.open_at(web, parent)
    cmd = m.command(p)
    assert m.post(web, "save", cmd | {"expected": "0" * 64}).status_code == 409
    assert m.post(web, "save", cmd | {"note": " "}).status_code == 422
    projects = web.app.state.projects

    def lost(*args):
        raise ObjectUnavailable("缺失试验")

    with monkeypatch.context() as ctx:
        ctx.setattr(projects.store, "save_export", lost)
        assert m.post(web, "save", cmd).status_code == 503
    with projects.connect() as db:
        assert records.last(db, parent["ref"]["id"]) is None
    a = m.save(web, cmd)
    raw = m.download(web, a)
    assert m.post(web, "save", cmd).json() == {"record": a, "replayed": True}
    assert m.post(web, "save", cmd | {"note": "另一说明"}).status_code == 409
    assert m.post(web, "save", m.command(p)).status_code == 409
    assert m.post(web, "handover", a["ref"] | {"seal": "0" * 64}).status_code == 409
    with projects.connect() as db:
        row = records.find(db, a["ref"]["id"])
        for change in [
            {"seal": "f" * 64},
            {"parent": uuid4()},
            {"revision": 9},
            {"mechanism": uuid4()},
        ]:
            with pytest.raises(ObjectUnavailable):
                records.unpack(row | change)
        assert records.unpack(row)[1]["version"] not in ["null", "", None]
    for method in ["read_review", "read_export"]:
        with monkeypatch.context() as ctx:
            ctx.setattr(projects.store, method, lost)
            assert (
                m.post(web, "open", {"mechanism": parent["ref"], "identity": None}).status_code
                == 503
            )
            assert m.post(web, "handover", a["ref"]).status_code == 503
    assert m.download(web, a) == raw


@pytest.mark.parametrize("upstream", [False, True])
def test_version_wins_at_insert_even_if_object_is_stored(web, monkeypatch, upstream):
    parent, _ = m.upstream(web)
    p, _ = m.open_at(web, parent)
    a = m.save(web, m.command(p))
    early = m.command(p, a)
    winner = m.command(p, a, note="先完成的支承安装")
    other = parent["form"] | {
        "base": parent["ref"],
        "operation": str(uuid4()),
        "note": "另一机械版",
    }
    projects = web.app.state.projects
    write = projects.store.save_export

    def interleave(scope, op, raw):
        entry = write(scope, op, raw)
        if str(op) == early["operation"]:
            if upstream:
                mechanism_records.save(projects, mechanism.Save.model_validate(other))
            else:
                records.save(projects, model.Save.model_validate(winner))
        return entry

    with monkeypatch.context() as ctx:
        ctx.setattr(projects.store, "save_export", interleave)
        assert m.post(web, "save", early).status_code == 409
    with projects.connect() as db, pytest.raises(Conflict):
        records.find(db, early["operation"])
    opened, record = m.open_at(web, parent)
    assert opened == p and record["form"] == (a["form"] if upstream else winner)
    assert m.post(web, "preview", {"base": a["ref"], "spec": early["spec"]}).status_code == 409
    assert m.download(web, a)
