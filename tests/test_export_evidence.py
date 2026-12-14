"""Validate the delivered export files, task identities and service timeline offline."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts.check_exports import ROOT, audit, load, sha, validate


def test_all_job_receipts_and_eight_real_packages():
    assert audit(ROOT) == load(ROOT / "independent.json")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("source", "different"),
        ("series", "different"),
        ("reach", 6.3),
        ("land", "L2"),
        ("revision", 5),
        ("unit", "cm"),
        ("datum", "F2"),
        ("design", "unrelated"),
        ("job.phase", "checking"),
        ("job.failure", "storage"),
        ("job.updated", "2001-01-01T00:00:00+00:00"),
    ],
)
def test_wrong_delivery_label(key, value):
    journal = load(ROOT / "service" / "journal.json")
    old, new = journal["versions"]
    receipt = journal["status"][0]
    if key.startswith("job."):
        receipt["job"][key.split(".")[1]] = value
    else:
        receipt[key] = value
    with pytest.raises(AssertionError):
        validate(old, new, receipt)


def test_download_receipt_belongs_to_one_saved_revision():
    journal = load(ROOT / "service" / "journal.json")
    old, new = journal["versions"]
    with pytest.raises(AssertionError):
        validate(old, new, journal["status"][1])
    with pytest.raises(AssertionError):
        validate(old, old, journal["status"][0])


def test_step_rebuild_restored_the_delivered_geometry():
    transfer = ROOT / "transfer"
    results = load(transfer / "rebuild.json")["results"]
    for key, reach in (("shifted", 17.2), ("D", 6.3)):
        with (
            ZipFile(transfer / (key + ".zip")) as z,
            ZipFile(BytesIO(z.read("original.zip"))) as parent,
        ):
            for name in ("jaw", "screw", "fence"):
                f = parent if name == "fence" else z
                row = results[key][name]
                amount = 10.5 if name == "screw" else reach
                assert row["amount"] == [amount, amount - 0.5, amount]
                with ZipFile(BytesIO(f.read(name + ".sc"))) as native:
                    assert row["document"] == sha(native.read("document.json"))
                first, modified, restored = row["step"]
                assert first == restored == sha(f.read(name + ".step")) != modified
                assert all(s.startswith("cache/") for s in row["cacheDifferences"])
