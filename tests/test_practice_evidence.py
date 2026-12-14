"""Challenge the public replay and physically change both issued native members."""

import csv
import json
from hashlib import sha256
from io import StringIO
from math import pi
from zipfile import ZipFile

import pytest

from dev import find_cli
from scripts.check_practice import ARCHIVES, DATA, FIELDS, audit, sample, signed
from server.base_model import resize
from server.carrier_model import change
from server.incoming_check import extent, read_part
from server.joint_check import holes
from server.route import volume


def test_delivery():
    rows = list(audit())
    assert len(rows) == 290
    assert {r[0] for r in rows if r[-1] == "pass"} == {"22", "21", "20"}
    stream = StringIO()
    csv.writer(stream).writerows([FIELDS, *rows])
    assert (DATA / "choices.csv").read_bytes() == stream.getvalue().encode("ascii")


@pytest.mark.parametrize(
    ("path", "wrong"),
    [
        ("source", "0" * 64),
        ("mode", "tool"),
        ("choice.driver", 16),
        ("choice.pitch", 19),
        ("saved", 1120.1),
        ("layout.play", 1.1),
        ("layout.fit", 0.145),
        ("layout.room", 4),
        ("proof.positions.1.floor.exactGap", 2),
        ("proof.positions.0.origin.1", -10),
        ("proof.base.3", 0),
        ("proof.plateVolume", 0),
        ("proof.protected", 30),
        ("proof.through.1.1", 3),
        ("proof.rays.0.status", "fail"),
        ("proof.certificates.driver1-leg-0.safe", False),
        ("chain.cases.3.rays.1.margin", 1),
        ("chain.cases.2.width", 5.5),
        ("state", "review"),
        ("pending", []),
    ],
)
def test_rewritten_proof(path, wrong):
    record = json.loads((DATA / "practice-cases.json").read_bytes())["cases"]["21"]
    obj = record
    *keys, last = path.split(".")
    for k in keys:
        obj = obj[int(k) if k.isdigit() else k]
    obj[int(last) if last.isdigit() else last] = wrong
    del record["receipt"]
    record["receipt"] = signed(record)
    with pytest.raises(ValueError):
        list(sample("21", record))


@pytest.mark.parametrize("name", ARCHIVES)
def test_reedit(tmp_path, name):
    find_cli()
    key, expected = ARCHIVES[name]
    path = DATA / name
    assert sha256(path.read_bytes()).hexdigest() == expected
    check_native_pair(tmp_path, path, int(key), 26)


def check_native_pair(tmp_path, path, pitch, span):
    half = pitch / 2
    center = -span / 2
    with ZipFile(path) as pkg:
        mount, base = pkg.read("carrier.sc"), pkg.read("base.sc")

        def read(raw, n):
            f = tmp_path / "part.step"
            f.write_bytes(raw)
            shape, faces = read_part(f, raw)
            assert faces == n
            return shape

        assert extent(read(pkg.read("F2.step"), 7)) == [-2.2, -2.2, -2, 2.2, 2.2, 13]
        for toe, length in [(2.6, 73.25), (2.7, 72.65)]:
            mount, plate = change(mount, 5.75, toe)
            base, step = resize(base, length)
            solid = read(plate, 13)
            platform = read(step, 8)
            assert extent(solid) == pytest.approx([0, -span, 0, 5.75 + toe, 0, 46], abs=1e-6)
            assert volume(solid) == pytest.approx(
                span * 5.75 * (46 + toe) - pi * (5.75 * 6.25 + 8), abs=1e-6
            )
            assert extent(platform) == pytest.approx([0, 0, 0, length, 48, 10], abs=1e-6)
            assert volume(platform) == pytest.approx(480 * length - pi * 1.4**2 * 20, abs=1e-6)
            holes(
                solid,
                [
                    ("z", 1, [4.75, y - 1, 0, 6.75, y + 1, 4])
                    for y in (center - half, center + half)
                ],
                ("x", 2.5, [0, center - 2.5, 34.5, 5.75, center + 2.5, 39.5]),
            )
            holes(
                platform,
                [("z", 1.4, [68.6, y - 1.4, 0, 71.4, y + 1.4, 10]) for y in (24 - half, 24 + half)],
                None,
            )
