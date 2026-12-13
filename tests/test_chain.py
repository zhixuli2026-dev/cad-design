"""Exercise real STEP, ID binding, extremes, local storage and package replay."""

import json
import os
from io import BytesIO
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import pytest
from test_carrier import ARCHIVE, CARRIER, ROOT, conditions, setup_head

CHAIN = ROOT + "/incoming/chain"
LOCKED = "检测头和邻件不动，只改底脚"
ALLOWED = "检测头和邻件不动，底脚可调，基座最多加长 1 mm，板厚最多减薄 0.5 mm"


def terms(parent):
    return {
        "parent": parent,
        "instruction": ALLOWED,
        "datum": "base-left-x",
        "mount": "0.1",
        "toeTol": "0.1",
        "wallTol": "0.05",
        "baseTol": "0.05",
        "reserve": "0.1",
        "process": "机加公差 K1",
        "assembly": "装配 K2",
        "edge": "接口 K3",
        "authority": "改型纪要 M1",
    }


def test_chain(web, saved_pair):
    item = setup_head(web, saved_pair)
    summary = web.post(CARRIER, json=conditions(item)).raise_for_status().json()
    old = {"request": summary["request"], "receipt": summary["receipt"]}
    previous = web.post(CARRIER + "/export", json=old).raise_for_status().content
    urls = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(u).json() for u in urls]
    cases = {}
    timing = {}

    def send(label, url, **kw):
        t = perf_counter()
        resp = web.post(CHAIN + url, **kw)
        timing[label] = round(perf_counter() - t, 3)
        assert resp.status_code == 200, (label, resp.text[:180])
        return resp

    def form(label, choice, **patch):
        b = {**terms(old), **patch}
        plan = send("preview_" + label, "/preview", json={"basis": b, "x": 28}).json()
        return {"basis": b, "preview": plan["digest"], "choice": choice, "confirmed": True}

    def trial(label, choice, **patch):
        req = form(label, choice, **patch)
        data = send(label, "", json=req).json()
        scenes = data.pop("meshes")
        assert len(scenes) == 4 and all(
            scene["carrier"]["faces"] and scene["base"]["faces"] for scene in scenes
        )
        cases[label] = data
        return data

    fail = trial("locked", "original", instruction=LOCKED)
    assert fail["state"] == "fail" and fail["failed"] == ["seat", "bearing", "outside"]
    assert fail["plan"]["proposal"] is None and fail["plan"]["need"] == {
        "extra": 0.65,
        "thin": 0.25,
        "blocked": ["extend", "thin"],
    }
    assert fail["plan"]["original"]["shortfall"] == 0.65
    assert (
        fail["proof"]["cases"][1]["seat"]["gap"] == 0.8
        and fail["proof"]["cases"][2]["width"] == 4.75
    )
    collision = trial("hit", "original", toeTol="1.2")
    assert collision["proof"]["cases"][1]["seat"]["volume"] == 28.8
    good = trial("proposal", "proposal")
    plan = good["plan"]["proposal"]
    assert (
        good["state"] == "pass"
        and plan["wall"] == 5.75
        and plan["toe"] == 2.7
        and plan["extra"] == 0.65
    )
    assert plan["margins"] == {"seat": 0.1, "bearing": 0.1, "outside": 0.1}
    assert all(v["safe"] for v in good["proof"]["certificates"].values())
    assert good["proof"]["cases"][1]["rays"][0]["distance"] == pytest.approx(6.183309674)
    assert good["proof"]["cases"][2]["rays"][1]["distance"] == pytest.approx(6.383309674)
    custom = trial("manual", "manual", manual={"wall": "5.7", "toe": "2.65", "extra": "0.8"})
    assert custom["state"] == "pass"
    margin = trial("reserve", "manual", manual={"wall": "5.8", "toe": "2.75", "extra": "0.65"})
    assert margin["failed"] == ["reserve-seat", "reserve-outside"]
    loss = trial("short", "proposal", mount="0.35", instruction=ALLOWED.replace(" 1 mm", " 1.5 mm"))
    assert loss["state"] == "fail" and loss["failed"] == ["ray-P02"]
    assert loss["proof"]["cases"][1]["rays"][1]["reason"] == "short"

    def pack(data):
        return {"request": data["request"], "receipt": data["receipt"]}

    for row in (fail, margin, loss):
        assert web.post(CHAIN + "/export", json=pack(row)).status_code == 422
    assert (
        web.post(CHAIN + "/export", json={**pack(good), "receipt": custom["receipt"]}).status_code
        == 409
    )
    assert web.post(CHAIN, json={**fail["request"], "choice": "proposal"}).status_code == 422
    assert web.post(CHAIN, json={**good["request"], "confirmed": False}).status_code == 422
    assert (
        web.post(CHAIN, json={**good["request"], "preview": fail["request"]["preview"]}).status_code
        == 409
    )
    wrong = form("wrong", "original", parent={**old, "receipt": "0" * 64})
    assert web.post(CHAIN, json=wrong).status_code == 409
    for wrong in [
        {"edge": " "},
        {"datum": "origin"},
        {"process": ""},
        {"instruction": "替我挪动邻件"},
        {"manual": {"wall": "4", "toe": "3", "extra": "1.1"}},
        {"reserve": -1},
        {"authority": ""},
    ]:
        assert (
            web.post(
                CHAIN + "/preview", json={"x": 28, "basis": {**terms(old), **wrong}}
            ).status_code
            == 422
        )
    pkg = send("export", "/export", json=pack(good)).content
    with ZipFile(BytesIO(pkg)) as z:
        assert z.testzip() is None and len(z.namelist()) == 8
        assert json.loads(z.read("review.json")) == {
            key: value for key, value in good.items() if key != "head"
        }
    result = send("reopen", "/reopen", content=pkg).json()
    result.pop("meshes")
    assert result == good
    assert web.post(CHAIN + "/reopen", content=pkg + b"x").status_code == 409
    assert web.post(CHAIN + "/reopen", content=previous).status_code == 409
    assert web.post(CARRIER + "/reopen", content=pkg).status_code == 409
    assert web.post(CHAIN + "/reopen", content=b"x" * (2 * 1024 * 1024 + 1)).status_code == 413
    assert web.post(CARRIER + "/reopen", content=previous).raise_for_status().json() == summary
    assert before == [web.get(u).json() for u in urls]
    if folder := os.getenv("CAD_SCREENSHOTS"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        (path / "chain-v021.zip").write_bytes(pkg)
        for name, body in (("cases", cases), ("timing", timing)):
            (path / ("chain-" + name + ".json")).write_text(
                json.dumps(body, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
