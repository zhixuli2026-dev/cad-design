"""Counterexamples to using a lower total time as proof of a valid M12 result."""

from copy import deepcopy

import pytest

from scripts import check_continuous as c


def test_all_five_paths_independently_agree():
    assert c.audit(c.ROOT) == c.journal(c.ROOT / "independent.json")


@pytest.mark.parametrize(
    "stage,key,value",
    [
        ("open", "position", 1),
        ("change", "geometry", 0),
        ("change", "readSource", 1),
        ("repeat", "upstreamPlan", 1),
        ("restore", "geometry", 1),
        ("save", "withinGeometryAssemble", 1),
        ("save", "geometry", 1),
        ("save", "upstreamPlan", 0),
        ("reopen", "readArchive", 1),
        ("download", "geometry", 0),
        ("download", "readSource", 0),
    ],
)
def test_shortcuts_that_lose_engineering_checks(stage, key, value):
    data = c.journal(c.ROOT / "latency.json")
    data["split"][stage]["inside"][key] = {"calls": value, "seconds": 0}
    with pytest.raises(AssertionError):
        c.workload(data, False)


def test_shared_change_cannot_omit_second_body():
    data = c.journal(c.ROOT / "latency.json")
    data["common"]["change"]["inside"]["geometry"]["calls"] = 1
    with pytest.raises(AssertionError):
        c.workload(data, False)


@pytest.mark.parametrize(
    "key,value",
    [
        ("legacy", "0.52.0"),
        ("stale", 200),
        ("identical", False),
        ("forced", {"20": False, "32": True}),
        ("partial", {"20": True, "32": False}),
        ("restart", {"20": True, "32": True}),
        ("independent", {"20": True, "32": False}),
    ],
)
def test_upgrade_invalid(key, value):
    note = c.journal(c.ROOT / "upgrade" / "journal.json")
    with pytest.raises(AssertionError):
        c.handoff(note | {key: value})


def test_unrelated_base_even_if_revisions_look_consecutive():
    note = c.journal(c.ROOT / "upgrade" / "journal.json")
    other = deepcopy(note["second"])
    other["form"]["base"] = note["original"]["ref"]
    with pytest.raises(AssertionError):
        c.handoff(note | {"second": other})


@pytest.mark.parametrize(
    "key,value",
    [
        ("step", 19),
        ("received", 6),
        ("retried", 16.7),
        ("kept", 16.801),
        ("latest", 16.5),
        ("next", 16.8),
        ("cpu", False),
    ],
)
def test_wrong_visible_values_are_not_evidence_of_recovery(key, value):
    result = c.journal(c.ROOT / "ux-cpu" / "journal.json")
    with pytest.raises(AssertionError):
        c.interaction(result | {key: value}, True)
