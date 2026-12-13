"""Check the numerical record and deliberately break one assertion per counterexample."""

import csv
import json

import pytest

from scripts.check_adjustments import DATA, FIELDS, audit

ROOT = DATA / "v014"


def test_adjustment_csv():
    rows = list(audit())
    assert len(rows) == 23
    with (ROOT / "positions.csv").open(encoding="ascii", newline="") as stream:
        assert list(csv.reader(stream)) == [list(map(str, row)) for row in (FIELDS, *rows)]


@pytest.mark.parametrize(
    "path,value",
    [
        (("trials", 0, "request", "authorized"), False),
        (("trials", 0, "request", "permission"), "other"),
        (("trials", 1, "options", 3, "offset"), 1.4),
        (("trials", 1, "recommended"), 3),
        (("trials", 2, "options", 2, "minimum"), 1),
        (("trials", 2, "options", 2, "eligible"), True),
        (("trials", 3, "recommended"), 3),
        (("trials", 3, "options", 2, "pose", "rz"), 91),
        (("trials", 4, "options", 1, "report", "samples", 2, "status"), "separate"),
        (("trials", 5, "options", 0, "report", "segments", 0, "witness", "gap"), 4),
        (("trials", 6, "options", 1, "issues"), []),
        (("saved", "adjustment", "target"), 0.9),
        (("saved", "adjustment", "options", 0, "minimum"), 2),
        (("saved", "parent", "seal"), "0" * 64),
        (("plan", "request", "basis"), "0" * 64),
        (("plan", "options", 1, "proof"), "f" * 64),
        (("plan", "receipt"), "a" * 64),
        (("after", "placement", "x"), 27),
    ],
)
def test_reject_changed_evidence(tmp_path, path, value):
    for name in ("adjust-cases.json", "adjust-export.json"):
        record = json.loads((ROOT / name).read_bytes())
        if path[0] in record:
            node = record
            for field in path[:-1]:
                node = node[field]
            assert node[path[-1]] != value
            node[path[-1]] = value
        (tmp_path / name).write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="Inconsistent"):
        list(audit(tmp_path))
