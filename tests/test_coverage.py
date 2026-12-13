"""Compare the assignment solver against an enumeration of station positions."""

from itertools import product
from types import SimpleNamespace

import pytest

from server.coverage import allocate


def make(owners, patterns, mode="split", gates=None):
    tasks = [SimpleNamespace(owner=o, code=f"P{i}") for i, o in enumerate(owners)]
    rows = []
    for i, col in enumerate(zip(*patterns, strict=True)):
        gate = "pass" if gates is None else gates[i]
        rows.append(
            {
                "offset": float(i),
                "mechanical": gate == "pass",
                "issues": [],
                "travel": {"status": gate},
                "readings": [{"status": s} for s in col],
            }
        )
    return allocate(tasks, mode, rows)


@pytest.mark.parametrize("mode", ["same", "split"])
def test_all_two_duty_partitions(mode):
    # A different oracle enumerates pairs of actual positions, including an idle side.
    # Each side can perform some or all of its eligible checks at exactly one position.
    for owners in product(["A", "B", "either", "pending"], repeat=2):
        for bits in product(["pass", "fail"], repeat=6):
            patterns = [bits[:3], bits[3:]]
            result = make(owners, patterns, mode)
            feasible = []
            for a, b in product((None, 0, 1, 2), repeat=2):
                mounted = {k: v for k, v in (("A", a), ("B", b)) if v is not None}
                if not mounted or mode == "same" and len(mounted) > 1:
                    continue
                can = [
                    [
                        k
                        for k, i in mounted.items()
                        if owners[j] in (k, "either", "pending") and tests[i] == "pass"
                    ]
                    for j, tests in enumerate(patterns)
                ]
                for assign in product(*can):
                    if set(assign) == set(mounted):
                        feasible.append(
                            (len(mounted), sum(mounted.values()), assign, tuple(mounted.items()))
                        )
            assert result["common"] == [
                i for i in range(3) if all(p[i] == "pass" for p in patterns)
            ]
            if not feasible:
                assert not result["layouts"] and result["state"] not in ("ready", "pending")
                continue
            _, _, assign, where = min(feasible)
            assert result["state"] == ("pending" if "pending" in owners else "ready")
            assert result["layouts"] == [
                {
                    "station": s,
                    "index": i,
                    "codes": [f"P{k}" for k, station in enumerate(assign) if station == s],
                }
                for s, i in where
            ]


def test_pairwise_intersection_does_not_prove_a_common_mount():
    a, b = "pass", "fail"
    patterns = [[a, a, b], [a, b, a], [b, a, a]]
    result = make(["either"] * 3, patterns, "same")
    assert result["state"] == "disjoint" and not result["common"]
    split = make(["either"] * 3, patterns)
    assert split["state"] == "ready" and len(split["layouts"]) == 2


def test_four_tasks_with_no_two_station_cover():
    pats = [["pass" if i == j else "fail" for i in range(4)] for j in range(4)]
    c = make(["either"] * 4, pats)
    assert c["state"] == "capacity" and c["uncovered"] == [] and c["layouts"] == []


def test_four_checks_same_offset_different_responsibilities():
    c = make(["B", "A", "B", "either"], [["pass"]] * 4)
    assert c["common"] == [0]
    assert c["layouts"] == [
        {"station": "A", "index": 0, "codes": ["P1", "P3"]},
        {"station": "B", "index": 0, "codes": ["P0", "P2"]},
    ]


@pytest.mark.parametrize(
    ("gate", "ray", "state"),
    [
        ("review", "pass", "review"),
        ("review", "review", "review"),
        ("fail", "review", "uncovered"),
        ("pass", "fail", "uncovered"),
        ("stationary", "pass", "uncovered"),
    ],
)
def test_unproven_job_never_promoted(gate, ray, state):
    c = make(["either", "either"], [["pass"], [ray]], gates=[gate])
    assert c["state"] == state and c["layouts"] == []
