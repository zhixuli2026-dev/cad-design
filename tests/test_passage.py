"""A motion-only preview must never sign off a changed station."""

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

from test_changes import URL, start
from test_saddle import DESIGN, ENDPOINT, revised, run

from server.engine import digest, encoded

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data/v029"
PATH = "/api/practice/passage"
A = (DATA / "ledge.step").read_bytes()
B = (DATA / "elbow.step").read_bytes()


def arguments(session, plan, raw=A):
    return {
        "source": session["source"],
        "design": plan["inputs"],
        "parent": plan["preview"],
        "pose": {
            "base": 1,
            "sha256": digest(raw),
            "x": 47,
            "y": 13.35,
            "z": 19,
            "rx": 0,
            "ry": 0,
            "rz": 0,
        },
        "owner": "总装",
        "edition": "R1",
        "instruction": "不动横梁和原孔组，怎样让工装退出",
        "locked": False,
        "clearance": "0.1",
    }


def survey(web, q, raw=A, path=PATH):
    return web.post(
        path,
        headers={"Content-Type": "application/octet-stream", "X-Cad-Placement": json.dumps(q)},
        content=raw,
    )


def ok(res):
    assert res.status_code == 200, res.text[:360]
    return res.json()


def initial(web):
    session = ok(web.post(URL + "/open", json=start(revised())))
    plan = ok(web.post(ENDPOINT, json={"source": session["source"], "design": DESIGN}))
    return arguments(session, plan)


def test_assemble_with_boundary(web, tmp_path):
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    elapsed = {}
    q = initial(web)

    def timed(name, fn):
        t = monotonic()
        v = ok(fn())
        elapsed[name] = round(monotonic() - t, 3)
        return v

    def analyse(key, req, raw):
        item = timed(key + "Preview", lambda: survey(web, req, raw))
        return item

    def adopt(key, req, item, raw):
        assert item["after"]["state"] == "clear" and "archive" not in item
        result = timed(key + "Formal", lambda: survey(web, dict(req, run=run(item)), raw))
        proof = result["passage"]
        assert proof["review"] == {k: v for k, v in item.items() if k != "mesh"}
        assert proof["saddle"] == result["receipt"]
        blob = base64.b64decode(result["archive"])
        with ZipFile(BytesIO(blob)) as z:
            assert len(z.namelist()) == 17 and z.read("passage.json") == encoded(proof)
            assert z.read("reopen.json").decode() == result["ticket"]
            assert all(z.read(k) != raw for k in z.namelist())
        (out / (key + ".zip")).write_bytes(blob)
        return result["ticket"]

    item = analyse("resize", q, A)
    b = item["before"]
    assert item["advice"] == "resize" and item["proposed"] == 26.3
    assert b["fails"] == ["wing"] and b["endpoints"]["seat"]["gap"] == 1.25
    assert b["exit"]["name"] == "wing" and b["entry"]["phase"] == "seat"
    assert item["after"]["minimum"] == 0.1
    ticket = adopt("resize", q, item, A)
    form = {"ticket": ticket, "confirmed": True, "parent": start()["parent"]}
    prev = timed("reopen", lambda: web.post(PATH + "/open", json=form))
    assert prev["plan"]["width"] == 26.3 and "passage" not in prev and "mesh" not in prev
    again = analyse("recheck", prev["request"], A)
    assert again["advice"] == "keep" and again["preview"] != item["preview"]
    assert survey(web, dict(prev["request"], run=run(item))).status_code == 409
    other = json.loads(ticket)
    other["request"]["pose"]["y"] = 15
    assert web.post(PATH + "/open", json=dict(form, ticket=json.dumps(other))).status_code == 409
    hand = dict(q, manual="26.2")
    manual = analyse("manual", hand, A)
    assert manual["after"]["width"] == 26.2 and manual["proposed"] == 26.3
    saved = adopt("manual", hand, manual, A)
    assert json.loads(saved)["request"]["locked"]
    opt = dict(q, pose=dict(q["pose"], sha256=digest(B), x=48.2, y=7, z=30, rz=90), edition="R2")
    keep = analyse("keep", opt, B)
    assert keep["before"]["hull"]["status"] == "interference" and keep["before"]["minimum"] == 0.9
    assert keep["advice"] == "keep"
    adopt("keep", opt, keep, B)
    (out / "timings.json").write_bytes(encoded(elapsed))


def test_boundaries(web, tmp_path, monkeypatch):
    from server import saddle

    q = initial(web)
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    facts = {}

    def review(name, raw=A, **kw):
        req = {**q, "pose": dict(q["pose"], sha256=digest(raw), **kw)}
        item = ok(survey(web, req, raw))
        facts[name] = {k: v for k, v in item.items() if k != "mesh"}
        return item

    # A local pass cannot authorize a collision on the stationary station.
    fixed = review("fixed", x=0, y=0, z=22)
    assert fixed["after"]["state"] == "clear"
    rejected = survey(web, dict(fixed["request"], run=run(fixed)))
    assert (
        rejected.status_code in (422, 409)
        and "archive" not in rejected.text
        and "现场边界" in rejected.text
    ), rejected.text[:160]
    facts["upstream"] = rejected.json()

    def forbidden(*args, **kwargs):
        raise AssertionError("A preview cannot replay the tooling")

    monkeypatch.setattr(saddle, "rebuild", forbidden)
    old = review("original")
    at_start = review("handoff", x=50)
    first = at_start["before"]["entry"]
    assert at_start["before"]["endpoints"]["handoff"]["hits"] == ["wing"]
    assert first["phase"] == "grip" and first["progress"] == [0, 0] and first["name"] == "wing"
    assert (
        first["pose"]["x"] == 8 and first["pose"]["open"] == 3 and first["pose"]["volume"] == 0.36
    )
    assert at_start["after"]["state"] == "clear"
    for kw in [
        {"owner": " "},
        {"edition": "a/b"},
        {"instruction": "帮我改掉原孔组"},
        {"clearance": "0"},
        {"locked": True, "manual": "26.2"},
        {"manual": "26.1"},
        {"manual": "29"},
        {"manual": "26.36"},
        {"manual": "26.2", "instruction": "只检查装卸"},
        {"extra": "."},
        {"run": dict(run(old), grip=False)},
    ]:
        assert survey(web, dict(q, **kw)).status_code == 422, kw
    for kw in [
        {"parent": "a" * 64},
        {"pose": dict(q["pose"], base=2)},
        {"design": dict(DESIGN, depth="4")},
    ]:
        assert survey(web, dict(q, **kw)).status_code == 409
    assert survey(web, q, B).status_code == 422
    assert survey(web, q, b"0" * 2097153).status_code == 413
    assert (
        survey(web, dict(q, pose=dict(q["pose"], sha256=digest(b"wrong"))), b"wrong").status_code
        == 422
    )
    assert survey(web, q, path="/api/projects/support/incoming/joint/passage").status_code == 409
    for kw in [
        {"pose": dict(q["pose"], y=13.38)},
        {"edition": "R2"},
        {"clearance": "0.12"},
        {"manual": "26.2"},
    ]:
        assert survey(web, dict(q, **kw, run=run(old))).status_code == 409
    other = review("blocked", B, x=48.2, y=5, z=30, rz=90)
    assert survey(web, dict(other["request"], run=run(old)), B).status_code == 409
    assert other["before"]["exit"]["name"] == "jaw1" and other["advice"] == "blocked"
    assert other["negotiate"]["shift"] == 1.2 and other["negotiate"]["previous"] == 1.19
    assert survey(web, dict(other["request"], run=run(other)), B).status_code == 422
    release = review("release", B, x=51.2, y=7, z=30, rz=90)
    assert (
        release["before"]["exit"]["phase"] == "release"
        and release["before"]["entry"]["phase"] == "grip"
    )
    assert review("touch", y=13.5)["before"]["state"] == "contact"
    assert review("short", y=13.69)["before"]["state"] == "margin"
    assert review("limit", y=13.7)["before"]["state"] == "clear"
    for name, kw in [
        ("locked", {"locked": True}),
        ("check", {"instruction": "只检查装卸"}),
        ("margin", {"manual": "26.4"}),
    ]:
        item = ok(survey(web, dict(q, **kw)))
        facts[name] = {k: v for k, v in item.items() if k != "mesh"}
        assert item["advice"] == "review"
        if name == "margin":
            assert item["after"]["minimum"] == 0.05 and item["after"]["state"] == "margin"
        else:
            assert not item["search"] and item["proposed"] is None
            if name == "locked":
                assert item["negotiate"]["shift"] == 0.35
            else:
                assert item["negotiate"] is None
        assert survey(web, dict(q, **kw, run=run(item))).status_code == 422
    (out / "examples.json").write_bytes(encoded(facts))
