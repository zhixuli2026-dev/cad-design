"""Replay the committed browser record and disprove internally rehashed edits."""

import json

import pytest

from scripts import check_shaft, shaft_cases

DATA = check_shaft.DATA / "v035"


def test_replay_entire_set():
    records = json.loads((DATA / "cases.json").read_bytes())
    exported = json.loads((DATA / "reading.json").read_bytes())
    assert len(records) == 52 and exported in records
    assert records == shaft_cases.collect()
    evidence = json.loads((DATA / "independent.json").read_bytes())
    for record, saved in zip([*records, exported], evidence, strict=True):
        actual = check_shaft.verify(record)
        assert saved["checksum"] == record["checksum"]
        for k in ("offset", "window", "sample"):
            assert actual[k] == saved[k]
        assert actual["commonMm3"] == pytest.approx(saved["commonMm3"], abs=1e-6)
        assert max(actual["maxRayErrorMm"], saved["maxRayErrorMm"]) < 1e-9
    assert len({row["sample"] for row in evidence}) == 8
    assert len([r for r in evidence if r["commonMm3"] > 0]) == 2


@pytest.mark.parametrize(
    "field,value",
    [
        ("request.sha256", "e" * 64),
        ("placement.localCenter.2", 0),
        ("placement.rotation.2.1", 1),
        ("placement.center.1", -4.75),
        ("placement.freeSpin", False),
        ("placement.datumY", 4.75),
        ("window.interval.0", 0),
        ("window.datumRange.1", -6),
        ("support.contacts.0.span.0", 0),
        ("support.state", "interference"),
        ("target.face", 5),
        ("datum.face", 2),
        ("rays.1.face", 5),
        ("rays.1.hit", "other"),
        ("rays.1.edgeMargin", 5.75),
        ("rays.0.point.0", -15),
        ("rays.0.length", 6.281),
        ("rays.0.range.state", "outside"),
        ("rays.1.trial.1", 12),
        ("conditionalEnvelope.height", 1),
        ("reserve", 0),
        ("suggested", 0),
        ("provisional", False),
        ("receipt", "obsolete"),
    ],
)
def test_wrong_even_after_rehash(field, value):
    data = json.loads((DATA / "reading.json").read_bytes())
    obj = data["study"]
    *parents, key = field.split(".")
    for k in parents:
        obj = obj[int(k) if k.isdigit() else k]
    obj[int(key) if key.isdigit() else key] = value
    data["checksum"] = check_shaft.signed(data["study"])
    with pytest.raises(AssertionError):
        check_shaft.verify(data)
