"""Replay public exercises and challenge both calculation and exported geometry after rehashing."""

import json
from zipfile import ZipFile

import pytest

from scripts import check_fence as check
from scripts import fence_cases

ROOT = check.DATA / "v036"


def test_replay_design_basis_and_results():
    assert json.loads((ROOT / "cases.json").read_bytes()) == fence_cases.collect()
    assert check.audit(ROOT) == json.loads((ROOT / "independent.json").read_bytes())


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("options.0.window.0", 1.5),
        ("options.1.limits.0", 9),
        ("options.1.conditions.1.low", 0),
        ("options.0.suggested", 8),
        ("preferred", 1),
        ("poses.2.errors.commonEffect", 0.2),
        ("poses.3.midY", 5),
        ("poses.1.rays.1.hit", "other"),
        ("poses.0.rays.1.edgeMargin", 1),
        ("poses.0.support.contacts.0.span.1", 14),
        ("poses.0.faceY", -31),
        ("slack", 0),
        ("provisional", False),
    ],
)
def test_corrupted_study_still_fails_after_rehash(tmp_path, field, replacement):
    with ZipFile(ROOT / "browser-fence.zip") as z:
        parts = {k: z.read(k) for k in z.namelist()}
    record = json.loads(parts["study.json"])
    node = record
    *path, name = field.split(".")
    for part in path:
        node = node[int(part) if part.isdigit() else part]
    node[int(name) if name.isdigit() else name] = replacement
    parts["study.json"] = json.dumps(
        record, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    assert check.sha(parts["study.json"]) == check.signed(record)
    reject(tmp_path, parts, "study.json")


@pytest.mark.parametrize("item", ["fence.sc", "fence.step", "checks.json"])
def test_substituting_right_for_left_fails_after_rehash(tmp_path, item):
    with ZipFile(ROOT / "browser-fence.zip") as z:
        parts = {k: z.read(k) for k in z.namelist()}
    with ZipFile(ROOT / "fence-32-right.zip") as z:
        parts[item] = z.read(item)
    reject(tmp_path, parts, item)


def reject(tmp_path, parts, name):
    m = json.loads(parts["manifest.json"])
    m["sha256"][name] = check.sha(parts[name])
    parts["manifest.json"] = json.dumps(m).encode()
    path = tmp_path / "changed.zip"
    with ZipFile(path, "x") as z:
        for k, v in parts.items():
            z.writestr(k, v)
    with pytest.raises(AssertionError):
        check.package(path)
