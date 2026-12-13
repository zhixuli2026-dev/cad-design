"""Independent dimensional checks, failed alternatives and revision lifecycle on local fixtures."""

import json
from io import BytesIO
from math import pi, sqrt
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from dev import find_cli, isolated
from scripts.verify_support import verify
from server.api import BoundaryStudy, RouteStudy, Study
from server.boundary import release
from server.engine import digest, encoded
from server.route import plan, sweep, volume
from server.support import PROJECT, Conflict, Supports

V03 = Path("docs/evidence/data/v03/boundary-v03.zip")


@pytest.fixture(scope="module")
def fixture():
    with ZipFile(V03) as z:
        return (
            json.loads(z.read("current/boundary.json")),
            {
                "step": z.read("current/32/design.step"),
                "shaftZ": json.loads(z.read("current/32/report.json"))["study"]["shaftZ"],
            },
            120,
            0.032,
            False,
        )


def test_geometry_and_release(fixture):
    report = plan(*fixture, 1)
    assert verify(V03)[-1][3] == 41.53
    assert report["basis"] == plan(*fixture[:2], 120.0, 0.032, False, 1)["basis"]
    assert report["suggestion"] == {
        "angle": 120,
        "half": 36,
        "edge": 28,
        "reserve": 0.5,
        "lift": 2,
        "offset": 10,
    }
    direct = report["straight"]
    assert not direct["ok"] and direct["length"] == 64
    shaft = fixture[0]["configs"]["32"]["shaft"]
    assert shaft[0]["gap"] >= 1 and shaft[-1]["gap"] >= 1
    seg = direct["segments"][0]
    assert seg["checks"]["head"]["volume"] == 8 * 4 * 4
    assert report["lipBand"] == pytest.approx(
        [90 - sqrt(112) - fixture[1]["shaftZ"], 94 + sqrt(112) - fixture[1]["shaftZ"]], abs=1e-6
    )
    assert seg["focus"]["volume"] == pytest.approx(126.663524, abs=1e-6)
    assert seg["focus"]["point"][1] == pytest.approx(92 - fixture[1]["shaftZ"], abs=1e-6)
    route = report["detour"]
    assert route["ok"] and route["length"] == 84
    assert route["points"] == [[0, 0], [0, 2], [-10, 2], [-10, 64], [0, 64]]
    first, back, up, finish = route["segments"]
    assert first["checks"]["seat"]["release"]
    assert first["checks"]["head"]["boxOverlap"] and first["checks"]["head"]["gap"] == 3
    assert back["checks"]["seat"]["gap"] == pytest.approx(sqrt(3), abs=1e-6)
    assert up["checks"]["head"]["gap"] == 28 - (36 - 10)
    assert finish["checks"]["head"]["gap"] > 16
    assert all(s["checks"]["base"]["gap"] > 14 for s in route["segments"])
    higher = plan(*fixture, 2.4)
    assert higher["lift"] == 4 and higher["offset"] == 11 and higher["detour"]["ok"]


@pytest.mark.parametrize(
    ("target", "lift", "offset", "index", "who", "state", "gap", "ok"),
    [
        (1, 2, 7, 2, "head", "interference", 0, False),
        (1, 2, 8, 2, "head", "contact", 0, False),
        (1, 2, 8.9, 2, "head", "separate", 0.9, False),
        (0.5, 2, 8.3, 2, "head", "separate", 0.3, False),
        (1, 2, 9, 2, "head", "separate", 1, True),
        (1, 1, 10, 1, "seat", "separate", 0.866025, False),
        (1, 60, 12, 0, "head", "interference", 0, False),
        (3.1, None, None, 0, "head", "separate", 3, False),
    ],
)
def test_minimum_not_only_nodes(fixture, target, lift, offset, index, who, state, gap, ok):
    route = plan(*fixture, target, lift, offset)["detour"]
    check = route["segments"][index]["checks"][who]
    assert (check["status"], check["gap"], check["ok"]) == (state, gap, ok)
    assert route["ok"] == ok


def test_limits_and_reversal(fixture):
    for args in (
        (0,),
        (0.31,),
        (float("nan"),),
        (1, 2, None),
        (1, None, 7),
        (1, 64, 11),
        (1, 2, 25),
        (1, True, 7),
    ):
        with pytest.raises(ValueError):
            plan(*fixture, *args)
    with pytest.raises(ValueError):
        plan({"pin": release("A")}, *fixture[1:], 1)
    for a, b, expect in (([0, 0], [0, 2], (pi * 256 + 64) * 72), ([0, 2], [-10, 2], pi * 256 * 82)):
        assert volume(sweep(60, a, b)) == pytest.approx(expect, abs=1e-6)
        assert volume(sweep(60, b, a)) == pytest.approx(expect, abs=1e-6)
    with pytest.raises(ValueError):
        sweep(60, [0, 0], [1, 1])


def test_retained_and_expired(tmp_path):
    find_cli()
    with isolated(tmp_path / "local", temporary=True) as settings:
        s = Supports(settings)
        s.initialize()
        assert s.current()["route"] is None
        client = uuid4()

        def commit(base, epoch, preview):
            return s.commit(PROJECT, base, client, epoch, uuid4(), candidate=preview["candidate"])

        def change_head(base, epoch, rev):
            args = {
                "base": base,
                "client": client,
                "epoch": epoch,
                "revision": rev,
                "sha256": release(rev)["sha256"],
            }
            check = s.compare_boundary(BoundaryStudy(**args, action="check"))
            return s.compare_boundary(
                BoundaryStudy(**args, action="prepare", proof=check["proof"], accept_blocked=True)
            )

        def manual(base, epoch, h):
            return s.evaluate(
                Study(
                    base=base,
                    epoch=epoch,
                    client=client,
                    dev=0.032,
                    locked=False,
                    action="manual",
                    manual={"diameter": 32, "angle": 120, "height": h},
                )
            )

        commit(1, 1, manual(1, 1, 41.53))
        commit(2, 2, change_head(2, 2, "B"))
        initial = s.current()

        def run(action="check", **kw):
            args = {"base": 3, "client": client, "epoch": 3, "action": action, "clearance": 1}
            return s.compare_route(RouteStudy(**{**args, **kw}))

        with s.connect() as db:
            count = db.execute("SELECT count(*) FROM cad_previews").fetchone()
        result = run()
        assert s.current() == initial and "candidate" not in result
        with s.connect() as db:
            assert count == db.execute("SELECT count(*) FROM cad_previews").fetchone()
        bad = run(lift=2, offset=8)
        with pytest.raises(ValueError):
            run("prepare", proof=bad["proof"], lift=2, offset=8)
        with pytest.raises(Conflict):
            run("prepare", proof=result["proof"], clearance=2)
        old = run("prepare", proof=result["proof"])
        s.interrupt(PROJECT, client, 4)
        with pytest.raises(Conflict):
            commit(3, 3, old)
        chosen = run("prepare", proof=result["proof"], epoch=5)
        args = (PROJECT, 3, client, 5, uuid4())
        s.commit(*args, candidate=chosen["candidate"])
        assert s.commit(*args, candidate=chosen["candidate"])["replayed"]
        with pytest.raises(Conflict):
            run("prepare", proof=result["proof"], epoch=6)
        adopted = Supports(settings).current()
        assert adopted["route"] == result["result"] and adopted["boundary"] == initial["boundary"]
        assert adopted["instances"] == initial["instances"]
        package = s.export(4)
        assert verify(BytesIO(package))[-1][3] == 41.53
        with ZipFile(BytesIO(package)) as z:
            data = {name: z.read(name) for name in z.namelist()}
        path = "current/route.json"
        route = json.loads(data[path])
        route["detour"]["segments"][2]["checks"]["head"]["gap"] = 9
        data[path] = encoded(route)
        meta = json.loads(data["manifest.json"])
        meta["sha256"][path] = digest(data[path])
        data["manifest.json"] = encoded(meta)
        fake = BytesIO()
        with ZipFile(fake, "w") as z:
            for k, v in data.items():
                z.writestr(k, v)
        with pytest.raises(ValueError):
            verify(fake)
        changed = manual(4, 6, 41.52)
        assert changed["route"] is None and changed["routeRetired"]
        assert changed["routeReview"]["basis"] != adopted["route"]["basis"]
        commit(4, 6, changed)
        assert s.current()["route"] is None
        s.commit(PROJECT, 5, client, 7, uuid4(), restore=4)
        assert s.current()["route"] == adopted["route"]
        commit(6, 8, change_head(6, 8, "A"))
        changed = s.current()
        assert changed["routeRetired"] and not changed["route"] and not changed["routeReview"]
        assert changed["instances"] == initial["instances"]
