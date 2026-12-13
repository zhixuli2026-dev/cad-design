"""Authenticated single-axis installation intervals and their controlling positions."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = "/api/projects/support"
SOLVE = ROOT + "/incoming/adjust"
ARCHIVE = ROOT + "/incoming/reviews"


def test_deviation(web, saved_pair):
    initial = web.get(ROOT).raise_for_status().json()
    tasks = web.get(ROOT + "/tasks").json()
    old = saved_pair(web, "outer", "A 外侧薄耳")
    new = saved_pair(web, "bridge", "B 内侧薄耳")
    tab = saved_pair(web, "tab", "C 固定挡块", x=19, z=88)
    far = saved_pair(web, "tab", "H 中途挡块", x=47, z=88)
    cards = web.get(ARCHIVE).json()

    def base(a, b):
        pair = {
            "before": a["ref"],
            "after": b["ref"],
            "reference": "before",
            "base": 1,
            "sameDatum": True,
        }
        cmp = web.post(ROOT + "/incoming/compare", json=pair).raise_for_status().json()
        return {"basis": cmp["result"]["basis"], "comparison": pair}

    def guard(card):
        return [{"ref": card["ref"], "confirmed": True, "clearance": "1", "source": "邻件边界 K03"}]

    signed = {
        "datum": "安装面 A",
        "axis": "+X",
        "source": "装配规范 P04",
        "low": "-0.2",
        "high": "+0.2",
        "scope": "nominal",
        "confirmed": True,
    }
    args = {
        **base(old, new),
        "instruction": "取轴至少留 1 mm",
        "source": "取轴委托 T01",
        "permission": "布置许可 M02",
        "direction": "+X",
        "limit": "2.5",
        "step": "0.5",
        "authorized": True,
        "neighbors": guard(tab),
        "deviation": signed,
    }
    plans = []

    def run(**diff):
        r = web.post(SOLVE, json={**args, **diff})
        assert r.status_code == 200, r.text[:320]
        p = r.json()
        p.pop("neighborMeshes", None)
        plans.append(p)
        return p

    plan = run()
    assert plan["recommended"] == 5 and plan["nominalRecommended"] == 4
    first, last = plan["options"][-2:]
    assert first["nominal"] and not first["eligible"] and last["eligible"]
    fault = first["deviation"]
    assert fault["id"] == "neighbor-0" and fault["status"] == "fail" and fault["at"] == -0.2
    assert fault["gap"] == pytest.approx(0.8) and fault["deficit"] == pytest.approx(0.2)
    assert fault["witness"]["closest"][0][0] == 20.8
    ok = last["deviation"]
    assert ok["status"] == "pass" and ok["lower"] == pytest.approx(1.299999)
    assert len(ok["checks"]) == 11 and all(c["spans"] for c in ok["checks"])
    actual = run(deviation={**signed, "scope": "actual"})
    assert (
        actual["recommended"] is None and actual["options"][5]["deviation"]["status"] == "outside"
    )
    relaxed = run(limit="3", deviation={**signed, "scope": "actual"})
    assert relaxed["recommended"] == 5 and relaxed["options"][-1]["deviation"]["deficit"] == 0.2
    boundary = run(limit="2.2")
    assert (
        boundary["recommended"] is None
        and boundary["options"][-1]["deviation"]["status"] == "review"
    )
    rounded = run(limit="2.1999999")
    assert (
        rounded["recommended"] is None and rounded["options"][-1]["deviation"]["status"] == "fail"
    )
    cross = run(
        neighbors=guard(far), limit="2", step="2", deviation={**signed, "low": "0", "high": "40"}
    )
    hit = cross["options"][-1]["deviation"]
    assert cross["recommended"] is None and hit["status"] == "fail" and hit["at"] == 20
    assert hit["witness"]["volume"] == 48
    single = run(neighbors=[], limit="2")
    assert single["recommended"] == 4 and single["nominalRecommended"] == 3
    assert single["options"][3]["deviation"]["id"] == "leg-0"
    reverse = run(
        **base(new, old),
        direction="-X",
        neighbors=[],
        limit="1.5",
        deviation={**signed, "low": "-0.1", "high": "0.25", "scope": "actual"},
    )
    assert reverse["recommended"] == 1 and reverse["options"][1]["deviation"]["physical"] == [
        0.25,
        0.6,
    ]
    assert reverse["options"][0]["deviation"]["shift"] == [0.25, 0, 0]
    assert len({p["receipt"] for p in plans}) == len(plans)
    for diff in (
        {"datum": ""},
        {"source": " "},
        {"axis": "+Y"},
        {"axis": "X"},
        {"confirmed": 1},
        {"confirmed": False},
        {"scope": "both"},
        {"low": "0.2"},
        {"high": "-1"},
        {"low": "1e-2"},
        {"high": "0.12345678"},
        {"low": "-101"},
        {"x": 0},
    ):
        assert web.post(SOLVE, json={**args, "deviation": {**signed, **diff}}).status_code == 422
    assert web.get(ARCHIVE).json() == cards
    keep = {
        "request": plan["request"],
        "receipt": plan["receipt"],
        "selected": 5,
        "confirmed": True,
        "operation": str(uuid4()),
        "title": "B 保留安装余量",
    }
    for stale in ({"deviation": {**signed, "source": "装配规范 P05"}}, {"deviation": None}):
        assert (
            web.post(
                SOLVE + "/save", json={**keep, "request": {**plan["request"], **stale}}
            ).status_code
            == 409
        )
    for reject, index in ((plan, 4), (actual, 5), (boundary, 5)):
        assert (
            web.post(
                SOLVE + "/save",
                json={
                    **keep,
                    "request": reject["request"],
                    "receipt": reject["receipt"],
                    "selected": index,
                },
            ).status_code
            == 422
        )
    item = web.post(SOLVE + "/save", json=keep).raise_for_status().json()["item"]
    assert item["adjustment"]["deviation"] == ok and item["placement"]["x"] == 27.5
    assert web.post(SOLVE + "/save", json=keep).raise_for_status().json()["replayed"]
    assert web.get(ARCHIVE + "/" + item["ref"]["id"]).raise_for_status().json()["item"] == item
    single_item = (
        web.post(
            SOLVE + "/save",
            json={
                **keep,
                "operation": str(uuid4()),
                "selected": 4,
                "request": single["request"],
                "receipt": single["receipt"],
            },
        )
        .raise_for_status()
        .json()["item"]
    )
    assert (
        web.get(ARCHIVE + "/" + single_item["ref"]["id"]).raise_for_status().json()["item"]
        == single_item
    )
    assert web.get(ARCHIVE).json()["items"][2:] == cards["items"]
    assert web.get(ROOT).json() == initial and web.get(ROOT + "/tasks").json() == tasks
    if dest := os.getenv("CAD_SCREENSHOTS"):
        path = Path(dest) / "deviation-cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"trials": plans, "saved": item}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
