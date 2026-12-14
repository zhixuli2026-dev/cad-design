"""Station synthesis remains scoped, read-only, and tied to its precise synthetic source."""

import json
import os
import time
from pathlib import Path

import pytest

from server import assessment, practice
from server.engine import digest, encoded

URL = "/api/practice/assessment"
SOURCE = practice.SOURCE


def read(ticket=None):
    return assessment.read(assessment.Read(source=SOURCE, ticket=ticket))


def test_assessment(web, tmp_path, monkeypatch):
    # No kernel invocation, workspace write, or import of an accepted outcome.
    def forbidden(*args, **kwargs):
        pytest.fail("review started a geometry run")

    monkeypatch.setattr(practice, "rebuild", forbidden)
    before = web.get("/api/projects/support").json()
    started = time.monotonic()
    res = web.post(URL, json={"source": SOURCE})
    first = time.monotonic() - started
    assert res.status_code == 200
    board = res.json()
    assert board["initial"] is None
    assert board["sections"]["30"]["affected"] == []
    assert board["sections"]["32"]["affected"] == ["32"]
    assert board["sections"]["32"]["common"] == []
    assert board["sections"]["32"]["proposal"]["32"]["angle"] == 120
    assert board["sections"]["32"]["current"]["32"]["margin"] < 0
    a, b = (board["variants"][p] for p in ("22", "21"))
    assert a["choice"]["span"] == 28 and b["choice"]["span"] == 26
    assert a["choice"]["play"] < b["choice"]["play"] < 1.5
    assert a["history"]["state"] == b["history"]["state"] == "reference"
    assert a["history"]["volume"] - b["history"]["volume"] == pytest.approx(560.05)
    assert a["history"]["rays"] == b["history"]["rays"]
    assert len(board["tickets"]) == 4
    times = {"first": first}
    for key, ticket in board["tickets"].items():
        started = time.monotonic()
        got = web.post(URL, json={"source": SOURCE, "ticket": ticket})
        times[key] = time.monotonic() - started
        pitch, microns = map(int, key.split("-"))
        assert got.status_code == 200 and got.json() == {
            **board,
            "initial": {"pitch": pitch, "microns": microns},
        }
        assert not {"confirmed", "adopted", "run", "approval"} & json.loads(ticket).keys()
    for wrong in (
        {"confirmed": True},
        {"source": "0" * 64},
        {"run": {}},
        {"pitch": 20},
        {"ticket": "bad"},
        {"ticket": "x" * 8193},
    ):
        assert web.post(URL, json={"source": SOURCE, **wrong}).status_code in (409, 422)
    assert web.get("/api/projects/support").json() == before
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    (out / "board.json").write_bytes(encoded(board))
    (out / "api-seconds.json").write_bytes(encoded(times))


@pytest.mark.parametrize(
    "field,changed",
    [
        ("station", "B"),
        ("basis", "prototype"),
        ("format", "cad-design/station-review-2"),
        ("pitch", 21),
        ("microns", 32),
        ("driver", 16),
        ("source", "f" * 64),
        ("preview", "1" * 64),
        ("geometryDiameter", 20),
        ("history", "2" * 64),
        ("layout", "3" * 64),
        ("confirmed", True),
        ("compared", {}),
        ("marginsMicrons", {"20": 1.2, "32": 3.2}),
    ],
)
def test_foreign_review(field, changed):
    board = read()
    raw = json.loads(board["tickets"]["22-30"])
    del raw["checksum"]
    if field == "history":
        changed = board["variants"][21]["history"]["receipt"]
    raw[field] = changed
    with pytest.raises(assessment.Conflict):
        read(encoded({**raw, "checksum": digest(encoded(raw))}).decode())


@pytest.mark.parametrize(
    "reason",
    [
        "missing",
        "corrupt",
        "mix",
        "source",
        "missingRay",
        "unsupported",
        "future",
        "unproven",
        "otherPitch",
        "floor",
        "version",
    ],
)
def test_reference_loss(monkeypatch, tmp_path, reason):
    initial = read()
    saved = initial["tickets"]["22-30"]
    root = assessment.ROOT
    monkeypatch.setattr(assessment, "ROOT", tmp_path)
    (tmp_path / "M12-21.json").write_bytes((root / "M12-21.json").read_bytes())
    raw = (root / "M12-22.json").read_bytes()
    if reason == "corrupt":
        raw += b" "
    elif reason == "mix":
        raw = (root / "M12-21.json").read_bytes()
    elif reason != "missing":
        data = json.loads(raw)
        del data["receipt"]
        if reason == "source":
            data["source"] = "4" * 64
        if reason == "missingRay":
            data["chain"]["cases"][-1]["rays"].pop()
        if reason == "unsupported":
            data["proof"]["certificates"]["carrier-seat"]["safe"] = False
        if reason == "future":
            data["format"] = "other"
        if reason == "version":
            data["version"] = "old"
        if reason == "unproven":
            data["unproven"] = ["turn"]
        if reason == "otherPitch":
            data["choice"]["pitch"] = 21
        if reason == "floor":
            data["proof"]["positions"][1]["floor"]["exactGap"] = 0
        raw = encoded({**data, "receipt": digest(encoded(data))})
        # Even if the file digest has been updated, verify cross-record semantics.
        monkeypatch.setitem(assessment.REFERENCES, 22, digest(raw))
    if reason != "missing":
        (tmp_path / "M12-22.json").write_bytes(raw)
    board = read()
    status = {"missing": "missing", "mix": "changed", "corrupt": "changed"}.get(reason, "stale")
    assert board["variants"][22]["history"] == {"state": status}
    assert board["variants"][21] == initial["variants"][21]
    assert board["sections"] == initial["sections"] and not board["tickets"]
    with pytest.raises(assessment.Conflict):
        read(saved)
