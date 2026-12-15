"""Rerun the independent calculations and challenge internally consistent-looking edits."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from scripts import check_takeover as audit
from scripts import rebuild_takeover as rebuild

ROOT = Path(__file__).resolve().parents[1] / "docs/evidence/data/v056"


def read(folder, key):
    return json.loads((folder / key).read_bytes())


def test_reopen_all_archives():
    result = audit.audit(ROOT)
    assert result == read(ROOT, "independent.json")
    assert all(
        s["root"] == ["32-P01", "32-P02"] and s["line"] == ["20-P01", "32-P01"]
        for s in result["reports"].values()
    )
    assert {r["freeSide"] for s in result["reports"].values() for r in s["mechanical"]} == {1, -1}


def test_offline_replay():
    assert rebuild.rebuild() == read(ROOT, "rebuild.json")


def patch(path, value):
    def apply(r):
        row = r
        for k in path[:-1]:
            row = row[k]
        row[path[-1]] = value

    return apply


@pytest.mark.parametrize(
    "key,change",
    [
        ("root", patch(["qualified"], True)),
        ("root", patch(["production"], True)),
        ("root", patch(["accepted"], True)),
        ("root", patch(["modifiedBodies"], ["seat"])),
        ("root", patch(["pending"], ["release"])),
        ("root", patch(["basis"], "0" * 64)),
        ("root", patch(["focus", 0], 20)),
        ("root", patch(["physicalFocus", 1], "P02")),
        ("root", patch(["affected"], ["32-P02"])),
        ("root", patch(["states", 0, "contactReview"], True)),
        ("root", patch(["states", 1, "axisAfter"], 0.00001)),
        ("root", patch(["states", 1, "lines", 0, "gap"], 0)),
        ("root", patch(["states", 1, "lines", 1, "physical", "margin"], 0.0001)),
        ("root", patch(["screen", "common"], [120])),
        ("root", patch(["screen", "windows", "20", 3, "flank"], True)),
        ("root", patch(["screen", "windows", "32", 2, "grid"], [40.47])),
        ("root", patch(["screen", "windows", "32", 2, "interval", 0], 40.46)),
        ("line", patch(["states", 1, "lines", 0, "action"], "none")),
        ("line", patch(["states", 1, "lines", 0, "changed"], True)),
        ("line", patch(["states", 0, "lines", 1, "reasons"], ["window"])),
        ("line", patch(["states", 1, "lines", 0, "source", "margin"], 0)),
        ("line", patch(["physicalCoverage"], "inside")),
        ("line", patch(["canTry"], False)),
    ],
)
def test_reject_changed_decisions_even_with_new_digest(key, change):
    folder = ROOT / "service"
    j = read(folder, "journal.json")
    base = j["initial"]["data"]["preview"]
    raw = (folder / (key + ".zip")).read_bytes()
    source = audit.unpack(raw, j[key]["sha256"])["source.zip"]
    held = audit.unpack(
        audit.unpack(source, j["first"]["sha256"])["holding.zip"], j["parent"]["sha256"]
    )
    obj = deepcopy(j["cases"][key]["analysis"])
    audit.analyze(obj, base, held, j)
    change(obj["report"])
    obj["fingerprint"] = audit.h.h.signed(obj["report"])
    with pytest.raises(AssertionError):
        audit.analyze(obj, base, held, j)
