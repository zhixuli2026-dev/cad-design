"""Prove a recomputed digest cannot mask invalid engineering evidence."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_saddle as audit
from scripts.check_practice import signed


def publish(record, name):
    record[name] = signed({k: v for k, v in record.items() if k != name})


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("plan.control.lockSpacing", False),
        ("plan.limit", 56),
        ("plan.parent", "0" * 64),
        ("plan.inputs.owner", ""),
        ("plan.initial.remaining", 0.9),
        ("plan.reserve", 1),
        ("plan.tools.jaw1", [41.5, 3, 43, 44, 7, 49]),
        ("plan.minWidth", 26),
        ("pending", []),
        ("confirmation.grip", False),
        ("proof.envelope", [40.95, -13.6, 17.9, 46.05, 13.6, 52.1]),
        ("proof.joints.setting0.area", 20),
        ("proof.stop.area", 12),
        ("proof.grip.jaw1.opened.exactGap", 2),
        ("proof.grip.jaw0.sweep.status", "interference"),
        ("proof.grip.jaw0.clear.stop.lower", 0),
        ("proof.checks.shank1.lower", 6),
        ("proof.checks.base.safe", False),
        ("proof.channels.P02.movement", 0),
        ("proof.channels.P01.lower", 0),
        ("proof.volume", 1224),
        ("sequence", []),
        ("transforms.saddle", [1, 0, 0, 41.25, 0, 1, 0, -13, 0, 0, 1, 18]),
    ],
)
def test_detection(path, value):
    files = audit.read(audit.ROOT / "revised.zip")
    r = json.loads(files["saddle.json"])
    row = r
    *parts, last = path.split(".")
    for key in parts:
        row = row[key]
    assert row[last] != value
    row[last] = value
    publish(r["plan"], "preview")
    r["confirmation"]["preview"] = r["plan"]["preview"]
    publish(r, "receipt")
    files["saddle.json"] = json.dumps(r).encode()
    with pytest.raises(ValueError):
        audit.verify(files, True)


@pytest.mark.parametrize(
    "name", ["saddle.step", "saddle.sc", "block.step", "change.json", "setting.json"]
)
def test_substituted(name):
    files = audit.read(audit.ROOT / "revised.zip")
    files[name] = audit.read(audit.ROOT / "initial.zip")[name]
    if name == "saddle.step":
        r = json.loads(files["saddle.json"])
        r["step"] = audit.fingerprint(files[name])
        publish(r, "receipt")
        files["saddle.json"] = json.dumps(r).encode()
    with pytest.raises(ValueError):
        audit.verify(files, True)


def test_package():
    audit.main()
    invalid = BytesIO()
    with ZipFile(invalid, "w") as z:
        z.writestr("saddle.json", "{}")
    with pytest.raises(ValueError):
        audit.read(invalid)
