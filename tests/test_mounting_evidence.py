"""Re-open the pinned evidence and reject plausible but untrue changes."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_mounting as audit
from scripts.rebuild_mounting import rebuild

ROOT = audit.ROOT


def test_all_installations():
    assert audit.audit(ROOT) == json.loads((ROOT / "independent.json").read_bytes())


def test_standalone_parameter_rebuild():
    assert rebuild(ROOT) == json.loads((ROOT / "rebuild.json").read_bytes())


def test_manifest_detects_modified_bytes():
    path = ROOT / "cpu" / "first.zip"
    buf = path.read_bytes()
    with pytest.raises(AssertionError):
        audit.unpack(buf + b".", audit.sha(buf))
    out = BytesIO()
    with ZipFile(BytesIO(buf)) as original, ZipFile(out, "w") as z:
        for k in original.namelist():
            z.writestr(k, original.read(k) + (b"." if k == "readme.txt" else b""))
    with pytest.raises(AssertionError):
        audit.unpack(out.getvalue(), audit.sha(out.getvalue()))


@pytest.mark.parametrize(
    "case",
    [
        "shift",
        "missing",
        "double",
        "approval",
        "table",
        "gap",
        "opposite",
        "note",
        "released",
        "revision",
        "new-parent",
        "stale",
        "omitted",
    ],
)
def test_resealed_claim_still_must_match_hardware_and_original(tmp_path, case):
    folder = ROOT / "service"
    j = json.loads((folder / "journal.json").read_bytes())
    rec = j["first"]
    files = audit.unpack((folder / "first.zip").read_bytes(), rec["sha256"])
    doc = json.loads(files["mounting.json"])
    r = doc["proof"]["report"]
    s = r["states"][0]
    if case == "shift":
        r["poses"]["bolt0"][0] += 0.5
    if case == "missing":
        files["installed-20.step"] = files["yoke.step"]
    if case == "double":
        files["installed-32.step"] = files["installed-20.step"]
    if case == "approval":
        r["production"] = True
    if case == "table":
        s["work"]["gaps"]["table"] += 0.2
    if case == "gap":
        s["path"]["checks"][0]["witness"]["gap"] += 0.1
    if case == "opposite":
        s["path"]["sign"] *= -1
    if case == "note":
        doc["save"]["note"] = "未注明的新条件"
    if case == "released":
        r["pending"].remove("shaft-restraint")
    if case == "revision":
        doc["revision"] += 1
    if case == "new-parent":
        r["sourceSha256"] = "0" * 64
    if case == "stale":
        r["meter"]["status"] = "confirmed"
    if case == "omitted":
        r["states"].pop()
    doc["proof"]["fingerprint"] = doc["save"]["expected"] = rec["form"]["expected"] = audit.signed(
        r
    )
    files["mounting.json"] = json.dumps(doc).encode()
    lines = "".join(f"{audit.sha(files[k])}  {k}\n" for k in sorted(files))
    dest = tmp_path / "tampered.zip"
    with ZipFile(dest, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
        z.writestr("sha256.txt", lines)
    rec["sha256"] = audit.sha(dest.read_bytes())
    with pytest.raises(AssertionError):
        audit.package(dest, j, "first")


@pytest.mark.parametrize("key", ["contact", "start", "end", "witness"])
def test_invented_endpoint_or_intersection(key):
    folder = ROOT / "service"
    j = json.loads((folder / "journal.json").read_bytes())
    files = audit.unpack((folder / "first.zip").read_bytes(), j["first"]["sha256"])
    parent = audit.unpack(files["mechanism.zip"], j["parent"]["sha256"])
    content = json.loads(parent["assembly.json"])
    originals = audit.original(parent, content, content["proof"]["report"]["states"][0])
    low = j["tests"]["low"]["report"]
    seat = low["states"][0]
    if key == "contact":
        seat["path"]["contact"] += 1
    else:
        seat["path"]["checks"][0][key]["volume"] += 1
    with pytest.raises(AssertionError):
        audit.track(seat, low["spec"], originals, audit.one(files["yoke.step"]))
