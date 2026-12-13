"""Counterexamples for review linkage and the independent geometry check."""

import json
from io import StringIO

import pytest

from scripts.check_reviews import DATA, audit, fingerprint, write

RECORDS = DATA / "v012"


def test_review_audit():
    rows = list(audit(RECORDS))
    stream = StringIO()
    write(stream, rows)
    assert stream.getvalue() == (RECORDS / "changes.csv").read_text(encoding="ascii")
    assert [r[5:8] for r in rows] == [
        (False, False, False),
        (False, True, False),
        (True, False, False),
        (False, False, True),
    ]


@pytest.mark.parametrize(
    "fault", ["source", "parent", "pose", "basis", "file", "volume", "lift", "export"]
)
def test_detect_inconsistent_archive(tmp_path, fault):
    rows = json.loads((RECORDS / "review-history.json").read_bytes())
    export = json.loads((RECORDS / "review-export.json").read_bytes())
    if fault == "source":
        rows[2]["item"]["issue"] = "H01-A"
    if fault == "parent":
        rows[3]["item"]["parent"] = rows[1]["item"]["ref"]
    if fault == "pose":
        rows[1]["item"]["placement"]["x"] = 25
    if fault == "basis":
        rows[3]["report"]["seat"] = rows[0]["report"]["seat"]
    if fault == "file":
        rows[2]["report"]["sha256"] = rows[1]["report"]["sha256"]
    if fault == "volume":
        rows[2]["report"]["volume"] = rows[1]["report"]["volume"]
    if fault == "lift":
        rows[3]["report"]["segments"][0]["witness"] = rows[0]["report"]["segments"][0]["witness"]
    if fault == "export":
        export["start"]["ref"]["id"] = export["review"]["ref"]["id"]
    # Rehash the measurements to exercise the independent checks as well.
    for row in rows:
        row["item"]["proof"] = fingerprint(row["report"])
    (tmp_path / "review-history.json").write_text(json.dumps(rows), encoding="utf-8")
    (tmp_path / "review-export.json").write_text(json.dumps(export), encoding="utf-8")
    with pytest.raises(ValueError, match="Inconsistent"):
        list(audit(tmp_path))
