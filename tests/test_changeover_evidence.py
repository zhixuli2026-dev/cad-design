"""Re-read the browser download and all test vectors using a separate calculation."""

import json
import os
from io import BytesIO
from itertools import product
from pathlib import Path
from zipfile import ZipFile

import pytest

from dev import find_cli
from scripts import check_changeover as audit
from server import changeover
from server.engine import digest, encoded
from server.seat import build_seat

DATA = audit.DATA / "v034"


def test_browser_study_replays():
    exported = json.loads((DATA / "window.json").read_bytes())
    assert audit.verify(exported)["placements"] == 162
    records = json.loads((DATA / "cases.json").read_bytes())
    assert len(records) == 40 and exported in records
    keys = set()
    for r in records:
        audit.verify(r)
        request = changeover.Study(**r["trial"]["conditions"])
        replay = changeover.evaluate(request)
        replay.pop("meshes")
        assert replay == r
        keys.add(
            (
                request.pitch,
                request.diameter,
                request.microns,
                request.mode,
                request.delta,
                request.screen,
                request.axial,
            )
        )
    assert keys == {
        (p, d, m, *variant)
        for p, d, m in product([21, 22], [20, 32], [30, 32])
        for variant in [
            ("extend", 0, False, "proxy72"),
            ("extend", 5.645, False, "proxy72"),
            ("shift", 6, False, "proxy72"),
            ("extend", 5.645, True, "proxy72"),
            ("extend", 0, False, "unknown"),
        ]
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("conditions.diameter", 32),
        ("centerZ", 60),
        ("conditions.axial", "unknown"),
        ("rays.1.hit", "screen"),
        ("rays.0.length", 6.28),
        ("rays.0.distance.1", 12.644),
        ("rays.0.trial.1", 12.644),
        ("rays.0.point.0", -9.53868),
        ("rays.0.coverage.margin", 0.001),
        ("other.rays.1.band", [0, 2]),
        ("other.cut.zMax", 60),
        ("shiftIntersection.0", 0.1),
        ("provisional", False),
        ("smallestExtension", 5.644),
        ("receipt", "old proof"),
        ("step", "0" * 64),
    ],
)
def test_even_rehashed_edits_fail(field, value):
    record = json.loads((DATA / "window.json").read_bytes())
    t = record["trial"]
    *sequence, key = field.split(".")
    for item in sequence:
        t = t[int(item)] if item.isdigit() else t[item]
    t[int(key) if key.isdigit() else key] = value
    record["checksum"] = audit.signed(record["trial"])
    with pytest.raises(AssertionError):
        audit.verify(record)


def native_parts(raw):
    # The native cache embeds elapsed time per feature. Keep the document,
    # body and every other member unmodified in the comparison.
    def without_ms(value):
        if isinstance(value, dict):
            return {k: without_ms(v) for k, v in value.items() if k != "ms"}
        if isinstance(value, list):
            return [without_ms(v) for v in value]
        return value

    with ZipFile(BytesIO(raw)) as part:
        members = {n: digest(part.read(n)) for n in part.namelist()}
        members["cache/model.json"] = digest(
            encoded(without_ms(json.loads(part.read("cache/model.json"))))
        )
        return members


@pytest.mark.parametrize("d,h", [(20, 47.79), (32, 40.47)])
def test_rebuild_change_revert(d, h, tmp_path):
    # Only regenerate local commands. Never execute CAD scripts from an incoming ZIP.
    find_cli()
    with ZipFile(audit.DATA / "v02/support-v02.zip") as z:
        report = json.loads(z.read(f"baseline/{d}/report.json"))
        baseline = z.read(f"baseline/{d}/profile.json")
        original = native_parts(z.read(f"baseline/{d}/design.sc"))
    rows = []
    for root in (h, round(h + 0.01, 2), h):
        solid = build_seat(d, 110, root)
        current = json.loads(encoded(solid.report))
        assert current["ok"] and current["height"] == root and current["angle"] == 110
        assert current["bores"] == report["bores"]
        assert current["translation"] == report["translation"]
        parts = native_parts(solid.native)
        if root == h:
            assert parts["document.json"] == original["document.json"]
            assert current["scriptSha256"] == digest(baseline)
            assert current["bounds"] == report["bounds"]
        else:
            assert parts["document.json"] != original["document.json"]
            assert current["scriptSha256"] != digest(baseline)
            assert current["bounds"][-1] - report["bounds"][-1] == pytest.approx(0.01)
        rows.append(
            {
                k: current[k]
                for k in (
                    "diameter",
                    "angle",
                    "height",
                    "translation",
                    "bores",
                    "bounds",
                    "engine",
                    "checks",
                    "scriptSha256",
                    "nativeSha256",
                    "stepSha256",
                )
            }
        )
        rows[-1]["nativeWithoutTimings"] = parts
        rows[-1]["sameAsArchive"] = [k for k, v in parts.items() if original.get(k) == v]
    assert rows[0]["scriptSha256"] == rows[-1]["scriptSha256"]
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(parents=True, exist_ok=True)
    (out / f"support-{d}.json").write_bytes(encoded(rows) + b"\n")
