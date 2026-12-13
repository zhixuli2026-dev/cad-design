"""Tamper even with recomputed public digests. The numeric evidence must still fail."""

import json

import pytest

from scripts.check_joint import ROOT, audit, package, sample
from scripts.check_reviews import fingerprint


def test_table():
    rows = list(audit())
    assert len(rows) == 348
    assert {r[0] for r in rows if r[-1] == "pass"} == {"pass", "web", "edit"}
    assert min(r[5] for r in rows) == -2 and max(r[5] for r in rows) == 18


@pytest.mark.parametrize(
    ("name", "field", "bad"),
    [
        ("pass", "request.basis.authority", "自定"),
        ("pass", "request.basis.instruction", "只查上装"),
        ("pass", "request.basis.pitch", "24"),
        ("pass", "request.basis.parent.receipt", "x"),
        ("pass", "request.confirmed", False),
        ("pass", "source.proof.cases.1.width", 0),
        ("pass", "layout.web.base", 0.11),
        ("pass", "layout.top.deficit", 0.1),
        ("pass", "layout.span", 30),
        ("pass", "layout.pitch", 21),
        ("pass", "layout.axis", 33.2),
        ("pass", "layout.range.0", 33.41),
        ("pass", "proof.through.0.0", 32),
        ("pass", "proof.blindAndHead.1.3", 31),
        ("pass", "proof.positions.0.origin.1", 0),
        ("pass", "proof.positions.0.annulus", 0),
        ("pass", "proof.plate.7", 12),
        ("pass", "proof.base.3", 36),
        ("pass", "proof.protected", 45),
        ("pass", "proof.plateVolume", 76),
        ("pass", "proof.baseVolume", 100),
        ("pass", "proof.rays.0.end.0", 11),
        ("pass", "proof.rays.1.status", "blocked"),
        ("pass", "proof.certificates.driver1-leg-0.safe", False),
        ("pass", "pending", []),
        ("pass", "proof.certificates.carrier-seat.lower", 0.05),
        ("blocked", "proof.positions.0.floor.volume", 0),
        ("blocked", "failed", []),
        ("blocked", "layout.room", 1),
        ("loose", "layout.fit", 0.015),
        ("angle", "layout.play", 0.01),
        ("angle", "state", "pass"),
        ("angle", "unproven", []),
        ("edit", "proof.contact", 137.484957),
    ],
)
def test_tamper(name, field, bad):
    d = json.loads((ROOT / "joint-cases.json").read_bytes())[name]
    v = d
    keys = [int(x) if x.isdigit() else x for x in field.split(".")]
    for k in keys[:-1]:
        v = v[k]
    v[keys[-1]] = bad
    layout = d["layout"]
    d["request"]["preview"] = layout["digest"] = fingerprint(
        {
            "basis": d["request"]["basis"],
            "result": {k: v for k, v in layout.items() if k != "digest"},
        }
    )
    d["receipt"] = fingerprint({k: v for k, v in d.items() if k not in ("receipt", "head")})
    with pytest.raises(ValueError):
        list(sample(name, d))


def test_archive_swap(tmp_path):
    path = tmp_path / "joint-web.zip"
    path.write_bytes((ROOT / "joint-v022.zip").read_bytes())
    with pytest.raises(ValueError, match="archive"):
        package(path)
