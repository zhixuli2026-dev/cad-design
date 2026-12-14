"""A switchable measurement distance is never a motion or a release."""

import json
from math import isclose

import pytest
from pydantic import ValidationError

from scripts import make_changeover
from server import assessment, practice
from server import changeover as co
from server.engine import digest, encoded
from server.projects import Conflict

URL = "/api/practice/changeover"
BASE = {
    "source": practice.SOURCE,
    "diameter": 20,
    "pitch": 22,
    "microns": 30,
    "screen": False,
    "axial": "proxy72",
    "mode": "extend",
    "delta": 0,
}


def trial(**kw):
    return co.evaluate(co.Study(**(BASE | kw)))["trial"]


@pytest.mark.parametrize("pitch", [21, 22])
@pytest.mark.parametrize("d", [20, 32])
@pytest.mark.parametrize("microns", [30, 32])
def test_beams(d, pitch, microns):
    t = trial(diameter=d, pitch=pitch, microns=microns)
    assert t["conditions"] == BASE | {"diameter": d, "pitch": pitch, "microns": microns}
    assert t["cut"]["ok"] is (d == 20 or microns == 30)
    assert t["lipMax"] < 58 and t["axisY"] == [-36, 36]
    assert t["inWindow"] is (d == 32)
    assert t["other"]["inWindow"] is (d == 20)
    assert t["smallestExtension"] == 5.645
    assert t["shiftIntersection"][0] > t["shiftIntersection"][1]
    assert t["radialBound"] == pytest.approx(11.85 if d == 20 else 5.85)
    for i, r in enumerate(t["rays"]):
        assert r["hit"] == "shaft"
        assert r["origin"] == [22, 2 * i, 63]
        assert r["window"] == [3 + 3 * i, 7 + 3 * i]
        assert r["seatGap"] > 5.4
        assert r["point"][1:] == r["origin"][1:]
        assert r["length"] == pytest.approx(12.46131716 if d == 20 else 6.28330967)
        assert r["distance"][0] < r["length"] < r["distance"][1]
        assert r["fixed"]["margin"] < r["nominal"]["margin"]
        assert r["fixed"] == r["coverage"]


def test_diameter_alone_and_reseating_are_distinct():
    ray = [22, 0, 63]
    h = trial(diameter=32)["centerZ"]
    old = co.target(ray, 16, h)
    swap = co.target(ray, 10, h)
    seated = trial()["rays"][0]["length"]
    assert old < 7 and 10 < swap < seated
    assert not isclose(swap, seated, abs_tol=1e-5)
    for center in (53, 52, 73):
        with pytest.raises(Conflict):
            co.target(ray, 10, center)


def test_unknown_length_never_borrows_a_hit():
    out = co.evaluate(co.Study(**(BASE | {"axial": "unknown"})))
    assert set(out["meshes"]) == {"seat"}
    t = out["trial"]
    assert t["axisY"] is None and t["radialBound"] > 10
    for r in t["rays"]:
        assert r["hit"] == "unknown" and r["length"] is r["point"] is r["nominal"] is None
    assert trial(axial="unknown", screen=True)["rays"][1]["hit"] == "screen"


@pytest.mark.parametrize("d", [20, 32])
def test_first_blocker_even_with_enough_range(d):
    t = trial(diameter=d, screen=True, delta=6)
    a, b = t["rays"]
    assert t["inWindow"] and a["hit"] == "shaft"
    assert (b["hit"], b["point"], b["length"]) == ("screen", [19, 2, 63], 3)
    assert b["nominal"] is None and t["provisional"]


def test_limiting_edges_and_alternate_strategy():
    t = trial()
    for k, key, sense in ((0, "lower", 1), (1, "upper", -1)):
        for sign, state in ((0, "edge"), (1, "inside"), (-1, "outside")):
            row = trial(mode="shift", delta=t[key] + sense * sign * 2e-6)["rays"][k]
            assert row["coverage"]["state"] == state
    shifted = trial(mode="shift", delta=6)
    assert shifted["inWindow"] and not shifted["other"]["inWindow"]
    assert shifted["other"]["rays"][1]["coverage"]["side"] == "near"
    assert shifted["rays"][0]["point"] == t["rays"][0]["point"]
    assert trial(delta=5.5)["rays"][0]["coverage"]["state"] == "outside"
    assert trial(delta=5.644)["inWindow"] is False
    assert trial(delta=5.645)["other"]["inWindow"] and trial(delta=5.645)["inWindow"]
    assert trial() == t


@pytest.mark.parametrize(
    "change",
    [
        {"diameter": 18},
        {"pitch": 19},
        {"microns": 29},
        {"axial": "valid"},
        {"delta": -1},
        {"delta": "6"},
        {"delta": 7.01},
        {"delta": float("nan")},
        {"screen": 1},
        {"mode": "move"},
        {"mount": 0},
        {"confirmed": True},
        {"ray": [0, 0, 0]},
        {"ticket": "old"},
    ],
)
def test_closed_inputs(change):
    with pytest.raises(ValidationError):
        co.Study(**(BASE | change))


def test_web_and_failed_proofs(web, tmp_path, monkeypatch):
    ref = web.get("/api/projects/support").json()
    before = practice.start()
    original = web.post(URL, json=BASE).raise_for_status().json()
    assert original["checksum"] == digest(encoded(original["trial"]))
    assert original["meshes"]["seat"] != before["meshes"]["seat"]
    assert original["meshes"]["shaft"] != before["meshes"]["shaft"]
    review = assessment.read(assessment.Read(source=practice.SOURCE))
    for denied in (
        {"ticket": review["tickets"]["22-30"]},
        {"receipt": review["variants"][22]["history"]["receipt"]},
        {"geometry": co.SHA},
        {"headX": 16},
        {"mode": "approve"},
        {"delta": True},
    ):
        assert web.post(URL, json=BASE | denied).status_code == 422
    assert web.post(URL, json=BASE | {"source": "0" * 64}).status_code == 409
    assert web.post(URL, json=BASE).json() == original
    assert web.get("/api/projects/support").json() == ref and before == practice.start()
    assets = json.loads(co.FIXTURE.read_bytes())
    monkeypatch.setattr(co, "FIXTURE", tmp_path / "broken.json")
    assert web.post(URL, json=BASE).status_code == 409
    assets["parts"]["20"]["pitches"]["22"]["P02"]["distance"] = 6.28
    co.FIXTURE.write_bytes(encoded(assets))
    assert web.post(URL, json=BASE).status_code == 409
    monkeypatch.setattr(co, "SHA", digest(co.FIXTURE.read_bytes()))
    assert web.post(URL, json=BASE).status_code == 409


def test_recreate_profiles_and_nominal_step_hits():
    assert make_changeover.generate() == co.FIXTURE.read_bytes()
