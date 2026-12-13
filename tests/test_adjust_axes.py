"""Keep the installation translation in assembly axes even when the STEP is rotated."""

import math
from uuid import uuid4

import pytest

from dev import find_cli
from scripts.check_incoming import AXIS

ROOT = "/api/projects/support"
TRIAL = ROOT + "/incoming/adjust"


@pytest.fixture(scope="module", autouse=True)
def require_cli():
    find_cli()


def test_other_axes_and_nonpreferred_choice(web, saved_pair):
    initial = web.get(ROOT).raise_for_status().json()
    old = saved_pair(web, "outer", "A 外侧薄耳")
    new = saved_pair(web, "bridge", "B 内侧薄耳")
    pair = {
        "base": 1,
        "reference": "after",
        "sameDatum": True,
        "before": old["ref"],
        "after": new["ref"],
    }
    data = web.post(ROOT + "/incoming/compare", json=pair).raise_for_status().json()

    def run(axis, limit, step, manual=None):
        payload = {
            "comparison": pair,
            "basis": data["result"]["basis"],
            "instruction": "取出轴件时净空不小于1毫米",
            "source": "测试任务",
            "permission": "布置演练",
            "authorized": True,
            "direction": axis,
            "limit": str(limit),
            "step": str(step),
            "manual": manual,
        }
        result = web.post(TRIAL, json=payload).raise_for_status().json()
        for row in result["options"]:
            key = axis[1].lower()
            expected = {
                **new["placement"],
                key: new["placement"][key] + (1 if axis[0] == "+" else -1) * row["offset"],
            }
            assert row["pose"] == expected
            assert row["report"]["matrix"] == [
                0,
                -1,
                0,
                expected["x"],
                1,
                0,
                0,
                expected["y"],
                0,
                0,
                1,
                expected["z"],
            ]
        return result

    for axis in ("+Y", "-Y"):
        # Shaft half-length 36 mm and lug half-width 4 mm in assembly Y.
        trial = run(axis, 41, 40)
        assert trial["recommended"] == 2
        base, touch, free = trial["options"]
        assert base["issues"] == ["leg-0"]
        assert touch["report"]["segments"][0]["status"] == "contact"
        assert free["minimum"] == 1 and free["eligible"]

    upper = run("+Z", 50, 50)
    assert upper["recommended"] == 1
    assert upper["options"][1]["minimum"] == pytest.approx(math.hypot(15.5, 133 - (AXIS + 64)) - 16)
    lower = run("-Z", 24, 24)
    assert lower["recommended"] is None
    assert "site-seat" in lower["options"][1]["issues"]
    assert "site-shaft" in lower["options"][1]["issues"]

    # At the request limit of eight samples, the engineer can explicitly
    # choose a feasible position other than the least-change proposal.
    study = run("+X", 6, 1, "1.5")
    assert [p["offset"] for p in study["options"]] == [0, 1, 1.5, 2, 3, 4, 5, 6]
    assert study["recommended"] == 2
    payload = {
        "operation": str(uuid4()),
        "title": "另选 2 mm",
        "selected": 3,
        "confirmed": True,
        "receipt": study["receipt"],
        "request": study["request"],
    }
    item = web.post(TRIAL + "/save", json=payload).raise_for_status().json()["item"]
    assert item["placement"]["x"] == 27 and item["adjustment"]["selected"] == 3
    assert item["adjustment"]["recommended"] == 2 and item["adjustment"]["minimum"] == 1.5
    assert web.get(ROOT).json() == initial
