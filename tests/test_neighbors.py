"""Use one immutable external neighbor in an adjustment and reopen its evidence."""

import json
import os
from pathlib import Path
from uuid import uuid4

from server import adjust
from server.projects import Conflict
from server.storage import ObjectStore

ROOT = "/api/projects/support"
SOLVE = ROOT + "/incoming/adjust"
ARCHIVE = ROOT + "/incoming/reviews"


def test_neighbors(web, saved_pair, monkeypatch):
    initial = web.get(ROOT).raise_for_status().json()
    tasks = web.get(ROOT + "/tasks").json()
    old = saved_pair(web, "outer", "A 外侧薄耳")
    new = saved_pair(web, "bridge", "B 内侧薄耳")
    tab = saved_pair(web, "tab", "C 固定挡块", x=19, z=88)
    same = saved_pair(web, "bridge", "D 同件异位", x=43)
    close = saved_pair(web, "bridge", "E 近侧邻件", x=42)
    gauge = saved_pair(web, "gauge", "F 孔内量销", x=25, z=67)
    prior = saved_pair(web, "bridge", "G 原有挡轴", x=25, y=18)
    pair = {
        "before": old["ref"],
        "after": new["ref"],
        "reference": "after",
        "base": 1,
        "sameDatum": True,
    }
    checked = web.post(ROOT + "/incoming/compare", json=pair).raise_for_status().json()
    req = {
        "basis": checked["result"]["basis"],
        "comparison": pair,
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "permission": "布置许可 M02",
        "direction": "+X",
        "limit": "2",
        "step": "0.5",
        "authorized": True,
    }
    cards = web.get(ARCHIVE).json()

    def guard(card, clearance="1"):
        return {
            "ref": card["ref"],
            "clearance": clearance,
            "source": "邻件边界 K03",
            "confirmed": True,
        }

    plans = []

    def run(card=None, clearance="1"):
        response = web.post(
            SOLVE, json={**req, "neighbors": [guard(card, clearance)] if card else []}
        )
        assert response.status_code == 200, response.text[:220]
        result = response.json()
        if card:
            (mesh,) = result.pop("neighborMeshes")
            assert mesh["faces"] and mesh["edges"]
            (context,) = result["neighbors"]
            assert context["item"]["ref"] == card["ref"] and context["proof"] == card["proof"]
            assert context["report"]["matrix"][3] == card["placement"]["x"]
            assert result["withoutNeighbors"] == 3
            assert all(row["neighbors"][0]["id"] == card["ref"]["id"] for row in result["options"])
        plans.append(result)
        return result

    baseline = run()
    assert baseline["recommended"] == 3 and "neighbors" not in baseline["request"]
    moved = run(tab)
    assert moved["recommended"] == 4 and not moved["neighbors"][0]["issues"]
    checks = [r["neighbors"][0] for r in moved["options"]]
    assert checks[0]["volume"] == 24 and checks[0]["zone"] == [19, -3, 88, 20, 3, 92]
    assert checks[2]["status"] == "contact" and checks[3]["gap"] == 0.5
    assert checks[4]["gap"] == 1 and checks[4]["passed"]
    assert moved["options"][3]["issues"] == ["neighbor-0"]
    assert sum(r["eligible"] for r in moved["options"]) == 1
    duplicate = run(same)
    assert duplicate["recommended"] == 3
    assert duplicate["neighbors"][0]["report"]["sha256"] == new["placement"]["sha256"]
    assert duplicate["options"][-1]["neighbors"][0]["gap"] == 0.5
    none = run(close)
    assert none["recommended"] is None
    assert none["options"][-1]["neighbors"][0]["volume"] == 8
    pin = run(gauge, "0.9")
    assert pin["recommended"] == 3, (
        pin["neighbors"][0]["issues"],
        [p["neighbors"] for p in pin["options"]],
    )
    assert all(
        r["neighbors"][0]["boxOverlap"]
        and r["neighbors"][0]["gap"] == 1
        and r["neighbors"][0]["passed"]
        for r in pin["options"]
    )
    assert run(tab, "1.0000001")["recommended"] is None
    blocked = run(prior)
    assert blocked["recommended"] is None and blocked["neighbors"][0]["issues"] == ["leg-0"]
    assert all("fixed-0" in r["issues"] and r["neighbors"][0]["passed"] for r in blocked["options"])
    boundary = run(gauge)
    for row in boundary["options"]:
        pair = row["neighbors"][0]
        assert pair["gap"] == 1
        assert pair["passed"] == (pair["exactGap"] >= 1)
    assert len({p["receipt"] for p in plans}) == len(plans)
    valid = guard(tab)
    for guards, status in (
        ([guard(old)], 422),
        ([guard(new)], 422),
        ([valid, guard(close)], 422),
        ([{**valid, "confirmed": False}], 422),
        ([{**valid, "confirmed": 1}], 422),
        ([{**valid, "source": " "}], 422),
        ([{**valid, "clearance": "-1"}], 422),
        ([{**valid, "x": 29}], 422),
        ([{**valid, "ref": {**tab["ref"], "seal": "a" * 64}}], 409),
    ):
        assert web.post(SOLVE, json={**req, "neighbors": guards}).status_code == status
    with monkeypatch.context() as patch:
        read = ObjectStore.read_review

        def missing(self, project, identity, entry, limit):
            if str(identity) == tab["ref"]["id"]:
                entry = {**entry, "version": str(uuid4())}
            return read(self, project, identity, entry, limit)

        patch.setattr(ObjectStore, "read_review", missing)
        assert web.post(SOLVE, json=moved["request"]).status_code == 503
    with monkeypatch.context() as patch:

        def late(*args, **kwargs):
            def stale(*args):
                raise Conflict("固定邻件已失效")

            patch.setattr(adjust, "context", stale)
            return {**moved, "neighborMeshes": [{}]}

        patch.setattr(adjust, "inspect_part", late)
        assert web.post(SOLVE, json=moved["request"]).status_code == 409
    assert web.get(ARCHIVE).json() == cards
    keep = {
        "request": moved["request"],
        "receipt": moved["receipt"],
        "selected": 4,
        "operation": str(uuid4()),
        "title": "B 避让固定挡块",
        "confirmed": True,
    }
    assert web.post(SOLVE + "/save", json={**keep, "selected": 3}).status_code == 422
    assert (
        web.post(SOLVE + "/save", json={**keep, "request": baseline["request"]}).status_code == 409
    )
    item = web.post(SOLVE + "/save", json=keep).raise_for_status().json()["item"]
    assert web.post(SOLVE + "/save", json=keep).raise_for_status().json()["replayed"]
    assert item["placement"]["x"] == 27 and item["adjustment"]["pairs"] == [checks[4]]
    url = ARCHIVE + "/" + item["ref"]["id"]
    opened = web.get(url).raise_for_status().json()
    assert opened["item"] == item and opened["neighborMeshes"][0]["faces"]
    with monkeypatch.context() as patch:
        patch.setattr(ObjectStore, "read_review", missing)
        assert web.get(url).status_code == 503
    assert web.get(ROOT).json() == initial and web.get(ROOT + "/tasks").json() == tasks
    assert web.get(ARCHIVE).json()["items"][1:] == cards["items"]
    if dest := os.getenv("CAD_SCREENSHOTS"):
        path = Path(dest) / "neighbor-cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"trials": plans, "saved": item}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
