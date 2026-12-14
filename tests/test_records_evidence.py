"""Substitute inputs, snapshots or link relations in a public handover."""

import json
from shutil import copyfile

import pytest

from scripts.check_changeover import signed
from scripts.check_records import SAMPLES, audit, compare, lineage


def test_replay():
    first = audit(SAMPLES)
    final = audit(SAMPLES / "recheck")
    assert first == json.loads((SAMPLES / "independent.json").read_bytes())
    assert final == json.loads((SAMPLES / "recheck/independent.json").read_bytes())
    for platform, run in first.items():
        assert run["studies"] == final[platform]["studies"]
        for key, package in run["files"].items():
            second = final[platform]["files"][key]
            assert all(second[k] == v for k, v in package.items() if k != "sha256")


@pytest.mark.parametrize(
    ("index", "path", "fake"),
    [
        (0, "report.request.setup.diameter", 11.5),
        (0, "view.picked", "toolB"),
        (0, "view.index", 7),
        (0, "reason", ""),
        (1, "base.seal", "1" * 64),
        (1, "revision", 1),
        (1, "delta.slack.wall.0", 0.8),
        (1, "dependencies.engine", "0.61.0"),
        (1, "location.midY", 4.6),
        (1, "report.request.parent.expected", "a" * 64),
        (2, "delta.affected", ["tool"]),
        (2, "report.checks.0.slack", 0),
        (3, "mode", "append"),
        (3, "delta.previousIssues", []),
    ],
)
def test_rehashed_edits(index, path, fake):
    rows = json.loads((SAMPLES / "web/journal.json").read_bytes())["records"]
    node = rows[index]
    *parents, last = path.split(".")
    for k in parents:
        node = node[int(k) if k.isdigit() else k]
    node[int(last) if last.isdigit() else last] = fake
    rows[index]["fingerprint"] = signed(rows[index]["report"])
    with pytest.raises(AssertionError):
        lineage(rows, False)


def test_swapped_artifacts(tmp_path):
    for f in ("journal.json", "small.zip"):
        copyfile(SAMPLES / "web" / f, tmp_path / f)
    copyfile(tmp_path / "small.zip", tmp_path / "long.zip")
    with pytest.raises(AssertionError):
        compare(tmp_path)
