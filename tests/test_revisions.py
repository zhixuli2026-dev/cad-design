"""Compare two independently saved components at one current support revision."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from server import reviews
from server.incoming_check import Rejected
from server.revision_check import balance
from server.storage import ObjectStore

ROOT = "/api/projects/support"
ARCHIVE = ROOT + "/incoming/reviews"
CHECK = ROOT + "/incoming/compare"


def test_compare(web, saved_pair, monkeypatch):
    original = web.get(ROOT).raise_for_status().json()
    tasks = web.get(ROOT + "/tasks").json()
    left = saved_pair(web, "outer", "A 外侧薄耳")
    right = saved_pair(web, "bridge", "B 内侧薄耳")
    trace = []

    def compare(first, second, reference="before", base=1):
        payload = {
            "before": first["ref"],
            "after": second["ref"],
            "base": base,
            "reference": reference,
            "sameDatum": True,
        }
        response = web.post(CHECK, json=payload)
        assert response.status_code == 200, response.text[:200]
        data = response.json()
        assert data["before"] == first and data["after"] == second
        assert data.pop("state")["revision"] == base
        r = data["result"]
        assert r["before"]["matrix"] == r["after"]["matrix"]
        assert r.pop("sharedMesh")["faces"]
        for k in ("before", "after"):
            assert r[k].pop("mesh")["faces"]
        for part in r["plus"] + r["minus"]:
            assert part.pop("mesh")["faces"]
        trace.append(data)
        return r

    main = compare(left, right)
    assert main["added"] == main["removed"] == 56
    assert main["before"]["volume"] == main["after"]["volume"]
    assert main["plus"][0]["bounds"] == [15.5, -4, 83, 19, 4, 85]
    assert main["minus"][0]["bounds"] == [31, -4, 83, 34.5, 4, 85]
    assert main["plus"][0]["overlap"] == {"leg-0": 8} and not main["minus"][0]["overlap"]
    assert main["before"]["segments"][0]["gap"] == 3
    assert main["after"]["segments"][0]["status"] == "interference"
    assert all(p["status"] == "separate" for p in main["after"]["samples"])
    joint = main["positions"][0]
    assert joint["before"]["gap"] == 3 and joint["after"]["volume"] == 7.833236
    assert joint["before"]["point"] == joint["after"]["point"] == [0, 23.997607]
    reverse = compare(right, left)
    assert reverse["plus"] == main["minus"] and reverse["minus"] == main["plus"]
    later = saved_pair(web, "restamped", "A1 另存")
    assert left["placement"]["sha256"] != later["placement"]["sha256"]
    shifted = saved_pair(web, "bridge", "B2 平移", x=27)
    lowered = saved_pair(web, "lower", "A2 降低")
    near = saved_pair(web, "bridge", "B3 低位", z=36)
    for baseline, variant in ((left, later), (right, shifted)):
        same = compare(baseline, variant)
        assert same["removed"] == same["added"] == 0 and same["plus"] == same["minus"] == []
    clear = compare(left, lowered)
    assert clear["added"] == clear["removed"] == 56
    assert clear["plus"][0]["overlap"] == clear["minus"][0]["overlap"] == {}
    assert clear["before"]["segments"][0]["gap"] == clear["after"]["segments"][0]["gap"] == 3
    alternate = compare(left, shifted, "after")
    assert alternate["after"]["segments"][0]["gap"] == 1.5 and not alternate["plus"][0]["overlap"]
    collision = compare(left, near, "after")
    assert collision["plus"][0]["overlap"]["shaft"] > 7
    assert collision["after"]["installed"]["shaft"]["status"] == "interference"
    assert len({r["result"]["basis"] for r in trace}) == len(trace)

    cards = web.get(ARCHIVE).json()
    args = {
        "base": 1,
        "before": left["ref"],
        "after": right["ref"],
        "sameDatum": True,
        "reference": "before",
    }
    for change, status in (
        ({"sameDatum": False}, 422),
        ({"sameDatum": 1}, 422),
        ({"base": 2}, 409),
        ({"after": left["ref"]}, 422),
        ({"reference": "auto"}, 422),
        ({"x": 25}, 422),
        ({"before": {**left["ref"], "seal": "0" * 64}}, 409),
        ({"after": {**right["ref"], "id": str(uuid4())}}, 409),
    ):
        assert web.post(CHECK, json={**args, **change}).status_code == status
    with monkeypatch.context() as patch:
        read = ObjectStore.read_review

        def stale(self, project, identity, entry, limit):
            return read(self, project, identity, {**entry, "version": str(uuid4())}, limit)

        patch.setattr(ObjectStore, "read_review", stale)
        assert web.post(CHECK, json=args).status_code == 503
    with monkeypatch.context() as patch:
        from server.projects import Conflict
        from server.support import Supports

        def late(*args, **kwargs):
            def changed(*args):
                raise Conflict("工程已更新")

            patch.setattr(Supports, "_head", staticmethod(changed))
            return main

        patch.setattr(reviews, "inspect_part", late)
        assert web.post(CHECK, json=args).status_code == 409
    assert web.get(ARCHIVE).json() == cards
    assert web.get(ROOT).json() == original and web.get(ROOT + "/tasks").json() == tasks
    if dest := os.getenv("CAD_SCREENSHOTS"):
        path = Path(dest) / "revision-cases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )


def test_imbalance_refused():
    with pytest.raises(Rejected, match="不守恒"):
        balance(56, 55.99)
