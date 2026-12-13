"""Synthetic S01 locator, end datum, movement, adoption, retirement and STEP exchange."""

import json
from io import BytesIO
from math import pi
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from dev import find_cli, isolated
from scripts.verify_support import verify
from server import axial, stop
from server.api import AxialStudy, BoundaryStudy, RouteStudy, StopStudy
from server.boundary import release
from server.engine import digest, encoded
from server.support import PROJECT, Conflict, Supports, retire_route


@pytest.fixture(scope="module")
def context():
    source = Path("docs/evidence/data/v05/axial-v05.zip")
    assert verify(source)[-1][3] == 41.53
    with ZipFile(source) as f:
        route = json.loads(f.read("current/route.json"))
        items = {
            k: {
                "step": f.read(f"current/{k}/design.step"),
                "shaftZ": json.loads(f.read(f"current/{k}/report.json"))["study"]["shaftZ"],
            }
            for k in ("20", "32")
        }
    return route, axial.evaluate(route, axial.example("end")), items


def spec(stroke=2, foot=15, diameter=10):
    return {"stroke": stroke, "foot": foot, "diameter": diameter}


@pytest.mark.parametrize(
    "stroke,ok,gap",
    [
        (0, False, 0),
        (-1, False, 0),
        (0.9, False, 0.9),
        (1, True, 1),
        (2, True, 2),
        (7, True, 7),
        (7.1, False, 7.1),
    ],
)
def test_release(context, stroke, ok, gap):
    result = stop.evaluate(*context, spec(stroke))
    assert result["mount"]["ok"] and result["seated"]["status"] == "contact"
    assert result["fixed"][0]["pin"]["status"] == "contact" and not result["fixed"][0]["ok"]
    assert result["ok"] == ok and bool(result["issues"]) != ok
    assert min(v["gap"] for v in result["legs"]) == gap
    assert result["release"]["end"]["gap"] == gap
    assert result["release"]["others"]["guide"]["gap"] == 0.1
    assert result["release"]["exposed"] == round(8 - stroke, 6)
    assert result["locator"]["high"] == 0.2 and result["axialMinimum"] == 1.25
    if stroke < 0:
        assert result["release"]["shaft"]["status"] == "interference"
        assert result["release"]["shaft"]["volume"] == pytest.approx(25 * pi)
    else:
        assert result["release"]["shaft"]["status"] == "contact"


@pytest.mark.parametrize(
    "foot,ok",
    [
        (13, False),
        (14, False),
        (14.9, False),
        (15, True),
        (15.2, True),
        (15.3, False),
        (16, False),
        (25, False),
    ],
)
def test_support_land(context, foot, ok):
    r = stop.evaluate(*context, spec(foot=foot))
    assert r["ok"] == ok and r["mount"]["ok"] == ok
    assert r["mount"]["edge"] == pytest.approx(24 - foot - 4.5 - 2.25)
    for k in ("20", "32"):
        assert r["mount"]["others"][k]["gap"] == pytest.approx(max(0, foot - 14))
    if foot > 24:
        assert r["mount"]["base"]["status"] == "separate"
    if foot < 14:
        assert r["mount"]["others"]["32"]["status"] == "interference"


@pytest.mark.parametrize(
    "bad",
    [spec(13), spec(1.01), spec(foot=10), spec(diameter=7), spec(True), dict(**spec(), high=0)],
)
def test_bad_inputs(context, bad):
    with pytest.raises(ValueError):
        stop.evaluate(*context, bad)


def test_reference_and_local_definitions(context):
    route, chain, items = context
    for invalid in [None, axial.evaluate(route, axial.example("center"))]:
        with pytest.raises(ValueError):
            stop.evaluate(route, invalid, items, spec())
    a = stop.evaluate(*context, spec())
    b = stop.evaluate(*context, spec(3))
    c = stop.evaluate(*context, spec(foot=15.2))
    d = stop.evaluate(*context, spec(diameter=12))
    assert a["basis"] != b["basis"] and a["parts"] == b["parts"]
    assert a["parts"]["pin"] == c["parts"]["pin"] and a["parts"]["guide"] != c["parts"]["guide"]
    for key in ("pin", "guide"):
        assert a["parts"][key]["definition"] != d["parts"][key]["definition"]
    assert d["parts"]["pin"]["volume"] == pytest.approx(22 * 36 * pi)
    assert a["parts"]["pin"]["translation"] == [0, 36, items["32"]["shaftZ"]]
    assert a["parts"]["guide"]["translation"] == [0, 15, 30]
    with pytest.raises(ValueError):
        stop.recover(stop.stored(a), route, {**chain, "basis": "changed"}, items)
    files = stop.exchange(d)
    stop.verify_exchange(d, files)
    with pytest.raises(ValueError):
        stop.verify_exchange(a, files)
    retired = retire_route({"stop": stop.stored(a), "axial": axial.stored(chain), "route": route})
    assert set(retired) == {"priorStop", "priorAxial", "priorRoute"}


def test_accept_and_reopen(tmp_path):
    find_cli()
    with isolated(tmp_path / "data", temporary=True) as settings:
        s = Supports(settings)
        s.initialize()
        s.current()
        client = uuid4()

        def op(base, epoch):
            return {"base": base, "client": client, "epoch": epoch}

        def commit(base, epoch, result):
            response = s.commit(
                PROJECT, base, client, epoch, uuid4(), candidate=result["candidate"]
            )
            assert response["revision"] == base + 1

        def adopt(base, func, model, **kwargs):
            common = op(base, base)
            r = func(model(**common, action="check", **kwargs))
            commit(base, base, func(model(**common, action="prepare", proof=r["proof"], **kwargs)))

        adopt(
            1,
            s.compare_boundary,
            BoundaryStudy,
            revision="B",
            sha256=release("B")["sha256"],
            accept_blocked=True,
        )
        adopt(2, s.compare_route, RouteStudy, clearance=1)
        adopt(3, s.check_axial, AxialStudy, inputs=axial.example("end"))
        initial = s.current()

        def test(data, proof=None, ack=True, epoch=4):
            return s.design_stop(
                StopStudy(
                    **op(4, epoch),
                    action="prepare" if proof else "check",
                    proof=proof,
                    inputs=data,
                    concept_only=ack,
                )
            )

        failed = test(spec(0))
        with pytest.raises(ValueError):
            test(spec(0), failed["proof"])
        trial = test(spec())
        proof = trial["proof"]
        with pytest.raises(ValueError):
            test(spec(), proof, False)
        with pytest.raises(Conflict):
            test(spec(3), proof)
        assert s.current() == initial
        late = test(spec(), proof)
        s.interrupt(PROJECT, client, 5)
        with pytest.raises(Conflict):
            commit(4, 4, late)
        candidate = test(spec(), proof, epoch=6)["candidate"]
        args = (PROJECT, 4, client, 6, uuid4())
        s.commit(*args, candidate=candidate)
        assert s.commit(*args, candidate=candidate)["replayed"]
        with pytest.raises(Conflict):
            test(spec(), proof, epoch=7)
        current = Supports(settings).current()
        assert current["stop"] == trial["result"]
        for k in ("route", "instances", "boundary", "axial"):
            assert initial[k] == current[k]
        source = s.export(5)
        verify(BytesIO(source))
        with ZipFile(BytesIO(source)) as z:
            files = {n: z.read(n) for n in z.namelist()}
        for name, bad in (
            ("current/pin.step", files["current/guide.step"]),
            ("current/stop.json", encoded({**stop.evidence(current["stop"]), "target": 0})),
        ):
            fake = BytesIO()
            meta = json.loads(files["manifest.json"])
            meta["sha256"][name] = digest(bad)
            with ZipFile(fake, "w") as z:
                for k, content in {**files, name: bad, "manifest.json": encoded(meta)}.items():
                    z.writestr(k, content)
            with pytest.raises(ValueError):
                verify(fake)
        center = axial.example("center")
        center["links"][2].update(high=0.15, source="manual")
        req = op(5, 7)
        r = s.check_axial(AxialStudy(**req, action="check", inputs=center))
        commit(
            5,
            7,
            s.check_axial(AxialStudy(**req, action="prepare", inputs=center, proof=r["proof"])),
        )
        changed = s.current()
        assert changed["stop"] is None and changed["priorStop"] == spec()
        assert changed["route"] == current["route"]
        s.commit(PROJECT, 6, client, 8, uuid4(), restore=5)
        assert s.current()["stop"] == current["stop"]
