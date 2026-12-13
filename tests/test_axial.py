"""Signed end-to-lip clearance, incomplete inputs, immutable checks and handoff."""

import json
from copy import deepcopy
from io import BytesIO
from itertools import product
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from dev import find_cli, isolated
from scripts.check_axial import corners
from scripts.verify_support import verify
from server.api import AxialStudy, BoundaryStudy, RouteStudy, Study
from server.axial import evaluate, example, recover, stored
from server.boundary import release
from server.engine import digest, encoded
from server.support import PROJECT, Conflict, Supports

V04 = Path("docs/evidence/data/v04/route-v04.zip")


@pytest.fixture(scope="module")
def route():
    assert verify(V04)[-1][3] == 41.53
    with ZipFile(V04) as z:
        return json.loads(z.read("current/route.json"))


def alter(data, key, **values):
    row = next(r for r in data["links"] if r["key"] == key)
    row.update({"source": "manual", **values})
    return data


@pytest.mark.parametrize("datum", ["center", "end"])
def test_all_corners(route, datum):
    data = example(datum)
    result = evaluate(route, data)
    gaps = []
    for values in product(*[(r["low"], r["high"]) for r in data["links"]]):
        fold, travel, location, *length = values
        tip = location + ((72 + length[0]) / 2 if length else 36) - (10 + travel)
        gaps.append(28 + fold - tip)
    assert [min(gaps), max(gaps)] == pytest.approx([result["minimum"], result["maximum"]])
    assert result["nominal"]["gap"] == 2 and result["budget"] == 1
    assert result["solid"]["gap"] == result["minimum"]
    if datum == "center":
        assert result["status"] == "short" and result["remaining"] == -0.15
        assert result["minimum"] == 0.85 and result["maximum"] == 2.6
        assert result["options"] == {"offset": 10.2, "locateHigh": 0.15, "addedTravel": 0.4}
        assert result["worst"] == {"foldY": 27.8, "endY": 26.95, "length": 72.6, "gap": 0.85}
    else:
        assert result["ok"] and result["minimum"] == 1.25
        assert result["remaining"] == 0.25 and result["worst"]["length"] == 72


def test_missing_not_zero(route):
    data = example("center")
    data["links"].pop()
    r = evaluate(route, data)
    assert r["status"] == "unknown" and not r["ok"] and r["remaining"] == 0.15
    assert r["missing"] == ["length"] and "minimum" not in r and "worst" not in r
    data["links"] = []
    r = evaluate(route, data)
    assert r["remaining"] == 1 and len(r["missing"]) == 4


@pytest.mark.parametrize(
    "error",
    ["direction", "gain", "duplicate", "wrongDatum", "crossed", "precision", "range", "source"],
)
def test_bad_links(route, error):
    d = example("center")
    if error == "direction":
        d["direction"] = "-Y"
    if error == "gain":
        alter(d, "travel", gain=-1)
    if error == "duplicate":
        d["links"][1] = d["links"][0]
    if error == "wrongDatum":
        d["datum"] = "end"
        d["links"] = [d["links"][-1]]
    if error == "crossed":
        alter(d, "edge", low=0.2)
    if error == "precision":
        alter(d, "edge", low=-0.0001)
    if error == "range":
        alter(d, "edge", low=-3)
    if error == "source":
        d["links"][0]["low"] = 0
    with pytest.raises(ValueError):
        evaluate(route, d)


@pytest.mark.parametrize(
    ("limit", "gap", "status"),
    [
        (0.15, 1, "pass"),
        (0.151, 0.999, "short"),
        (1.15, 0, "contact"),
        (1.16, -0.01, "interference"),
    ],
)
def test_zero_and_equal(route, limit, gap, status):
    d = alter(example("center"), "locate", high=limit)
    result = evaluate(route, d)
    assert result["minimum"] == gap and result["status"] == status
    assert result["ok"] == (gap >= 1)
    if gap <= 0:
        assert result["solid"]["status"] == status


def test_half_micron_and_stale(route):
    data = alter(example("center"), "length", high=0.301)
    assert evaluate(route, data)["minimum"] == 0.9995
    with pytest.raises(ValueError):
        evaluate(None, data)
    valid = evaluate(route, example("end"))
    old = deepcopy(route)
    old["offset"] = 9.0
    assert evaluate(old, example("center"))["status"] == "interference"
    with pytest.raises(ValueError):
        recover(stored(valid), old)


def test_store_invalidate_handoff(tmp_path):
    find_cli()
    with isolated(tmp_path / "data", temporary=True) as settings:
        s = Supports(settings)
        s.initialize()
        s.current()
        client = uuid4()

        def commit(base, epoch, candidate):
            return s.commit(PROJECT, base, client, epoch, uuid4(), candidate=candidate["candidate"])

        def prepare(func, cls, base, epoch, **params):
            args = {"client": client, "base": base, "epoch": epoch, **params}
            r = func(cls(**args, action="check"))
            return func(cls(**args, action="prepare", proof=r["proof"]))

        commit(
            1,
            1,
            prepare(
                s.compare_boundary,
                BoundaryStudy,
                1,
                1,
                revision="B",
                sha256=release("B")["sha256"],
                accept_blocked=True,
            ),
        )
        commit(2, 2, prepare(s.compare_route, RouteStudy, 2, 2, clearance=1))
        before = s.current()

        def check(data, epoch=3, proof=None):
            return s.check_axial(
                AxialStudy(
                    base=3,
                    client=client,
                    epoch=epoch,
                    inputs=data,
                    action="check" if proof is None else "prepare",
                    proof=proof,
                )
            )

        d = example("center")
        fail = check(d)
        with pytest.raises(ValueError):
            check(d, proof=fail["proof"])
        ok = example("end")
        result = check(ok)
        assert result["result"]["ok"]
        with pytest.raises(Conflict):
            check(ok, proof=fail["proof"])
        assert before == s.current()
        old = check(ok, proof=result["proof"])
        s.interrupt(PROJECT, client, 4)
        with pytest.raises(Conflict):
            commit(3, 3, old)
        pending = check(ok, 5, result["proof"])
        args = (PROJECT, 3, client, 5, uuid4())
        s.commit(*args, candidate=pending["candidate"])
        assert s.commit(*args, candidate=pending["candidate"])["replayed"]
        with pytest.raises(Conflict):
            check(ok, 6, result["proof"])
        current = Supports(settings).current()
        assert current["axial"] == result["result"]
        for k in ("instances", "route", "boundary"):
            assert current[k] == before[k]
        archive = s.export(4)
        verify(BytesIO(archive))
        lo, hi, n, _ = corners(BytesIO(archive))
        assert n == 8 and (float(lo), float(hi)) == (1.25, 2.35)
        with ZipFile(BytesIO(archive)) as z:
            files = {k: z.read(k) for k in z.namelist()}
        name = "current/axial.json"
        forged = json.loads(files[name])
        forged["minimum"] = 1.99
        files[name] = encoded(forged)
        meta = json.loads(files["manifest.json"])
        meta["sha256"][name] = digest(files[name])
        files["manifest.json"] = encoded(meta)
        fake = BytesIO()
        with ZipFile(fake, "w") as z:
            for k, v in files.items():
                z.writestr(k, v)
        with pytest.raises(ValueError):
            verify(fake)
        with pytest.raises(ValueError):
            corners(fake)
        commit(4, 6, prepare(s.compare_route, RouteStudy, 4, 6, clearance=1, lift=2, offset=9))
        changed = s.current()
        assert changed["axial"] is None and changed["priorAxial"] == ok
        assert changed["route"]["offset"] == 9
        s.commit(PROJECT, 5, client, 7, uuid4(), restore=4)
        assert s.current()["axial"] == current["axial"]
        commit(
            6,
            8,
            prepare(
                s.compare_boundary, BoundaryStudy, 6, 8, revision="A", sha256=release("A")["sha256"]
            ),
        )
        assert s.current()["axial"] is None and s.current()["route"] is None
        s.commit(PROJECT, 7, client, 9, uuid4(), restore=4)
        proposal = s.evaluate(
            Study(base=8, epoch=10, client=client, dev=0.032, locked=False, action="preview")
        )
        assert proposal["axial"] is None and proposal["route"] is None
        assert proposal["priorAxial"] == ok
