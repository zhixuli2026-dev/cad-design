"""Pinned synthetic STEP releases. Does not accept general third-party STEP."""

import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from dev import find_cli, isolated
from scripts.verify_support import verify
from server.api import BoundaryStudy, Study
from server.boundary import LEGACY, assess, read_release, release
from server.engine import digest, encoded
from server.support import PROJECT, Conflict, Supports

V02 = Path("docs/evidence/data/v02/support-v02.zip")


def fixtures():
    with ZipFile(V02) as z:
        return {
            k: {
                "id": k,
                "step": z.read(f"current/{k}/design.step"),
                "shaftZ": json.loads(z.read(f"current/{k}/report.json"))["study"]["shaftZ"],
            }
            for k in ("20", "32")
        }


def test_same_extents_different_contact():
    items = fixtures()
    a, b = (assess(release(r), read_release(release(r)), items) for r in ("A", "B"))
    assert a["bounds"] == b["bounds"] == [12, -6, 60, 31, 48, 96]
    assert b["volume"] - a["volume"] == pytest.approx(384)
    assert not a["blocked"] and b["blocked"] and not b["configs"]["20"]["blocked"]
    first = a["configs"]["32"]["shaft"][3]
    assert first["boxOverlap"] and first["gap"] == 3 and not first["volume"]
    failures = [r for r in b["configs"]["32"]["shaft"] if r["status"] != "separate"]
    assert len(failures) == 1 and failures[0]["lift"] == 32
    assert failures[0]["volume"] == pytest.approx(126.663497, abs=1e-6)
    assert all(r["status"] == "separate" for r in b["configs"]["32"]["seat"])
    assert a["basis"] != b["basis"]
    assert verify(V02)[-1][3] == 41.53


@pytest.mark.parametrize(
    "field", ["unit", "matrix", "frame", "sha256", "revision", "damaged", "missingUnit"]
)
def test_before_kernel(monkeypatch, field):
    from server import boundary

    pin = release("A")
    data = read_release(pin)
    if field == "damaged":
        data = data[:-100]
    elif field == "missingUnit":
        data = data.replace(b".MILLI.", b"$")
    else:
        del pin[field]
    monkeypatch.setattr(boundary, "_measure", lambda *_: pytest.fail("reached kernel"))
    with pytest.raises(ValueError):
        assess(pin, data, {})


def test_design_retained_across_adoption(tmp_path):
    find_cli()
    with isolated(tmp_path / "data", temporary=True) as settings:
        service = Supports(settings)
        service.initialize()
        state = service.current()
        assert state["boundary"]["pin"] == release("A")
        with service.connect() as db:
            old = service._revision(db, PROJECT, 1)
            old.pop("boundary")
            assert service._load_revision(PROJECT, old)["boundary"]["pin"] == LEGACY
        client = uuid4()
        manual = service.evaluate(
            Study(
                base=1,
                client=client,
                epoch=1,
                dev=0.032,
                locked=False,
                action="manual",
                manual={"diameter": 32, "height": 41.53, "angle": 120},
            )
        )
        service.commit(PROJECT, 1, client, 1, uuid4(), candidate=manual["candidate"])
        edited = service.current()
        assert edited["boundary"]["basis"] != state["boundary"]["basis"]

        def inspect(action="check", **kw):
            args = {
                "revision": "B",
                "client": client,
                "epoch": 2,
                "base": 2,
                "sha256": release("B")["sha256"],
                "action": action,
            }
            return service.compare_boundary(BoundaryStudy(**{**args, **kw}))

        with service.connect() as db:
            count = db.execute("SELECT count(*) FROM cad_previews").fetchone()
        check = inspect()
        assert check["delta"] == {
            "added": {"low": [12, 28, 90], "high": [20, 40, 94], "volume": 384},
            "removed": None,
        }
        assert service.current() == edited and "candidate" not in check
        with service.connect() as db:
            assert count == db.execute("SELECT count(*) FROM cad_previews").fetchone()
        with pytest.raises(Conflict):
            inspect("prepare", proof="1" * 64, accept_blocked=True)
        with pytest.raises(ValueError):
            inspect("prepare", proof=check["proof"])
        preview = inspect("prepare", proof=check["proof"], accept_blocked=True)
        service.interrupt(PROJECT, client, 3)
        with pytest.raises(Conflict):
            service.commit(PROJECT, 2, client, 2, uuid4(), candidate=preview["candidate"])
        preview = inspect("prepare", epoch=4, proof=check["proof"], accept_blocked=True)
        params = (PROJECT, 2, client, 4, uuid4())
        service.commit(*params, candidate=preview["candidate"])
        assert service.commit(*params, candidate=preview["candidate"])["replayed"]
        with pytest.raises(Conflict):
            inspect("prepare", epoch=5, proof=check["proof"], accept_blocked=True)
        current = Supports(settings).current()
        assert current["boundary"] == check["boundary"] and current["boundary"]["blocked"]
        assert (
            current["rows"]["32"]["height"] == 41.53 and current["instances"] == edited["instances"]
        )
        archive = service.export(3)
        assert verify(BytesIO(archive))[-1][3] == 41.53
        with ZipFile(BytesIO(archive)) as z:
            data = {name: z.read(name) for name in z.namelist()}
        meta = json.loads(data["manifest.json"])
        data["current/boundary.json"] = data["baseline/boundary.json"]
        meta["sha256"]["current/boundary.json"] = digest(data["current/boundary.json"])
        data["manifest.json"] = encoded(meta)
        bad = BytesIO()
        with ZipFile(bad, "w") as z:
            for k, v in data.items():
                z.writestr(k, v)
        with pytest.raises(ValueError):
            verify(bad)
        service.commit(PROJECT, 3, client, 6, uuid4(), restore=2)
        assert service.current()["boundary"] == edited["boundary"]
