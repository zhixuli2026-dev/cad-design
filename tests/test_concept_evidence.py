"""Independent evaluation of the four public deliveries, including adverse edits."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from scripts import check_concept as audit

ROOT = Path(__file__).resolve().parents[1] / "docs/evidence/data/v057"


def test_four_deliveries():
    result = audit.audit(ROOT)
    assert json.loads(json.dumps(result)) == json.loads((ROOT / "independent.json").read_bytes())
    assert result["gl"]["order"] == [32, 20] and result["gl"]["corrected"]
    assert {v["first"]["outcome"] for v in result.values()} == {"range"}
    assert {v["second"]["outcome"] for v in result.values()} == {"conditional"}


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("angle", 111),
        ("diameter", 21),
        ("contact", [5.52, 6.00]),
        ("height", 47.8),
        ("margin", 0.005),
        ("possible", False),
        ("extremes", [59.9, 60.1]),
        ("grid", 2),
    ],
)
def test_a_resealed_report_cannot_invent_a_working_section(key, bad):
    cases = json.loads((ROOT / "service" / "journal.json").read_bytes())["cases"]
    case = deepcopy(cases["original"])
    row = next(
        r for r in case["record"]["study"]["options"] if r["diameter"] == 20 and r["angle"] == 110
    )
    assert row[key] != bad
    row[key] = bad
    case["seal"] = audit.batch.signed(case["record"])
    with pytest.raises(AssertionError):
        audit.check(case)


@pytest.mark.parametrize("key", ["top", "unknown", "move", "continuous", "locked", "split"])
def test_blocked_commissions_have_no_stale_review(key):
    cases = json.loads((ROOT / "service" / "journal.json").read_bytes())["cases"]
    case = deepcopy(cases[key])
    case["record"]["review"] = cases["original"]["record"]["review"]
    case["seal"] = audit.batch.signed(case["record"])
    with pytest.raises(AssertionError):
        audit.check(case)
