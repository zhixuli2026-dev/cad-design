"""Change a single field, rehash the public receipt and demand independent rejection."""

import csv
import json

import pytest

from scripts.check_reviews import fingerprint
from scripts.check_sight import FIELDS, ROOT, X_HIT, audit


def test_sight_csv():
    rows = list(audit())
    assert len(rows) == 39
    with (ROOT / "positions.csv").open(encoding="ascii", newline="") as source:
        assert list(csv.reader(source)) == [list(FIELDS), *[list(map(str, r)) for r in rows]]
    assert X_HIT == pytest.approx(15.716690325658249)


@pytest.mark.parametrize(
    ("label", "path", "bad"),
    [
        ("lost", "request.sight.axis", "-Y"),
        ("lost", "request.sight.source", "检测方案 Q09"),
        ("lost", "request.sight.confirmed", False),
        ("lost", "request.sight.target", "far-side"),
        ("lost", "request.sight.near", "2"),
        ("lost", "request.sight.yLow", "-3"),
        ("lost", "request.sight.x", "1"),
        ("lost", "neighbors.0.item.placement.z", 77),
        ("lost", "options.1.mechanical", False),
        ("lost", "options.1.eligible", True),
        ("lost", "options.1.sight.samples.0.deficit", 1),
        ("lost", "options.1.travel.lower", 55),
        ("lost", "options.0.issues", []),
        ("lost", "mechanicalRecommended", 0),
        ("probe", "options.1.sight.direction.0", 1),
        ("probe", "options.1.sight.reserve", 0),
        ("probe", "options.1.sight.samples.0.origin.0", 25),
        ("probe", "options.1.sight.samples.0.end.0", -15.71669),
        ("probe", "options.1.sight.samples.0.distance", 6),
        ("probe", "options.1.sight.samples.0.channels.0.status", "review"),
        ("probe", "options.1.sight.samples.0.channels.1.gap", 18),
        ("probe", "options.1.sight.samples.0.margin", 0.8),
        ("probe", "recommended", 2),
        ("signed", "options.1.sight.samples.1.shift.0", 0.2),
        ("signed", "options.1.sight.samples.2.at", 0),
        ("signed", "options.1.sight.proof", "nominal"),
        ("signed", "options.1.sight.selected", 0),
        ("signed", "options.2.deviation.status", "pass"),
        ("signed", "options.1.deviation.checks.0.spans.0.4", 10),
        ("signed", "options.1.deviation.shift.0", 0.2),
        ("signed", "options.2.deviation.deficit", 0),
        ("lateral", "options.1.deviation.checks.0.gap", 2.8),
        ("far", "options.1.sight.status", "pass"),
        ("screen", "options.1.sight.samples.0.block.point.0", 19),
        ("screen", "options.1.sight.samples.0.channels.2.at", 1),
        ("away", "options.1.sight.samples.0.distance", 6),
        ("parallel", "options.1.sight.samples.0.end.1", 0),
        ("band", "options.1.sight.samples.0.reason", "above"),
        ("edge", "options.1.sight.samples.0.boundary", "long"),
        ("self", "options.1.sight.samples.0.block.id", "site-seat"),
        ("close", "options.1.sight.samples.0.status", "pass"),
        ("lateral", "options.1.sight.proof", "nested"),
        ("old", "options.1.sight", {}),
        ("saved", "0.adjustment.sight.samples.2.distance", 7),
        ("saved", "0.adjustment.options.2.sight.status", "pass"),
        ("saved", "1.placement.x", 25),
        ("saved", "1.adjustment.key", "0" * 64),
        ("web_lost", "format", "cad-design/adjustment-4"),
        ("web_probe", "plan.options.1.sight.reason", "blocked"),
        ("web_screen", "before.placement.rz", 0),
        ("web_screen-plan", "receipt", "0" * 64),
    ],
)
def test_tampered_record(tmp_path, label, path, bad):
    selected = "sight-" + (label[4:] if label.startswith("web_") else "cases") + ".json"
    for file in ROOT.glob("sight-*.json"):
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
