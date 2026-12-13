"""Exercise shape extremes through the limited worker, independent of saved reviews."""

from hashlib import sha256

import pytest
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt

from scripts.check_incoming import AXIS
from scripts.make_incoming import write_samples
from server.incoming import Placement, inspect_part


def block(offset=0):
    return BRepPrimAPI_MakeBox(gp_Pnt(offset, 0, 0), 30, 4, 6).Shape()


def compare(folder, first, second):
    # A small isolated block is sufficient as the stationary object for these shape tests.
    write_samples(folder, [("one", first), ("two", second), ("seat", block(100))])
    raw = (folder / "one.step").read_bytes()
    pose = Placement(base=1, sha256=sha256(raw).hexdigest(), x=45, y=0, z=60, rx=0, ry=0, rz=0)
    station = {
        "shaftZ": AXIS,
        "points": [[0, 0], [0, 64]],
        "target": None,
        "adopted": False,
        "stop": None,
    }
    return inspect_part(
        pose,
        raw,
        (folder / "seat.step").read_bytes(),
        station,
        other=(folder / "two.step").read_bytes(),
        comparison={"reference": "before", "sameDatum": True},
    )


def lugs(count):
    shape = block()
    for i in range(count):
        lug = BRepPrimAPI_MakeBox(gp_Pnt(1 + 2 * i, 1, 5), 1, 1, 2).Shape()
        shape = BRepAlgoAPI_Fuse(shape, lug).Shape()
    return shape


def test_disjoint_solids(tmp_path):
    result = compare(tmp_path, block(), block(32))
    assert result["shared"] == 0 and result["sharedMesh"] is None
    assert result["added"] == result["removed"] == 720
    assert result["plus"][0]["bounds"] == [77, 0, 60, 107, 4, 66]
    assert result["minus"][0]["bounds"] == [45, 0, 60, 75, 4, 66]


@pytest.mark.parametrize("add", [True, False])
def test_single_direction_at_region_limit(tmp_path, add):
    a, b = block(), lugs(12)
    r = compare(tmp_path, a, b) if add else compare(tmp_path, b, a)
    assert r["shared"] == 720
    zones = r["plus"] if add else r["minus"]
    assert (r["added"], r["removed"]) == ((12, 0) if add else (0, 12))
    assert not r["minus" if add else "plus"]
    assert [z["bounds"][0] for z in zones] == list(range(46, 70, 2))
    assert all(z["volume"] == 1 and not z["overlap"] for z in zones)


def test_over_region_limit_refused(tmp_path):
    with pytest.raises(ValueError, match="差区过多"):
        compare(tmp_path, block(), lugs(13))
