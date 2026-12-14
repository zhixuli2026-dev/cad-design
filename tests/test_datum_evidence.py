"""Counterexamples with recomputed JSON digests. These audit the shipped synthetic cases only."""

import json

import pytest

from scripts.check_datum import ROOT, examples, prior, signed, verify


@pytest.mark.parametrize("key", ["ledge", "elbow", "frame", "web-datum"])
def test_read(key):
    verify(prior.read(ROOT / (key + ".zip")), "elbow" if key == "web-datum" else key)


def test_examples():
    examples(json.loads((ROOT / "cases.json").read_bytes()))


def resign(item, key):
    item.pop(key)
    item[key] = signed(item)


@pytest.mark.parametrize(
    "change",
    [
        "reverse",
        "part",
        "pair",
        "matrix",
        "consent",
        "partial",
        "prior",
        "edge",
        "fixed",
        "offset",
        "shift",
    ],
)
def test_resigned_geometry(change):
    files = prior.read(ROOT / "frame.zip")
    proof = json.loads(files["passage.json"])
    q = proof["review"]
    r = q["registration"]
    ticket = json.loads(files["reopen.json"])
    result = r["result"]
    if change == "reverse":
        r["part"]["planes"][0]["n"] = [0, 1, 0]
    if change == "part":
        r["part"]["planes"][3]["center"][0] += 0.01
    if change == "pair":
        result["selection"]["pairs"][0]["part"] = 2
    if change == "matrix":
        result["matrix"][7] += 0.01
    if change == "consent":
        r["binding"]["confirmed"] = False
    if change == "partial":
        result["free"] = 1
    if change == "prior":
        r["history"]["options"][0]["matrix"][3] += 0.01
    if change == "edge":
        r["part"]["edges"]["8"] = "7" * 64
    if change == "fixed":
        r["fixed"]["planes"][4]["center"][0] += 0.01
    if change == "offset":
        result["rows"][0]["offset"] += 0.01
    if change == "shift":
        q["request"]["pose"]["x"] += 0.01
        ticket["request"]["pose"]["x"] += 0.01
        q["boundary"]["matrix"][3] += 0.01
        result["pose"]["x"] += 0.01
        result["matrix"][3] += 0.01
    key = signed({"source": q["request"]["source"], "part": r["part"], "fixed": r["fixed"]})
    result["basis"] = key
    resign(result, "solution")
    r["binding"].update(result["selection"], basis=key, solution=result["solution"])
    ticket["datum"] = {"binding": r["binding"], "part": r["part"]}
    resign(q, "preview")
    resign(proof, "receipt")
    ticket["previous"] = proof["receipt"]
    resign(ticket, "checksum")
    files["passage.json"] = json.dumps(proof).encode()
    files["reopen.json"] = json.dumps(ticket).encode()
    with pytest.raises(ValueError):
        verify(files, "frame")


@pytest.mark.parametrize("name", ["delta", "symmetric", "wrong", "direction"])
def test_no_false_reuse(name):
    cases = json.loads((ROOT / "cases.json").read_bytes())
    if name == "delta":
        cases[name]["state"] = "frame"
    elif name == "symmetric":
        cases[name]["options"].pop()
    elif name == "direction":
        cases[name]["state"] = "located"
        resign(cases[name], "solution")
    else:
        cases[name]["boundary"]["bounds"][0] = 47
        resign(cases[name], "preview")
    with pytest.raises(ValueError):
        examples(cases)
