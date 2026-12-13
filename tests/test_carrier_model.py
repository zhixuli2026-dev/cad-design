"""Exercise the native history through repeated edits, including a return to the first size."""

import math

import pytest
from OCP.GeomAbs import GeomAbs_Cylinder

from server.carrier_check import faces
from server.carrier_model import build, change
from server.incoming_check import extent, read_part
from server.route import volume


def test_native_edit_cycle(tmp_path):
    native = None
    path = tmp_path / "carrier.step"
    for wall, toe in [(6, 3), (5, 6), (7, 2.5), (4.01, 1.09), (8, 8), (6, 3)]:
        native, raw = build(wall, toe) if native is None else change(native, wall, toe)
        path.write_bytes(raw)
        shape, n = read_part(path, raw)
        assert n == 9
        assert extent(shape) == pytest.approx([0, -16, 0, wall + toe, 0, 46], abs=1e-6)
        assert volume(shape) == pytest.approx(
            16 * wall * (46 + toe) - math.pi * 6.25 * wall, abs=1e-5
        )
        holes = [extent(f) for f, s in faces(shape) if s.GetType() == GeomAbs_Cylinder]
        assert len(holes) == 1
        assert holes[0] == pytest.approx([0, -10.5, 34.5, wall, -5.5, 39.5], abs=1e-6)


def test_delivered_source_reopens(tmp_path):
    # Only the two immutable samples checked into this repo, never client input.
    from hashlib import sha256
    from zipfile import ZipFile

    from scripts.check_carrier import PACKS, ROOT

    for name, checksum in PACKS.items():
        archive = ROOT / name
        if sha256(archive.read_bytes()).hexdigest() != checksum:
            pytest.fail("Unrecognized native sample")
        with ZipFile(archive) as z:
            native = z.read("carrier.sc")
            path = tmp_path / "model.step"
            path.write_bytes(z.read("carrier.step"))
            shape, _ = read_part(path, path.read_bytes())
            baseline = volume(shape)
            original = 6 if name == "carrier-v020.zip" else 5
            assert baseline == pytest.approx((16 * 49 - 6.25 * math.pi) * original, abs=1e-5)
        for w, t in ((7, 1.5), (original, 3)):
            native, raw = change(native, w, t)
            path.write_bytes(raw)
            shape, count = read_part(path, raw)
            assert count == 9
            assert extent(shape) == pytest.approx([0, -16, 0, w + t, 0, 46], abs=1e-6)
            assert volume(shape) == pytest.approx((16 * (46 + t) - 6.25 * math.pi) * w, abs=1e-5)
        assert volume(shape) == pytest.approx(baseline, abs=1e-6)
