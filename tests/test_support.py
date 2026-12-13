import pytest

from server.section import BASE, analyze, drivers, limits
from server.support import interpret


def test_grid_and_impact():
    a = analyze(BASE, 0.03, True)
    assert a["common"] == ["110"] and drivers(a["proposal"]) == BASE
    b = analyze(BASE, 0.032, True)
    assert b["affected"] == ["32"] and not b["common"] and b["proposal"] is None
    c = analyze(BASE, 0.032, False)
    assert drivers(c["proposal"]) == {"20": BASE["20"], "32": {"angle": 120, "height": 41.52}}
    assert c["current"]["32"]["zMax"] == pytest.approx(60.10022351, abs=1e-8)
    assert c["choices"]["120"]["20"]["reason"] == "接触越界"
    assert c["current"]["32"]["highCase"]["diameter"] == 32.1
    assert c["current"]["32"]["highCase"]["beta"] == 54.98
    assert c["proposal"]["32"]["margin"] > 0


def test_only_check():
    assert interpret(
        "工艺部门把装入后的交线偏差改为 ±0.032 mm。先查哪里受影响，别改模型。", 0.03, True
    ) == ("check", 0.032, True)
    assert interpret("只试改大件到120°", 0.032, True) == ("large120", 0.032, True)
    with pytest.raises(ValueError):
        interpret("先查影响，移动检测头", 0.032, True)
    with pytest.raises(ValueError):
        limits(32, 110, 40.465, 0.032)


def test_wrong_shape_and_path(tmp_path):
    from dev import find_cli
    from server.engine import rebuild
    from server.inspection import read_shape
    from server.seat import build_seat
    from server.seat_check import measure_seat

    find_cli()
    p = build_seat(20, 110, 47.79)
    path = tmp_path / "sample.step"
    path.write_bytes(p.step)
    r = measure_seat(read_shape(path), 20, 110, 47.80)
    assert not r["ok"] and not r["checks"]["height"]
    samples = p.report["study"]["samples"]
    assert samples[1]["seat"]["boxOverlap"] and samples[1]["seat"]["gap"] == pytest.approx(0.819152)
    assert samples[0]["obstacle"]["status"] == samples[-1]["obstacle"]["status"] == "separate"
    assert samples[3]["obstacle"]["volume"] == 576
    path.write_bytes(rebuild().step)
    assert not measure_seat(read_shape(path), 20, 110, 47.79)["ok"]
