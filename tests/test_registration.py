"""Reference frames, signed distances and proper rotation, independent of the STEP samples."""

from itertools import permutations
from math import sqrt

import pytest

from server import registration as fit

SEED = {"sha256": "6" * 64, "base": 8, "x": 5, "y": 9, "z": 1, "rx": 19, "ry": 14, "rz": -45}
I, J, K = (1, 0, 0), (0, 1, 0), (0, 0, 1)
ZERO = (0, 0, 0)


def plane(i, n, c=ZERO):
    return {"id": i, "n": list(n), "center": list(c)}


def catalog(*faces):
    return {"sha256": SEED["sha256"], "planes": list(faces)}


SOURCE = catalog(plane(15, I), plane(2, J), plane(4, K))
TARGET = catalog(plane(7, J), plane(8, K), plane(1, I))


def link(p, b, text="同向贴合"):
    return {"part": p, "base": b, "rule": text}


ABC = [link(15, 7, "同向偏移 −8.25 毫米"), link(2, 8, "同向偏置 5mm"), link(4, 1, "同向偏置 +1 mm")]


def result(pairs, base=TARGET, part=SOURCE, seed=SEED):
    return fit.solve("a" * 64, base, part, fit.Selection(seed=seed, pairs=pairs))


def test_order_and_oblique():
    for order in permutations(ABC):
        out = result(order)
        assert out["matrix"] == [0, 0, 1, 1, 1, 0, 0, -8.25, 0, 1, 0, 5]
        assert out["state"] == "located"
        assert out["free"] == 0
    v = (1 / sqrt(2), 1 / sqrt(2), 0)
    fixed = catalog(plane(7, J), plane(8, (0, *v[:2]), (1, -8.25, 5)), plane(1, I))
    slant = catalog(plane(15, I), plane(2, v), plane(4, K))
    out = result([ABC[2], link(2, 8), ABC[0]], fixed, slant)
    assert out["state"] == "located"
    assert out["matrix"] == [0, 0, 1, 1, 1, 0, 0, -8.25, 0, 1, 0, 5]
    assert max(abs(f["residual"]) for f in out["rows"]) < 1e-7


@pytest.mark.parametrize("sign", [1, -1])
def test_gimbal_lock(sign):
    fixed = catalog(plane(7, (0, 0, -sign)), plane(8, I), plane(1, (0, -sign, 0)))
    out = result([link(15, 7), link(2, 8), link(4, 1)], fixed)
    assert out["state"] == "located"
    assert out["matrix"] == [0, 1, 0, 0, 0, 0, -sign, 0, -sign, 0, 0, 0]
    assert out["pose"]["ry"] == 90 * sign


def test_partial_antipodal_and_redundant():
    assert result([])["free"] == 6
    seed = dict(SEED, rx=0, ry=0, rz=0)
    row = link(15, 1, "反向偏置 -5.1 mm")
    one = result([row, row], seed=seed)
    assert one["dof"] == {"translation": 2, "rotation": 1, "axis": [1, 0, 0]}
    assert one["rows"][1]["role"] == "redundant"
    assert one["matrix"][:4] == [-1, 0, 0, -5.1] and one["matrix"][7::4] == [9, 1]
    two = result(ABC[:2])
    assert two["dof"] == {"translation": 1, "rotation": 0, "axis": [1, 0, 0]}
    assert two["pose"]["x"] == 5


def test_no_reflection_or_slide_to_hide_conflict():
    reflected = result([*ABC[:2], link(4, 1, "反向齐平")])
    assert reflected["issues"] == [{"index": 2, "reason": "orientation"}]
    assert reflected["state"] == "conflict"
    assert result([*ABC, link(15, 7)])["issues"] == [{"index": 3, "reason": "offset"}]
    assert result([link(15, 7), link(15, 8)])["state"] == "conflict"
    assert result([link(15, 7, "同向偏置 1000 mm")], catalog(plane(7, J, J)))["issues"] == [
        {"index": -1, "reason": "range"}
    ]
    with pytest.raises(ValueError):
        result([link(99, 7)])
    with pytest.raises(ValueError):
        result(ABC, seed=dict(SEED, sha256="7" * 64))


@pytest.mark.parametrize(
    "text",
    [
        "请挪一点",
        "朝左",
        "同向偏移 0.00001 mm",
        "同向对齐后平移 3",
        "同向偏置 1001",
        "反向偏置 2 cm",
        "反向偏置 1 0 mm",
        "同向偏移 1. 5 mm",
        "反向偏置 NaN",
        "同向偏置 -3°",
    ],
)
def test_no_guess(text):
    with pytest.raises(ValueError):
        fit.parse(text)


def permuted_boundary():
    """Simulate an exporter changing its entity order, independently of the STEP worker."""
    import json
    from copy import deepcopy

    from scripts.check_datum import ROOT, prior, shell

    saved = json.loads((ROOT / "reopen.json").read_bytes())["datum"]
    model = deepcopy(saved["part"])
    _, entities = shell((prior.ROOT / "elbow.step").read_bytes())
    model["sha256"] = "0" * 64
    # Put old faces 1..8 in slots 8..1 and reverse every loop.
    edges = {}
    for row in model["planes"]:
        old = row["id"]
        row["id"] = 9 - old
        edges[str(row["id"])] = [
            [[x / 1e6 for x in p] for p in reversed(edge)] for edge in reversed(entities[old][2])
        ]
    model["edges"] = edges
    model["planes"].reverse()
    return saved, model


def test_exporter_order_independent():
    from server.datum_compare import compare

    saved, model = permuted_boundary()
    value = compare(saved, model)
    assert value["state"] == "equivalent"
    (option,) = value["options"]
    assert [p["part"] for p in option["pairs"]] == [5, 8, 3]
    assert [p["base"] for p in option["pairs"]] == [5, 2, 6]
    assert option["matrix"] == [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]


def test_remap_across_three_axes():
    from server.datum_compare import compare

    saved, model = permuted_boundary()

    def change(p):
        x, y, z = p
        return [y + 3, z - 7, x + 5]

    for p in model["planes"]:
        p["center"] = change(p["center"])
        x, y, z = p["n"]
        p["n"] = [y, z, x]
    model["bounds"] = [3, -7, 5, 4.2, 10, 21]
    for key, items in model["edges"].items():
        model["edges"][key] = [[change(p) for p in edge] for edge in items]
    value = compare(saved, model)
    assert value["state"] == "frame"
    (option,) = value["options"]
    assert option["matrix"] == [0, 1, 0, 3, 0, 0, 1, -7, 1, 0, 0, 5]
    assert [p["part"] for p in option["pairs"]] == [5, 8, 3]


def test_plane_statistics_do_not_prove_edges():
    from server.datum_compare import compare

    saved, model = permuted_boundary()
    model["edges"]["1"][0][0][1] += 0.01
    value = compare(saved, model)
    assert value["state"] == "changed" and not value["options"]
    assert not value["deltaVolume"] and all(row["sameArea"] for row in value["affected"])


def test_missing_line_proof_requires_reselection():
    from server.datum_compare import compare

    saved, model = permuted_boundary()
    model["edges"] = {}
    value = compare(saved, model)
    assert value["state"] == "unknown" and not value["options"]
