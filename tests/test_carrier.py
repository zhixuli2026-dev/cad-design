"""Carrier delivery and protected rebuild in a disposable project."""

import json
import os
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

ROOT = "/api/projects/support"
SOLVE = ROOT + "/incoming/adjust"
ARCHIVE = ROOT + "/incoming/reviews"


CARRIER = ROOT + "/incoming/carrier"


def setup_head(web, saved_pair, *, full=False):
    web.get(ROOT).raise_for_status()
    a = saved_pair(web, "outer", "A 外侧薄耳")
    b = saved_pair(web, "bridge", "B 内侧薄耳")
    h = saved_pair(web, "tab", "H 途中挡块", x=45, z=88)

    def base(old, new):
        pair = {
            "before": old["ref"],
            "after": new["ref"],
            "reference": "before",
            "base": 1,
            "sameDatum": True,
        }
        cmp = web.post(ROOT + "/incoming/compare", json=pair).raise_for_status().json()
        return {"basis": cmp["result"]["basis"], "comparison": pair}

    def guard(card):
        return [{"ref": card["ref"], "confirmed": True, "clearance": "1", "source": "邻件边界 K03"}]

    travel = {"stage": "seated", "source": "调节工序 S06", "clearance": "1", "confirmed": True}
    dev = {
        "datum": "安装面 A",
        "axis": "+X",
        "low": "-0.2",
        "high": "+0.2",
        "scope": "actual",
        "source": "装配规范 P04",
        "confirmed": True,
    }
    sight = {
        "target": "seated-od",
        "x": "0",
        "y": "6",
        "z": "3",
        "axis": "+Y",
        "yLow": "-2",
        "yHigh": "2",
        "near": "3",
        "far": "7",
        "source": "检测方案 Q08",
        "confirmed": True,
    }
    args = {
        **base(a, b),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "direction": "+X",
        "step": "2",
        "limit": "4",
        "permission": "布置许可 M03",
        "authorized": True,
        "neighbors": guard(h),
        "travel": travel,
    }
    one = {"code": "P01", "revision": "R1", "owner": "A", "sight": sight}
    two = {
        "code": "P02",
        "revision": "R2",
        "owner": "either",
        "sight": {
            **sight,
            "x": "2",
            "yLow": "1",
            "yHigh": "3",
            "near": "6",
            "far": "10",
            "source": "检测方案 Q09",
        },
    }
    together = {"mode": "same", "source": "分工纪要 M12", "confirmed": True, "tasks": [one, two]}
    split = {**together, "mode": "split", "tasks": [one, {**two, "owner": "B"}]}

    def record(title, index, **changes):
        p = web.post(SOLVE, json={**args, **changes}).raise_for_status().json()
        data = {
            "request": p["request"],
            "receipt": p["receipt"],
            "operation": str(uuid4()),
            "confirmed": True,
            "title": title,
            "selected": index,
        }
        return web.post(SOLVE + "/save", json=data).raise_for_status().json()["item"]

    selected = record("B 双测点 M12", 2, manual="3", inspection=together)
    if not full:
        return selected
    return [
        selected,
        record("B 分工", 2, inspection=split),
        record("B 单点", 2, sight=sight, manual="3", deviation=dev),
        b,
    ]


def conditions(item):
    return {
        "review": item["ref"],
        "station": "A",
        "headSource": "检测头接口 H12",
        "baseSource": "支架布置 F03",
        "interface": "rear-x-5",
        "pad": "base-top-30",
        "joint": "face-pad",
        "outside": "40",
        "bearing": "5",
        "wall": "6",
        "toe": "3",
        "confirmed": True,
    }


def test_carrier(web, saved_pair):
    a, b, c, d = setup_head(web, saved_pair, full=True)
    urls = (ROOT, ARCHIVE, ROOT + "/tasks")
    before = [web.get(url).json() for url in urls]
    req = conditions(a)
    cases = {}

    def trial(name, **patch):
        response = web.post(CARRIER, json={**req, **patch})
        assert response.status_code == 200, response.text[:360]
        data = response.json()
        assert data.pop("mesh")["faces"]
        cases[name] = data
        return data

    def package(test, **patch):
        return web.post(
            CARRIER + "/export",
            json={"request": test["request"], "receipt": test["receipt"], **patch},
        )

    good = trial("base")
    g = good["geometry"]
    assert g["issues"] == [] and good["nominal"]
    assert g["bounds"] == [31, -8, 30, 40, 8, 76] and g["areas"] == {"head": 172.365046, "base": 80}
    assert g["contacts"]["seat"]["gap"] == 1 and g["segments"][0]["gap"] == 18
    assert [r["code"] for r in g["rays"]] == ["P01", "P02"]
    assert all(r["channel"]["gap"] == pytest.approx(12) for r in g["rays"])
    loss = trial("collision", toe="6")
    assert loss["geometry"]["contacts"]["seat"]["volume"] == 192
    assert loss["geometry"]["issues"] == ["seat"] and not loss["nominal"]
    assert package(loss).status_code == 422
    assert trial("bearing", toe="2")["geometry"]["issues"] == ["bearing"]
    assert trial("outside", wall="7")["geometry"]["issues"] == ["outside"]
    assert trial("touch", toe="4")["geometry"]["contacts"]["seat"]["status"] == "contact"
    assert trial("tight", toe="3.01")["geometry"]["issues"] == ["seat"]
    assert trial("gap", toe="3.1")["geometry"]["issues"] == ["seat"]
    slim = trial("slim", wall="5")
    assert slim["nominal"] and slim["geometry"]["bore"] == [34, -2.5, 64.5, 39, 2.5, 69.5]
    assert package(slim, receipt=good["receipt"]).status_code == 409
    fractional = trial("fractional", wall="4.1", toe="2.8", bearing="4.8")
    assert fractional["nominal"] and fractional["geometry"]["areas"]["base"] == 76.8
    assert trial("signed", review=c["ref"], station="single")["nominal"]
    aa = trial("split_a", review=b["ref"], toe="2")
    bb = trial("split_b", review=b["ref"], station="B", toe="4", wall="5")
    assert aa["pose"]["x"] == 27 and bb["pose"]["x"] == 29
    assert aa["nominal"] and bb["nominal"]
    assert [[r["code"] for r in t["geometry"]["rays"]] for t in (aa, bb)] == [["P01"], ["P02"]]
    for change in (
        {"confirmed": False},
        {"confirmed": 1},
        {"headSource": " "},
        {"baseSource": " "},
        {"interface": "left"},
        {"joint": "invented"},
        {"pad": "any"},
        {"wall": "0"},
        {"wall": "8.01"},
        {"toe": "0.999"},
        {"bearing": "0"},
        {"outside": "50"},
        {"foo": "bar"},
        {"station": "B"},
        {"review": d["ref"]},
    ):
        resp = web.post(CARRIER, json={**req, **change})
        assert resp.status_code == 422, (change, resp.text[:80])
    assert (
        web.post(CARRIER, json={**req, "review": {**a["ref"], "seal": "0" * 64}}).status_code == 409
    )
    zipfile = package(good).raise_for_status().content
    with ZipFile(BytesIO(zipfile)) as z:
        assert z.testzip() is None
        assert set(z.namelist()) == {
            "seed.json",
            "carrier.sc",
            "carrier.step",
            "review.json",
            "manifest.json",
        }
        assert json.loads(z.read("review.json")) == {k: v for k, v in good.items() if k != "head"}
    resp = web.post(CARRIER + "/reopen", content=zipfile).raise_for_status().json()
    resp.pop("mesh")
    assert resp == good
    assert web.post(CARRIER + "/reopen", content=zipfile + b"!").status_code == 409
    assert web.post(CARRIER + "/reopen", content=b"x" * (2 * 1024 * 1024 + 1)).status_code == 413
    assert [web.get(url).json() for url in urls] == before
    if out := os.getenv("CAD_SCREENSHOTS"):
        path = Path(out)
        path.mkdir(parents=True, exist_ok=True)
        (path / "carrier-cases.json").write_text(
            json.dumps(cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        (path / "carrier-v020.zip").write_bytes(zipfile)
