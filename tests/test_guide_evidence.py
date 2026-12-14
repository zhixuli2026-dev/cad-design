"""Counterexamples with recalculated receipts, independent of the product implementation."""

import json

import pytest

from scripts import check_guide as cg


def test_handoffs():
    cg.main()


@pytest.mark.parametrize(
    "case,reason",
    [
        ("translation", "pin vertices"),
        ("shaft", "pin cylinder"),
        ("bearing", "contact area"),
        ("withdrawal", "stroke"),
        ("phase", "phase"),
        ("adjacent", "protected parts"),
        ("condition", "fit"),
        ("channel", "channels"),
        ("approval", "acceptance"),
        ("neighbor", "next size"),
        ("beam", "beam"),
        ("input", "permit"),
    ],
)
def test_resealed(case, reason):
    files = cg.read("tab")
    r = json.loads(files["guide.json"])
    ticket = json.loads(files["reopen.json"])
    v = r["review"]
    proof = r["proof"]
    if case == "translation":
        v["plan"]["placement"]["matrix"][3] += 0.1
    if case == "shaft":
        raw = files["guide.step"].replace(b",1.3);", b",1.4);")
        assert raw != files["guide.step"]
        files["guide.step"] = raw
        proof["step"] = cg.fingerprint(raw)
    if case == "bearing":
        v["after"]["pad"] = 28
    if case == "withdrawal":
        v["before"]["rail"]["intervals"][0]["entry"] = [3, 6]
    if case == "phase":
        proof["omittedDuringSetup"].append("driver1")
    if case == "adjacent":
        proof["checks"]["sweep"].pop("shank1")
    if case == "condition":
        v["plan"]["fit"]["min"] = 0.2
    if case == "channel":
        proof["channels"].pop("P02")
    if case == "approval":
        r["confirmation"]["remove"] = False
    if case == "neighbor":
        v["neighbor"]["reach"] = 5
    if case == "beam":
        v["after"]["rail"]["path"]["lower"] = 0.19
    if case == "input":
        v["request"]["phase"] = "occupied"

    def reseal(item, key):
        item.pop(key)
        item[key] = cg.signed(item)
        return item[key]

    ticket["request"] = v["request"]
    proof["preview"] = r["confirmation"]["preview"] = reseal(v, "preview")
    ticket["previous"] = reseal(r, "receipt")
    reseal(ticket, "checksum")
    files["guide.json"] = json.dumps(r).encode()
    files["reopen.json"] = json.dumps(ticket).encode()
    with pytest.raises(ValueError, match=reason):
        cg.audit("tab", files)
