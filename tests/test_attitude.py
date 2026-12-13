"""Held measurement on fresh geometry from two independently authorized entry points."""

import json
import os
from pathlib import Path
from time import monotonic

import pytest
from test_carrier import ARCHIVE, ROOT
from test_joint import JOINT, basis, pack, prepare
from test_practice import form

from dev import find_cli
from server import attitude
from server.engine import digest, encoded

PATH = "/api/practice/attitude"
OLD = Path("docs/evidence/data/v023/practice-cases.json")
CONTROL = {
    "datum": "pattern-midpoint",
    "kind": "trial",
    "source": "定位试算 L01",
    "budget": "量程试算 M01",
    "travel": "0.04",
    "yaw": "0.24",
    "reserve": "0.24",
    "confirmed": True,
    "compare": True,
}


def legacy(pitch=21):
    previous = json.loads(OLD.read_bytes())["cases"][str(pitch)]
    return {**form(previous["mode"], pitch), "expected": previous["receipt"]}


def test_control_guard(web, monkeypatch):
    def reject(*a, **kw):
        pytest.fail("must reject before rebuild")

    monkeypatch.setattr(attitude.practice, "check", reject)
    request = {"control": CONTROL, "parent": legacy()}
    for item in (
        {"source": "   "},
        {"source": "bad/file"},
        {"budget": ""},
        {"datum": "origin"},
        {"confirmed": False},
        {"confirmed": 1},
        {"compare": "yes"},
        {"travel": "-0.1"},
        {"yaw": 0},
        {"yaw": "3.01"},
        {"yaw": "0.12345"},
        {"travel": "2"},
        {"travel": "nan"},
        {"reserve": "2.5"},
        {"extra": 1},
        {"kind": "inferred"},
    ):
        assert web.post(PATH, json={**request, "control": {**CONTROL, **item}}).status_code == 422
    assert web.post(PATH, json={**request, "parent": form()}).status_code == 422
    assert web.post(PATH, json={**request, "meshes": {}}).status_code == 422
    assert web.post(PATH, json=request, headers={"X-Cad-Intent": "other"}).status_code == 403
    assert web.post(JOINT + "/attitude", json=request).status_code == 422
    with attitude.BUSY:
        assert web.post(PATH, json=request).status_code == 409


def check(r):
    assert "archive" not in r
    meshes = r.pop("meshes")
    assert r.pop("record").encode() == encoded(r)
    assert set(meshes) >= {"head", "shaft", "carrier", "seat", "base", "neighbor"}
    assert all(m["faces"] and m["edges"] for m in meshes.values())
    assert digest(encoded({k: v for k, v in r.items() if k != "receipt"})) == r["receipt"]
    proof = r["proof"]
    for f in proof["frames"]:
        assert [v["code"] for v in f["rays"]] == ["P01", "P02"]
        for ray in f["rays"]:
            assert abs(ray["solidDistance"] - ray["distance"]) < 1e-7
            assert all(c["status"] == "clear" for c in ray["channels"])
    return r


def test_recover_and_study(web, tmp_path):
    find_cli()
    old = legacy()
    assert old["preview"] == json.loads(OLD.read_bytes())["plan"]["preview"]
    before = web.get(ROOT).json()
    cases, times = {}, {}

    def run(label, **patch):
        t = monotonic()
        req = {"parent": old, "control": {**CONTROL, **patch}}
        out = web.post(PATH, json=req)
        assert out.status_code == 200, out.text[:250]
        r = check(out.json())
        assert r["parent"] == old["expected"]
        times[label] = round(monotonic() - t, 3)
        cases[label] = r
        return r

    short = run("reserve")
    assert short["state"] == "fail" and short["reasons"] == ["reserve"]
    p = short["proof"]
    assert len(p["frames"]) == 7 and p["critical"] == 1
    critical = p["points"][1]
    witness = p["frames"][critical["worst"]]
    assert (witness["u"], witness["angle"]) == (-0.04, 0.24)
    assert witness["rays"][1]["status"] == "pass"
    assert critical["margin"] == pytest.approx(-0.004907905673912749)
    assert [o["cap"] for o in short["options"]] == [0.095, 0.095, 0.095, None]
    assert short["options"][-1]["issues"][0] == "turn"
    held = run("held", yaw="0.095", source="定位控制试算")
    assert held["state"] == "pass" and 1e-6 < held["proof"]["points"][1]["margin"] < 2e-5
    assert run("over", yaw="0.096")["state"] == "fail"
    free = run("raw", reserve="0", budget="", kind="declared")
    assert free["state"] == "pass" and free["receipt"] != short["receipt"]
    assert free["proof"]["bounds"] == p["bounds"]
    assert free["proof"]["points"][1]["distances"] == critical["distances"]
    uncertain = run("outside", yaw="1.39")
    assert uncertain["state"] == "review" and {"fit", "stack"} <= set(uncertain["reasons"])
    assert uncertain["proof"]["points"][1]["margin"] < 0
    for req, conditions, code in [
        ({**old, "expected": "f" * 64}, {}, 409),
        ({**old, "source": "d" * 64}, {}, 409),
        (legacy(19), {}, 409),
        (legacy(22), {}, 422),
        (old, {"travel": "0.11"}, 422),
    ]:
        assert (
            web.post(PATH, json={"parent": req, "control": {**CONTROL, **conditions}}).status_code
            == code
        )
    assert before == web.get(ROOT).json()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    (out / "attitude-cases.json").write_bytes(encoded(cases))
    (out / "attitude-timing.json").write_bytes(encoded(times))


def test_project_reverified(web, saved_pair, monkeypatch):
    b = basis(prepare(web, saved_pair))
    layout = web.post(JOINT + "/preview", json={"x": 28, "basis": b}).raise_for_status().json()
    original = (
        web.post(JOINT, json={"basis": b, "confirmed": True, "preview": layout["digest"]})
        .raise_for_status()
        .json()
    )
    parent = pack(original)
    url = JOINT + "/attitude"
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(k).json() for k in keys]
    request = {
        "parent": parent,
        "control": dict(CONTROL, reserve="0", kind="declared", compare=False),
    }
    assert web.post(PATH, json=request).status_code == 422
    assert web.post(url, json=request, headers={"X-Cad-Intent": "other"}).status_code == 403
    res = web.post(url, json=request)
    assert res.status_code == 200, res.text[:300]
    r = check(res.json())
    assert r["origin"] == "project" and r["state"] == "pass" and len(r["options"]) == 1
    assert r["parent"] == original["receipt"] and r["pitch"] == 22
    assert (
        web.post(url, json={**request, "parent": {**parent, "receipt": "c" * 64}}).status_code
        == 409
    )
    actual = attitude.inspect_part

    def advance(*args, **kw):
        out = actual(*args, **kw)
        local.setattr(attitude.reviews, "head", lambda db: r["revision"] + 1)
        return out

    with monkeypatch.context() as local:
        local.setattr(attitude, "inspect_part", advance)
        assert web.post(url, json=request).status_code == 409
    assert before == [web.get(k).json() for k in keys]
