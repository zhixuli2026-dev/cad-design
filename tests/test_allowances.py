"""Reproduce a released comparison, then replace one real actuator tolerance at a time."""

import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from scripts.verify_support import verify
from server import allowances, axial, brief
from server.api import BriefStudy

SAMPLE = Path("docs/evidence/data/v07/brief-v07.zip")
CHANGE = {
    "key": "travel",
    "gain": 1,
    "low": -0.95,
    "high": 0.15,
    "owner": "控制组",
    "reference": "CTRL-B",
}
MISSING = {"key": "travel", "gain": 1, "withdraw": True}


def changes(*rows):
    return {"datum": "end", "direction": "+Y", "links": list(rows)}


@pytest.fixture(scope="module")
def baseline():
    assert verify(SAMPLE)[-1][3] == 41.53
    with ZipFile(SAMPLE) as z:

        def read(f):
            return json.loads(z.read("current/" + f + ".json"))

        items = {
            k: {
                "step": z.read(f"current/{k}/design.step"),
                "shaftZ": read(k + "/report")["study"]["shaftZ"],
            }
            for k in ("20", "32")
        }
        state = {k: read(k) for k in ("axial", "route", "stop")}
        scope = (read("boundary"), items["32"], 120, 0.032, False)
        req = {**read("brief")["context"]["requirements"], "sample": False}
    return state, scope, items, req


def review(baseline, *terms, empty=False, **overrides):
    state, scope, items, req = baseline
    if empty:
        state = {"route": None, "axial": None, "stop": None, "priorStop": None}
    ctx = brief.context(state, 4, {**req, **overrides}, changes(*terms))
    return brief.compare(scope, items, ctx)


@pytest.mark.parametrize(
    "delta",
    [
        {"gain": -1},
        {"low": -2.1},
        {"high": -1},
        {"low": -0.9501},
        {"key": "length"},
        {"reference": "  "},
        {"reference": "CTRL\nB"},
        {"owner": ""},
        {"owner": "a" * 25},
        {"key": "locate", "gain": 1},
        {"withdraw": True},
        {"low": False},
        {"key": "foreign"},
    ],
)
def test_invalid(delta):
    with pytest.raises(ValueError):
        allowances.apply(axial.example("end"), changes({**CHANGE, **delta}))


def test_shape():
    term = {"key": "travel", "gain": 1}
    for links in (
        [],
        [term],
        [{**term, "withdraw": 1}],
        [{**term, "withdraw": False}],
        [dict(CHANGE, reference=None)],
    ):
        with pytest.raises(ValueError):
            BriefStudy(
                client=uuid4(),
                base=1,
                epoch=1,
                action="check",
                instruction="先比较",
                changes=changes(*links),
            )
    for wrong in ({"direction": "-Y"}, {"datum": "center"}, {"links": [CHANGE, CHANGE]}):
        with pytest.raises(ValueError):
            allowances.apply(axial.example("end"), {**changes(CHANGE), **wrong})
    with pytest.raises(ValueError):
        allowances.apply(axial.example("center"), changes(CHANGE))
    current, _ = allowances.apply(axial.example("end"), changes(CHANGE))
    with pytest.raises(ValueError):
        allowances.apply(current, changes({**CHANGE, "low": -1}))
    removed, _ = allowances.apply(current, changes(MISSING))
    with pytest.raises(ValueError):
        allowances.apply(removed, changes(MISSING))


def test_partial(baseline):
    r = review(baseline, CHANGE, empty=True)
    assert r["impact"]["original"] is None and r["best"] is None
    assert r["impact"]["missing"] == [
        {"key": "edge", "owner": "量测组"},
        {"key": "locate", "owner": "机械组"},
    ]
    assert r["rows"][1]["chain"]["remaining"] == 0.05
    assert all(not row["stop"] for row in r["rows"])
    r = review(baseline, MISSING)
    original = r["impact"]["original"]
    assert (
        original["status"] == "unknown"
        and original["after"] is None
        and original["remaining"] == 0.9
    )
    with pytest.raises(ValueError):
        brief.decision(r, "previous")
    edge = {
        **CHANGE,
        "key": "edge",
        "low": -0.2,
        "high": 0.1,
        "owner": "量测组",
        "reference": "H01-B",
    }
    locate = {
        **CHANGE,
        "key": "locate",
        "gain": -1,
        "low": -0.1,
        "high": 0.2,
        "owner": "机械组",
        "reference": "定位评审 02",
    }
    direct = review(baseline, edge, CHANGE, locate, empty=True)
    assert direct["best"] == "short" and direct["minimumOffset"] == 10.4
    assert all(t["source"] == "project" for t in direct["context"]["inputs"]["links"])


def test_impact_and_locks(baseline):
    state, scope, items, _ = baseline
    initial = deepcopy(state)
    limit = review(baseline, {**CHANGE, "low": -0.9})
    orig = limit["impact"]["original"]
    assert orig["remaining"] == 0 and orig["status"] == "limit" and orig["difference"] == -0.55
    r = review(baseline, CHANGE)
    orig = r["impact"]["original"]
    assert orig["before"]["gap"] == 1.55 and orig["after"]["gap"] == 0.95
    assert orig["remaining"] == -0.05 and orig["status"] == "short" and orig["difference"] == -0.6
    assert r["best"] == "short"
    repair = next(row for row in r["rows"] if row["id"] == "repair")
    assert repair["ok"] and repair["stroke"] == 2 and repair["route"]["offset"] == 10.4
    assert repair["route"]["detour"]["length"] == 84.8 and repair["reserve"] == 0.05
    assert repair["stop"]["spec"] == state["stop"]["spec"]
    assert not next(row for row in r["rows"] if row["id"] == "previous")["ok"]
    chosen = brief.decision(r, "repair")

    def restore(rec):
        return brief.recover(rec, scope, items, repair["route"], repair["chain"], repair["stop"])

    assert restore(chosen) == chosen
    fake = deepcopy(chosen)
    fake["context"]["amendment"]["changes"]["links"][0]["reference"] = "CTRL-X"
    with pytest.raises(ValueError):
        restore(fake)
    for locks in ({"offset": 10.3}, {"maximum": 84.7}, {"stroke": 0}):
        trial = review(baseline, CHANGE, **locks)
        assert trial["best"] is None and trial["impact"] == r["impact"]
    locked = review(baseline, CHANGE, stroke=2, maximum=84.8)
    assert all(row["stroke"] == 2 for row in locked["rows"])
    assert locked["best"] and locked["impact"]["original"]["offset"] == 10.3
    changed = review(baseline, CHANGE, offset=11, clearance=1.2)
    assert changed["impact"]["original"]["remaining"] == -0.25
    assert state == initial
