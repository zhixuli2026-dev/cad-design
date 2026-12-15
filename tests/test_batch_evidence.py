"""Mutate the engineering result and re-sign it to test the independent reader."""

import json
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_batch as c


@pytest.fixture(scope="module")
def original():
    folder = c.ROOT / "service"
    data = json.loads((folder / "journal.json").read_bytes())
    with ZipFile(folder / "first.zip") as z:
        files = {d: z.read(f"shaft-{d}.step") for d in [20, 32]}
    return data, files


def test_archives_and_systems():
    report = c.audit(c.ROOT)
    assert json.loads(json.dumps(report)) == json.loads((c.ROOT / "independent.json").read_bytes())
    fixture = report["service"]
    assert (
        fixture["first"]["sharedCandidates"] == 3351 and fixture["third"]["sharedCandidates"] == 0
    )
    assert fixture["first"]["reach"] == [6.675, 6.675]
    assert fixture["third"]["reach"] == [16.925, 6.675]


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("geometry", "0" * 64),
        ("provisional", False),
        ("budget.part", 0),
        ("query.pitch", 21),
        ("states.0.axis", "X"),
        ("states.0.placement.center.1", 4.9),
        ("states.0.land.name", "L3"),
        ("states.0.reach", 7.1),
        ("states.0.geometry.ok", False),
        ("states.1.end.side", "right"),
        ("states.0.beams.1.length", 3),
        ("states.1.beams.0.name", "L4"),
        ("states.0.beams.0.distance.1", 12.46),
        ("states.0.cut.height", 47.8),
        ("decision.outcome", "conditional"),
        ("decision.intersection.1", 9.85),
        ("decision.range.suggestion", 5.644),
        ("decision.range.currentMargin", 0.01),
        ("decision.range.shift.1", 6),
        ("decision.pending", []),
        ("decision.faults", []),
        ("decision.exchange", []),
        ("decision.shared", 5.0),
        ("decision.range.status", "trial"),
    ],
)
def test_changed_calculation_with_matching_digest(original, path, value):
    data, files = original
    proof = deepcopy(data["first"]["proof"])
    node = proof["report"]
    *path, k = [int(v) if v.isdigit() else v for v in path.split(".")]
    for v in path:
        node = node[v]
    assert node[k] != value
    node[k] = value
    proof["fingerprint"] = c.signed(proof["report"])
    proof["confirm"] = [
        c.signed({k: r[k] for k in ("source", "axis", "basis", "land", "end")})
        for r in proof["report"]["states"]
    ]
    with pytest.raises(AssertionError):
        c.verify(proof, files)


def test_screen_is_not_a_valid_land(original):
    data, files = original
    proof = deepcopy(data["studies"]["screen"])
    proof["report"]["states"][0]["beams"][1]["hit"] = "target"
    proof["fingerprint"] = c.signed(proof["report"])
    with pytest.raises(AssertionError):
        c.verify(proof, files)


@pytest.mark.parametrize("name", ["review.json", "shaft-20.step", "shaft-32.step", "readme.txt"])
def test_renamed_or_replaced_input_with_new_checksums(original, name):
    data, _ = original
    buf = BytesIO()
    with ZipFile(c.ROOT / "service" / "first.zip") as src, ZipFile(buf, "w") as z:
        members = {f: src.read(f) for f in src.namelist() if f != "sha256.txt"}
        members[name] = b"{}"
        for key, raw in members.items():
            z.writestr(key, raw)
        z.writestr(
            "sha256.txt", "".join(f"{c.sha(raw)}  {k}\n" for k, raw in sorted(members.items()))
        )
    with pytest.raises(AssertionError):
        c.package(buf, data["first"])
