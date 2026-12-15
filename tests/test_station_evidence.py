"""Counterexamples for the offline calculation, including coherent JSON with a new digest."""

from copy import deepcopy

import pytest

from scripts.check_station import ROOT, audit, edition, load, replacement, review, signed

CHAIN = load(ROOT / "chain.json")
C = (ROOT / "C.step").read_bytes()
D = (ROOT / "D.step").read_bytes()


def test_station_independent():
    assert audit(ROOT) == load(ROOT / "independent.json")


@pytest.mark.parametrize(
    "path,value",
    [
        (("query", "brief"), "测 L2"),
        (("requirements", "side"), "right"),
        (("target", "face"), 3),
        (("query", "locks", "reach"), 17),
        (("rotation", 1, 2), -1),
        (("budget", "mount"), 0),
        (("setup", "diameter"), 13),
        (("toolChecks", 8, "slack"), 1),
        (("alternatives", 0, "available", 0), 15),
        (("alternatives", 0, "window", 1), -3.2),
        (("alternatives", 0, "slack"), 1.96),
        (("alternatives", 0, "geometry", "contacts", "seat", "gap"), 1),
        (("alternatives", 0, "geometry", "area"), 336.29),
        (("alternatives", 0, "extremes", 3, "edges", 0), 2.45),
        (("alternatives", 0, "axes", 0, 1), 19.5),
        (("alternatives", 1, "issues"), []),
    ],
)
def test_wrong_plan_even_if_rehashed(path, value):
    receipt = deepcopy(CHAIN["cases"]["final"])
    r = receipt["report"]
    target = r
    for k in path[:-1]:
        target = target[k]
    target[path[-1]] = value
    if path[0] == "alternatives":
        r["chosen"] = deepcopy(r["alternatives"][0])
    receipt["fingerprint"] = signed(r)
    with pytest.raises(AssertionError):
        review("final", receipt, C)


@pytest.mark.parametrize("case", ["blockedSide", "locked", "tools", "short", "clash"])
def test_cannot_promote_obstructed(case):
    proof = deepcopy(CHAIN["cases"][case])
    r = proof["report"]
    r["chosen"] = deepcopy(r["alternatives"][1])
    r["outcome"] = "ready"
    proof["fingerprint"] = signed(r)
    raw = (ROOT / (case + ".step")).read_bytes() if case in {"short", "clash"} else C
    with pytest.raises(AssertionError):
        review(case, proof, raw)


def test_changed_file_or_wrong_parent():
    old, new = deepcopy(CHAIN["versions"])
    with pytest.raises(AssertionError):
        edition(old, D, 17.2, "L4", -5.2)
    old["base"] = new["ref"]
    with pytest.raises(AssertionError):
        edition(old, C, 17.2, "L4", -5.2)
    foreign = load(ROOT / "gl" / "journal.json")["first"]
    with pytest.raises(AssertionError):
        replacement(C, D, foreign, new)


def test_no_swap_between_same_diameter_faces():
    old, new = deepcopy(CHAIN["versions"])
    r = new["change"]["report"]
    r["proposal"]["at"]["rays"][0]["face"] = 7
    new["change"]["fingerprint"] = signed(r)
    with pytest.raises(AssertionError):
        replacement(C, D, old, new)
