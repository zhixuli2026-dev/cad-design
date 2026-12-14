"""Offline attempts to pass a different geometry, task, placement or download under a fresh digest."""

import pytest

from scripts.check_local_shaft import ROOT, audit, handover, load, review, signed, stock


def test_independent_replay():
    assert audit(ROOT) == load(ROOT / "independent.json")


@pytest.mark.parametrize(
    ("name", "field", "bad"),
    [
        ("A", "query.size", 10),
        ("A", "query.sha256", "1" * 64),
        ("A", "new.center.1", 0),
        ("A", "changes.0.new", 30),
        ("A", "choices.1.hits", ["P02"]),
        ("A", "current.rays.0.face", 7),
        ("A", "after.area", 392.042513),
        ("A-L2", "query.axis", "X"),
        ("A-L2", "proposal.axes.0.0", 6),
        ("A-L2", "limits.slack", 2.425),
        ("A-L4", "original.center.1", 0),
        ("A-L4", "current.rays.1.edgeMargin", 1),
        ("A-L4", "proposal.geometry.contacts.head.gap", 5.9),
        ("A-L4", "proposal.extremes.1.edges.0", 2),
        ("A-L4", "proposal.reach", 16.925),
        ("A-L4", "proposal.at.support.state", "unsupported"),
        ("short-L2", "outcome", "keep"),
        ("short-L2", "limits.window", [0, 1]),
        ("B", "original.center.1", 4.575),
        ("B-L2", "proposal.y", 5.5),
        ("moved-L4", "changes", [{"y": [0, 2], "old": 30, "new": 32}]),
        ("groove-L1", "query.sample", "local"),
    ],
)
def test_rehash_is_insufficient(name, field, bad):
    log = load(ROOT / "chain.json")
    case = log["cases"][name]
    root = log["versions"][
        2 if name == "groove-L1" else 1 if name.startswith(("moved", "B")) else 0
    ]
    x = case["report"]
    *path, last = field.split(".")
    for part in path:
        x = x[int(part) if part.isdigit() else part]
    k = int(last) if last.isdigit() else last
    assert x[k] != bad
    x[k] = bad
    case["fingerprint"] = signed(case["report"])
    with pytest.raises(AssertionError):
        review(stock(ROOT), name, case, root)


@pytest.mark.parametrize("error", ["part", "zip", "owner", "identity", "instance", "parent"])
def test_wrong_handover(error):
    log = load(ROOT / "chain.json")
    root, a, b = log["versions"]
    path = ROOT / "A.zip"
    parts = stock(ROOT)
    if error == "part":
        parts["A"] = parts["B"]
    elif error == "zip":
        path = ROOT / "B.zip"
    elif error == "owner":
        a["series"] = "other"
    elif error == "identity":
        a["dependencies"] = b["dependencies"]
    elif error == "instance":
        a["report"]["axes"][0] = [0, 0]
        a["fingerprint"] = signed(a["report"])
    else:
        root = b
    with pytest.raises(AssertionError):
        handover(parts, root, a, log["cases"]["A-L4"], "A-L4", path)
