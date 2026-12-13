"""Continuous coverage is distinct from testing a few favorable positions."""

import math

import pytest

from server.adjust import Deviation
from server.deviation_check import interval
from server.incoming_check import Rejected


def solve(low, high, f, *, target=1.0, budget=12):
    def sample(t):
        d = f(t)
        return {"status": "separate" if d > 1e-6 else "contact", "exactGap": d}

    return interval(low, high, target, f(0), sample, [budget])


def test_not_just_endpoints():
    def clearance(t):
        return 0.8 + abs(t - 3)

    # 0, 4, 8 all pass. The failing offset is inside the left subinterval.
    r = solve(0, 8, clearance)
    assert r["status"] == "fail" and r["at"] == 3
    assert solve(0, 8, clearance, budget=2)["status"] == "review"


def test_cover():
    r = solve(-1, 1, lambda t: 1.3)
    assert r["status"] == "pass" and len(r["spans"]) > 1
    prev = -1
    for a, b, t, gap, floor in r["spans"]:
        assert a == prev and a < b
        assert 1 <= floor <= gap - max(abs(a - t), abs(b - t)) - 1e-6
        prev = b
    assert prev == 1
    assert r["lower"] == min(s[-1] for s in r["spans"])


def test_asymmetric_interval_outside_origin():
    r = solve(1, 1.5, lambda t: 1.01 + t)
    assert r["status"] == "pass"
    assert all(c[2] > 0 for c in r["spans"])


def test_unresolved_limit():
    assert solve(-0.2, 0.2, lambda t: 1.2 + t)["status"] == "review"
    assert solve(-0.2, 0.2, lambda t: 1.2 + t - 1e-7)["status"] == "fail"
    assert solve(-0.2, 0.2, lambda t: 1.2 + t + 1e-5)["status"] == "pass"
    assert solve(-0.2, 0.2, lambda t: 0.2 + t, target=0)["status"] == "fail"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1])
def test_failed_measurement(bad):
    with pytest.raises(Rejected):
        solve(-1, 1, lambda t: 1 if t == 0 else bad)


@pytest.mark.parametrize("axis", ["X", "Y", "Z"])
def test_orthogonal_error_forbidden(axis):
    d = Deviation(
        axis="-" + axis,
        datum="A",
        low="-0.3",
        high="0",
        source="R04",
        scope="actual",
        confirmed=True,
    )
    for direction in ("+", "-"):
        assert d.interval(direction + axis, "1")["axis"] == "-" + axis
    with pytest.raises(ValueError, match="同轴"):
        d.interval("+" + ("X" if axis != "X" else "Z"), "1")


def test_separation_function_never_below_certified_bound():
    for center in [-2, -0.49, 0.125, 0.76, 2]:
        for height in [0.4, 1.0, 1.22, 1.7]:

            def gap(t, center=center, height=height):
                return math.hypot(t - center, height)

            result = solve(-0.5, 0.8, gap)
            exact = gap(min(0.8, max(-0.5, center)))
            if result["status"] == "pass":
                assert 1 <= result["lower"] <= exact
            elif result["status"] == "fail":
                assert gap(result["at"]) < 1 and exact < 1
            else:
                assert result["status"] == "review"
