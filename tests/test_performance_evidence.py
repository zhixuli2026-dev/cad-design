"""Reject altered engineering evidence even when an inner checksum has been recomputed."""

import json

import pytest

from scripts.check_performance import ROOT, signed, verify


def material():
    return json.loads((ROOT / "performance-cases.json").read_bytes()), (
        ROOT / "decision.json"
    ).read_bytes()


def test_independent_decisions():
    cases, raw = material()
    assert verify(cases, raw) == 112
    with pytest.raises(ValueError, match="browser bytes"):
        verify(cases, raw + b" ")


@pytest.mark.parametrize(
    ("case", "key"),
    [
        ("fixedYaw", "threshold"),
        ("unchanged", "verdict"),
        ("declined", "veto"),
        ("manual", "allocation"),
        ("limited", "owner"),
        ("v023", "prior"),
        ("relaxed", "ray"),
        ("limited", "channel"),
        ("fixedYaw", "trial"),
    ],
)
def test_rehashed_inputs(case, key):
    cases, raw = material()
    d = cases[case]
    h = d["held"]
    match key:
        case "threshold":
            d["limits"]["x"]["guarded"] -= 1
        case "verdict":
            h["state"] = "pass"
        case "veto":
            d["brief"]["rejected"] = []
        case "allocation":
            d["rows"][-1]["yaw"] -= 1
        case "owner":
            d["brief"]["owner"] = "quality"
        case "prior":
            h["parent"] = "0" * 64
        case "ray":
            h["proof"]["frames"][0]["rays"][0]["solidDistance"] += 0.001
        case "channel":
            h["proof"]["frames"][1]["rays"][1]["channels"].pop()
        case "trial":
            d["trial"] = False
            h["control"]["kind"] = "declared"
    d["preview"] = signed(
        {k: v for k, v in d.items() if k not in {"choice", "held", "trial", "preview"}}
    )
    h["receipt"] = signed({k: v for k, v in h.items() if k != "receipt"})
    with pytest.raises(ValueError):
        verify(cases, raw)
