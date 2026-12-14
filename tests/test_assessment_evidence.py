import json

import pytest
from test_practice_evidence import check_native_pair

from dev import find_cli
from scripts import check_assessment as audit
from scripts.check_practice import signed


@pytest.mark.parametrize("pitch,span", [(21, 26), (22, 28)])
def test_reedit_review(tmp_path, pitch, span):
    find_cli()
    check_native_pair(tmp_path, audit.DATA / f"M12-{pitch}.zip", pitch, span)


def test_delivered_review():
    assert audit.audit() == ["8be456e95736", "27c46da8eec1"]


@pytest.mark.parametrize(
    "path,value",
    [
        ("current.32.highCase.diameter", 32.0),
        ("current.32.ok", True),
        ("current.20.xMax", 4.0),
        ("current.32.margin", 0),
        ("affected", []),
        ("common", ["110"]),
        ("proposal.32.angle", 110),
    ],
)
def test_section_counterexamples(path, value):
    review = json.loads((audit.DATA / "board.json").read_bytes())["sections"]["32"]
    target = review
    *keys, field = path.split(".")
    for k in keys:
        target = target[k]
    target[field] = value
    with pytest.raises(ValueError):
        audit.verify_section(review, 32)


@pytest.mark.parametrize(
    "field,value",
    [
        ("origins", [[34, -11, 20], [34, 11, 20]]),
        ("room", 12),
        ("receipt", "0" * 64),
        ("state", "pass"),
        ("contact", 137.484957),
        ("pending", []),
        ("volume", 7702.666273),
        ("protected", 0),
        ("rays.P02.margin", 0.61669),
        ("rays.P02.source", "检测方案 Q08"),
    ],
)
def test_mixed_evidence(field, value):
    row = json.loads((audit.DATA / "board.json").read_bytes())["variants"]["21"]
    current = row["history"]
    *keys, k = field.split(".")
    for name in keys:
        current = current[name]
    current[k] = value
    with pytest.raises(ValueError):
        audit.verify_row(row, *audit.archive(audit.DATA, 21))


@pytest.mark.parametrize(
    "key,value",
    [
        ("approved", True),
        ("history", "22"),
        ("driver", 16),
        ("pitch", 22),
        ("geometryDiameter", 20),
        ("microns", 30),
        ("marginsMicrons", {}),
        ("compared", {}),
    ],
)
def test_resealed_download(key, value):
    data = json.loads((audit.DATA / "review.json").read_bytes())
    reports = {p: audit.archive(audit.DATA, p) for p in (21, 22)}
    del data["checksum"]
    data[key] = reports[22][0]["receipt"] if key == "history" else value
    with pytest.raises(ValueError, match="handover scope"):
        audit.verify_ticket(json.dumps({**data, "checksum": signed(data)}), 21, 32, reports)
