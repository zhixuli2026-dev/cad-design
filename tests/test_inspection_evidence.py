"""Change a single field, rehash the public receipt and demand independent rejection."""

import csv
import json

import pytest

from scripts.check_inspection import FIELDS, ROOT, audit
from scripts.check_reviews import fingerprint


def test_inspection_csv():
    rows = list(audit())
    assert len(rows) == 117
    with (ROOT / "positions.csv").open(encoding="ascii", newline="") as source:
        assert list(csv.reader(source)) == [list(FIELDS), *[list(map(str, r)) for r in rows]]


@pytest.mark.parametrize(
    ("label", "path", "bad"),
    [
        ("common", "request.inspection.source", "会议纪要 M13"),
        ("common", "request.inspection.mode", "split"),
        ("common", "request.inspection.tasks.1.owner", "B"),
        ("common", "request.inspection.tasks.1.code", "P01"),
        ("common", "request.inspection.tasks.1.revision", "R1"),
        ("common", "request.inspection.tasks.1.sight.x", "0"),
        ("common", "request.inspection.tasks.1.sight.near", "2"),
        ("common", "request.inspection.tasks.1.sight.source", "检测方案 Q08"),
        ("common", "request.inspection.confirmed", False),
        ("common", "coverage.tasks.0.passed", [2]),
        ("common", "coverage.tasks.1.passed", [1]),
        ("common", "coverage.common", [1]),
        ("common", "coverage.state", "ready"),
        ("common", "options.1.eligible", True),
        ("common", "options.2.mechanical", False),
        ("common", "recommended", 1),
        ("probe", "coverage.layouts.0.codes", ["P01"]),
        ("probe", "coverage.layouts.0.index", 1),
        ("probe", "options.2.readings.1.samples.0.origin.1", 0),
        ("probe", "options.2.readings.1.samples.0.end.0", 0),
        ("probe", "options.2.readings.0.samples.0.distance", 7),
        ("probe", "options.2.readings.1.samples.0.margin", 1),
        ("probe", "options.2.readings.1.code", "P01"),
        ("probe", "options.2.travel.lower", 12),
        ("split", "coverage.layouts.1.codes", ["P01", "P02"]),
        ("split", "coverage.layouts.1.station", "A"),
        ("split", "coverage.layouts.1.index", 1),
        ("split", "options.1.readings.1.status", "pass"),
        ("split", "options.1.readings.1.samples.0.reason", "hit"),
        ("split", "options.1.readings.1.samples.0.deficit", 1),
        ("split", "options.2.pose.x", 28),
        ("split", "options.2.eligible", False),
        ("either", "coverage.layouts.0.station", "B"),
        ("conflict", "coverage.common", []),
        ("conflict", "coverage.state", "ready"),
        ("pending", "coverage.pending", []),
        ("pending", "options.2.eligible", True),
        ("stranded", "coverage.state", "uncovered"),
        ("screen", "options.2.readings.1.samples.0.block.at", 3),
        ("screen", "options.2.readings.1.samples.0.block.point.1", 0),
        ("empty", "coverage.uncovered", []),
        ("empty", "options.1.readings.1.samples.0.distance", 42),
        ("edge", "coverage.tasks.1.review", []),
        ("edge", "options.2.readings.1.samples.0.boundary", "above"),
        ("signed", "options.2.readings.1.proof", "nominal"),
        ("signed", "options.2.deviation.lower", 2.5),
        ("signed", "options.2.readings.1.samples.1.shift.0", 0.2),
        ("trim", "options.2.readings.1.selected", 0),
        ("trim", "options.2.readings.1.samples.1.deficit", 0),
        ("solo", "request.sight", {}),
        ("legacy", "coverage", {}),
        ("saved", "0.adjustment.inspection.positions.0.pose.x", 29),
        ("saved", "0.adjustment.inspection.positions.1.readings.1.samples.0.distance", 6),
        ("saved", "0.adjustment.inspection.coverage.layouts.0.index", 2),
        ("saved", "0.adjustment.selected", 1),
        ("saved", "1.adjustment.options.2.readings.0.proof", "nominal"),
        ("saved", "1.adjustment.inspection.positions.0.deviation.lower", 1),
        ("saved", "2.adjustment.request.inspection.source", "M13"),
        ("web_common", "format", "cad-design/adjustment-5"),
        ("web_probe", "plan.coverage.common", []),
        ("web_split", "after.placement.x", 29),
        (
            "web_split-plan",
            "receipt",
            "0000000000000000000000000000000000000000000000000000000000000000",
        ),
    ],
)
def test_tampered_record(tmp_path, label, path, bad):
    selected = "inspection-" + (label[4:] if label.startswith("web_") else "cases") + ".json"
    for file in ROOT.glob("inspection-*.json"):
        name = file.name
        (tmp_path / name).write_bytes((ROOT / name).read_bytes())
    file = tmp_path / selected
    doc = json.loads(file.read_bytes())
    rec = (
        doc["saved"]
        if label == "saved"
        else doc
        if label.startswith("web_")
        else doc["cases"][label]
    )
    *parents, key = path.split(".")
    context = rec
    for p in parents:
        context = context[int(p) if p.isdigit() else p]
    name = int(key) if key.isdigit() else key
    assert isinstance(context, dict) and name not in context or context[name] != bad
    context[name] = bad
    if label != "saved" and not label.startswith("web_"):
        rec["receipt"] = fingerprint({k: v for k, v in rec.items() if k != "receipt"})
    file.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        list(audit(tmp_path))
