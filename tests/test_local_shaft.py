"""Unregistered STEP bytes live for one comparison unless explicitly adopted."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from scripts.local_shaft_cases import A, check, make_inputs, query, send
from scripts.make_incoming import bridge, sleeve
from scripts.make_shaft import generate
from scripts.workpiece_cases import URL, adoption, baseline, compare, select
from server import incoming, shaft, workpiece_change
from server import retainer_records as records
from server.engine import digest, encoded
from server.projects import Projects
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def inputs():
    parts = make_inputs()
    assert all(digest(b) not in shaft.PINS.values() for b in parts.values())
    return parts


@pytest.fixture(scope="module")
def root(web):
    return baseline(web)


@pytest.fixture(scope="module")
def trials(web, root, inputs):
    data = inputs["A"]
    first = check(web, root, data)
    small = check(web, root, data, select(first, "L2"))
    large = check(web, root, data, select(first, "L4"))
    return first, small, large


def test_no_shared_preview(web, root, trials, inputs, isolated_settings):
    first, small, large = trials
    before = first["report"]
    assert before["new"]["center"] == [163, -93, 221]
    assert before["new"]["sha256"] == digest(inputs["A"])
    assert before["current"]["target"] is before["proposal"] is before["limits"] is None
    assert [item["hits"] for item in before["choices"]] == [["P01", "P02"], []]
    assert small["report"]["outcome"] == "keep" and small["report"]["limits"]["window"] == [3.15, 7]
    assert large["report"]["proposal"]["reach"] == 17.925
    assert large["report"]["limits"]["window"] == [-7.6, -4.25]
    basis = before["new"]["basis"]
    assert basis not in shaft.CATALOG and basis not in workpiece_change._meshes
    assert send(web, inputs["A"], adoption(first), "adopt").status_code == 422
    assert web.get(URL + "/" + root["ref"]["id"]).json() == root
    store = Projects(isolated_settings).store
    assert not store.client.list_object_versions(
        Bucket=store.bucket, Prefix=f"cad-incoming/v1/{records.SCOPE}/local/"
    ).get("Versions")


@pytest.mark.parametrize(
    "variant,status",
    [
        ("empty", 413),
        ("large", 413),
        ("garbage", 422),
        ("truncated", 422),
        ("unit", 422),
        ("external", 422),
        ("mesh", 422),
        ("multi", 422),
        ("length", 409),
        ("noLand", 422),
        ("tooFar", 422),
        ("profile", 422),
        ("fake", 422),
    ],
)
def test_reject_before_writing(web, root, inputs, tmp_path, variant, status):
    a = inputs["A"]
    if variant == "multi":
        writer = STEPControl_Writer()
        for item in bridge(), sleeve():
            assert writer.Transfer(item, STEPControl_AsIs) == IFSelect_RetDone
        output = tmp_path / "multiple.step"
        assert writer.Write(str(output)) == IFSelect_RetDone
        raw = output.read_bytes()
    else:
        raw = {
            "empty": lambda: b"",
            "large": lambda: b"x" * (incoming.MAX_BYTES + 1),
            "garbage": lambda: b"not STEP",
            "truncated": lambda: a[:-24],
            "unit": lambda: a.replace(b".MILLI.", b".CENTI."),
            "external": lambda: a.replace(b"ENDSEC;", b"EXTERNAL_SOURCE;ENDSEC;", 1),
            "mesh": lambda: b"solid mesh\nendsolid",
            "length": lambda: generate(32, [(-35, 4, 0), (4, 35, -3)]),
            "noLand": lambda: generate(32, [(-36, 4, -2), (4, 36, -3)]),
            "tooFar": lambda: generate(32, A, (2100, 0, 0)),
            "profile": lambda: generate(32, [(-36, -35.95, 0), (-35.95, 36, -1)]),
            "fake": lambda: Path("docs/evidence/data/v011/bridge.step").read_bytes(),
        }[variant]()
    reply = send(web, raw, query(root, raw))
    assert reply.status_code == status and reply.json()["detail"]
    assert web.get(URL + "/" + root["ref"]["id"]).json() == root


def test_bounded_reader_timeout(web, root, inputs, monkeypatch):
    a = inputs["A"]
    locations = []
    original = subprocess.run

    def interrupt(args, **kwargs):
        if any(str(x).endswith("incoming_worker.py") for x in args):
            locations.append(kwargs["cwd"])
            assert kwargs["timeout"] == 24
            assert not any(k.startswith(("CAD_", "AWS_", "PG")) for k in kwargs["env"])
            raise subprocess.TimeoutExpired(args, 24)
        return original(args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(subprocess, "run", interrupt)
        res = send(web, a, query(root, a))
        assert res.status_code == 422 and "超时" in res.json()["detail"]
    assert locations and not any(p.exists() for p in locations)
    assert check(web, root, a)["report"]["outcome"] == "choose"


def test_closed_body_shape(web, root, inputs, trials):
    a = inputs["A"]
    q = query(root, a)
    endpoint = URL + "/files/compare"
    headers = {"X-Cad-Placement": json.dumps(q), "Content-Type": "application/octet-stream"}
    assert (
        httpx.post(
            web.base_url.join(endpoint), headers=headers, content=a, trust_env=False
        ).status_code
        == 403
    )
    for header, status in [
        ({"Content-Type": "application/json"}, 415),
        ({"Content-Encoding": "gzip"}, 415),
        ({"X-Cad-Placement": "{}"}, 422),
    ]:
        assert web.post(endpoint, headers={**headers, **header}, content=a).status_code == status
    for bad in (
        {"file": "example.step"},
        {"path": "example.step"},
        {"sample": "revision"},
        {"axis": "any"},
    ):
        assert send(web, a, {**q, **bad}).status_code == 422
    assert web.post(URL + "/compare", json=q).status_code == 422
    assert web.post(URL + "/adopt", json=adoption(trials[2])).status_code == 422
    assert send(web, a, {**q, "size": len(a) - 1}).status_code == 409
    assert send(web, inputs["B"], q).status_code == 409
    assert send(web, a, {**q, "sha256": "f" * 64}).status_code == 409


def test_stale_selection_and_approval(web, root, inputs, trials):
    a = inputs["A"]
    first, small, large = trials
    cmd = adoption(large)
    q = cmd["query"]
    assert send(web, a, {**q, "axis": "X"}).status_code == 409
    assert send(web, a, {**q, "axis": None}).status_code == 409
    assert send(web, a, {**first["report"]["query"], "axis": "Z"}).status_code == 409
    assert send(web, a, {**cmd, "expected": small["fingerprint"]}, "adopt").status_code == 409
    assert send(web, a, {**cmd, "decision": "skip"}, "adopt").status_code == 422
    assert (
        send(web, a, {**cmd, "query": {**q, "selection": None, "axis": None}}, "adopt").status_code
        == 422
    )
    b = inputs["B"]
    assert send(web, b, cmd, "adopt").status_code == 409
    assert send(web, b, query(root, b, q["selection"])).status_code == 409
    assert web.get(URL + "/" + cmd["operation"]).status_code == 409
    assert q["selection"]["basis"] not in shaft.CATALOG


def test_right_and_short(web, inputs):
    start = baseline(web, 20, True)
    a = make_inputs(20)["A"]
    first = check(web, start, a)
    target = check(web, start, a, select(first, "L2"))
    assert target["report"]["current"]["end"]["side"] == "right"
    assert target["report"]["axes"] == [[-6, 19.5], [6, 19.5]]
    wrong = inputs["A"]
    assert send(web, wrong, query(start, wrong)).status_code == 422


@pytest.mark.parametrize("axis", ["X", "Y", "inclined"])
def test_local_step_orientation(web, tmp_path, root, inputs, axis):
    """A change of local coordinate convention must not move the station."""
    from math import pi

    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    from scripts.check_shaft import read

    tr = gp_Trsf()
    direction = gp_Dir(0, 1, 0) if axis == "X" else gp_Dir(-1, 0, 0)
    tr.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), direction), pi / 4 if axis == "inclined" else pi / 2)
    shape = BRepBuilderAPI_Transform(read(inputs["A"]), tr, True).Shape()
    writer = STEPControl_Writer()
    assert writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
    step = tmp_path / "rotated.step"
    assert writer.Write(str(step)) == IFSelect_RetDone
    raw = step.read_bytes()
    result = send(web, raw, query(root, raw))
    if axis == "inclined":
        assert result.status_code == 422
        return
    info = result.raise_for_status().json()
    assert info["newPart"]["part"]["axis"] == axis
    r = info["report"]
    assert r["new"]["center"] == ([221, -93, -163] if axis == "X" else [163, 221, 93])
    assert r["new"]["rotation"][1] == ([1, 0, 0] if axis == "X" else [0, 1, 0])
    assert [item["hits"] for item in r["choices"]] == [["P01", "P02"], []]
    # Carrying over the Z confirmation from the other file must fail.
    q = query(root, raw, select(info, "L4"))
    assert send(web, raw, q).status_code == 409
    confirmed = send(web, raw, {**q, "axis": axis}).raise_for_status().json()["report"]
    assert confirmed["outcome"] == "rebuild" and confirmed["original"]["center"][1] == 4.575
    assert confirmed["limits"]["window"] == [-7.6, -4.25]
    assert confirmed["proposal"]["reach"] == 17.925
    assert web.get(URL + "/" + root["ref"]["id"]).json() == root


def test_concurrent_adoption_branch_reopen_and_object(
    web, root, trials, inputs, isolated_settings, monkeypatch
):
    dbs = Projects(isolated_settings)
    candidates = [adoption(t) for t in trials[1:]]
    a = inputs["A"]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda cmd: send(web, a, cmd, "adopt"), candidates))
    assert sorted(x.status_code for x in results) == [200, 409]
    i = next(j for j, r in enumerate(results) if r.is_success)
    cmd = candidates[i]
    saved = results[i].json()["record"]
    assert saved["base"] == root["ref"] and saved["revision"] == 3
    assert send(web, a, cmd, "adopt").json() == {"record": saved, "replayed": True}
    assert send(web, a, {**cmd, "reason": "换理由"}, "adopt").status_code == 409
    assert send(web, a, {**cmd, "operation": str(uuid4())}, "adopt").status_code == 409
    assert saved["change"]["report"]["new"]["basis"] not in shaft.CATALOG
    assert saved["dependencies"]["files"]["workpiece.step"] == digest(a)
    assert web.get(URL + "/" + root["ref"]["id"]).json() == root
    with dbs.connect() as db:
        row = records.fetch(db, saved["ref"]["id"])
        frozen = records.unpack(row)
    obj = frozen["object"]
    assert obj["origin"] == saved["ref"]["id"] and obj["size"] == len(a)
    scope = f"{records.SCOPE}/local/{obj['origin']}"
    assert dbs.store.read_review(scope, digest(a), obj, incoming.MAX_BYTES) == a
    broken = deepcopy(frozen)
    broken["object"]["origin"] = str(uuid4())
    raw = encoded(broken)
    with pytest.raises(ObjectUnavailable):
        records.unpack({**row, "snapshot": raw, "seal": digest(raw)})
    # A newer version under the same key must never supply this revision's geometry.
    dbs.store.save_review(scope, digest(a), inputs["B"])
    shaft.CATALOG.clear()
    assert web.post(URL + "/reopen", json=saved["ref"]).json()["record"] == saved
    assert compare(web, saved, "groove")["report"]["old"]["sha256"] == digest(a)
    setup = {**saved["report"]["request"]["setup"], "length": 10.5}
    revised = (
        web.post(URL + "/revise", json={"base": saved["ref"], "setup": setup})
        .raise_for_status()
        .json()
    )
    request = revised["report"]["request"]
    job = {"request": request, "expected": revised["fingerprint"]}
    fork = {
        "operation": str(uuid4()),
        "title": "本机件接手",
        "reason": "保留原件，另试螺钉",
        "todo": "",
        "base": saved["ref"],
        "mode": "fork",
        "view": saved["view"],
        "job": job,
    }
    child = web.post(URL, json=fork).raise_for_status().json()["record"]
    assert child["dependencies"] == saved["dependencies"] and "change" not in child
    assert web.post(URL + "/reopen", json=child["ref"]).json()["record"] == child
    assert (
        web.post(
            URL, json={**fork, "base": None, "mode": "new", "operation": str(uuid4())}
        ).status_code
        == 409
    )
    original = type(dbs.store).read_review

    def unavailable(store, project, identity, entry, limit):
        if project == scope:
            raise ObjectUnavailable("指定原件版本不可用")
        return original(store, project, identity, entry, limit)

    with monkeypatch.context() as m:
        m.setattr(type(dbs.store), "read_review", unavailable)
        assert web.post(URL + "/reopen", json=saved["ref"]).status_code == 503
        assert (
            web.post(URL + "/generate", json={"base": child["ref"], "job": job}).status_code == 503
        )
        assert send(web, inputs["B"], query(saved, inputs["B"])).status_code == 503
        assert web.get(URL + "/" + saved["ref"]["id"]).json() == saved
        assert web.post(URL + "/reopen", json=root["ref"]).is_success
