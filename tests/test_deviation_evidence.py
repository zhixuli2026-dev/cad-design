"""Deliberately invalidate one source, witness or interval certificate at a time."""

import csv
import json

import pytest

from scripts.check_deviation import FIELDS, ROOT, audit


def test_interval_csv():
    rows = list(audit())
    assert len(rows) == 49
    with (ROOT / "positions.csv").open(encoding="ascii", newline="") as f:
        assert list(csv.reader(f)) == [list(map(str, r)) for r in (FIELDS, *rows)]


@pytest.mark.parametrize(
    "file,path,value",
    [
        ("cases", ("trials", 0, "request", "deviation", "datum"), "other"),
        ("cases", ("trials", 0, "request", "deviation", "low"), "0"),
        ("cases", ("trials", 0, "request", "deviation", "axis"), "-X"),
        ("cases", ("trials", 0, "request", "deviation", "confirmed"), False),
        ("cases", ("trials", 0, "request", "deviation", "source"), "rev"),
        ("cases", ("trials", 0, "nominalRecommended"), 3),
        ("cases", ("trials", 0, "recommended"), 4),
        ("cases", ("trials", 0, "options", 4, "nominal"), False),
        ("cases", ("trials", 0, "options", 4, "deviation", "at"), 0.2),
        ("cases", ("trials", 0, "options", 4, "deviation", "witness", "closest", 0, 0), 22),
        ("cases", ("trials", 0, "options", 5, "deviation", "checks", 0, "spans", 0, 0), -0.1),
        ("cases", ("trials", 0, "options", 5, "deviation", "checks", 0, "spans", 0, 3), 1.7),
        ("cases", ("trials", 0, "options", 5, "deviation", "checks", 0, "spans", 0, 4), 1.35),
        ("cases", ("trials", 0, "options", 5, "deviation", "checks", 2, "id"), "site-shaft"),
        ("cases", ("trials", 0, "options", 5, "deviation", "reserve"), 0),
        ("cases", ("trials", 1, "request", "deviation", "scope"), "nominal"),
        ("cases", ("trials", 1, "options", 5, "deviation", "deficit"), 0),
        ("cases", ("trials", 2, "options", 5, "deviation", "physical", 0), 2.5),
        ("cases", ("trials", 3, "options", 5, "deviation", "status"), "pass"),
        ("cases", ("trials", 4, "options", 5, "eligible"), True),
        ("cases", ("trials", 5, "options", 1, "deviation", "witness", "volume"), 0),
        ("cases", ("trials", 5, "options", 1, "deviation", "at"), 40),
        ("cases", ("trials", 6, "options", 3, "deviation", "gap"), 1),
        ("cases", ("trials", 7, "options", 1, "deviation", "shift", 0), 0.1),
        ("cases", ("saved", "placement", "x"), 27.3),
        ("cases", ("saved", "adjustment", "deviation", "lower"), 1.5),
        ("cases", ("saved", "adjustment", "options", 4, "deviation", "id"), "site-seat"),
        ("export", ("plan", "options", 5, "deviation", "checks"), []),
        ("export", ("plan", "receipt"), "0" * 64),
        ("probe", ("plan", "request", "manual"), "2.3"),
        ("probe-plan", ("options", 5, "deviation", "id"), "site-base"),
    ],
)
def test_changed_record(tmp_path, file, path, value):
    for key in ("cases", "export", "probe", "probe-plan"):
        name = f"deviation-{key}.json"
        content = (ROOT / name).read_bytes()
        if key == file:
            record = json.loads(content)
            obj = record
            for field in path[:-1]:
                obj = obj[field]
            assert obj[path[-1]] != value
            obj[path[-1]] = value
            content = json.dumps(record).encode()
        (tmp_path / name).write_bytes(content)
    with pytest.raises(ValueError, match="Inconsistent"):
        list(audit(tmp_path))
