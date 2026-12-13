"""Constrained proposals stay attached to the reviewed component and engineering intent."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from server import adjust
from server.projects import Conflict

ROOT = "/api/projects/support"
REVIEWS = ROOT + "/incoming/reviews"
SOLVE = ROOT + "/incoming/adjust"
SAVE = SOLVE + "/save"


def test_adjustment(web, saved_pair, monkeypatch):
    current = web.get(ROOT).raise_for_status().json()
    tasks = web.get(ROOT + "/tasks").json()
    old = saved_pair(web, "outer", "A 外侧薄耳")
    new = saved_pair(web, "bridge", "B 内侧薄耳")

    def request(left, right):
        pair = {
            "base": 1,
            "before": left["ref"],
            "after": right["ref"],
            "sameDatum": True,
            "reference": "before",
        }
        data = web.post(ROOT + "/incoming/compare", json=pair).raise_for_status().json()
        return {
            "comparison": pair,
            "basis": data["result"]["basis"],
            "instruction": "取轴至少留 1 mm，看看能怎么避让",
            "source": "工位任务 T01",
            "permission": "布置确认 M02",
            "direction": "+X",
            "limit": "1.5",
            "step": "0.5",
            "authorized": True,
        }

    req = request(old, new)
    pair = req["comparison"]
    before = web.get(REVIEWS).json()
    for update, status in (
        ({"authorized": False}, 422),
        ({"authorized": 1}, 422),
        ({"permission": " "}, 422),
        ({"instruction": "保留测量基准，取轴至少留 1 mm"}, 422),
        ({"instruction": "取轴至少留 1 或 2 mm"}, 422),
        ({"instruction": "不允许移动"}, 422),
        ({"direction": "X"}, 422),
        ({"step": "0.1"}, 422),
        ({"limit": "NaN"}, 422),
        ({"manual": "1.5000001"}, 422),
        ({"x": 26}, 422),
        ({"source": ""}, 422),
        ({"basis": "0" * 64}, 409),
        ({"comparison": {**pair, "base": 2}}, 409),
        ({"comparison": {**pair, "sameDatum": False}}, 422),
        ({"comparison": {**pair, "before": {**pair["before"], "seal": "0" * 64}}}, 409),
        ({"comparison": {**pair, "reference": "after"}}, 409),
    ):
        assert web.post(SOLVE, json={**req, **update}).status_code == status
    records = []

    def trial(payload, **edits):
        response = web.post(SOLVE, json={**payload, **edits})
        assert response.status_code == 200, response.text[:220]
        data = response.json()
        assert all("mesh" not in r["report"] for r in data["options"])
        assert len(data["receipt"]) == 64 and data["target"] == 1
        records.append(data)
        return data

    one = trial(req)
    zero, touch, short, ok = one["options"]
    assert one["recommended"] == 3 and ok["minimum"] == 1 and ok["eligible"]
    assert zero["issues"] == ["leg-0"] and zero["report"]["segments"][0]["volume"] == 8
    assert touch["report"]["segments"][0]["status"] == "contact"
    assert short["minimum"] == 0.5 and not short["eligible"]
    assert all(p["status"] == "separate" for p in zero["report"]["samples"])
    assert trial(req, limit="1.3")["recommended"] is None
    manual = trial(req, limit="2", step="1", manual="1.4999996")
    rounded = manual["options"][2]
    assert rounded["report"]["segments"][0]["gap"] == 1 and rounded["minimum"] < 1
    assert not rounded["eligible"] and manual["recommended"] == 3
    refined = trial(req, limit="2", step="1", manual="1.5")
    assert refined["recommended"] == 2 and refined["options"][3]["eligible"]
    assert trial(req, direction="-X", step="1.5")["recommended"] is None
    reverse = trial(request(new, old), step="1")
    assert reverse["recommended"] == 0
    assert web.get(REVIEWS).json() == before

    keep = {
        "request": req,
        "receipt": one["receipt"],
        "operation": str(uuid4()),
        "confirmed": True,
        "selected": 3,
        "title": "B 让位试算",
    }
    for patch, status in (
        ({"confirmed": False}, 422),
        ({"selected": 0}, 422),
        ({"selected": 2}, 422),
        ({"receipt": "0" * 64}, 409),
        ({"request": {**req, "limit": "2"}}, 409),
    ):
        assert web.post(SAVE, json={**keep, **patch}).status_code == status
    assert web.get(REVIEWS).json() == before
    created = web.post(SAVE, json=keep).raise_for_status().json()
    assert not created["replayed"]
    item = created["item"]
    assert item["placement"] == ok["pose"] and item["parent"] == new["ref"]
    assert item["proof"] == ok["proof"] and item["adjustment"]["offset"] == 1.5
    assert web.post(SAVE, json=keep).raise_for_status().json() == {**created, "replayed": True}
    assert web.post(SAVE, json={**keep, "title": "另一项"}).status_code == 409
    opened = web.get(REVIEWS + "/" + item["ref"]["id"]).raise_for_status().json()
    assert opened["item"] == item and opened["comparison"]["item"] == new
    assert opened["report"]["segments"][0]["gap"] == 1
    assert len(web.get(REVIEWS).json()["items"]) == 3

    other = saved_pair(web, "bridge", "B2 偏置", x=27)
    assert web.post(SOLVE, json=request(old, other)).status_code == 409
    # New part already touches the seat at its low mounting height. A clear
    # sweep alone is insufficient even after translating the lug away.
    low = saved_pair(web, "bridge", "B3 低位", z=36)
    low_old = saved_pair(web, "outer", "A3 低位", z=36)
    stopped = trial(request(low_old, low), limit="2", step="2")
    assert stopped["recommended"] is None
    assert stopped["options"][1]["minimum"] >= 1 and "site-seat" in stopped["options"][1]["issues"]
    with monkeypatch.context() as patch:

        def late(*args, **kwargs):
            from server.support import Supports

            def changed(*args):
                raise Conflict("工程已更新")

            patch.setattr(Supports, "_head", staticmethod(changed))
            return one

        patch.setattr(adjust, "inspect_part", late)
        assert web.post(SOLVE, json=req).status_code == 409
    assert web.get(ROOT).json() == current and web.get(ROOT + "/tasks").json() == tasks
    if dest := os.getenv("CAD_SCREENSHOTS"):
        path = Path(dest) / "adjust-cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"trials": records, "saved": item}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )


@pytest.mark.parametrize("axis", ["+X", "-X", "+Y", "-Y", "+Z", "-Z"])
def test_only_one_axis(axis):
    from decimal import Decimal

    p = {"x": 25.0, "y": 0.0, "z": 60.0, "rz": 90.0}
    a, b = adjust.proposed_moves(p, axis, [Decimal(0), Decimal("0.2")])
    assert a["pose"] == p
    k = axis[1].lower()
    assert b["pose"] == {**p, k: p[k] + (0.2 if axis[0] == "+" else -0.2)}
