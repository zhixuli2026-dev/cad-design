"""Known intersections, rigidly transformed local axes and controlled occlusion."""

import math

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt

from server.incoming_check import Rejected
from server.sight_check import channel, first_hit, inspect_sight, launch


@pytest.mark.parametrize(
    ("point", "ray", "reason"),
    [
        ((20, 0, 0), (1, 0, 0), "away"),
        ((20, 0, 0), (0, 1, 0), "parallel"),
        ((20, 0, 17), (-1, 0, 0), "miss"),
        ((20, 0, 16), (-1, 0, 0), "edge"),
        ((20, 36, 0), (-1, 0, 0), "edge"),
        ((20, 36.01, 0), (-1, 0, 0), "end"),
        ((12, 0, 0), (-1, 0, 0), "inside"),
        ((16, 0, 0), (-1, 0, 0), "edge"),
    ],
)
def test_miss_or_unresolved(point, ray, reason):
    assert first_hit(point, ray, 0) == (reason, None)


def test_near_surface_and_euler_direction():
    # Initial point lies on x=20 and aims diagonally in both X and Y.
    d = math.sqrt(0.5)
    status, length = first_hit((20, -3, 0), (-d, d, 0), 0)
    assert status == "hit" and length == pytest.approx(4 / d)
    assert -3 + d * length == pytest.approx(1)
    shape = BRepPrimAPI_MakeBox(gp_Pnt(20, -5, -4), 5, 8, 8).Shape()
    pose = {"x": 20, "y": -3, "z": 0, "rx": 0, "ry": 0, "rz": 45}
    point, ray, cardinal = launch({"local": [0, 0, 0], "axis": "+Y"}, pose, shape)
    assert not cardinal and ray == pytest.approx([-d, d, 0])
    assert point == [20, -3, 0]
    with pytest.raises(Rejected):
        launch({"local": [50, 0, 0], "axis": "+Y"}, pose, shape)


@pytest.mark.parametrize(("low", "position"), [(17, 2), (19.5, 0), (15, 4), (21, None)])
def test_bounded_line_and_first_entry(low, position):
    block = BRepPrimAPI_MakeBox(gp_Pnt(low, -1, -1), 1, 2, 2).Shape()
    channel_check = channel("site-pin", block, [20, 0, 0], [-1, 0, 0], [16, 0, 0], 4)
    if position is None:
        assert channel_check["status"] == "clear"
    else:
        assert channel_check["status"] == "blocked" and channel_check["at"] == pytest.approx(
            position
        )


def test_signed_parallel_channel():
    # A +Y local beam rotated 90° points at -X. Specified -X error
    # increases the working distance at its negative end.
    pose = {"x": 20, "y": 0, "z": 0, "rx": 0, "ry": 0, "rz": 90}
    head = BRepPrimAPI_MakeBox(gp_Pnt(20, -2, -2), 2, 4, 4).Shape()
    spec = {"axis": "+Y", "local": [0, 0, 0], "window": [3.5, 4.4], "band": [-1, 1]}
    job = {
        "station": {"shaftZ": 0},
        "adjustment": {"sight": spec, "deviation": {"axis": "-X", "low": "-0.5", "high": "0.25"}},
    }
    result = inspect_sight(job, {"pose": pose}, head, {})
    assert result["status"] == "fail" and result["selected"] == 1
    assert result["samples"][1]["shift"] == [0.5, 0, 0]
    assert result["samples"][1]["deficit"] == pytest.approx(0.1)
    spec["window"][1] = 5
    result = inspect_sight(job, {"pose": pose}, head, {})
    assert result["proof"] == "nested" and result["status"] == "pass"
    assert all(s["end"] == pytest.approx([16, 0, 0]) for s in result["samples"])


def test_nearest_blocker_not_enumeration_order():
    pose = {"x": 20, "y": 0, "z": 0, "rx": 0, "ry": 0, "rz": 0}
    head = BRepPrimAPI_MakeBox(gp_Pnt(20, -2, -2), 2, 4, 4).Shape()
    spec = {"axis": "-X", "local": [0, 0, 0], "window": [2, 8], "band": [-1, 1]}
    job = {"station": {"shaftZ": 0}, "adjustment": {"sight": spec}}
    objects = {
        k: BRepPrimAPI_MakeBox(gp_Pnt(x, -1, -1), 0.5, 2, 2).Shape()
        for k, x in (("site-pin", 17), ("neighbor-0", 18))
    }
    result = inspect_sight(job, {"pose": pose}, head, objects)
    block = result["samples"][0]["block"]
    assert block["id"] == "neighbor-0" and block["at"] == pytest.approx(1.5)
