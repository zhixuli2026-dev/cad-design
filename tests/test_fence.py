"""Placing a unilateral end fence is conditional on the whole installation, not a clamp."""

import base64
import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from pydantic import ValidationError
from test_shaft import inspect, query

from server import fence, fence_check, fence_model, shaft
from server import fence_plan as fp
from server.engine import EngineError, digest, encoded
from server.projects import Conflict

DEFAULT = {"part": 400, "cut": 100, "mount": 100, "repeat": 100, "beam": 50, "common": 200}
URL = "/api/practice/fence"


@pytest.fixture(scope="module")
def groove():
    return inspect()


def job(piece, goal=0, ref=0, *, end=None, access="both", reach=None, budget=None, **kw):
    trial = shaft.Trial(**query(piece, goal, ref, **kw))
    return fp.Ask(
        trial=trial,
        checksum=shaft.evaluate(trial)["checksum"],
        end=end,
        access=access,
        reach=reach,
        budget=DEFAULT if budget is None else budget,
    )


def study(piece, *args, **kw):
    return fp.solve(job(piece, *args, **kw))[0]


def generate(req):
    t, _ = fp.solve(req)
    return fp.Generate(request=req, expected=digest(encoded(t)))


def test_limits_and_provenance(groove):
    t = study(groove)
    assert t["issues"] == [] and t["preferred"] == t["selected"] == 0
    a, b = t["options"]
    assert a["window"] == [2.15, 7] and a["limits"] == [5, 9.85]
    assert a["lower"]["name"] == "P02" and a["upper"]["name"] == "entry"
    assert b["window"] == [2.25, 7.6] and b["limits"] == [14.25, 19.6]
    assert [a["suggested"], b["suggested"]] == [7.425, 16.925]
    assert t["position"] == 4.575 and t["slack"] == 2.425
    assert t["nominal"] == [1.5, 8]
    for p, g in zip(t["poses"], [0, 0, 0.1, 0.6], strict=True):
        assert p["faceY"] - p["clipY"] == pytest.approx(g)
        assert p["support"]["state"] == "seated"
    r = study(groove, ref=-1)
    assert r["selected"] == 1 and r["preferred"] == 0
    assert r["reach"] == 16.925 and r["slack"] == 2.675
    assert r["poses"][0]["faceY"] == 40.925


def test_common_translation_cancels_and_one_sided_gap_reverses(groove):
    x = study(groove, budget=DEFAULT | {"common": 0})
    y = study(groove, budget=DEFAULT | {"common": 1000})
    assert x["options"] == y["options"]
    for pose in y["poses"]:
        assert pose["errors"]["commonEffect"] == 0
    assert [v["errors"]["gap"] for v in y["poses"]] == [0, 0, 0.1, 0.1]
    assert [v["errors"]["gap"] for v in study(groove, ref=-1)["poses"]] == [0, 0.1, 0, 0.1]


@pytest.mark.parametrize("ref,reach,slack", [(0, 10.5, -0.65), (-1, 13.5, -0.75)])
def test_nominal_masks_a_missed_land(groove, ref, reach, slack):
    t = study(groove, ref=ref, offset=1.5)
    assert t["reach"] == reach and t["issues"] == ["outside"] and t["slack"] == slack
    assert t["poses"][0]["rays"][1]["hit"] == "target"
    p = t["poses"][1]["rays"][1]
    assert p["name"] == "L2" and p["hit"] == "other" and p["range"]["state"] == "inside"
    with pytest.raises(ValueError):
        fence.generate(generate(job(groove, ref=ref, reach=reach)))
    assert not study(groove, ref=ref, reach=t["options"][t["selected"]]["suggested"])["issues"]


def test_entry_fouls_before_seated():
    item = inspect(label="shoulder")
    t = study(item, 1)
    assert t["issues"] == ["outside"] and t["options"][0]["upper"]["name"] == "shoulder-L1"
    nominal, _, extreme, entry = t["poses"]
    assert nominal["support"]["state"] == extreme["support"]["state"] == "seated"
    assert entry["support"]["state"] == "interference"
    assert study(item, 1, reach=15.775)["issues"] == []


def test_access_is_not_implied_by_blank_material(groove):
    for access in ("right", "none"):
        q = job(groove, access=access)
        v = fence.plan(q)
        assert v["meshes"] == [] and v["report"]["issues"] == ["access"]
        with pytest.raises(ValueError):
            fence.generate(generate(q))
    y = study(groove, access="right", ref=None)
    assert y["selected"] == 1 and y["preferred"] == 1
    assert study(groove, ref=-1, access="left")["issues"] == ["access"]


def test_too_short_and_no_band():
    assert "short" in study(inspect(label="narrow"), 1)["issues"]
    from scripts.make_shaft import generate as form

    piece = inspect(raw=form(32, [(-22, 4, 0), (4, 22, -2)]))
    assert "budget" in study(piece)["issues"]
    tiny = inspect(raw=form(32, [(-36, -35.75, 0), (-35.75, 2, -2), (2, 36, 0)]))
    assert "order" in study(tiny)["issues"]


@pytest.mark.parametrize(
    "kw,reason",
    [
        ({"screen": True}, "screen"),
        ({"microns": 32}, "height"),
        ({"mode": "shift", "delta": 6}, "range"),
        ({"goal": 1}, "diameter"),
    ],
)
def test_cannot_bypass_station_failures(groove, kw, reason):
    q = job(groove, **kw)
    assert reason in fp.solve(q)[0]["issues"]
    with pytest.raises(ValueError):
        fence.generate(generate(q))


def test_freshness_and_selection(groove):
    with pytest.raises(ValueError):
        study(groove, None)
    with pytest.raises(Conflict):
        study(groove, end=groove["part"]["planes"][1]["key"])
    with pytest.raises(Conflict):
        study(inspect(label="revision"), 1, end=groove["part"]["planes"][0]["key"])
    q = job(groove)
    with pytest.raises(Conflict):
        fp.solve(q.model_copy(update={"checksum": "f" * 64}))
    with pytest.raises(Conflict):
        fence.generate(fp.Generate(request=q, expected="0" * 64))
    assert study(groove, reach=4)["issues"] == ["outside"]
    assert study(groove, reach=9.85)["issues"] == []
    assert study(groove, reach=9.8501)["issues"] == ["outside"]


@pytest.mark.parametrize(
    "patch",
    [
        {"reach": True},
        {"reach": "7"},
        {"reach": float("nan")},
        {"reach": 3.99},
        {"reach": 20.001},
        {"approval": True},
        {"receipt": "old"},
        {"access": "all"},
        {"budget": DEFAULT | {"cut": -1}},
        {"budget": DEFAULT | {"beam": 201}},
        {"budget": DEFAULT | {"part": True}},
        {"budget": DEFAULT | {"common": 0.5}},
    ],
)
def test_reject_invalid_fields(groove, patch):
    with pytest.raises(ValidationError):
        fp.Ask.model_validate(job(groove).model_dump() | patch)


def test_changed_support_and_wrong_step_fail(groove, monkeypatch, tmp_path):
    q = job(groove)
    t, lands = fp.solve(q)
    _, wrong = fence_model.build(8)
    with pytest.raises(EngineError):
        fence_check.prove(wrong, t, lands)
    monkeypatch.setattr(shaft, "ROOT", tmp_path)
    with pytest.raises(EngineError):
        fence_check.prove(wrong, t, lands)


def test_web_api(web, groove):
    before = web.get("/api/projects/support").json()
    q = job(groove)
    a = web.post(URL + "/plan", json=q.model_dump()).raise_for_status().json()
    assert len(a["meshes"]) == 4 and digest(encoded(a["report"])) == a["fingerprint"]
    payload = {"request": q.model_dump(), "expected": a["fingerprint"]}
    assert web.post(URL + "/generate", json=payload | {"expected": "0" * 64}).status_code == 409
    assert web.post(URL + "/plan", json=q.model_dump() | {"approved": True}).status_code == 422
    b = web.post(URL + "/generate", json=payload).raise_for_status().json()
    data = base64.b64decode(b["archive"])
    assert b["sha256"] == digest(data)
    with ZipFile(BytesIO(data)) as z:
        assert json.loads(z.read("study.json")) == a["report"]
        assert all(digest(z.read(name)) == key for name, key in b["manifest"]["sha256"].items())
        assert b["checks"]["placement"]["rotateZ"] == 180
        assert b["checks"]["fixed"]["seat"]["gap"] == 1
        assert b["checks"]["endArea"] > 390
        assert b["checks"]["poses"][3]["contact"]["gap"] == 0.6
    assert web.get("/api/projects/support").json() == before
