"""Physically re-edit the two issued archives and verify the exchanged bodies."""

from hashlib import sha256
from math import pi
from zipfile import ZipFile

import pytest

from scripts.check_joint import ARCHIVES, ROOT
from server.base_model import resize
from server.carrier_model import change
from server.incoming_check import extent, read_part
from server.joint_check import holes
from server.route import volume


@pytest.mark.parametrize(("name", "expected"), ARCHIVES.items())
def test_edit_joint(tmp_path, name, expected):
    file = ROOT / name
    assert sha256(file.read_bytes()).hexdigest() == expected

    def body(data, n):
        path = tmp_path / "item.step"
        path.write_bytes(data)
        shape, faces = read_part(path, data)
        assert faces == n
        return shape

    with ZipFile(file) as z:
        carrier, base = z.read("carrier.sc"), z.read("base.sc")
        bolt = body(z.read("F2.step"), 7)
        assert extent(bolt) == [-2.2, -2.2, -2, 2.2, 2.2, 13]
        assert volume(bolt) == pytest.approx(pi * (2 * 2.2**2 + 9.75 * 1.2**2 + 3.25), abs=1e-6)
    for toe, length in [(2.6, 73.25), (2.7, 72.65)]:
        carrier, shape = change(carrier, 5.75, toe)
        part = body(shape, 13)
        assert extent(part) == pytest.approx([0, -28, 0, 5.75 + toe, 0, 46], abs=1e-6)
        assert volume(part) == pytest.approx(
            28 * 5.75 * (46 + toe) - pi * (5.75 * 6.25 + 8), abs=1e-6
        )
        holes(
            part,
            [("z", 1, [4.75, y - 1, 0, 6.75, y + 1, 4]) for y in (-25, -3)],
            ("x", 2.5, [0, -16.5, 34.5, 5.75, -11.5, 39.5]),
        )
        base, shape = resize(base, length)
        part = body(shape, 8)
        assert extent(part) == pytest.approx([0, 0, 0, length, 48, 10], abs=1e-6)
        assert volume(part) == pytest.approx(length * 480 - pi * 1.4**2 * 20, abs=1e-6)
        holes(part, [("z", 1.4, [68.6, y - 1.4, 0, 71.4, y + 1.4, 10]) for y in (13, 35)], None)
