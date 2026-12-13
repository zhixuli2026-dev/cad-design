"""Multiple duties on the same adjustable head, compared with separate installations."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = "/api/projects/support"
SOLVE = ROOT + "/incoming/adjust"
ARCHIVE = ROOT + "/incoming/reviews"


def test_inspection(web, saved_pair):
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
    cases = {}

    def study(name, **changes):
        response = web.post(SOLVE, json={**args, **changes})
        assert response.status_code == 200, response.text[:360]
        result = response.json()
        result.pop("neighborMeshes", None)
        cases[name] = result
        return result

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
    args["inspection"] = together
    first = study("common")
    assert first["coverage"]["state"] == "disjoint"
    assert [t["passed"] for t in first["coverage"]["tasks"]] == [[1], [2]]
    assert first["recommended"] is None and first["mechanicalRecommended"] == 1
    both = study("probe", manual="3")
    assert both["coverage"]["common"] == [2] and both["recommended"] == 2
    assert both["coverage"]["layouts"] == [{"station": "A", "index": 2, "codes": ["P01", "P02"]}]
    assert [v["samples"][0]["distance"] for v in both["options"][2]["readings"]] == pytest.approx(
        [6.28330967434] * 2
    )
    pair = study("split", inspection=split)
    assert pair["coverage"]["layouts"] == [
        {"station": "A", "index": 1, "codes": ["P01"]},
        {"station": "B", "index": 2, "codes": ["P02"]},
    ]
    assert pair["recommended"] == 1 and pair["options"][2]["eligible"]
    direct = study("either", inspection={**together, "mode": "split"}, manual="3")
    assert direct["coverage"] == both["coverage"]
    conflict = study("conflict", inspection={**split, "mode": "same"}, manual="3")
    assert conflict["coverage"]["common"] == [2] and conflict["coverage"]["state"] == "conflict"
    pending = study("pending", inspection={**split, "tasks": [one, {**two, "owner": "pending"}]})
    assert (
        pending["coverage"]["state"] == "pending"
        and pending["coverage"]["layouts"] == pair["coverage"]["layouts"]
    )
    assert pending["recommended"] is None
    stranded = study("stranded", inspection={**split, "tasks": [one, {**two, "owner": "A"}]})
    assert stranded["coverage"]["state"] == "capacity"
    empty = study(
        "empty",
        inspection={**split, "tasks": [one, {**two, "sight": {**two["sight"], "axis": "-Y"}}]},
    )
    assert empty["coverage"]["uncovered"] == ["P02"] and empty["coverage"]["state"] == "uncovered"
    screen = study("screen", neighbors=guard(c), travel=None, manual="3")
    assert screen["coverage"]["uncovered"] == ["P01", "P02"]
    assert screen["options"][2]["readings"][1]["samples"][0]["block"]["point"] == pytest.approx(
        [20, 2, 63]
    )
    edge = study(
        "edge",
        manual="3",
        inspection={**together, "tasks": [one, {**two, "sight": {**two["sight"], "yLow": "2"}}]},
    )
    assert edge["coverage"]["state"] == "review"
    signed = study("signed", manual="3", deviation=dev)
    assert signed["recommended"] == 2 and all(
        v["proof"] == "nested" for v in signed["options"][2]["readings"]
    )
    far = study(
        "trim",
        manual="3",
        deviation=dev,
        inspection={**together, "tasks": [one, {**two, "sight": {**two["sight"], "near": "6.2"}}]},
    )
    assert far["recommended"] is None
    v = far["options"][2]["readings"][1]
    assert v["samples"][0]["status"] == "pass" and v["samples"][v["selected"]]["at"] == -0.2
    assert v["samples"][1]["deficit"] == pytest.approx(0.11669032566)
    solo = study("solo", manual="3", neighbors=[], travel=None)
    assert solo["recommended"] == 2
    old = study("legacy", sight=sight, inspection=None)
    assert "inspection" not in old["request"] and "coverage" not in old and old["recommended"] == 1
    assert len({p["receipt"] for p in cases.values()}) == len(cases)
    for diff in (
        {"confirmed": False},
        {"confirmed": 1},
        {"source": " "},
        {"mode": "free"},
        {"extra": 1},
        {"tasks": [one]},
        {"tasks": [one, two] * 3},
        {"tasks": [one, {**two, "code": " P01 "}]},
        {"tasks": [one, {**two, "revision": " "}]},
        {"tasks": [one, {**two, "owner": "C"}]},
        {"tasks": [one, {**two, "code": "p02"}]},
        {"tasks": [one, {**two, "sight": {**two["sight"], "confirmed": False}}]},
        {"tasks": [one, {**two, "sight": {**two["sight"], "x": "20"}}]},
    ):
        assert web.post(SOLVE, json={**args, "inspection": {**together, **diff}}).status_code == 422
    assert web.post(SOLVE, json={**args, "sight": sight}).status_code == 422

    def save(plan, index, operation=None, **changes):
        return web.post(
            SOLVE + "/save",
            json={
                "operation": operation or str(uuid4()),
                "request": plan["request"],
                "receipt": plan["receipt"],
                "selected": index,
                "confirmed": True,
                "title": "B 双测点 M12",
                **changes,
            },
        )

    for p in (first, conflict, pending, empty, edge, far, stranded, screen, both):
        assert save(p, 1).status_code == 422
    for change in (
        {**together, "source": "分工纪要 M13"},
        split,
        {**together, "tasks": [one, {**two, "revision": "R3"}]},
        {**together, "tasks": [two, one]},
        None,
    ):
        assert save(both, 2, request={**both["request"], "inspection": change}).status_code == 409
    assert web.get(ARCHIVE).json() == original
    saved = []
    for p in (pair, signed, solo):
        op = str(uuid4())
        item = save(p, 2, op).raise_for_status().json()["item"]
        assert item["placement"]["x"] == (29 if p is pair else 28)
        assert item["adjustment"]["inspection"]["coverage"] == p["coverage"]
        assert save(p, 2, op).raise_for_status().json()["replayed"]
        assert save(p, 1, op).status_code == 409
        assert web.get(ARCHIVE + "/" + item["ref"]["id"]).raise_for_status().json()["item"] == item
        saved.append(item)
    assert web.get(ARCHIVE).json()["items"][3:] == original["items"]
    assert web.get(ROOT).json() == initial and web.get(ROOT + "/tasks").json() == tasks
    if out := os.getenv("CAD_SCREENSHOTS"):
        path = Path(out) / "inspection-cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"cases": cases, "saved": saved}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def test_four_duties_at_eight_positions(web, saved_pair):
    initial = web.get(ROOT).raise_for_status().json()
    assert initial["revision"] == 1
    a = saved_pair(web, "outer", "X 旧件")
    b = saved_pair(web, "bridge", "Y 新件")
    h = saved_pair(web, "tab", "Z 固定件", x=45, z=88)
    before = web.get(ARCHIVE).json()
    pair = {
        "before": a["ref"],
        "after": b["ref"],
        "reference": "before",
        "base": 1,
        "sameDatum": True,
    }
    basis = (
        web.post(ROOT + "/incoming/compare", json=pair).raise_for_status().json()["result"]["basis"]
    )
    specs = [
        {
            "code": f"Q{i}",
            "revision": "R3",
            "owner": owner,
            "sight": {
                "target": "seated-od",
                "x": str(x),
                "y": "6",
                "z": "3",
                "axis": "+Y",
                "yLow": str(x - 1),
                "yHigh": str(x + 1),
                "near": "3" if i == 0 else "5.5",
                "far": "7",
                "source": f"检测图 D{i}",
                "confirmed": True,
            },
        }
        for i, (owner, x) in enumerate(
            zip(("A", "B", "either", "either"), (-2, -1, 0, 2), strict=True)
        )
    ]
    request = {
        "comparison": pair,
        "basis": basis,
        "source": "取轴委托 T01",
        "instruction": "取轴至少留 1 mm",
        "permission": "总装 M03",
        "direction": "+X",
        "authorized": True,
        "limit": "6",
        "step": "1",
        "manual": "2.5",
        "neighbors": [{"ref": h["ref"], "confirmed": True, "clearance": "1", "source": "固定 K03"}],
        "deviation": {
            "datum": "安装面 A",
            "axis": "+X",
            "low": "-0.2",
            "high": "+0.2",
            "scope": "actual",
            "source": "装配规范 P04",
            "confirmed": True,
        },
        "travel": {"stage": "seated", "confirmed": True, "source": "调节 S06", "clearance": "1"},
        "inspection": {"source": "分工 M13", "mode": "split", "confirmed": True, "tasks": specs},
    }
    p = web.post(SOLVE, json=request).raise_for_status().json()
    assert [r["offset"] for r in p["options"]] == [0, 1, 2, 2.5, 3, 4, 5, 6]
    # A can perform Q0 alone at 2 mm, so the first split has the lower total.
    assert p["coverage"]["common"] == [3, 4] and p["recommended"] == 2
    assert p["coverage"]["layouts"] == [
        {"station": "A", "index": 2, "codes": ["Q0"]},
        {"station": "B", "index": 3, "codes": ["Q1", "Q2", "Q3"]},
    ]
    assert sum(len(r["samples"]) for v in p["options"] for r in v["readings"]) == 96
    specs[0]["revision"] = "R4"
    specs[0]["sight"]["near"] = "5.5"
    p = web.post(SOLVE, json=request).raise_for_status().json()
    assert p["coverage"]["common"] == [3, 4] and p["recommended"] == 3
    assert p["coverage"]["layouts"] == [
        {"station": "A", "index": 3, "codes": ["Q0", "Q2", "Q3"]},
        {"station": "B", "index": 3, "codes": ["Q1"]},
    ]
    for row in p["options"]:
        assert len(row["readings"]) == 4 and all(len(r["samples"]) == 3 for r in row["readings"])
    body = {
        "operation": str(uuid4()),
        "title": "独立布置同位置",
        "selected": 3,
        "request": p["request"],
        "receipt": p["receipt"],
        "confirmed": True,
    }
    stored = web.post(SOLVE + "/save", json=body).raise_for_status().json()["item"]
    group = stored["adjustment"]["inspection"]
    assert len(group["positions"]) == 1 and group["coverage"] == p["coverage"]
    assert web.get(ARCHIVE + "/" + stored["ref"]["id"]).raise_for_status().json()["item"] == stored
    assert web.get(ARCHIVE).json()["items"][1:] == before["items"]
    assert web.get(ROOT).json() == initial
