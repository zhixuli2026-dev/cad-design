"""Reopen issued M12 range evidence and reject internally re-signed mistakes."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_metrology as audit
from scripts.rebuild_metrology import rebuild

ROOT = audit.ROOT
DIR = ROOT / "service"
J = json.loads((DIR / "journal.json").read_bytes())
ARCHIVE = (DIR / "first.zip").read_bytes()
DATA = audit.h.unpack(ARCHIVE, J["first"]["sha256"])
BASIS = audit.h.unpack(DATA["holding.zip"], J["parent"]["sha256"])


def test_downloads_placed_step_sources_and_extreme_poses():
    assert audit.audit(ROOT) == json.loads((ROOT / "independent.json").read_bytes())


def test_look_back_without_database():
    assert rebuild(ROOT) == json.loads((ROOT / "rebuild.json").read_bytes())


def test_edited_payload_and_missing_basis():
    damaged = BytesIO()
    with ZipFile(BytesIO(ARCHIVE)) as z, ZipFile(damaged, "w") as out:
        for k in z.namelist():
            out.writestr(k, z.read(k) + (b"1" if k == "limits.csv" else b""))
    with pytest.raises(AssertionError):
        audit.h.unpack(damaged.getvalue(), audit.h.sha(damaged.getvalue()))
    with pytest.raises(AssertionError):
        audit.edition(ARCHIVE, J, "first", DATA["holding.zip"][:-1])


@pytest.mark.parametrize(
    "item",
    [
        "axis",
        "radius",
        "contribution",
        "release",
        "root",
        "head",
        "side",
        "proposal",
        "reserve",
        "gap",
        "approval",
        "selected",
        "step",
        "association",
        "diameter",
        "halfAngle",
        "offset",
        "order",
        "batch",
        "edge",
    ],
)
def test_signed_wrong_calculation_fails(item):
    p = json.loads(DATA["metrology.json"])["proof"]
    r = p["report"]
    s = r["states"][0]
    pt = s["chain"]["poses"]["near"]
    line = s["lines"][0]
    match item:
        case "axis":
            pt["z"] += 0.001
        case "radius":
            pt["hitX"] += 0.1
        case "contribution":
            pt["contributions"][1] += 0.02
        case "release":
            r["pending"].remove("release")
        case "root":
            s["chain"]["rootUm"] = 60
        case "head":
            line["origin"][0] += 1
        case "side":
            s["side"] *= -1
        case "proposal":
            r["recommend"][0]["span"][1] = 12.5
        case "reserve":
            r["spec"]["reserve"] = 0.2
        case "gap":
            line["gap"] += 1
        case "approval":
            r["qualified"] = True
        case "selected":
            r["selected"]["pose"] = "near"
        case "step":
            s["heldSha256"] = "0" * 64
        case "association":
            r["source"]["review"] = J["parent"]["ref"]
        case "diameter":
            pt["d"] += 0.1
        case "halfAngle":
            pt["beta"] += 0.2
        case "offset":
            pt["offset"] = 0
        case "order":
            s["lines"].reverse()
        case "batch":
            r["states"].reverse()
        case "edge":
            line["candidate"]["net"]["state"] = "edge"
    p["fingerprint"] = audit.h.signed(r)
    with pytest.raises(AssertionError):
        audit.check_proof(p, J, BASIS)


@pytest.mark.parametrize("column", [1, 2, 3, 6, 7, 9, 10, 11, 12, 13, 14])
def test_csv_is_geometrically_checked(column):
    rows = DATA["limits.csv"].decode().splitlines()
    values = rows[2].split(",")
    values[column] = "111"
    rows[2] = ",".join(values)
    expected = audit.check_proof(J["initial"], J, BASIS)
    with pytest.raises(AssertionError):
        audit.check_csv("\n".join(rows).encode(), expected)


def test_platform_fingerprints_replay_all_integer_deviations():
    from scripts import check_metrology_precision as directions

    observations = directions.samples()
    assert len(observations) == 57
    assert observations == directions.recorded()
    assert len({p["common"] for p in observations[:51]}) == 51
