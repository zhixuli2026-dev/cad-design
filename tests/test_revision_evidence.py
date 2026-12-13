"""Offline evidence must reject plausible but misleading changes to a STEP comparison."""

import csv
import json

import pytest

from scripts.check_revisions import DATA, FIELDS, audit

ROOT = DATA / "v013"


def test_download_and_cases():
    rows = [FIELDS, *audit()]
    with (ROOT / "changes.csv").open(encoding="ascii", newline="") as stream:
        assert list(csv.reader(stream)) == [list(map(str, row)) for row in rows]


@pytest.mark.parametrize(
    "source,path,value",
    [
        (0, ("reference",), "after"),
        (0, ("before", "placement", "x"), 27),
        (0, ("result", "plus", 0, "overlap", "leg-0"), 7.833236),
        (1, ("result", "minus", 0, "bounds", 0), 15),
        (2, ("after", "placement", "sha256"), "a" * 64),
        (3, ("result", "after", "matrix", 3), 27),
        (4, ("result", "added"), 0),
        (5, ("result", "positions", 0, "before", "point", 1), 23.997607),
        (6, ("result", "after", "installed", "shaft", "volume"), 7.916017),
        (None, ("sameDatum",), False),
        (None, ("result", "positions", 0, "after", "volume"), 8),
        (None, ("result", "before", "station", "target"), 1),
    ],
)
def test_invalid_evidence(tmp_path, source, path, value):
    for filename in ("revision-cases.json", "revision-export.json"):
        data = json.loads((ROOT / filename).read_bytes())
        if (source is None) == (filename == "revision-export.json"):
            target = data if source is None else data[source]
            for key in path[:-1]:
                target = target[key]
            assert target[path[-1]] != value
            target[path[-1]] = value
        (tmp_path / filename).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Inconsistent"):
        list(audit(tmp_path))
