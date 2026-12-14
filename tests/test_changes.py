"""Take over a released two-land trial using only bounded inputs and same-scope receipts."""

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

import pytest
from test_carrier import ARCHIVE, ROOT
from test_joint import JOINT, basis, pack, prepare
from test_locator import LIVE, SETUP, approve, decision
from test_performance import early

from server import attitude, change_plan, changes, locator, locator_model, performance
from server.engine import digest, encoded
from server.incoming_check import read_part
from server.locator_check import verify_profile

OLD = Path(__file__).resolve().parents[1] / "docs/evidence/data/v026"
URL = "/api/practice/changes"
PROJECT = JOINT + "/changes"
GAP = "台肩让位至少 2.5 mm"
SHIFT = "配作残差改为 0.0215 mm"


def legacy(path=OLD / "setting.zip"):
    with ZipFile(path) as z:
        dec = z.read("decision.json")
        raw = z.read("setting.json")
    p = json.loads(raw)
    j = json.loads(dec)
    return {
        "format": "cad-design/change-1",
        "origin": j["origin"],
        "scope": j["scope"],
        "setup": p["plan"]["setup"],
        "first": digest(raw),
        "decision": {
            "brief": j["brief"],
            "choice": j["choice"],
            "preview": j["preview"],
            "expected": digest(dec),
        },
        "updates": [],
    }


def notice(text=GAP, **kw):
    return {"instruction": text, "owner": "装配 T13", "lockLand": False, "lockSpacing": False, **kw}


def start(record=None):
    return {"record": record or legacy(), "confirmed": True, "parent": early()}


def old():
    with ZipFile(OLD / "setting.zip") as z:
        return json.loads(z.read("setting.json"))


def proposal(text=GAP, **kw):
    return change_plan.propose(
        old(), change_plan.constraints(), change_plan.Notice(**notice(text, **kw))
    )


def test_selection():
    assert proposal("底脚间隙至少1.9毫米")["outcome"] == "keep"
    assert proposal("下台肩与底脚间隙不小于 1.91 mm")["suggested"] == 5.9
    assert proposal()["suggested"] == 5.4
    assert proposal("台肩让位至少 3.90 mm")["suggested"] == 4
    assert "range" in proposal("台肩让位至少 3.91 mm")["issues"]
    assert "locked" in proposal(lockLand=True)["issues"]
    assert proposal(manual="5.5")["issues"] == ["gap"]
    assert proposal(manual="4.9")["control"]["lockLand"]
    assert proposal("台肩让位至少1.8 mm", manual="6")["control"]["lockLand"]
    assert proposal("配作残差改为 0.006 mm", manual="20")["control"]["lockSpacing"]
    assert "owner" in proposal(owner="")["issues"]
    assert proposal(SHIFT)["suggested"] == 20.2
    assert proposal(SHIFT, manual="20.1")["issues"] == ["capacity"]
    assert "locked" in proposal(SHIFT, lockSpacing=True)["issues"]
    assert proposal(SHIFT, manual="21")["control"]["lockSpacing"]
    assert "span" in proposal("配作残差上限0.022 mm")["issues"]
    assert proposal("临时 X 上限 54.05 mm")["outcome"] == "keep"
    assert proposal("临时 X 上限 54.04 mm")["issues"] == ["access"]
    assert "expand" in proposal("临时X上限改为 56 mm")["issues"]
    assert proposal(veto="process")["outcome"] == "stop"


@pytest.mark.parametrize(
    "bad",
    [
        "台肩让位至少 2",
        "间隙 2 毫米",
        "台肩让位至少 2.5mm，改孔",
        "不要台肩让位至少 2 mm",
        "临时 X 上限 53 mm 配作残差改为0.02mm",
        "配作残差改为 -0.5 mm",
        "配作残差改为0.00123 mm",
        "台肩让位至少 2.555 mm",
        "临时X上限1e1 mm",
        "临时X上限 55 cm",
    ],
)
def test_whole_instruction(bad):
    with pytest.raises(ValueError):
        proposal(bad)


def test_permissions(web, monkeypatch):
    def no(*args, **kw):
        pytest.fail("unexpected rebuild")

    monkeypatch.setattr(performance, "calculate", no)
    form = start()
    url = URL + "/open"
    assert web.post(url, json=form, headers={"X-Cad-Intent": "off"}).status_code == 403
    for patch in ({"confirmed": False}, {"confirmed": 1}, {"payload": "bytes"}):
        assert web.post(url, json={**form, **patch}).status_code == 422
    for patch in ({"scope": "f" * 64}, {"origin": "project"}):
        assert web.post(url, json=start({**legacy(), **patch})).status_code == 409
    for patch in ({"permission": "modify"}, {"authority": ""}, {"unlock": 1}):
        assert (
            web.post(url, json=start({**legacy(), "setup": {**SETUP, **patch}})).status_code == 422
        )
    with attitude.BUSY:
        assert web.post(url, json=form).status_code == 409
    assert web.post(URL, json={"source": "0" * 64, "action": notice()}).status_code == 409


def verify(item):
    r = item["report"]
    assert r["state"] == "conditional" and r["pending"] == old()["pending"]
    raw = base64.b64decode(r["archive"])
    assert digest(raw) == r["sha256"]
    with ZipFile(BytesIO(raw)) as z:
        assert len(z.namelist()) == 11
        files = {n: z.read(n) for n in z.namelist()}
    manifest = json.loads(files.pop("manifest.json"))
    assert manifest == {n: digest(b) for n, b in files.items()}
    assert files["change.json"] == item["record"].encode()
    assert digest(files["change.json"]) == item["source"]
    step = json.loads(files["change.json"])["updates"][-1]
    assert digest(files["setting.json"]) == step["checksum"]
    assert json.loads(files["setting.json"]) == {
        k: v for k, v in r.items() if k not in ("meshes", "archive", "sha256")
    }
    return files


def test_actual(web, tmp_path, monkeypatch):
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(k).json() for k in keys]
    metrics = {}

    def call(name, payload, opening=False):
        t = monotonic()
        response = web.post(URL + ("/open" if opening else ""), json=payload)
        metrics[name] = round(monotonic() - t, 4)
        assert response.status_code == 200, response.text[:154]
        return response.json()

    prior = call("open", start(), True)
    assert prior["report"]["receipt"] == old()["receipt"]
    assert "archive" not in prior["report"]

    def request(a=None, key=None):
        return {"source": key or prior["source"], "action": a or notice()}

    def apply(name, a, key=None):
        data = request(a, key)
        p = call(name + "Plan", data)
        result = call(name, {**data, "run": approve(p)})
        files = verify(result)
        r = result["report"]
        assert r["revision"]["outcome"] == p["outcome"]
        assert r["revision"]["parent"] == data["source"]
        assert r["revision"]["fromReceipt"] == p["fromReceipt"]
        (out / (name + ".zip")).write_bytes(base64.b64decode(r["archive"]))
        return result, files

    def no(*args, **kw):
        pytest.fail("unexpected geometry")

    rejected = {}
    with monkeypatch.context() as local:
        local.setattr(performance, "calculate", no)
        local.setattr(locator_model, "build", no)
        assert web.post(PROJECT, json=request()).status_code == 409
        preview = call("preview", request())
        for patch in ({"confirmed": False}, {"trial": False}, {"preload": False}):
            assert (
                web.post(URL, json={**request(), "run": approve(preview, **patch)}).status_code
                == 422
            )
        for name, a in (
            ("lock", notice(lockLand=True)),
            ("veto", notice(veto="reuse")),
            ("manual", notice(manual="5.5")),
            ("space", notice("临时 X 上限 53 mm")),
            ("range", notice("台肩让位至少4 mm")),
            ("size", notice(SHIFT, lockSpacing=True)),
        ):
            p = call(name, request(a))
            rejected[name] = p
            assert p["outcome"] == "stop" and "archive" not in p
            assert web.post(URL, json={**request(a), "run": approve(p)}).status_code == 422
            assert web.post(URL, json={**request(a), "run": approve(preview)}).status_code == 409
    keep, files = apply("keep", notice("台肩让位至少 1.8 mm"))
    edited, lower = apply("reshape", notice())
    moved, shift = apply("move", notice(SHIFT, owner="配作 Q19"))
    assert keep["report"]["revision"]["room"] == 1.9
    assert edited["report"]["revision"]["room"] == 2.5
    assert edited["report"]["proof"]["volume"] == pytest.approx(494.16)
    assert moved["report"]["plan"]["spacing"] == 20.2
    assert moved["report"]["plan"]["budget"] == 0.0335
    assert files["block.step"] == shift["block.step"] != lower["block.step"]
    for name in ("decision.json", "carrier.step", "base.step"):
        assert files[name] == shift[name] == lower[name]
    changes._RECENT.clear()
    assert web.post(URL, json=request()).status_code == 409
    ticket = json.loads(edited["record"])
    restored = call("restore", start(ticket), True)
    assert restored["report"]["receipt"] == edited["report"]["receipt"]
    assert restored["source"] == edited["source"]
    assert (
        "relax" in call("relax", request(notice("台肩让位至少 2 mm"), restored["source"]))["issues"]
    )
    both, final = apply("next", notice(SHIFT, owner="配作 Q19", manual="21"), restored["source"])
    assert final["block.step"] == lower["block.step"]
    assert both["control"] == {"gap": 2.5, "lockSpacing": True, "lockLand": False}
    assert (
        "locked"
        in call("lockedAgain", request(notice(SHIFT, manual="22"), both["source"]))["issues"]
    )
    again = call("reopen", start(json.loads(both["record"])), True)
    assert again["report"]["receipt"] == both["report"]["receipt"]
    ticket["updates"][0]["action"]["owner"] = "异源"
    assert web.post(URL + "/open", json=start(ticket)).status_code == 409
    assert web.post(URL + "/open", json=start({**legacy(), "first": "f" * 64})).status_code == 409
    assert before == [web.get(k).json() for k in keys]
    native = lower["block.sc"]
    for h in (4.8, 6):
        native, step = locator_model.change(native, h)
        path = tmp_path / "second.step"
        path.write_bytes(step)
        solid, count = read_part(path, step)
        assert count == 10
        verify_profile(solid, 3.1, h)
    (out / "rejected.json").write_bytes(encoded(rejected))
    (out / "change-times.json").write_bytes(encoded(metrics))


def test_project(web, saved_pair, monkeypatch):
    b = basis(prepare(web, saved_pair))
    layout = web.post(JOINT + "/preview", json={"x": 28, "basis": b}).raise_for_status().json()
    original = (
        web.post(JOINT, json={"basis": b, "confirmed": True, "preview": layout["digest"]})
        .raise_for_status()
        .json()
    )
    parent = pack(original)
    doc = decision(web, "keep", parent)
    req = {"source": doc["sha256"], "setup": SETUP}
    p = web.post(LIVE, json=req).raise_for_status().json()
    r = web.post(LIVE, json={**req, "run": approve(p)}).raise_for_status().json()
    form = {"parent": parent, "confirmed": True, "record": {**req, "receipt": r["receipt"]}}
    before = web.get(ROOT).json()
    prior = web.post(PROJECT + "/open", json=form).raise_for_status().json()
    data = {"source": prior["source"], "action": notice()}
    assert web.post(URL, json=data).status_code == 409
    p = web.post(PROJECT, json=data).raise_for_status().json()
    assert p["outcome"] == "reshape"
    data["run"] = approve(p)
    result = web.post(PROJECT, json=data).raise_for_status().json()
    verify(result)
    assert result["report"]["revision"]["gaps"] == [2.6, 2.6]
    original_measure = locator.measure

    def change_version(*args, **kw):
        output = original_measure(*args, **kw)
        monkeypatch.setattr(
            locator.reviews, "head", lambda db: output[0]["plan"]["basis"]["revision"] + 1
        )
        return output

    monkeypatch.setattr(locator, "measure", change_version)
    assert web.post(PROJECT, json=data).status_code == 409
    assert web.post(PROJECT, json=data).status_code == 409
    assert before == web.get(ROOT).json()
