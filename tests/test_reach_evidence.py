"""Check shipped data without opening an engineering service or loading a production solver."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts.check_reach import ROOT, audit, fork, load, review, samples, series, sha, signed


def test_independent_station_records_and_six_packages():
    transfer = load(ROOT / "transfer" / "handover.json")
    assert transfer["oldVersion"] == "0.41.0" and transfer["oldPlatform"] == "linux"
    checked = audit(ROOT)
    assert checked == load(ROOT / "independent.json")
    assert len(checked["archives"]) == 6
    results = checked["results"]
    assert results["same"]["grid"]["count"] == 4351
    assert results["middle"]["grid"] == {
        "count": 2601,
        "available": [5, 7.6],
        "window": [4.4, 7],
        "nearest": 7.6,
        "middle": 6.3,
    }
    assert results["back"]["grid"]["nearest"] == 15.25


@pytest.mark.parametrize(
    ("index", "field", "value"),
    [
        (1, "unit", "inch"),
        (2, "datumY", 41.2),
        (2, "side", "right"),
        (3, "scope", "prefer"),
        (4, "reach", 17.2),
        (4, "event", "adjust"),
        (4, "source", "wrong reference"),
        (4, "prior", None),
    ],
)
def test_inconsistent_inheritance(index, field, value):
    chain = load(ROOT / "series.json")["versions"]
    chain[index]["control"][field] = value
    with pytest.raises(AssertionError):
        series(chain, samples())


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("query", "strategy", None),
        ("control", "scope", "trial"),
        ("control", "updated", "some-other-branch"),
        ("impact", "nearest", 6.3),
        ("impact", "available", [5, 7.601]),
        ("impact", "requiresChange", False),
        ("proposal", "slack", 0.001),
        ("proposal", "reach", 7.599),
        ("proposal", "y", 4.401),
    ],
)
def test_rehash_cannot_substitute_a_different_offer(section, field, value):
    data = load(ROOT / "series.json")
    receipt = data["nearest"]
    receipt["report"][section][field] = value
    receipt["fingerprint"] = signed(receipt["report"])
    raw = samples()
    with pytest.raises(AssertionError):
        review(data["versions"][3], receipt, raw["shifted"], raw["D"], 1, nearest=True)


def test_same_bytes_do_not_make_series_interchangeable():
    data = load(ROOT / "series.json")
    data["fork"]["base"] = data["versions"][0]["ref"]
    with pytest.raises(AssertionError):
        fork(data)


def test_old_export_can_finish_after_next_revision_without_switching_parts():
    observed = load(ROOT / "timing.json")
    versions = load(ROOT / "series.json")["versions"]
    checks = load(ROOT / "independent.json")["archives"]
    clock = observed["overlapSeconds"]
    assert 0 < clock["generationStarted"] <= clock["listRequested"] < clock["listReturned"]
    assert (
        clock["listReturned"]
        <= clock["amendRequested"]
        < clock["amendReturned"]
        < clock["oldReturned"]
    )
    assert observed["mixedParent"] == 409
    assert len(observed["changed"]) == 2
    for out, key, num in [
        (observed["old"], "shifted", 4),
        *((x, "D", 5) for x in observed["changed"]),
    ]:
        assert out["revision"] == num
        assert out["design"] == versions[num - 1]["fingerprint"]
        assert out["reach"] == versions[num - 1]["control"]["reach"]
        for k in ("jaw", "screw", "parent", "neighborGap"):
            assert out[k] == checks[key][k]
    for changed in observed["changed"]:
        secs = changed["seconds"]
        assert secs["total"] == pytest.approx(
            sum(v for k, v in secs.items() if k != "total"), abs=5e-5
        )


def test_rebuilt_documents_correspond_to_archived_native_parts():
    results = load(ROOT / "transfer" / "rebuild.json")["results"]
    for key, reach in (("D", 6.3), ("shifted", 17.2)):
        with ZipFile(ROOT / "transfer" / (key + ".zip")) as archive:
            for item in ("jaw", "screw", "fence"):
                ref = results[key][item]
                with ZipFile(BytesIO(archive.read("original.zip"))) as nested:
                    part = nested if item == "fence" else archive
                    with ZipFile(BytesIO(part.read(item + ".sc"))) as native:
                        assert ref["document"] == sha(native.read("document.json"))
                    expected = sha(part.read(item + ".step"))
                amount = 10.5 if item == "screw" else reach
                assert ref["parameter"] == ("stem" if item == "screw" else "reach")
                assert ref["amount"] == [amount, amount - 0.5, amount]
                a, b, c = ref["step"]
                assert a == c == expected != b
                assert all(path.startswith("cache/") for path in ref["cacheDifferences"])
