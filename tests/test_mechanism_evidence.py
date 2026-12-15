"""Try to pass incorrect physics and swapped geometry with fresh checksums."""

import json
from copy import deepcopy
from zipfile import ZipFile

import pytest

from scripts import check_mechanism as audit

IN = audit.ROOT / "service"
JOURNAL = json.loads((IN / "journal.json").read_bytes())


def test_four_journeys_independently_match():
    evidence = audit.audit(audit.ROOT)
    assert evidence == json.loads((audit.ROOT / "independent.json").read_bytes())


def read_files():
    with ZipFile(IN / "first.zip") as z:
        return {k: z.read(k) for k in z.namelist() if k != "sha256.txt"}


@pytest.fixture(scope="module")
def trusted():
    files = read_files()
    proof = json.loads(files["assembly.json"])["proof"]
    parts = {d: files[f"shaft-{d}.step"] for d in (20, 32)}
    return proof, parts


@pytest.mark.parametrize(
    "key,value",
    [
        ("production", True),
        ("provisional", False),
        ("pending", []),
        ("seeds", {}),
        ("origin", "0" * 64),
        ("mechanical", "blocked"),
        ("inventory.screwCount", 4),
        ("head.stop", "separate"),
        ("groups.common.value", 7),
        ("groups.common.uses", [20]),
        ("groups.common.limits", [5, 9.85]),
        ("groups.common.frozen", True),
        ("states.0.seatStep", "0" * 64),
        ("states.0.group", "20"),
        ("states.0.axial.issues", []),
        ("states.0.axial.slack", 2),
        ("states.1.axial.poses.0.rays.1.length", 4),
        ("states.0.axial.poses.1.midY", 4),
        ("states.0.axial.poses.2.support.state", "edge"),
        ("states.0.joint.request.setup.advance", 2),
        ("states.1.joint.axes.1.0", 5.9),
        ("states.0.joint.path", []),
        ("states.1.checks.pilot.endArea", 1),
        ("states.0.checks.tools.gap", 1),
        ("states.1.checks.endContact.volume", 0.1),
        ("states.0.checks.installed.threadRepresentation", "verified"),
    ],
)
def test_resigned_report(trusted, key, value):
    proof, parts = trusted
    edited = deepcopy(proof)
    r = edited["report"]
    obj = r
    *nodes, last = key.split(".")
    for k in nodes:
        obj = obj[int(k) if isinstance(obj, list) else k]
    index = int(last) if isinstance(obj, list) else last
    assert obj[index] != value
    obj[index] = value
    for state in r["states"]:
        state["joint"]["request"]["parent"]["expected"] = audit.signed(state["axial"])
    edited["fingerprint"] = audit.signed(r)
    with pytest.raises(AssertionError):
        audit.check(edited, JOURNAL["original"], parts)


@pytest.mark.parametrize("key", ["tool", "installed"])
def test_cannot_issue_colliding_tools(trusted, key):
    original, parts = trusted
    changed = deepcopy(JOURNAL["blocked"])
    r = changed["report"]
    c = r["states"][0]["checks"]
    if key == "tool":
        c["tools"]["volume"] = 0
    else:
        c["installed"] = original["report"]["states"][0]["checks"]["installed"]
    changed["fingerprint"] = audit.signed(r)
    with pytest.raises(AssertionError):
        audit.check(changed, JOURNAL["original"], parts)


@pytest.mark.parametrize(
    "bad", ["pilot", "assembly", "frame", "location", "hardware", "driver", "extra"]
)
def test_repack_with_replaced_parts(tmp_path, bad):
    files = read_files()
    p = json.loads(files["assembly.json"])
    config = p["configurations"]["20"]
    if bad == "pilot":
        files["stop-common/jaw.step"] = files["stop-common/blank.step"]
    elif bad == "assembly":
        files["assembly-20.step"] = files["assembly-32.step"]
    elif bad == "frame":
        files["frame/seat-20.step"] = files["frame/seat-32.step"]
    elif bad == "location":
        config["nominalCenter"][1] += 0.1
    elif bad == "hardware":
        config["screwPositions"][0][1] += 0.1
    elif bad == "driver":
        with ZipFile(IN / "second.zip") as z:
            files["stop-common/jaw.sc"] = z.read("stop-common/jaw.sc")
    else:
        files["spare.step"] = files["screw.step"]
    files["assembly.json"] = json.dumps(p).encode()
    path = tmp_path / "altered.zip"
    with ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
        z.writestr("sha256.txt", "".join(f"{audit.sha(files[k])}  {k}\n" for k in sorted(files)))
    receipt = JOURNAL["first"] | {"sha256": audit.sha(path.read_bytes())}
    with pytest.raises(AssertionError):
        audit.package(path, receipt, JOURNAL["original"])
