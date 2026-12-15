"""Keep a right-hand installation and its real probe faces when the supplier changes axes."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from scripts.check_fence import distance, near, overlap
from scripts.check_retainer import native
from scripts.check_shaft import move, read
from scripts.check_station import ROOT, load
from scripts.station_cases import URL, approval, design, send
from scripts.workpiece_cases import package
from server.engine import digest


@pytest.mark.parametrize(
    ("axis", "mapping", "center", "rotation"),
    [
        (
            "X",
            (0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0),
            [-17, 0, 125],
            [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
        ),
        (
            "Y",
            (1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0),
            [0, -17, -125],
            [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        ),
    ],
)
def test_rotated_supplier_part(tmp_path, web, axis, mapping, center, rotation):
    shape = move(read((ROOT / "small.step").read_bytes()), *mapping)
    path = tmp_path / "supplier.step"
    writer = STEPControl_Writer()
    assert writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
    assert writer.Write(str(path)) == IFSelect_RetDone
    source = path.read_bytes()
    expected = load(ROOT / "chain.json")["cases"]["small"]["report"]
    brief = "测L2，右端定位"
    receipt = design(web, source, brief)
    r = receipt["report"]
    assert (r["axis"], r["rotation"], r["center"]) == (axis, rotation, center)
    assert r["outcome"] == "ready" and r["diameter"] == 20 and r["target"]["name"] == "L2"
    assert r["chosen"]["end"]["name"] == "F5" and r["chosen"]["end"]["side"] == "right"
    assert r["chosen"]["y"] == 5.05 and r["chosen"]["reach"] == 17.05
    for key in ("geometry", "extremes", "checks", "window", "slack", "axes"):
        assert r["chosen"][key] == expected["chosen"][key]
    cmd = approval(receipt) | {"title": "外圆检测 " + axis, "reason": brief}
    assert send(web, source, cmd | {"axis": "Z"}, "create").status_code == 409
    record = send(web, source, cmd, "create").raise_for_status().json()["record"]
    assert record["dependencies"]["files"]["workpiece.step"] == digest(source)
    assert record["base"] is None and record["revision"] == 1 and record["start"] == receipt
    reopened = web.post(URL + "/reopen", json=record["ref"], timeout=90).raise_for_status().json()
    assert reopened["record"] == record and reopened["design"]["report"] == record["report"]
    if axis == "Y":
        with ZipFile(BytesIO(package(web, record))) as archive:
            assert json.loads(archive.read("study.json")) == record["report"]
            assert json.loads(archive.read("manifest.json"))["jaw"] == {
                "rotateZ": 0,
                "translate": [-12, 15, 11],
            }
            native(archive.read("jaw.sc"), "reach", 17.05)
            jaw = move(read(archive.read("jaw.step")), 1, 0, 0, -12, 0, 1, 0, 15, 0, 0, 1, 11)
            screw = read(archive.read("screw.step"))
            checks = json.loads(archive.read("checks.json"))
            for x, instance in zip((-6, 6), checks["screws"], strict=True):
                assert instance["xyz"] == [x, 19.5, 9]
                placed = move(screw, 1, 0, 0, x, 0, 1, 0, 19.5, 0, 0, 1, 9)
                near(distance(placed, jaw), 0)
                near(overlap(placed, jaw), 0)
