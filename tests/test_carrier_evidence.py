"""Ensure the independent audit notices physical changes even with a new receipt."""

import json

import pytest

from scripts.check_carrier import CASES, ROOT, audit, package, study
from scripts.check_reviews import fingerprint


def test_evidence():
    rows = list(audit())
    assert len(rows) == len(CASES) + 1
    assert [r[0] for r in rows if r[-1] == "nominal"] == [
        "base",
        "slim",
        "fractional",
        "signed",
        "split_a",
        "split_b",
        "web_edit",
    ]


@pytest.mark.parametrize(
    ("case", "path", "value"),
    [
        ("base", "geometry.matrix.3", 39),
        ("base", "geometry.bore.4", 3),
        ("collision", "geometry.contacts.seat.volume", 0),
        ("touch", "geometry.contacts.seat.status", "separate"),
        ("tight", "nominal", True),
        ("gap", "geometry.contacts.seat.passed", True),
        ("slim", "geometry.volume", 4586.190275),
        ("fractional", "geometry.areas.base", 80),
        ("bearing", "geometry.issues", []),
        ("outside", "request.outside", "41"),
        ("split_a", "geometry.rays.0.code", "P02"),
        ("split_b", "request.station", "A"),
        ("signed", "geometry.segments.0.gap", 19),
        ("base", "geometry.rays.1.distance", 6.8),
        ("base", "geometry.rays.0.channel.gap", 0),
        ("base", "request.headSource", ""),
        ("base", "source.neighbors.0.pose.x", 41),
        ("base", "pending", []),
    ],
)
def test_tamper(case, path, value):
    data = json.loads((ROOT / "carrier-cases.json").read_bytes())[case]
    dest = data
    keys = path.split(".")
    for key in keys[:-1]:
        dest = dest[int(key) if key.isdigit() else key]
    leaf = keys[-1]
    dest[int(leaf) if leaf.isdigit() else leaf] = value
    data["receipt"] = fingerprint({k: v for k, v in data.items() if k not in ("receipt", "head")})
    with pytest.raises(ValueError):
        study(case, data)


def test_tampered_zip(tmp_path):
    path = tmp_path / "carrier-v020.zip"
    path.write_bytes((ROOT / path.name).read_bytes() + b"!")
    with pytest.raises(ValueError, match="original example ZIP"):
        package(path)
