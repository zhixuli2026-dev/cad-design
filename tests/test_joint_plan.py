"""Independent fit, angular play, permission and extreme-value tests."""

import json
import math
from itertools import product
from pathlib import Path

import pytest
from test_joint import ALLOW, basis

from server.joint_plan import Basis, permission, solve

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data"


def form(**kw):
    row = json.loads((DATA / "v021/chain-cases.json").read_bytes())["proposal"]
    parent = {"request": row["request"], "receipt": row["receipt"]}
    return Basis.model_validate({**basis(parent), **kw})


@pytest.mark.parametrize(
    "text",
    [
        "禁止下装，两件可开孔，安装件可加宽至 28 mm",
        "取消" + ALLOW,
        ALLOW + "，不要动基座",
        ALLOW + "，只查上装",
        "从下方安装，安装件可加宽至 28 mm",
        "允许下装，两件可开孔，安装件可加宽至 28",
        "允许下装，两件可开孔，安装件可加宽至 28 cm",
        ALLOW.replace("28", "36.01"),
        ALLOW.replace("28", "15"),
        ALLOW.replace("28", "28.003"),
        "允许下装，两件可开孔，安装件加宽到 28 mm 或更宽",
        "上装不行就换成下面",
        "下方有空间就行",
    ],
)
def test_unknown_permission(text):
    with pytest.raises(ValueError):
        permission(text)


def test_scope_and_width():
    assert permission("从下方安装，允许两件开孔，安装件宽度不超过28毫米。") == 28
    assert solve(form(instruction="不改件，只查上装"), 28)["blocked"] == ["permission"]
    assert solve(form(instruction=ALLOW.replace("28", "27.99")), 28)["blocked"] == ["span"]
    assert "band" in solve(form(pitch="18"), 28)["blocked"]
    assert "base" in solve(form(axis="34.18"), 28)["blocked"]
    assert "foot" in solve(form(axis="33.41"), 28)["blocked"]
    for val in ("33.42", "34.17"):
        assert not solve(form(axis=val), 28)["blocked"]


@pytest.mark.parametrize(
    ("k", "v"),
    [
        ("authority", ""),
        ("radial", "0.201"),
        ("radial", "0.21"),
        ("depth", "9.99"),
        ("turn", "0"),
        ("turn", "5.01"),
        ("pitch", "26.01"),
        ("axis", "29.99"),
        ("process", "A" * 65),
        ("axis", "3.4e1"),
        ("hardware", " "),
        ("access", ""),
    ],
)
def test_out_of_scope(k, v):
    with pytest.raises(ValueError):
        solve(form(**{k: v}), 28)


def test_binding():
    one = form()
    on = solve(one, 28)
    for change in [
        {"pitch": "20"},
        {"axis": "34"},
        {"depth": "37"},
        {"radial": "0.01"},
        {"turn": "1.45"},
        {"process": "P2"},
        {"instruction": "只查上装"},
    ]:
        assert solve(form(**change), 28)["digest"] != on["digest"]
    one.parent.request.confirmed = False
    with pytest.raises(ValueError):
        solve(one, 28)
    with pytest.raises(ValueError):
        solve(form(), 28.1)


def test_integer_extremes_and_angular_limit():
    # Units of 0.001 mm. Independent construction of both hole axes and shoulder surfaces.
    count = 0
    for radial, pitch, axis in product(
        (0, 10, 20, 30, 40, 50), (20, 22, 24), (33500, 33800, 34000, 34170)
    ):
        plan = solve(form(radial=str(radial / 1000), pitch=str(pitch), axis=str(axis / 1000)), 28)
        observations = []
        for signs in product((-1, 1), repeat=7):
            u, foot, db, da, leg, br, shoulder = signs
            x = axis + 100 * u + foot * radial
            hole = axis + db * radial
            edge = 36650 + 50 * da
            r = 1400 + br * 10
            observations.append(
                (
                    r - (1200 + shoulder * 5) - abs(x - hole),
                    edge - hole - r,
                    x - (31300 + 100 * u - leg * 100) - 1000,
                    edge - x - 2200,
                )
            )
            count += 1
        actual = [min(a) for a in zip(*observations, strict=True)]
        assert actual == [
            round(num * 1000)
            for num in (plan["fit"], plan["web"]["base"], plan["web"]["foot"], plan["web"]["head"])
        ]
        assert ("fit" in plan["misses"]) == (actual[0] < 20)
        # Rotation about the midpoint displaces the two shoulder centers in opposite directions.
        angle = math.radians(plan["play"])
        radius = pitch / 2
        chord = math.hypot(radius * math.sin(angle), radius * (1 - math.cos(angle)))
        assert chord == pytest.approx(0.215 + radial / 500)
        assert ("turn" in plan["misses"]) == (chord > pitch * math.sin(math.radians(0.75)))
    assert count == 9216


def test_reserves_are_not_display_rounding():
    assert "depth" not in solve(form(depth="32.50"), 28)["misses"]
    assert "depth" in solve(form(depth="32.49"), 28)["misses"]
    assert "turn" in solve(form(turn="1.32"), 28)["misses"]
    assert "turn" not in solve(form(turn="1.33"), 28)["misses"]
    assert "fit" not in solve(form(radial="0.03"), 28)["misses"]
    assert "fit" in solve(form(radial="0.04"), 28)["misses"]
