"""Declared measurement line versus mechanical clearance on the same STEP study."""

import json
import math
import os
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = "/api/projects/support"
SOLVE = ROOT + "/incoming/adjust"
ARCHIVE = ROOT + "/incoming/reviews"


def test_sight(web, saved_pair):
    initial = web.get(ROOT).raise_for_status().json()
    tasks = web.get(ROOT + "/tasks").json()
    a = saved_pair(web, "outer", "A 外侧薄耳")
    b = saved_pair(web, "bridge", "B 内侧薄耳")
    c = saved_pair(web, "tab", "C 遮挡片", x=19, z=60)
    h = saved_pair(web, "tab", "H 途中挡块", x=45, z=88)
    original = web.get(ARCHIVE).json()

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
        "sight": sight,
        **base(a, b),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "direction": "+X",
        "step": "6",
        "limit": "6",
        "permission": "布置许可 M03",
        "authorized": True,
        "neighbors": guard(h),
        "travel": travel,
    }
    cases = {}

    def study(name, **changes):
        response = web.post(SOLVE, json={**args, **changes})
        assert response.status_code == 200, response.text[:360]
        result = response.json()
        result.pop("neighborMeshes", None)
        cases[name] = result
        return result

    z = 40.47 + 16 / math.sin(math.radians(55))
    xhit = math.sqrt(16**2 - (63 - z) ** 2)

    def proof(p, i=1):
        return p["options"][i]["sight"]

    def sample(p, i=1):
        s = proof(p, i)
        return s["samples"][s["selected"]]

    cross = study("lost")
    first, last = cross["options"]
    assert not first["mechanical"] and proof(cross, 0)["status"] == "pass"
    assert last["mechanical"] and last["travel"]["status"] == "pass" and last["terminal"]
    assert cross["mechanicalRecommended"] == 1 and cross["recommended"] is None
    assert sample(cross)["reason"] == "long"
    assert sample(cross)["deficit"] == pytest.approx(25 - xhit - 7)
    assert sample(cross)["end"] == pytest.approx([xhit, 0, 63])
    checked = study("probe", manual="3")
    assert checked["recommended"] == 1 and checked["options"][1]["offset"] == 3
    assert proof(checked)["proof"] == "nominal" and proof(checked)["direction"] == [-1, 0, 0]
    assert sample(checked)["distance"] == pytest.approx(22 - xhit)
    assert all(c["status"] == "clear" for c in sample(checked)["channels"])
    assert len(sample(checked)["channels"]) == 4

    signed = study("signed", manual="3", deviation=dev)
    assert signed["recommended"] == 1 and proof(signed)["proof"] == "nested"
    assert [r["distance"] for r in proof(signed)["samples"]] == pytest.approx(
        [22 - xhit, 21.8 - xhit, 22.2 - xhit]
    )
    assert sample(signed)["at"] == 0.2
    trim = study("far", manual="3", deviation=dev, sight={**sight, "far": "6.4"})
    assert trim["recommended"] is None and trim["options"][1]["mechanical"]
    assert proof(trim)["samples"][0]["status"] == "pass" and sample(trim)["reason"] == "long"
    assert sample(trim)["at"] == 0.2 and sample(trim)["shift"] == [0.2, 0, 0]

    blocked = study("screen", limit="3", travel=None, neighbors=guard(c))
    assert blocked["options"][1]["mechanical"] and blocked["recommended"] is None
    obstacle = sample(blocked)["block"]
    assert obstacle["id"] == "neighbor-0" and obstacle["point"] == pytest.approx([20, 0, 63])
    reverse = study("away", limit="3", sight={**sight, "axis": "-Y"})
    assert sample(reverse)["reason"] == "away" and "distance" not in sample(reverse)
    for label, change, reason in (
        ("parallel", {"axis": "+X"}, "parallel"),
        ("band", {"yLow": "1", "yHigh": "3"}, "below"),
        ("edge", {"yLow": "0"}, "edge"),
        ("self", {"y": "-6"}, "blocked"),
        ("close", {"near": "6.5"}, "short"),
    ):
        p = study(label, limit="3", sight={**sight, **change})
        assert p["recommended"] is None and sample(p)["reason"] == reason
        if label == "self":
            assert sample(p)["block"]["id"] == "head"
        if label == "edge":
            assert proof(p)["status"] == "review"

    transverse = study(
        "lateral",
        **base(b, a),
        direction="+Y",
        neighbors=[],
        limit="3",
        sight={**sight, "yLow": "-5", "yHigh": "5"},
        deviation={**dev, "axis": "+Y", "scope": "nominal"},
    )
    assert transverse["options"][1]["mechanical"] and transverse["recommended"] is None
    assert all(s["status"] == "pass" for s in proof(transverse)["samples"])
    assert proof(transverse)["reason"] == "unproven"
    alone = study("alone", manual="3", neighbors=[], travel=None)
    assert alone["recommended"] == 1
    old = study("old", sight=None)
    assert old["recommended"] == 1 and "mechanicalRecommended" not in old
    assert "sight" not in old["request"] and "sight" not in old["options"][1]
    assert len({p["receipt"] for p in cases.values()}) == len(cases)
    for diff in (
        {"confirmed": False},
        {"confirmed": 1},
        {"source": " "},
        {"target": "other"},
        {"x": "nan"},
        {"y": "1e-1"},
        {"axis": "X"},
        {"near": "0"},
        {"far": "2"},
        {"far": "100.1"},
        {"near": "7"},
        {"yLow": "-37"},
        {"yHigh": "37"},
        {"yLow": "2"},
        {"z": "7"},
        {"x": "15"},
        {"ignore": "shaft"},
    ):
        r = web.post(SOLVE, json={**args, "sight": {**sight, **diff}})
        assert r.status_code == 422, (diff, r.status_code, r.text[:120])

    def save(plan, index, **changes):
        body = {
            "operation": str(uuid4()),
            "request": plan["request"],
            "receipt": plan["receipt"],
            "selected": index,
            "confirmed": True,
            "title": "B 测量点 Q08",
            **changes,
        }
        return web.post(SOLVE + "/save", json=body)

    for p in (cross, blocked, reverse, transverse, trim, cases["edge"]):
        assert save(p, 1).status_code == 422
    for diff in (
        {"sight": None},
        {"sight": {**sight, "source": "检测方案 Q09"}},
        {"sight": {**sight, "far": "8"}},
        {"sight": {**sight, "z": "2"}},
    ):
        assert save(checked, 1, request={**checked["request"], **diff}).status_code == 409
    assert save(checked, 1, receipt=old["receipt"]).status_code == 409
    assert web.post(SOLVE, json={**args, "basis": "0" * 64}).status_code == 409
    assert web.get(ARCHIVE).json() == original
    operation = str(uuid4())
    item = save(signed, 1, operation=operation).raise_for_status().json()["item"]
    assert item["placement"]["x"] == 28 and item["adjustment"]["sight"] == proof(signed)
    assert save(signed, 1, operation=operation).raise_for_status().json()["replayed"]
    assert save(checked, 1, operation=operation).status_code == 409
    single = save(alone, 1).raise_for_status().json()["item"]
    for saved in (item, single):
        assert (
            web.get(ARCHIVE + "/" + saved["ref"]["id"]).raise_for_status().json()["item"] == saved
        )
    assert web.get(ARCHIVE).json()["items"][2:] == original["items"]
    assert web.get(ROOT).json() == initial and web.get(ROOT + "/tasks").json() == tasks
    if out := os.getenv("CAD_SCREENSHOTS"):
        path = Path(out) / "sight-cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {"cases": cases, "saved": [item, single]},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
