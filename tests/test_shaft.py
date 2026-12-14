"""Refuse to equate two disconnected lands of the same radius."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.make_shaft import PROFILES, generate
from server import practice, shaft
from server.engine import digest
from server.projects import Conflict

URL = "/api/practice/shaft"


def inspect(d=32, label="groove", raw=None):
    if raw is None:
        raw = shaft.example(d, label)
    req = shaft.Read(source=practice.SOURCE, diameter=d, sha256=digest(raw))
    return shaft.inspect(req, raw)


def query(entry, goal=0, ref=0, **overrides):
    part = entry["part"]
    return {
        **{k: entry[k] for k in ("source", "diameter", "sha256", "basis")},
        "target": part["lands"][goal]["key"] if goal is not None else None,
        "datumKey": part["planes"][ref]["key"] if ref is not None else None,
        "offset": 0,
        "pitch": 22,
        "microns": 30,
        "screen": False,
        "mode": "extend",
        "delta": 0,
        **overrides,
    }


def solve(entry, *args, **kwargs):
    return shaft.evaluate(shaft.Trial(**query(entry, *args, **kwargs)))["study"]


@pytest.fixture(scope="module")
def shaft32():
    return inspect()


def test_frame_and_face_identity(shaft32):
    p = shaft32["part"]
    assert p["unit"] == "mm" and p["length"] == 72
    assert p["axis"] == "Z" and p["center"] == [7, -4, 46]
    assert p["rotation"] == [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
    a, b, c = p["lands"]
    assert a["diameter"] == c["diameter"] == 32 and b["diameter"] == 30
    assert a["key"] != c["key"] and a["face"] != c["face"]
    faces = {s["face"] for s in p["lands"] + p["planes"]}
    assert faces == {s["id"] for s in shaft32["mesh"]["faces"]}
    initial = solve(shaft32, None, None)
    assert initial["placement"]["localCenter"] == p["center"]
    assert initial["placement"]["rotation"] == p["rotation"]
    assert initial["placement"]["freeY"] and initial["placement"]["freeSpin"]
    assert initial["window"]["reason"] == "select" and not initial["inside"]
    assert initial["suggested"] is None


@pytest.mark.parametrize(
    "offset,hits",
    [
        (0, ["target", "other"]),
        (-0.75, ["reserve", "other"]),
        (-1, ["edge", "other"]),
        (1, ["target", "edge"]),
        (1.25, ["target", "reserve"]),
        (1.5, ["target", "target"]),
        (8, ["target", "target"]),
        (-8, ["other", "other"]),
    ],
)
def test_first_hit(shaft32, offset, hits):
    t = solve(shaft32, offset=offset)
    assert [r["hit"] for r in t["rays"]] == hits
    assert t["inside"] == (offset >= 1.5)
    assert t["placement"]["datumY"] == offset - 36
    assert t["window"]["datumRange"] == [-34.5, -28]
    if offset == -0.75:
        a, b = t["rays"]
        assert a["length"] == b["length"] and a["face"] != b["face"]
        assert b["range"]["state"] == "inside" and b["edgeMargin"] == -1.75
    if offset == 0:
        assert t["rays"][1]["length"] == pytest.approx(7.30257319)
        assert t["rays"][1]["range"]["state"] == "inside"


def test_datum_and_reversal(shaft32):
    a = solve(shaft32, 0, None)
    assert a["window"]["interval"] == [1.5, 8]
    assert a["window"]["datumRange"] is None and a["placement"]["freeY"]
    b = solve(shaft32, 2, -1)
    assert b["window"]["interval"] == [-8, -3]
    assert b["window"]["datumRange"] == [28, 33]
    assert b["suggested"] == -5.5
    c = solve(shaft32, 2, -1, offset=b["suggested"])
    assert c["inside"] and c["placement"]["datumY"] == 30.5 and c["suggested"] is None
    assert solve(shaft32, 2, -1) == b
    assert solve(shaft32, 1)["window"]["reason"] == "diameter"
    with pytest.raises(ValueError, match="外端面"):
        solve(shaft32, 0, 1)


def test_independent_failures(shaft32):
    for kw, reason in [
        ({"screen": True}, "screen"),
        ({"microns": 32}, "height"),
        ({"mode": "shift", "delta": 6}, "range"),
    ]:
        t = solve(shaft32, **kw)
        assert t["suggested"] is None and t["blockers"] == [reason]
        assert t["window"]["interval"] == [1.5, 8]
    r = solve(shaft32, screen=True, offset=4.75)["rays"][1]
    assert r["hit"] == "screen" and r["length"] == 3 and r["face"] is None


def test_larger_shoulder_intersects_before_measuring():
    incoming = inspect(label="shoulder")
    initial = solve(incoming, 1)
    assert initial["window"]["interval"] == [-7.5, 0.5]
    edge = solve(incoming, 1, offset=1)
    assert edge["support"]["state"] == "edge"
    v = solve(incoming, 1, offset=2)
    assert v["support"]["state"] == "interference" and not v["inside"]
    assert all(r["hit"] == "target" for r in v["rays"])


def test_no_common_window():
    p = inspect(label="narrow")
    t = solve(p, 1)
    assert t["window"]["reason"] == "short" and t["window"]["interval"] is None
    assert t["suggested"] is None


def test_short_and_shifted_part():
    entry = inspect(raw=generate(32, [(-3, -2, 0), (-2, 3, -1)], (12, 15, 27)))
    assert entry["part"]["center"] == [12, 15, 27]
    t = solve(entry, offset=8)
    assert all(r["hit"] == "miss" for r in t["rays"])
    assert t["support"]["state"] == "unsupported"
    assert (
        shaft.contact([{"name": "L1", "low": -1, "high": 2, "diameter": 30}], 32, 0)["state"]
        == "floating"
    )


def test_two_specs():
    small = inspect(20)
    assert solve(small)["blockers"] == ["range"]
    ok = solve(small, delta=5.645, microns=32, pitch=21)
    assert ok["suggested"] == 4.75 and not ok["blockers"]
    assert ok["placement"]["center"][2] == pytest.approx(59.9977459)


def test_revision_invalidates_selection(shaft32):
    b = inspect(label="revision")
    assert solve(b, 1)["support"]["state"] == "unsupported"
    assert solve(b, 1)["window"]["interval"] == [3, 8]
    for key in ("sha256", "basis", "target", "datumKey"):
        with pytest.raises(Conflict):
            solve(b, **{key: query(shaft32)[key]})
    with pytest.raises(Conflict):
        solve(shaft32, basis="f" * 64)


@pytest.mark.parametrize(
    "extra",
    [
        {"offset": 8.01},
        {"offset": "5"},
        {"offset": float("nan")},
        {"offset": True},
        {"receipt": "old"},
        {"approved": True},
        {"head": 16},
        {"reserve": 0},
        {"lands": []},
        {"target": 1},
    ],
)
def test_trial_cannot_override_source(shaft32, extra):
    with pytest.raises(ValidationError):
        shaft.Trial(**(query(shaft32) | extra))


def test_station_api(web, monkeypatch, tmp_path):
    before = web.get("/api/projects/support").json()
    raw = web.get(URL + "/sample/32/groove").raise_for_status().content
    meta = {"source": practice.SOURCE, "diameter": 32, "sha256": digest(raw)}

    def upload(content, **kw):
        return web.post(
            URL + "/read",
            headers={
                "Content-Type": "application/octet-stream",
                "X-Cad-Placement": json.dumps(meta | kw),
            },
            content=content,
        )

    entry = upload(raw).raise_for_status().json()
    payload = query(entry)
    r = web.post(URL + "/solve", json=payload).raise_for_status().json()
    assert r["study"]["provisional"] is True
    assert upload(raw + b" ").status_code == 409
    assert upload(raw, source="0" * 64).status_code == 409
    assert web.post(URL + "/solve", json=payload | {"approved": True}).status_code == 422
    assert web.post(URL + "/solve", json=payload | {"basis": digest(raw)}).status_code == 409
    assert web.get(URL + "/sample/22/groove").status_code == 422
    assert web.get(URL + "/sample/32/unknown").status_code == 422
    monkeypatch.setattr(shaft, "ROOT", tmp_path)
    assert web.get(URL + "/sample/32/groove").status_code == 409
    (tmp_path / "shaft-32-groove.step").write_bytes(raw + b" ")
    assert web.get(URL + "/sample/32/groove").status_code == 409
    assert web.get("/api/projects/support").json() == before


@pytest.mark.parametrize("label", ["units", "broken", "wrong-spec", "not-turned"])
def test_bad_sources(label):
    raw = shaft.example(32, "groove")
    if label == "units":
        raw = raw.replace(b".MILLI.", b".CENTI.")
    if label == "broken":
        raw = raw[:300]
    if label == "not-turned":
        raw = (Path("server/lessons/head.step")).read_bytes()
    with pytest.raises(ValueError):
        inspect(20 if label == "wrong-spec" else 32, raw=raw)


def test_all_pinned_inputs():
    for label, profile in PROFILES.items():
        for d in (20, 32):
            assert generate(d, profile) == shaft.example(d, label)


@pytest.mark.parametrize(
    "profile,reason,state",
    [
        ([(-36, -30, 0), (-30, 36, -2)], "travel", "floating"),
        ([(-36, -14, 2), (-14, 0.5, 0), (0.5, 36, -2)], "support", "edge"),
        ([(-36, -1, -2), (-1, 2, 0), (2, 36, -2)], "edge", "seated"),
    ],
)
def test_distinguish_conflicts(profile, reason, state):
    entry = inspect(raw=generate(32, profile))
    goal = next(i for i, (_, _, s) in enumerate(profile) if s == 0)
    t = solve(entry, goal)
    assert t["window"]["reason"] == reason and t["window"]["interval"] is None
    assert t["support"]["state"] == state and t["suggested"] is None


def test_physical_end_and_just_past():
    entry = inspect(raw=generate(32, [(-4, -1, -2), (-1, 4, 0)]))
    end = solve(entry, 1, offset=-2)["rays"][1]
    assert end["hit"] == "edge" and end["name"] is end["face"] is end["range"] is None
    assert end["length"] > 6
    past = solve(entry, 1, offset=-2.001)["rays"][1]
    assert past["hit"] == "miss" and past["point"] is past["length"] is None


@pytest.mark.parametrize("axis", ["X", "Y", "tilted"])
def test_local_axes(tmp_path, axis):
    from math import pi

    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    from scripts.check_shaft import read

    tr = gp_Trsf()
    direction = gp_Dir(0, 1, 0) if axis == "X" else gp_Dir(-1, 0, 0)
    tr.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), direction), pi / 2 if axis != "tilted" else pi / 4)
    shape = BRepBuilderAPI_Transform(read(shaft.example(32, "groove")), tr, True).Shape()
    writer = STEPControl_Writer()
    assert writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
    step = tmp_path / "turned.step"
    assert writer.Write(str(step)) == IFSelect_RetDone
    if axis == "tilted":
        with pytest.raises(ValueError):
            inspect(raw=step.read_bytes())
        return
    entry = inspect(raw=step.read_bytes())
    assert entry["part"]["axis"] == axis
    t = solve(entry)
    assert t["window"]["interval"] == pytest.approx([1.5, 8])
    assert t["rays"][1]["name"] == "L2"
