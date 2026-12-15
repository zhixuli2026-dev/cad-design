"""An independent reconstruction must notice changes even with a recomputed checksum."""

import json
from copy import deepcopy

import pytest

from scripts import check_position_goal as audit
from scripts.check_changeover import signed
from scripts.check_workpiece import load


@pytest.fixture(scope="module")
def sample():
    return load(audit.ROOT / "service" / "journal.json")["study"]


def test_independent_replay_all_twelve_archives():
    observed = audit.audit(audit.ROOT)
    assert json.loads(json.dumps(observed)) == load(audit.ROOT / "independent.json")
    v = observed["service"]
    assert v["selection"]["accepted"] == 1101
    assert v["contrasts"]["D"]["accepted"] == 1601
    assert v["contrasts"]["over"]["accepted"] == 0 and v["contrasts"]["over"]["maxReserve"] == 1.05
    assert v["contrasts"]["maximum"]["accepted"] == 1
    assert v["contrasts"]["hold"]["status"] == "protected"


@pytest.mark.parametrize(
    "bad",
    [
        "goal",
        "scope",
        "limit",
        "max",
        "lower",
        "wrong",
        "new",
        "worst",
        "excess",
        "contact",
        "blocked",
        "axis",
        "reach",
    ],
)
def test_reject_resealed_interpretation_and_geometry(sample, bad):
    study = deepcopy(sample)
    r = study["report"]
    g = r["objective"]
    witness = r["slots"][0]["byGoal"]
    p = witness["report"]["proposal"]
    match bad:
        case "goal":
            g["minimum"] = 0.499
        case "scope":
            g["protected"] = "A"
        case "limit":
            g["allowedReach"][1] = 6.601
        case "max":
            g["maxReserve"] = 1.06
        case "lower":
            g["lower"] = "P01"
        case "wrong":
            r["query"]["goal"]["target"] = r["slots"][1]["target"]["key"]
        case "new":
            r["query"]["goal"]["text"] = audit.TEXT.replace("0.5", "1.1")
        case "worst":
            g["worst"]["distance"] = 1.001
        case "excess":
            g["reach"] = p["reach"] = 6.05
        case "contact":
            p["geometry"]["contacts"]["stop"]["gap"] = 0.01
        case "blocked":
            p["fixedIssues"] = ["obstruction"]
        case "axis":
            p["axes"][0][1] += 1
        case "reach":
            p["reach"] = 7.1
    witness["fingerprint"] = signed(witness["report"])
    study["fingerprint"] = signed(r)
    with pytest.raises(AssertionError):
        audit.confirm_choice(study, "E")


def test_recorded_transfer_cannot_borrow_another_edition():
    folder = audit.ROOT / "transfer"
    journal = load(folder / "journal.json")
    other = load(audit.ROOT / "service" / "journal.json")
    journal["command"] = other["command"]
    with pytest.raises(AssertionError):
        audit.check_handover(folder, journal, {"reach": 6.6})
