"""Short controlled solid tests, independent of the long STEP walk-through."""

from itertools import pairwise, product

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

from server.assembly import relation
from server.seat_check import translated
from server.travel_check import traverse


def motion(direction, center, *, d=16, required=1, side=0):
    key = "site-shaft"
    axis = "XYZ".index(direction[1])
    sign = 1 if direction[0] == "+" else -1

    def offset(along, across=0):
        xyz = [0, 0, 0]
        xyz[axis] = sign * along
        xyz[(axis + 1) % 3] = across
        return xyz

    origin = BRepPrimAPI_MakeBox(1, 1, 1).Shape()
    fixed = translated(origin, offset(center, side))

    def result(at):
        measured = relation(translated(origin, offset(at)), fixed, exact=True)
        return {
            "offset": at,
            "gaps": {key: measured["exactGap"]},
            "report": {"installed": {"shaft": measured}},
        }

    spec = {"direction": direction, "stage": "seated", "required": required}
    return traverse(spec, {key: fixed}, origin, result(0), result(d))


@pytest.mark.parametrize(("sign", "axis"), list(product("+-", "XYZ")))
def test_quarter_point(sign, axis):
    # Unit cubes are separated by 3 mm at the start and at the midpoint.
    t = motion(sign + axis, 4)
    assert t["status"] == "fail" and t["where"] == "inside"
    assert t["at"] == 4 and t["start"] == 3 and t["finish"] == 11
    assert t["witness"]["volume"] == 1 and t["witness"]["status"] == "interference"
    expected = [0, 0, 0]
    expected["XYZ".index(axis)] = -12 if sign == "+" else 12
    assert t["shift"] == expected


@pytest.mark.parametrize(("center", "where"), [(1, "start"), (17, "finish")])
def test_touch(center, where):
    t = motion("-Y", center)
    assert t["status"] == "fail" and t["where"] == where
    assert t["witness"]["status"] == "contact" and t["gap"] == 0


def test_interior_clearance_without_collision():
    t = motion("+Z", 8, side=1.75)
    assert t["start"] > 7 and t["finish"] > 7
    assert t["status"] == "fail" and t["gap"] == 0.75 and t["at"] == 8
    assert t["deficit"] == 0.25 and t["witness"]["status"] == "separate"


def test_positive_multispan():
    t = motion("-Z", 8, side=4)
    assert t["status"] == "pass" and 1 <= t["lower"] <= 3
    spans = t["checks"][0]["spans"]
    assert len(spans) > 1 and spans[0][0] == 0 and spans[-1][1] == 16
    assert all(a[1] == b[0] for a, b in pairwise(spans))


def test_no_proof_on_flat_equality():
    t = motion("+X", 8, side=2)
    assert t["status"] == "review" and t["gap"] == 1
    assert "unresolved" in t and "lower" not in t
