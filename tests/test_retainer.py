"""Design choices span instance identity, travel, access, thread assumptions and native output."""

import base64
import itertools
import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from pydantic import ValidationError
from test_fence import generate, job
from test_shaft import inspect

from server import retainer
from server import retainer_check as rc
from server import retainer_model as rm
from server import retainer_plan as rp
from server.engine import EngineError, digest, encoded
from server.projects import Conflict

URL = "/api/practice/retainer"
NORMAL = {
    "thread": True,
    "length": 11,
    "diameter": 13,
    "setback": 12,
    "drop": 33,
    "advance": 3,
    "drive": "separate",
    "spread": 200,
    "relief": 0.6,
}


@pytest.fixture(scope="module")
def source():
    return generate(job(inspect()))


def ask(source, **patch):
    return rp.Ask(parent=source, setup=NORMAL | patch)


def solve(source, **patch):
    return rp.solve(ask(source, **patch))[0]


def test_limits(source):
    t = solve(source)
    assert not t["issues"] and t["provisional"]
    assert t["critical"] == "travel" and t["limits"] == {
        "advance": [2.3, 2.7],
        "length": [9.9, 12.7],
        "suggested": 11,
        "minSetback": 11.5,
        "minDrop": 31.3,
        "maxDiameter": 13.762,
        "gap": [2.8, 3.2],
    }
    assert t["witness"][:3] == [["seated", "target", "target"]] * 3
    assert t["datum"] == "F1" and t["axes"] == [[-6, -19.5], [6, -19.5]]
    opposite = solve(generate(job(inspect(), ref=-1)))
    assert opposite["axes"] == [[-6, 19.5], [6, 19.5]] and opposite["reach"] == 16.925
    assert opposite["path"][0]["slide"] == 10 and opposite["path"][3]["toolSlide"] == 30
    assert opposite["checks"] == t["checks"]


@pytest.mark.parametrize("drive,n", [("separate", 20), ("together", 12)])
def test_reverse_path(source, drive, n):
    t = solve(source, drive=drive, diameter=11.5)
    path = t["path"]
    assert not t["issues"] and len(path) == n
    assert path[-1]["advance"] == [2.5, 2.5] and path[0]["advance"] == [0, 0]
    for a, b in itertools.pairwise(path):
        for i in (0, 1):
            if a["advance"][i] != b["advance"][i]:
                assert i in a["drivers"] and i in b["drivers"]
                assert (
                    a["withdraw"] == b["withdraw"] == 0
                    and b["advance"][i] - a["advance"][i] == 1.25
                )
        if a["toolSlide"] != b["toolSlide"]:
            assert max(a["withdraw"], b["withdraw"]) == 5
        if a["out"] > 0:
            assert a["advance"] == [0, 0] and not a["drivers"]


@pytest.mark.parametrize(
    ("patch", "issue"),
    [
        ({"thread": False}, "thread"),
        ({"setback": 0}, "lip"),
        ({"setback": 10}, "wall"),
        ({"diameter": 13.763}, "adjacent"),
        ({"drive": "together"}, "adjacent"),
        ({"relief": 0.951}, "engagement"),
        ({"advance": 2.699}, "travel"),
        ({"drop": 31.299}, "floor"),
        ({"length": 9.899}, "neck"),
        ({"length": 12.701}, "floor"),
        ({"drop": 12}, "bodyFloor"),
    ],
)
def test_refuse_despite_matching_hash(source, patch, issue):
    study = solve(source, **patch)
    assert issue in study["issues"]
    with pytest.raises(ValueError):
        retainer.generate(
            rp.Generate(request=ask(source, **patch), expected=digest(encoded(study)))
        )


@pytest.mark.parametrize(
    "patch",
    [
        {"length": 9.9},
        {"length": 12.7},
        {"diameter": 13.762},
        {"drive": "together", "diameter": 11.5},
        {"setback": 11.5},
        {"drop": 31.3},
        {"relief": 0.95},
        {"advance": 2.7},
    ],
)
def test_boundaries(source, patch):
    assert not solve(source, **patch)["issues"]


@pytest.mark.parametrize(
    "patch",
    [
        {"thread": 1},
        {"diameter": True},
        {"drop": "33"},
        {"length": 11.0001},
        {"drive": "both"},
        {"spread": 0.1},
        {"length": float("nan")},
        {"diameter": 10.9},
        {"relief": 2.1},
        {"approved": True},
    ],
)
def test_validation(source, patch):
    with pytest.raises(ValidationError):
        ask(source, **patch)


def test_insufficient_wall_has_no_solution_at_any_length(source):
    for length in (9.9, 11, 12.7):
        result = solve(source, length=length, relief=1)
        assert result["issues"] == ["engagement"]
        assert result["limits"]["length"] is result["limits"]["suggested"] is None
    assert solve(source, relief=0.95)["limits"]["suggested"] == 11


def test_micron_band_suggestion_can_always_be_submitted(source):
    from scripts.check_retainer import envelope

    for depth, expected in [(30.2, 9.9), (30.201, 9.9), (30.203, 9.901), (30.3, 10)]:
        t = solve(source, drop=depth)
        pick = t["limits"]["suggested"]
        assert t["issues"] == ["floor"]
        assert pick == expected == envelope(t["request"]["setup"])[2]
        assert not solve(source, drop=depth, length=pick)["issues"]


def test_suggested_length_on_every_spread_and_tick_boundaries():
    # With both reliefs at the limit, vary space on either side of a closed band.
    for spread in range(501):
        for width in (-1, 0, 1, 2, 3, 9, 98, 99, 100, 299, 999, 1000):
            lo = 9700 + spread
            hi = lo + width
            setup = rp.Setup(
                **(
                    NORMAL
                    | {"spread": spread, "drop": (20100 + spread + hi) / 1000, "relief": 0.95}
                )
            )
            limits = rp.margins(setup)[1]
            pick = limits["suggested"]
            if width < 0:
                assert limits["length"] is pick is None
                continue
            assert limits["length"] == [lo / 1000, hi / 1000]
            whole = range((lo + 999) // 1000, hi // 1000 + 1)
            expected = whole[(len(whole) - 1) // 2] if whole else (lo + hi) // 2 / 1000
            assert pick == expected
            use = rp.Setup(**(setup.model_dump() | {"length": pick}))
            assert all(row["slack"] >= 0 for row in rp.margins(use)[0])


def test_parent_must_still_be_valid(source):
    with pytest.raises(Conflict):
        solve(source.model_copy(update={"expected": "f" * 64}))
    item = inspect()
    for q in [job(item, access="none"), job(item, reach=10.5), job(item, screen=True)]:
        with pytest.raises(ValueError):
            solve(generate(q))
    change = generate(job(inspect(label="revision"), goal=1))
    with pytest.raises(Conflict):
        solve(change.model_copy(update={"expected": source.expected}))


def test_real_intersections():
    pair = rc.cup(13)
    clash = rc.relation(pair, rc.put(pair, 12, 0, 0))
    assert clash["status"] == "interference" and clash["volume"] > 30
    shelf, _ = rc.boundaries(rp.Setup.model_validate(NORMAL | {"setback": 10}))
    assert rc.relation(shelf, rc.put(pair, 6, 19.5, 9))["status"] == "interference"
    assert rc.relation(shelf, rc.put(rc.screw(11), 6, 19.5, 9))["status"] == "separate"


def test_api_and_readback(web, source):
    before = web.get("/api/projects/support").json()
    req = ask(source)
    plan = web.post(URL + "/plan", json=req.model_dump()).raise_for_status().json()
    assert len(plan["meshes"]) == 7 and digest(encoded(plan["report"])) == plan["fingerprint"]
    form = {"request": req.model_dump(), "expected": plan["fingerprint"]}
    assert web.post(URL + "/generate", json=form | {"expected": "0" * 64}).status_code == 409
    assert web.post(URL + "/plan", json=req.model_dump() | {"approved": True}).status_code == 422
    form["request"] = ask(source, length=12).model_dump()
    assert web.post(URL + "/generate", json=form).status_code == 409
    form["request"] = req.model_dump()
    exported = web.post(URL + "/generate", json=form).raise_for_status().json()
    archive = base64.b64decode(exported["archive"])
    assert digest(archive) == exported["sha256"]
    with ZipFile(BytesIO(archive)) as z:
        assert all(digest(z.read(k)) == v for k, v in exported["manifest"]["sha256"].items())
        assert exported["checks"]["basePatches"] == [216, 240]
        assert all(p["area"] == pytest.approx(19.634954) for p in exported["checks"]["screws"])
        assert json.loads(z.read("study.json")) == plan["report"]
        report, parent, lands = rp.solve(req)
        with pytest.raises(EngineError):
            rc.prove(parent, report, lands, req.setup, rm.screw(11.5)[1], z.read("jaw.step"))
        with ZipFile(BytesIO(z.read("original.zip"))) as f:
            assert digest(f.read("study.json")) == source.expected
            with pytest.raises(EngineError):
                rc.prove(
                    parent, report, lands, req.setup, z.read("screw.step"), f.read("fence.step")
                )
    assert web.get("/api/projects/support").json() == before
