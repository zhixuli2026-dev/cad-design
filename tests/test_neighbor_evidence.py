"""Check the numerical record and deliberately break one assertion per counterexample."""

import csv
import json

import pytest

from scripts.check_neighbors import DATA, FIELDS, audit

ROOT = DATA / "v015"


def test_neighbor_csv():
    rows = list(audit())
    assert len(rows) == 40
    with (ROOT / "positions.csv").open(encoding="ascii", newline="") as stream:
        assert list(csv.reader(stream)) == [list(map(str, row)) for row in (FIELDS, *rows)]


@pytest.mark.parametrize(
    "path,value",
    [
        (("trials", 0, "recommended"), 4),
        (("trials", 1, "request", "neighbors", 0, "confirmed"), False),
        (("trials", 1, "request", "neighbors", 0, "source"), "other"),
        (("trials", 1, "neighbors", 0, "item", "placement", "x"), 25),
        (
            ("trials", 1, "neighbors", 0, "item", "ref", "id"),
            "00000000-0000-0000-0000-000000000000",
        ),
        (("trials", 1, "neighbors", 0, "gaps", "leg-0"), 1),
        (("trials", 1, "options", 0, "neighbors", 0, "zone", 0), 18),
        (("trials", 1, "options", 1, "neighbors", 0, "volume"), 0),
        (("trials", 1, "options", 2, "neighbors", 0, "status"), "separate"),
        (("trials", 1, "options", 3, "neighbors", 0, "passed"), True),
        (("trials", 1, "options", 4, "neighbors", 0, "closest", 1, 1), 1),
        (("trials", 2, "options", 4, "eligible"), True),
        (("trials", 3, "recommended"), 4),
        (("trials", 4, "options", 2, "neighbors", 0, "boxOverlap"), False),
        (("trials", 5, "neighbors", 0, "clearance"), 1),
        (("trials", 6, "neighbors", 0, "issues"), []),
        (("trials", 6, "options", 3, "issues"), []),
        (("trials", 7, "options", 3, "neighbors", 0, "exactGap"), 1.00001),
        (("saved", "adjustment", "neighbors", 0, "bounds", 1), 2),
        (("saved", "adjustment", "options", 0, "neighbors", 0, "volume"), 12),
        (("saved", "adjustment", "pairs", 0, "gap"), 2),
        (("saved", "adjustment", "withoutNeighbors"), 0),
        (("saved", "parent", "seal"), "f" * 64),
        (("plan", "request", "comparison", "reference"), "after"),
        (("plan", "neighbors", 0, "id"), "00000000-0000-0000-0000-000000000000"),
        (("plan", "options", 0, "neighbors", 0, "passed"), True),
        (("plan", "receipt"), "0" * 64),
        (("after", "placement", "x"), 27),
    ],
)
def test_reject_changed_evidence(tmp_path, path, value):
    for name in ("neighbor-cases.json", "neighbor-export.json"):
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
