"""Re-hashing a changed result must not make it match the registered solids or parent."""

import pytest

from scripts.check_changeover import signed
from scripts.check_workpiece import ROOT, audit, chain, load, review


def test_replay_workpiece():
    assert audit(ROOT) == load(ROOT / "independent.json")


@pytest.mark.parametrize(
    ("name", "field", "bad"),
    [
        ("revision", "current.rays.1.face", 7),
        ("revision", "choices.0.overlap", 14),
        ("revision", "choices.1.hits", ["P02"]),
        ("revision", "current.end.side", "right"),
        ("revision", "changes.0.y.1", -11),
        ("translated", "new.center.2", 46),
        ("translated-L1", "new.volume", 50233),
        ("translated-L1", "changes", [{"old": 32, "new": 30, "y": [0, 3]}]),
        ("revision-L2", "limits.slack", 2.425),
        ("revision-L2", "after.area", 392.042513),
        ("revision-L4", "proposal.reach", 7.425),
        ("revision-L4", "proposal.at.rays.0.edgeMargin", 3.9),
        ("revision-L4", "proposal.axes.1.1", 19.5),
        ("revision-L4", "proposal.extremes.3.y", 0),
        ("revision-L4", "proposal.rebuild", []),
        ("shoulder-L2", "after.contacts.seat.volume", 0),
        ("shoulder-L2", "proposal.geometry.contacts.head.gap", 2),
        ("narrow-L2", "limits.window", [0, 1]),
        ("narrow-L2", "outcome", "keep"),
        ("narrow-L2", "query.base.seal", "0" * 64),
    ],
)
def test_rehashed_report(name, field, bad):
    item = load(ROOT / "cases.json")[name]
    current = item["report"]
    *keys, last = field.split(".")
    for k in keys:
        current = current[int(k) if k.isdigit() else k]
    current[int(last) if last.isdigit() else last] = bad
    item["fingerprint"] = signed(item["report"])
    with pytest.raises(AssertionError):
        review(name, item, load(ROOT / "retained.json")["original"])


def test_wrong_projection_package():
    with pytest.raises(AssertionError):
        chain(
            load(ROOT / "web/journal.json"),
            load(ROOT / "web/comparison.json"),
            "L4",
            ROOT / "retained.zip",
        )


def test_swapped_parent():
    journal = load(ROOT / "web/journal.json")
    journal["derived"]["base"] = load(ROOT / "cpu/journal.json")["original"]["ref"]
    with pytest.raises(AssertionError):
        chain(journal, load(ROOT / "web/comparison.json"), "L4", ROOT / "web/changed.zip")
