"""Independent checks of prior decisions, current requirements and mixed deliveries."""

import json
from copy import deepcopy

import pytest

from scripts import check_precedent as audit
from scripts.check_changeover import signed
from scripts.check_workpiece import load


@pytest.fixture(scope="module")
def journal():
    return load(audit.ROOT / "service" / "journal.json")


def test_replay_both_orders_and_twelve_deliveries():
    data = audit.audit(audit.ROOT)
    assert json.loads(json.dumps(data)) == load(audit.ROOT / "independent.json")
    e, d = data["service"], data["transfer"]
    assert e["comparison"]["result"] == "adjust" and e["comparison"]["atCurrent"] == 0
    assert d["comparison"]["result"] == "keep" and d["comparison"]["atCurrent"] == 1
    assert e["selection"]["reach"] == d["selection"]["reach"] == 6.6
    assert e["selection"]["accepted"] == 1101 and d["selection"]["accepted"] == 1601


@pytest.mark.parametrize(
    "bad",
    [
        "source",
        "new",
        "old",
        "links",
        "owner",
        "target",
        "evidence",
        "amended",
        "after",
        "limit",
        "requirement",
        "current",
        "result",
        "carried",
    ],
)
def test_reject_a_plausible_story_even_with_an_updated_hash(journal, bad):
    study = deepcopy(journal["board"]["change"]["review"])
    r = study["report"]
    x = r["comparison"]
    p = x["basis"]
    match bad:
        case "source":
            p["source"]["id"] = journal["old"]["ref"]["id"]
        case "new":
            p["workpiece"] = r["query"]["sha256"]
        case "old":
            p["before"] = 7.1
        case "links":
            p["links"].reverse()
        case "owner":
            p["owner"] = "B"
        case "target":
            p["target"] = r["objective"]["target"]
        case "evidence":
            p["evidence"] = "shop-floor"
        case "amended":
            p["amended"] = False
        case "after":
            p["after"] = 6.6
        case "limit":
            p["lower"] = "P01"
        case "requirement":
            p["minimum"] = 0.3
        case "current":
            x["atCurrent"] = 0.5
        case "result":
            x["result"] = "keep"
        case "carried":
            r["objective"]["reach"] = 7.1
    study["fingerprint"] = signed(r)
    with pytest.raises(AssertionError):
        audit.compare(journal["prior"], study, "D", "E")


def test_do_not_reuse_an_approval_even_in_the_same_series(journal):
    current = deepcopy(journal["board"])
    previous = journal["prior"]
    current["change"]["command"]["actions"][0]["amendment"] = previous["change"]["command"][
        "actions"
    ][0]["amendment"]
    current["ref"]["seal"] = audit.d.seal(current)
    with pytest.raises(AssertionError):
        audit.trace(previous, current, "E", 6.6)


def test_otherwise_identical_package_is_bound_to_its_job(journal):
    s = journal["checked"]["report"]["stations"][1]
    for x in (s["before"], s["after"]):
        assert x["reach"] == 17.425
    with pytest.raises(AssertionError):
        audit.files.file_proof(
            audit.ROOT / "service" / "before-L4.zip", s["after"], audit.d.part("E")
        )
