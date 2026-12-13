"""Independent corner enumeration, explicit language scopes and native round trips."""

import json
from hashlib import sha256
from itertools import product
from math import pi
from pathlib import Path
from zipfile import ZipFile

import pytest
from test_chain import ALLOWED, LOCKED, terms

from server.base_model import resize
from server.carrier_model import change
from server.chain_plan import Basis, authority, solve
from server.incoming_check import extent, read_part
from server.route import volume

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data"


def basis(**patch):
    parent = json.loads((DATA / "v020/carrier-cases.json").read_bytes())["base"]
    source = {"request": parent["request"], "receipt": parent["receipt"]}
    return Basis.model_validate({**terms(source), **patch})


@pytest.mark.parametrize(
    "instruction",
    [
        "不锁定检测头和邻件，底脚可调",
        "检测头和邻件不动，底脚可调，基座至少加长 0.1 mm",
        "锁定检测头和邻件，只改底脚，板厚最多减薄 0.2 mm",
        "检测头和邻件不动，底脚可调，基座最多加长 1 mm，但不要修改基座",
        "检测头和邻件不动，底脚可调，基座最多加长 3.01 mm",
        "检测头和邻件不动，底脚可调，板厚最多减薄 2.01 mm",
        "检测头和邻件不动，底脚可调，板厚最多减薄 1 cm",
        "检测头和邻件不动，底脚可调，基座最多加长 1 mm，基座不动",
        "检测头和邻件不动，底脚可调，基座最多加长 1",
        "底脚可调",
        "保持检测头和邻件不动",
        "固定检测头和邻件，底脚可调，贴合改为4",
        "检测头和邻件不动，底脚可调，允许移动邻件",
    ],
)
def test_unsupported_instructions(instruction):
    with pytest.raises(ValueError):
        authority(instruction)


def test_read_permissions():
    assert authority(LOCKED) == (0, 0)
    assert authority("固定检测头和邻件，底脚可调") == (0, 0)
    assert authority(
        "保持检测头和邻件不动；调整底脚；基座加长不超过 1 毫米，板厚减薄不超过 0.5 mm。"
    ) == authority(ALLOWED)
    plan = solve(
        basis(instruction="检测头与邻件锁定，调整底脚，基座最多加长0.64mm，板厚最多减薄0.25mm"), 28
    )
    assert plan["proposal"] is None and plan["need"]["blocked"] == ["extend"]
    plan = solve(
        basis(instruction="检测头与邻件锁定，调整底脚，基座最多加长0.65mm，板厚最多减薄0.24mm"), 28
    )
    assert plan["proposal"] is None and plan["need"]["blocked"] == ["thin"]
    assert solve(
        basis(instruction="检测头与邻件锁定，调整底脚，基座最多加长0.65mm，板厚最多减薄0.25mm"), 28
    )["proposal"]


def test_previous_seal_and_scope_are_inputs():
    b = basis()
    old = solve(b, 28)
    for other in [
        basis(process="最新版 K4"),
        basis(assembly="装配 K4"),
        basis(edge="接口 K4"),
        basis(authority="纪要 M2"),
    ]:
        data = solve(other, 28)
        assert data["digest"] != old["digest"] and data["proposal"] == old["proposal"]
    for changes in [
        {"mount": "0.001"},
        {"wallTol": "1.1"},
        {"toeTol": "-1"},
        {"edge": " "},
        {"reserve": "1e-1"},
        {"baseTol": ""},
        {"process": "K" * 65},
        {"manual": {"toe": "3", "wall": "6.1", "extra": "0.1"}},
    ]:
        with pytest.raises(ValueError):
            solve(basis(**changes), 28)


def test_zero_uncertainty_and_common_shift():
    b = basis(mount="0", toeTol="0", wallTol="0", baseTol="0", reserve="0", instruction=LOCKED)
    a = solve(b, 28)
    assert a["proposal"] == a["original"]
    assert a["original"]["interval"] == [3, 3]
    # A short foot is plate-limited. Common X motion drops out of width.
    b.parent.request.wall = "4.5"
    b.parent.request.toe = "1.7"
    b.parent.request.bearing = "4"
    b = Basis.model_validate(
        {
            **b.model_dump(),
            "manual": {"toe": "1.7", "wall": "4.5", "extra": "3"},
            "instruction": ALLOWED.replace("1 mm", "3 mm"),
        }
    )
    b.mount = "0.5"
    b.toeTol = "0.06"
    b.wallTol = "0.03"
    assert solve(b, 27)["manual"]["width"] == 6.11


def test_independent_interval_corners_and_minimal_change():
    # All computations here use integer hundredths and explicitly transform
    # each edge. No analytic extremum formula from the service is imported.
    n = verified = 0
    for e, h, j, k, r in product((0, 1, 10, 25, 40), (0, 10, 24), (0, 5, 11), (0, 5), (0, 10)):
        form = basis(
            mount=str(e / 100),
            toeTol=str(h / 100),
            wallTol=str(j / 100),
            baseTol=str(k / 100),
            reserve=str(r / 100),
            instruction=ALLOWED.replace(" 1 mm", " 3 mm").replace("0.5 mm", "2 mm"),
        )
        ans = solve(form, 28)

        def corners(w, t, p, e=e, h=h, j=j, k=k):
            nonlocal n
            results = []
            for a, b, c, d in product((-1, 1), repeat=4):
                x = 3400 + a * e
                l = x - (t + b * h)
                u = x + w + c * j
                edge = 3600 + p + d * k
                results.append((l - 3000, min(u, edge) - l, max(u, edge)))
                n += 1
            gap, width, right = zip(*results, strict=True)
            return min(gap), min(width), max(right)

        def meets(w, t, p, r=r):
            gap, width, right = corners(w, t, p)
            return gap >= 100 + r and width >= 500 + r and right <= 4000 - r

        for row in [ans["original"], ans["proposal"]]:
            assert row is not None
            w, t, p = [round(100 * row[key]) for key in ("wall", "toe", "extra")]
            assert tuple(round(100 * row[key]) for key in ("gap", "width", "outside")) == corners(
                w, t, p
            )
        assert meets(w, t, p)
        if p > 0:
            assert not meets(w, t, p - 1)
            assert not meets(w, t + 1, p - 1)
        if w < 600:
            assert not meets(w + 1, t, p)
        verified += 1
    assert verified == 180 and n >= 5760


def test_edit_delivered_plate_and_mount(tmp_path):
    from scripts.check_chain import ARCHIVES

    for name, expected in ARCHIVES.items():
        pack = DATA / "v021" / name
        if sha256(pack.read_bytes()).hexdigest() != expected:
            pytest.fail("untrusted file")
        with ZipFile(pack) as z:
            mount = z.read("carrier.sc")
            base = z.read("base.sc")
        for w, t, length in [(5, 2.5, 73), (5.75, 2.7, 72.65)]:
            base, raw = resize(base, length)
            out = tmp_path / "base.step"
            out.write_bytes(raw)
            shape, count = read_part(out, raw)
            assert count == 6 and extent(shape) == [0, 0, 0, length, 48, 10]
            assert volume(shape) == pytest.approx(length * 48 * 10, abs=1e-6)
            mount, raw = change(mount, w, t)
            out = tmp_path / "carrier.step"
            out.write_bytes(raw)
            shape, count = read_part(out, raw)
            assert count == 9 and extent(shape) == pytest.approx(
                [0, -16, 0, w + t, 0, 46], abs=1e-6
            )
            assert volume(shape) == pytest.approx((16 * (46 + t) - pi * 6.25) * w, abs=1e-6)
