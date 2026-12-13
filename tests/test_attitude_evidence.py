"""Witness completeness, obstruction and interval counterexamples without service dependencies."""

import json
from copy import deepcopy
from math import asin, degrees
from pathlib import Path

import pytest

from server import attitude
from server import attitude_plan as plan
from server.attitude_check import bound_channels, solid_reading
from server.chain_check import box
from server.projects import Conflict
from server.route import cylinder

ROOT = Path("docs/evidence/data/v024")
TASK = json.loads(Path("server/lessons/task.json").read_bytes())
Z = TASK["station"]["shaftZ"]
LAYOUT = {"pitch": 21, "span": 26, "axis": 34, "play": 1.3915031284, "radial": 0.02}
INPUTS = {"mount": 0.1, "toe": 0.1, "wall": 0.05}
V = {"toe": 2.7, "wall": 5.75}


def records():
    return plan.prepare(TASK["rays"], Z, 34, 0.04)


def test_stationary_minimum_away_from_corners_and_finite_band():
    p = records()[0]
    p["origin"][1] = 0.03
    p["window"] = [6.25, 9]
    result = plan.study([p], LAYOUT, INPUTS, V, 34, 0.04, 0.24, 0)
    row = result["points"][0]
    witness = result["frames"][row["worst"]]
    assert witness["angle"] == pytest.approx(degrees(asin(0.03 / (34 - 0.04 - p["hitX"]))))
    assert row["distances"][0] < min(
        f["rays"][0]["distance"] for f in result["frames"] if abs(f["angle"]) == 0.24
    )
    assert attitude.verdict(
        {
            **result,
            "clearances": {},
            "points": [dict(row, channels={})],
            "frames": [dict(f, rays=[dict(f["rays"][0], channels=[])]) for f in result["frames"]],
        }
    ) == ("fail", ["window"])
    p = records()[1]
    p["band"] = [1.98, 2.02]
    result = plan.study([p], LAYOUT, INPUTS, V, 34, 0.04, 0.24, 0)
    assert result["points"][0]["control"] == "high" and result["issues"] == ["measurement"]
    p["band"] = [1, 3]
    p["window"] = [3, 6.3]
    assert plan.study([p], LAYOUT, INPUTS, V, 34, 0.04, 0.24, 0)["points"][0]["control"] == "far"
    z = plan.study([p], LAYOUT, INPUTS, V, 34, 0, 0, 0)
    assert len(z["frames"]) == 1 and z["issues"] == []


def test_obstruction_on_rotated_beam_and_conservative_lower_bound():
    p = records()[1]
    proof = plan.study([p], LAYOUT, INPUTS, V, 34, 0.04, 0.24, 0)
    row = proof["points"][0]
    head = box([22, 0, 60], [26, 4, 65])
    cover = box([33, -13, 30], [39, 13, 76])
    # Cross only the +0.24 degree ray at x=19. The nominal beam is clear.
    guard = box([18.9, 1.92, 62], [19.1, 1.95, 64])
    layers = bound_channels(row, head, cover, {"neighbor": guard}, 34, {"x": 0.04, "angle": 0.24})
    assert layers["neighbor"]["status"] == "clear" and not layers["neighbor"]["safe"]
    z = cylinder(Z, -36)
    from server.attitude_check import moved

    for f, expected in [(proof["frames"][0], "hit"), (proof["frames"][row["worst"]], "blocked")]:
        ray = f["rays"][0]
        solid_reading(
            ray, z, moved(head, f["matrix"]), {"record": p, "z": Z, "solids": {"neighbor": guard}}
        )
        assert ray["reason"] == expected
        assert abs(ray["distance"] - ray["solidDistance"]) < 1e-7


def test_coherence_requires_all_sources():
    known = json.loads((ROOT / "attitude-cases.json").read_bytes())["held"]
    spec = {"rays": TASK["rays"], "joint": LAYOUT, "neighbors": TASK["neighbors"]}

    def verify(proof):
        attitude.require_coverage(proof, spec, TASK["station"], known["limits"])

    verify(known["proof"])
    for key in ("frames", "points", "clearances", "channels", "rays", "solid"):
        test = deepcopy(known["proof"])
        if key == "channels":
            del test["points"][1]["channels"]["head"]
        elif key == "rays":
            test["frames"][-1]["rays"].pop()
        elif key == "solid":
            test["frames"][0]["rays"][0]["solidDistance"] += 1e-4
        else:
            test[key].clear()
        with pytest.raises(Conflict):
            verify(test)
    test = deepcopy(known["proof"])
    test["points"][1]["channels"]["head"]["safe"] = False
    assert attitude.verdict(test) == ("review", ["channel"])
    test["frames"][1]["rays"][1]["channels"][0]["status"] = "blocked"
    assert "sight" in attitude.verdict(test)[1]
    for wrong in (
        [],
        TASK["rays"] * 2,
        [dict(TASK["rays"][0], direction=[1, 0, 0])],
        [dict(TASK["rays"][1], distance=2)],
    ):
        with pytest.raises(ValueError):
            plan.prepare(wrong, Z, 34, 0.04)


def test_pitch_and_limits_are_not_interchangeable():
    options = plan.compare(
        records(),
        [dict(LAYOUT, pitch=p, span=s, blocked=[], misses=[]) for p, s in [(22, 28), (21, 26)]],
        INPUTS,
        V,
        34,
        {"x": 0.04, "angle": 0.25, "reserve": 0},
    )
    assert options[0]["issues"] == ["stack"] and options[1]["issues"] == []
    assert options[0]["cap"] < 0.25 <= options[1]["cap"]
    assert plan.study(records(), LAYOUT, INPUTS, V, 34, 0.04, 1.4, 0)["issues"][:3] == [
        "fit",
        "stack",
        "incompatible",
    ]


def test_evidence_and_rehashed_contradictions():
    from scripts.check_attitude import DATA, check, signed, verify

    examples = json.loads((ROOT / "attitude-cases.json").read_bytes())
    record = json.loads((ROOT / "held-sight.json").read_bytes())
    verify(examples, record)
    old = json.loads((DATA / "practice-cases.json").read_bytes())["cases"]["21"]
    for target in ["receipt", "measurement", "window", "frame", "clearance", "source", "status"]:
        case = deepcopy(record)
        proof = case["proof"]
        if target == "receipt":
            case["receipt"] = "0" * 64
        elif target == "measurement":
            proof["frames"][2]["rays"][1]["solidDistance"] += 0.01
        elif target == "window":
            proof["points"][1]["window"][0] = 5.8
        elif target == "frame":
            proof["frames"].pop()
        elif target == "clearance":
            proof["clearances"].pop("carrier-neighbor")
        elif target == "source":
            case["parent"] = "f" * 64
        else:
            case["state"] = "pass"
        if target != "receipt":
            case.pop("receipt")
            case["receipt"] = signed(case)
        with pytest.raises(ValueError):
            check("reserve", case, old, TASK)
