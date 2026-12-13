"""Change a single field, rehash the public receipt and demand independent rejection."""

import csv
import json

import pytest

from scripts.check_reviews import fingerprint
from scripts.check_travel import FIELDS, ROOT, audit, gap


def test_motion_csv():
    rows = list(audit())
    assert len(rows) == 35
    with (ROOT / "positions.csv").open(encoding="ascii", newline="") as source:
        assert list(csv.reader(source)) == [list(FIELDS), *[list(map(str, r)) for r in rows]]
    assert gap("neighbor-0", 65, "B", "H") == pytest.approx(9.962429422585638)


@pytest.mark.parametrize(
    ("label", "path", "bad"),
    [
        ("cross", "request.travel.stage", "retracted"),
        ("cross", "request.travel.confirmed", False),
        ("cross", "request.travel.source", "调节工序 S07"),
        ("cross", "request.travel.clearance", "0.5"),
        ("cross", "request.direction", "-X"),
        ("cross", "neighbors.0.item.placement.x", 40),
        ("cross", "options.1.terminal", False),
        ("cross", "options.1.eligible", True),
        ("cross", "options.1.travel.where", "start"),
        ("cross", "options.1.travel.at", 40),
        ("cross", "options.1.travel.shift.0", 20),
        ("cross", "options.1.travel.witness.zone.2", 84),
        ("cross", "options.1.travel.witness.volume", 0),
        ("cross", "options.1.travel.checks.3.finish", 13),
        ("quarter", "options.1.travel.checks.0.spans.1.0", 41),
        ("quarter", "options.1.travel.checks.1.spans.1.1", 79),
        ("quarter", "options.1.travel.checks.1.spans.1.2", 81),
        ("quarter", "options.1.travel.checks.2.spans.0.3", 83),
        ("probe", "recommended", 2),
        ("probe", "terminalRecommended", 0),
        ("probe", "options.1.travel.checks.0.id", "site-pin"),
        ("probe", "options.1.travel.checks.1.spans.0.4", 30),
        ("probe", "options.1.travel.witness.closest.1.0", 19),
        ("probe", "options.1.travel.reserve", 0),
        ("start", "options.5.deviation.status", "review"),
        ("start", "options.5.travel.witness.volume", 48),
        ("start", "options.5.travel.status", "pass"),
        ("start", "options.6.terminal", True),
        ("single", "options.4.travel.lower", 3),
        ("reverse", "options.1.travel.shift.0", -1.5),
        ("finish", "options.1.travel.deficit", 0),
        ("rounded", "options.1.travel.checks.3.status", "pass"),
        ("threshold", "options.1.travel.checks.3.unresolved.1", 11),
        ("old", "options.1.terminal", True),
        ("saved", "0.adjustment.options.2.travel.status", "pass"),
        ("saved", "0.adjustment.key", "0" * 64),
        ("saved", "1.adjustment.travel.at", 2),
        ("saved", "2.placement.x", 26.5),
        ("web_cross", "format", "cad-design/adjustment-3"),
        ("web_probe", "plan.options.1.travel.status", "review"),
    ],
)
def test_tampered_record(tmp_path, label, path, bad):
    selected = "travel-" + (label[4:] if label.startswith("web_") else "cases") + ".json"
    for name in ("travel-cases.json", "travel-probe.json", "travel-cross.json"):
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
