"""The assertions below are for this one engineering fixture, not a general CAD test."""

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from server.bracket import normalized_thickness, seed_script
from server.engine import (
    InspectionError,
    digest,
    encoded,
    inspect_saved,
    invoke,
    rebuild,
)


def assert_part(part, value):
    check = part.report
    assert check["ok"] and all(check["checks"].values())
    assert check["samples"] == [value] * 3
    assert check["mountZ"] == [0, 0, 0]
    assert check["bounds"] == [0, -60, -30, 40, 0, 0]
    assert check["driver"] == f"{value:g} mm"
    assert check["nativeSha256"] == digest(part.native)
    assert check["stepSha256"] == digest(part.step)
    for hole, y in zip(check["holes"], [-15, -45], strict=True):
        assert hole == {
            "center": [25, y],
            "diameter": 8,
            "through": True,
            "clearRays": 5,
            "depth": value,
        }
    (mount,) = [f for f in part.mesh["faces"] if f["role"] == "mount"]
    assert set(mount["positions"][2::3]) == {0}
    assert len(part.mesh["edges"]) >= 24


def test_reopen_and_branch():
    six = rebuild()
    assert_part(six, 6)
    eight = rebuild(six.native, 8)
    assert_part(eight, 8)
    for thickness in (7, 9):
        next_part = rebuild(eight.native, thickness)
        assert_part(next_part, thickness)
    with TemporaryDirectory() as tmp:
        (Path(tmp) / "part.sc").write_bytes(six.native)
        restored = inspect_saved(Path(tmp), 6)
        assert_part(restored, 6)
        assert restored.native == six.native


@pytest.mark.parametrize("depth,open_count", [(8, 5), (4, 0)])
def test_legacy_driver_blocked(depth, open_count):
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        (directory / "source.json").write_bytes(encoded(seed_script(legacy=True)))
        invoke(directory, "run", "source.json", "--save", "legacy.sc", "--quiet")
        invoke(
            directory,
            "run",
            "legacy.sc",
            "--param",
            f"thickness={depth} mm",
            "--save",
            "part.sc",
            "--quiet",
        )
        with pytest.raises(InspectionError) as exc:
            inspect_saved(directory, depth)
        check = exc.value.report
        assert check["checks"]["solid"]
        assert check["samples"] == [6, 6, 6]
        assert all(h["clearRays"] == open_count for h in check["holes"])
        assert not check["checks"]["thickness"] and not check["checks"]["history"]


@pytest.mark.parametrize("value", [0, 3.99, 12.01, 7.444, True, float("nan"), float("inf")])
def test_limits(value):
    with pytest.raises(ValueError):
        normalized_thickness(value)
