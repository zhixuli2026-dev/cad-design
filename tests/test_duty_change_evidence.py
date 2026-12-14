"""Offline, including coherent but physically invalid revisions with new outer hashes."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts.check_duty_change import ROOT, audit, load, seal, sha, signed, verify_change


def test_two_stops_eight_archives_and_shared_steel():
    report = audit(ROOT)
    assert report == load(ROOT / "independent.json")
    first, second = report["service"]["checks"]
    assert first["changed"] == ["fence", "jaw"] and not second["changed"]
    assert (first["priorSlack"], first["newSlack"]) == (-0.2, 1.05)
    assert report["transfer"]["checks"][0]["newSlack"] == 0
    assert [x["priorSlack"] for x in report["gl"]["checks"]] == [0.3, 1.425]


@pytest.mark.parametrize(
    "case",
    [
        "ray",
        "distance",
        "sign",
        "edge",
        "nominal",
        "policy",
        "old",
        "target",
        "slack",
        "defer",
        "approval",
        "initial",
        "latest",
        "tip",
    ],
)
def test_reject_resealed_crossings(case):
    s = load(ROOT / "service" / "journal.json")
    b = s["board"]
    claim = b["change"]
    proof = claim["review"]
    cmd = claim["command"]
    slot = proof["report"]["slots"][0]
    item = b["stations"][0]["item"]
    if case == "ray":
        slot["worst"]["ray"] = "P01"
    elif case == "distance":
        slot["worst"]["distance"] += 0.001
    elif case == "sign":
        slot["worst"]["direction"] = 1
    elif case == "edge":
        slot["worst"]["edgeY"] += 0.001
        slot["worst"]["rayY"] += 0.001
    elif case == "nominal":
        slot["worst"]["nominal"] -= 0.001
    elif case == "policy":
        item["control"]["datumY"] -= 0.001
    elif case == "old":
        cmd["actions"][0]["prior"] = b["links"][0]
    elif case == "target":
        slot["target"]["name"] = "L4"
    elif case == "slack":
        item["location"]["slack"] += 0.001
    elif case == "defer":
        cmd["actions"][0]["decision"] = "defer"
    elif case == "approval":
        cmd["actions"][0]["amendment"]["before"] = 7.1
    elif case == "initial":
        b["form"]["query"]["picks"]["installations"][0]["initialY"] = 5.95
        b["proof"]["report"]["query"] = b["form"]["query"]
        b["proof"]["fingerprint"] = b["form"]["expected"] = signed(b["proof"]["report"])
    elif case == "latest":
        s["history"]["stations"][1]["latest"] = s["before"]["stations"][1]["latest"]
    else:
        b["stations"][1]["item"]["base"] = b["links"][1]
    proof["fingerprint"] = cmd["expected"] = signed(proof["report"])
    b["ref"]["seal"] = seal(b)
    s["history"]["latest"]["seal"] = b["ref"]["seal"]
    with pytest.raises(AssertionError):
        verify_change(s, "E", "margin")


def test_rebuilt_six_native_parts_restore_delivery():
    transfer = ROOT / "transfer"
    results = load(transfer / "rebuild.json")["results"]
    for key, reach in (("L2", 7.1), ("L4", 17.425)):
        with (
            ZipFile(transfer / (key + ".zip")) as z,
            ZipFile(BytesIO(z.read("original.zip"))) as parent,
        ):
            for name in ("jaw", "screw", "fence"):
                f = parent if name == "fence" else z
                row = results[key][name]
                amount = 11 if name == "screw" else reach
                assert row["sameAsMargin"] == (key == "L4" or name == "screw")
                assert row["parameter"] == ("stem" if name == "screw" else "reach")
                assert row["amount"] == [amount, amount - 0.5, amount]
                with ZipFile(BytesIO(f.read(name + ".sc"))) as native:
                    assert row["document"] == sha(native.read("document.json"))
                first, modified, restored = row["step"]
                assert first == restored == sha(f.read(name + ".step")) != modified
                assert all(s.startswith("cache/") for s in row["cacheDifferences"])
