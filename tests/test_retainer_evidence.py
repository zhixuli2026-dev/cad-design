"""Replay distributed inputs, then replace a field or a model and rehash the outer archive."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_retainer as checker
from scripts import retainer_cases

ROOT = checker.ROOT


def test_replay():
    assert json.loads((ROOT / "cases.json").read_bytes()) == retainer_cases.collect()
    assert checker.audit(ROOT) == json.loads((ROOT / "independent.json").read_bytes())


def change(parts, member, field, value):
    record = json.loads(parts[member])
    current = record
    *parents, key = field.split(".")
    for node in parents:
        current = current[int(node) if node.isdigit() else node]
    current[int(key) if key.isdigit() else key] = value
    parts[member] = json.dumps(
        record, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()


def refuse(tmp_path, parts, member):
    m = json.loads(parts["manifest.json"])
    m["sha256"][member] = checker.sha(parts[member])
    parts["manifest.json"] = json.dumps(m).encode()
    path = tmp_path / "changed.zip"
    with ZipFile(path, "x") as z:
        for name, v in parts.items():
            z.writestr(name, v)
    with pytest.raises(AssertionError):
        checker.check_archive(path)


@pytest.fixture
def package():
    with ZipFile(ROOT / "browser-retainer.zip") as z:
        return {k: z.read(k) for k in z.namelist()}


@pytest.mark.parametrize(
    ("member", "field", "value"),
    [
        ("study.json", "axes.1.1", -18),
        ("study.json", "request.parent.expected", "a" * 64),
        ("study.json", "request.setup.spread", 400),
        ("study.json", "request.setup.drive", "together"),
        ("study.json", "path.3.toolSlide", 0),
        ("study.json", "path.6.advance.0", 2.5),
        ("study.json", "checks.5.actual", 5),
        ("study.json", "limits.maxDiameter", 14),
        ("study.json", "limits.length.1", 13),
        ("study.json", "provisional", False),
        ("checks.json", "screws.1.xyz.0", -6),
        ("checks.json", "screws.0.toolToNeighbor", 1),
        ("checks.json", "screws.0.area", 18),
        ("checks.json", "screws.0.slide.1.base", 2.3),
        ("checks.json", "threadRepresentation", "cut"),
    ],
)
def test_rehashed_numbers(tmp_path, package, member, field, value):
    change(package, member, field, value)
    refuse(tmp_path, package, member)


@pytest.mark.parametrize("part", ["jaw.sc", "jaw.step", "original.zip", "screw.step", "plain"])
def test_substitute_part(tmp_path, package, part):
    if part == "plain":
        with ZipFile(BytesIO(package["original.zip"])) as source:
            part = "jaw.step"
            package[part] = source.read("fence.step")
    elif part == "screw.step":
        package[part] = package["jaw.step"]
    else:
        with ZipFile(ROOT / "32-right-separate.zip") as z:
            package[part] = z.read(part)
    refuse(tmp_path, package, part)
