"""End-to-end joint verification on retained measurement assignments."""

import json
import os
from io import BytesIO
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from test_carrier import ARCHIVE, CARRIER, ROOT, conditions, setup_head
from test_chain import CHAIN, terms

JOINT = ROOT + "/incoming/joint"
ALLOW = "允许下装，两件可开孔，安装件可加宽至 28 mm"


def prepare(web, saved_pair):
    item = setup_head(web, saved_pair)
    parent = web.post(CARRIER, json=conditions(item)).raise_for_status().json()
    b = terms({"request": parent["request"], "receipt": parent["receipt"]})
    summary = web.post(CHAIN + "/preview", json={"basis": b, "x": 28}).raise_for_status().json()
    trial = {"basis": b, "preview": summary["digest"], "choice": "proposal", "confirmed": True}
    verified = web.post(CHAIN, json=trial).raise_for_status().json()
    assert verified["state"] == "pass"
    return {"request": verified["request"], "receipt": verified["receipt"]}


def basis(parent):
    return {
        "parent": parent,
        "instruction": ALLOW,
        "hardware": "配套 F2",
        "access": "装配 A6",
        "process": "孔组 P6",
        "authority": "设计纪要 S2",
        "pitch": "22",
        "radial": "0.02",
        "turn": "1.5",
        "depth": "36",
    }


def pack(data):
    return {"request": data["request"], "receipt": data["receipt"]}


def test_joint(web, saved_pair):
    original = prepare(web, saved_pair)
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(k).json() for k in keys]
    prior = web.post(CHAIN + "/export", json=original).raise_for_status().content
    cases, timing = {}, {}

    def hit(name, url, **kw):
        start = perf_counter()
        r = web.post(JOINT + url, **kw)
        timing[name] = round(perf_counter() - start, 3)
        assert r.status_code == 200, (name, r.status_code, r.text[:100])
        return r

    def form(name, **patch):
        b = {**basis(original), **patch}
        layout = hit("preview_" + name, "/preview", json={"x": 28, "basis": b}).json()
        return layout, {"basis": b, "preview": layout["digest"], "confirmed": True}

    def trial(name, **patch):
        layout, request = form(name, **patch)
        r = hit(name, "", json=request).json()
        assert layout == r["layout"]
        meshes = r.pop("meshes")
        assert set(meshes) == {"base", "carrier", "driver", "floor", "fastener"} and all(
            m["faces"] for m in meshes.values()
        )
        cases[name] = r
        return r

    top, restricted = form("top", instruction="只查上装")
    assert top["top"] == {"deficit": 2.2, "available": 2.7, "required": 4.9}
    assert top["blocked"] == ["permission"]
    assert web.post(JOINT, json=restricted).status_code == 422
    blocked = trial("blocked", depth="30")
    assert blocked["failed"] == ["depth"] and blocked["state"] == "fail"
    assert blocked["proof"]["positions"][0]["floor"]["status"] == "interference"
    good = trial("pass")
    assert good["state"] == "pass" and not good["unproven"] and not good["failed"]
    assert good["layout"]["range"] == [33.42, 34.17] and good["layout"]["fit"] == 0.045
    assert good["layout"]["web"]["base"] == 1.17
    assert good["proof"]["protected"] == 85.6
    assert all(s["floor"]["gap"] == 4 for s in good["proof"]["positions"])
    assert [r["code"] for r in good["proof"]["rays"]] == ["P01", "P02"]
    assert all(c["safe"] for c in good["proof"]["certificates"].values())
    loose = trial("loose", radial="0.05")
    assert (
        loose["state"] == "fail" and loose["failed"] == ["fit"] and loose["layout"]["fit"] == -0.015
    )
    angle = trial("angle", turn="1.2")
    assert angle["state"] == "review" and angle["unproven"] == ["turn"]
    edit = trial("edit", axis="33.8", pitch="20")
    assert edit["state"] == "pass" and edit["layout"]["span"] == 26
    assert good["proof"]["through"] != edit["proof"]["through"]
    for case in (angle, blocked, loose):
        assert web.post(JOINT + "/export", json=pack(case)).status_code == 422
    assert web.post(JOINT, json={**good["request"], "confirmed": False}).status_code == 422
    assert (
        web.post(JOINT, json={**good["request"], "preview": restricted["preview"]}).status_code
        == 409
    )
    _, wrong = form("wrong", parent={**original, "receipt": "f" * 64})
    assert web.post(JOINT, json=wrong).status_code == 409
    for patch in [
        {"authority": ""},
        {"access": "  "},
        {"process": ""},
        {"hardware": ""},
        {"instruction": "随便改孔"},
        {"radial": "-0.1"},
        {"pitch": "22.001"},
    ]:
        assert (
            web.post(
                JOINT + "/preview", json={"x": 28, "basis": {**basis(original), **patch}}
            ).status_code
            == 422
        )
    assert (
        web.post(JOINT + "/export", json={**pack(good), "receipt": angle["receipt"]}).status_code
        == 409
    )
    raw = hit("export", "/export", json=pack(good)).content
    with ZipFile(BytesIO(raw)) as z:
        assert len(z.namelist()) == 9 and z.testzip() is None
        assert json.loads(z.read("review.json")) == {k: v for k, v in good.items() if k != "head"}
    again = hit("reopen", "/reopen", content=raw).json()
    again.pop("meshes")
    assert again == good
    for wrong in (raw + b"x", prior):
        assert web.post(JOINT + "/reopen", content=wrong).status_code == 409
    assert web.post(CHAIN + "/reopen", content=raw).status_code == 409
    assert web.post(CARRIER + "/reopen", content=raw).status_code == 409
    assert web.post(JOINT + "/reopen", content=b"0" * (2 * 1024 * 1024 + 1)).status_code == 413
    assert before == [web.get(k).json() for k in keys]
    if d := os.getenv("CAD_SCREENSHOTS"):
        out = Path(d)
        out.mkdir(exist_ok=True, parents=True)
        (out / "joint-v022.zip").write_bytes(raw)
        for name, result in [("cases", cases), ("timing", timing)]:
            (out / f"joint-{name}.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
