"""One decision per accepted bundle, with deterministic handoff and no silent assumptions."""

import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from dev import find_cli, isolated
from scripts.verify_support import verify
from server import brief
from server.api import BoundaryStudy, BriefStudy, StopStudy
from server.boundary import release
from server.engine import digest, encoded
from server.support import PROJECT, Conflict, Supports

SENTENCE = "别改两只座和检测头，Ø32 端面定位，净空至少 1 mm，尽量少走，先给我比较"


@pytest.fixture(scope="module")
def station():
    path = Path("docs/evidence/data/v06/stop-v06.zip")
    assert verify(path)[-1][3] == 41.53
    with ZipFile(path) as z:

        def get(p):
            return json.loads(z.read("current/" + p + ".json"))

        items = {
            k: {
                "step": z.read("current/" + k + "/design.step"),
                "shaftZ": get(k + "/report")["study"]["shaftZ"],
            }
            for k in ("20", "32")
        }
        original = {"route": None, "axial": None, "stop": None, "priorStop": None}
        scope = (get("boundary"), items["32"], 120, 0.032, False)
        later = {**original, **{k: get(k) for k in ("route", "axial", "stop")}}

    def compare(existing=False, **changes):
        cond = {**brief.interpret(SENTENCE), **changes}
        return brief.compare(
            scope,
            items,
            brief.context(later if existing else original, 12 if existing else 3, cond),
        )

    return compare


@pytest.mark.parametrize(
    "text",
    [
        "别比较Ø32端面定位净空1",
        "Ø32不要端面定位净空1",
        "Ø32中心定位净空1",
        "Ø20端面定位净空1",
        "Ø32端面定位净空1净空2",
        "Ø32端面定位净空1短行程优先余量优先",
        "端面定位净空1",
        "Ø32端面定位",
        "Ø32端面定位净空0,5",
        "Ø32端面定位净空1cm",
        "Ø32端面定位净空1立即采用",
        "Ø32端面定位净空1.01mm",
        "Ø32端面定位净空1同时换掉检测头",
    ],
)
def test_reject_ambiguity(text):
    with pytest.raises(ValueError):
        brief.interpret(text)


def test_controls():
    assert brief.interpret(SENTENCE) == {
        "clearance": 1,
        "preference": "short",
        "maximum": None,
        "offset": None,
        "stroke": None,
        "sample": False,
    }
    assert brief.interpret(
        "只查 直径32毫米轴件 按+Y端面定位，间隙不低于1.2毫米，单程不超过90，锁定让位11，锁定退销2，余量优先，不要采用"
    ) == {
        "clearance": 1.2,
        "preference": "margin",
        "maximum": 90,
        "offset": 11,
        "stroke": 2,
        "sample": False,
    }


def test_unknown_and_variants(station):
    pending = station()
    assert pending["best"] is None and pending["minimumOffset"] is None
    assert [r["chain"]["remaining"] for r in pending["rows"]] == [0, 1]
    assert all(r["stop"] is None for r in pending["rows"])
    report = station(sample=True)
    assert report["best"] == "short" and report["minimumOffset"] == 9.8
    a, b, c = report["rows"]
    assert a["route"]["detour"]["ok"] and not a["ok"] and a["gaps"]["axial"] == 0.25
    assert b["reserve"] == 0 and c["reserve"] == 0.55
    assert [r["route"]["detour"]["length"] for r in (a, b, c)] == [82, 83.6, 84.6]
    assert station(sample=True, preference="margin")["best"] == "margin"
    assert station(sample=True, maximum=83.6)["best"] == "short"
    assert station(sample=True, maximum=83.5)["best"] is None
    assert station(sample=True, clearance=3.1)["best"] is None
    assert station(sample=True, clearance=3)["best"] is not None
    locked = station(sample=True, offset=10, stroke=0)
    assert len(locked["rows"]) == 1 and locked["best"] is None
    assert "滑擦" in locked["rows"][0]["issues"][0]
    assert station(sample=True, offset=9.7)["best"] is None


def test_adopted_inputs(station):
    r = station(True, preference="margin")
    assert r["context"]["source"] == "adopted" and r["context"]["foot"] == 15
    assert r["context"]["diameter"] == 12
    assert r["rows"][-1]["id"] == "previous"
    assert all(row["stop"]["spec"]["diameter"] == 12 for row in r["rows"] if row["stop"])
    with pytest.raises(ValueError):
        station(True, sample=True)


def test_atomic_change(tmp_path):
    find_cli()
    with isolated(tmp_path / "data", temporary=True) as settings:
        srv = Supports(settings)
        srv.initialize()
        srv.current()
        client = uuid4()
        args = {"client": client, "base": 1, "epoch": 1}
        target = {"revision": "B", "sha256": release("B")["sha256"], "accept_blocked": True}
        with pytest.raises(ValueError):
            srv.compare_brief(BriefStudy(**args, action="check", instruction=SENTENCE))
        before = srv.compare_boundary(BoundaryStudy(**args, **target, action="check"))
        prepared = srv.compare_boundary(
            BoundaryStudy(**args, **target, action="prepare", proof=before["proof"])
        )
        srv.commit(PROJECT, 1, client, 1, uuid4(), candidate=prepared["candidate"])
        original = srv.current()
        assert original["route"] is None
        meta = {"client": client, "base": 2, "epoch": 2}

        def action(**kw):
            return srv.compare_brief(BriefStudy(**{**meta, **kw}))

        missing = action(instruction=SENTENCE, action="check")
        assert missing["result"]["best"] is None
        req = {**brief.interpret(SENTENCE), "sample": True}
        review = action(conditions=req, action="check")
        assert review["result"]["best"] == "short"
        save = {
            "action": "prepare",
            "proof": review["proof"],
            "choice": "margin",
            "conditions": req,
            "concept_only": True,
        }
        with pytest.raises(ValueError):
            action(**{**save, "choice": "nominal"})
        with pytest.raises(ValueError):
            action(**{**save, "concept_only": False})
        with pytest.raises(Conflict):
            action(**{**save, "conditions": {**req, "maximum": 83}})
        assert srv.current() == original
        late = action(**save)
        srv.interrupt(PROJECT, client, 3)
        with pytest.raises(Conflict):
            srv.commit(PROJECT, 2, client, 2, uuid4(), candidate=late["candidate"])
        picked = action(**save, epoch=4)
        args = (PROJECT, 2, client, 4, uuid4())
        srv.commit(*args, candidate=picked["candidate"])
        assert srv.commit(*args, candidate=picked["candidate"])["replayed"]
        with pytest.raises(Conflict):
            action(**save, epoch=5)
        loaded = Supports(settings).current()
        assert loaded["revision"] == 3 and len(loaded["history"]) == 3
        assert loaded["brief"]["choice"] == "margin" and loaded["brief"]["best"] == "short"
        assert loaded["route"]["offset"] == 10.3 and loaded["axial"]["minimum"] == 1.55
        assert loaded["stop"]["spec"]["stroke"] == 2
        for k in ("boundary", "instances", "rows"):
            assert loaded[k] == original[k]
        src = srv.export(3)
        verify(BytesIO(src))
        with ZipFile(BytesIO(src)) as z:
            files = {n: z.read(n) for n in z.namelist()}
        name = "current/brief.json"
        fake = json.loads(files[name])
        fake["choice"] = "short"
        fake.pop("digest")
        fake["digest"] = digest(encoded(fake))
        files[name] = encoded(fake)
        m = json.loads(files["manifest.json"])
        m["versions"]["current"]["brief"] = fake["digest"]
        m["sha256"][name] = digest(files[name])
        files["manifest.json"] = encoded(m)
        out = BytesIO()
        with ZipFile(out, "w") as z:
            for n, b in files.items():
                z.writestr(n, b)
        with pytest.raises(ValueError):
            verify(out)
        change = {
            "base": 3,
            "client": client,
            "epoch": 5,
            "inputs": {**loaded["stop"]["spec"], "diameter": 12},
        }
        checked = srv.design_stop(StopStudy(**change, action="check"))
        revised = srv.design_stop(
            StopStudy(**change, action="prepare", proof=checked["proof"], concept_only=True)
        )
        srv.commit(PROJECT, 3, client, 5, uuid4(), candidate=revised["candidate"])
        assert srv.current()["brief"] is None
        srv.commit(PROJECT, 4, client, 6, uuid4(), restore=3)
        assert srv.current()["brief"] == loaded["brief"]
        srv.commit(PROJECT, 5, client, 7, uuid4(), restore=2)
        assert all(srv.current()[k] is None for k in ("brief", "route", "axial", "stop"))
