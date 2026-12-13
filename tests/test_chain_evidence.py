"""Provenance changes and physical mutations after both public hashes are replaced."""

import json

import pytest

from scripts.check_chain import ROOT, audit, package, sample
from scripts.check_reviews import fingerprint


def test_independent_corner_table():
    rows = list(audit())
    assert len(rows) == 112
    assert {r[0] for r in rows if r[-1] == "pass"} == {"proposal", "manual", "web"}


@pytest.mark.parametrize(
    ("name", "field", "bad"),
    [
        ("proposal", "proof.mountMatrix.3", 99),
        ("proposal", "proof.baseMatrix.3", 0),
        ("proposal", "proof.cases.0.bounds.0", 31),
        ("proposal", "proof.cases.1.bore.4", 3),
        ("proposal", "proof.cases.2.sourceBore.1", -1),
        ("proposal", "proof.cases.2.rays.1.distance", 6.28),
        ("proposal", "proof.cases.1.rays.1.origin.0", 24),
        ("proposal", "proof.cases.1.rays.1.channels.3.status", "blocked"),
        ("proposal", "proof.cases.1.width", 4.7),
        ("proposal", "proof.cases.2.base.3", 39),
        ("proposal", "proof.cases.2.volume", 4586),
        ("proposal", "proof.cases.2.contact", 192),
        ("proposal", "proof.certificates.carrier-neighbor.safe", False),
        ("proposal", "proof.certificates.head-leg-0.lower", 4),
        ("proposal", "plan.proposal.margins.seat", 5),
        ("proposal", "plan.proposal.baseVolumeAdded", 0),
        ("proposal", "plan.proposal.interval.1", 8),
        ("proposal", "plan.permission.thin", 1),
        ("proposal", "plan.locked", []),
        ("proposal", "pending", []),
        ("locked", "state", "pass"),
        ("locked", "request.basis.mount", "0"),
        ("locked", "request.basis.parent.request.bearing", "4"),
        ("manual", "source.pose.x", 29),
        ("hit", "proof.cases.1.seat.volume", 0),
        ("reserve", "failed", []),
        ("short", "proof.cases.1.rays.1.status", "pass"),
        ("short", "request.basis.authority", ""),
    ],
)
def test_resealed(name, field, bad):
    record = json.loads((ROOT / "chain-cases.json").read_bytes())[name]
    v = record
    keys = [int(k) if k.isdigit() else k for k in field.split(".")]
    for k in keys[:-1]:
        v = v[k]
    v[keys[-1]] = bad
    plan = record["plan"]
    record["request"]["preview"] = plan["digest"] = fingerprint(
        {
            "basis": record["request"]["basis"],
            "result": {k: v for k, v in plan.items() if k != "digest"},
        }
    )
    record["receipt"] = fingerprint(
        {k: v for k, v in record.items() if k not in {"receipt", "head"}}
    )
    with pytest.raises(ValueError):
        list(sample(name, record))


def test_wrong_zip(tmp_path):
    path = tmp_path / "chain-web.zip"
    path.write_bytes((ROOT / "chain-v021.zip").read_bytes())
    with pytest.raises(ValueError, match="original design ZIP"):
        package(path)
