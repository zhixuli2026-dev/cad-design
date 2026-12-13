"""Fail closed if the retained review or its independent fixtures have changed."""

import csv
import json
import shutil
from io import StringIO
from pathlib import Path

import pytest

from scripts.check_incoming import audit, write

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data/v011"


def test_retained_measurements():
    rows = list(audit(DATA))
    out = StringIO()
    write(out, rows)
    assert len(rows) == 5
    assert list(csv.reader(StringIO(out.getvalue()))) == list(
        csv.reader((DATA / "checks.csv").read_text(encoding="ascii").splitlines())
    )


@pytest.mark.parametrize("fault", ["file", "matrix", "sweep", "stale", "witness", "sample"])
def test_reject_corrupt_review(tmp_path, fault):
    for name in ("bridge.step", "sleeve.step", "incoming-report.json", "placements.json"):
        shutil.copyfile(DATA / name, tmp_path / name)
    summary = tmp_path / "incoming-report.json"
    api = tmp_path / "placements.json"
    records = json.loads(api.read_bytes())
    first = records[0]["report"]
    if fault == "file":
        with (tmp_path / "bridge.step").open("ab") as f:
            f.write(b" ")
    elif fault == "matrix":
        records[2]["report"]["matrix"][1] = 1
    elif fault == "sweep":
        first["segments"][0].update(status="separate", volume=0)
    elif fault == "stale":
        first["base"] = 2
    elif fault == "witness":
        first["segments"][0]["witness"]["volume"] = 8
    else:
        records[3]["report"]["samples"][-1]["gap"] = 0
    # Keep the two records consistent so comparison alone cannot catch the mutation.
    summary.write_text(json.dumps({**json.loads(summary.read_bytes()), **first}), encoding="utf-8")
    api.write_text(json.dumps(records), encoding="utf-8")
    with pytest.raises(ValueError, match="Inconsistent"):
        list(audit(tmp_path))
