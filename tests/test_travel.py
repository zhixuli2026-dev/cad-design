"""Real STEP studies of a seated-stage, straight on-machine adjustment."""

import json
import math
import os
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = "/api/projects/support"
SOLVE = ROOT + "/incoming/adjust"
ARCHIVE = ROOT + "/incoming/reviews"


def test_travel(web, saved_pair):
    initial = web.get(ROOT).raise_for_status().json()
    tasks = web.get(ROOT + "/tasks").json()
    a = saved_pair(web, "outer", "A 外侧薄耳")
    b = saved_pair(web, "bridge", "B 内侧薄耳")
    c = saved_pair(web, "tab", "C 原位挡块", x=19, z=88)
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
    args = {
        **base(a, b),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "direction": "+X",
        "step": "40",
        "limit": "40",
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

    cross = study("cross")
    assert cross["recommended"] is None and cross["terminalRecommended"] == 1
    first, last = cross["options"]
    assert first["travel"]["status"] == "stationary" and last["terminal"]
    hit = last["travel"]
    assert hit["id"] == "neighbor-0" and hit["where"] == "inside"
    assert hit["at"] == 20 and hit["start"] == 13
    assert hit["finish"] == pytest.approx(math.hypot(9.5, 3))
    assert hit["shift"] == [-20, 0, 0] and hit["witness"]["volume"] == 48
    assert hit["witness"]["zone"] == pytest.approx([44, -3, 88, 46, 3, 92], abs=1e-5)
    assert all(r["status"] == "pass" for r in hit["checks"] if r["id"] != "neighbor-0")
    quarter = study("quarter", limit="80", step="80")
    assert quarter["options"][-1]["travel"]["at"] == 20
    checked = study("probe", manual="6")
    assert checked["recommended"] == 1 and checked["options"][1]["travel"]["status"] == "pass"
    assert checked["options"][1]["offset"] == 6
    assert checked["options"][2]["travel"] == hit
    start = study(
        "start",
        neighbors=guard(c),
        limit="2.5",
        step="0.5",
        manual="2.25",
        deviation=dev,
        permission="布置许可 M02",
    )
    assert start["recommended"] is None and start["terminalRecommended"] == 5
    blocked = start["options"][5]
    assert blocked["deviation"]["status"] == "pass" and blocked["terminal"]
    assert blocked["travel"]["where"] == "start" and blocked["travel"]["at"] == 0
    assert blocked["travel"]["witness"]["volume"] == 24
    assert start["options"][6]["deviation"]["status"] == "outside"
    finish = study("finish", limit="12", travel={**travel, "clearance": "1.2"})
    tight = finish["options"][1]
    assert tight["terminal"] and tight["travel"]["where"] == "finish"
    assert tight["travel"]["deficit"] == pytest.approx(0.2)
    review = study("threshold", limit="12")
    edge = review["options"][1]["travel"]
    assert edge["status"] == "review" and edge["gap"] == 1 and edge["unresolved"]
    assert review["recommended"] is None
    rounded = study("rounded", limit="12", travel={**travel, "clearance": "1.0000001"})
    assert rounded["options"][1]["travel"]["status"] == "fail"
    single = study("single", neighbors=[], limit="2.5", step="0.5", deviation=dev)
    assert single["recommended"] == 4 and single["options"][4]["travel"]["status"] == "pass"
    assert len(single["options"][4]["travel"]["checks"]) == 3
    backward = study("reverse", **base(b, a), direction="-X", limit="1.5", neighbors=[])
    r = backward["options"][1]["travel"]
    assert r["status"] == "pass" and r["id"] == "site-shaft"
    assert r["shift"] == [1.5 - r["at"], 0, 0] and backward["recommended"] == 1
    assert backward["terminalRecommended"] == 0
    bare = study("old", travel=None)
    assert bare["recommended"] == 1 and "travel" not in bare["request"]
    assert "terminal" not in bare["options"][-1]
    assert len({p["receipt"] for p in cases.values()}) == len(cases)

    for diff in (
        {"confirmed": False},
        {"confirmed": 1},
        {"source": " "},
        {"stage": "empty"},
        {"stage": "moving"},
        {"clearance": "0"},
        {"clearance": "1e-3"},
        {"clearance": "-1"},
        {"clearance": "100.0000001"},
        {"ignore": "shaft"},
        {"at": 6},
    ):
        assert web.post(SOLVE, json={**args, "travel": {**travel, **diff}}).status_code == 422

    def save(plan, index, **changes):
        body = {
            "operation": str(uuid4()),
            "request": plan["request"],
            "receipt": plan["receipt"],
            "selected": index,
            "confirmed": True,
            "title": "B 现场调节",
            **changes,
        }
        return web.post(SOLVE + "/save", json=body)

    for bad, index in (
        (cross, 1),
        (start, 5),
        (finish, 1),
        (review, 1),
        (checked, 2),
        (checked, 0),
    ):
        assert save(bad, index).status_code == 422
    for changed in (
        {"travel": None},
        {"travel": {**travel, "source": "调节工序 S07"}},
        {"travel": {**travel, "clearance": "0.5"}},
        {"manual": "5"},
    ):
        assert save(checked, 1, request={**checked["request"], **changed}).status_code == 409
    assert save(checked, 1, receipt=bare["receipt"]).status_code == 409
    stale = {**args, "basis": "0" * 64}
    assert web.post(SOLVE, json=stale).status_code == 409
    assert web.get(ARCHIVE).json() == original
    operation = str(uuid4())
    item = save(checked, 1, operation=operation).raise_for_status().json()["item"]
    assert (
        item["placement"]["x"] == 31
        and item["adjustment"]["travel"] == checked["options"][1]["travel"]
    )
    assert save(checked, 1, operation=operation).raise_for_status().json()["replayed"]
    assert save(single, 4, operation=operation).status_code == 409
    alone = save(single, 4).raise_for_status().json()["item"]
    reversed_item = save(backward, 1).raise_for_status().json()["item"]
    for saved in (item, alone, reversed_item):
        assert (
            web.get(ARCHIVE + "/" + saved["ref"]["id"]).raise_for_status().json()["item"] == saved
        )
    assert web.get(ARCHIVE).json()["items"][3:] == original["items"]
    assert web.get(ROOT).json() == initial and web.get(ROOT + "/tasks").json() == tasks
    if out := os.getenv("CAD_SCREENSHOTS"):
        path = Path(out) / "travel-cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {"cases": cases, "saved": [item, alone, reversed_item]},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
