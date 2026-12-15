"""Re-open the pinned evidence and reject plausible but untrue changes."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_holding as audit
from scripts.rebuild_holding import rebuild

ROOT = audit.ROOT


def test_all_handovers():
    assert audit.audit(ROOT) == json.loads((ROOT / "independent.json").read_bytes())


def test_step_pressure_downloads_both_platforms():
    assert audit.pressure(ROOT) == json.loads((ROOT / "pressure.json").read_bytes())
    folder = ROOT / "step/web"
    with ZipFile(folder / "first.zip") as z:
        assert json.loads(z.read("holding.json"))["proof"] == json.loads(
            (folder / "accepted.json").read_bytes()
        )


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
        "out",
        "beam",
        "contact",
        "missing",
        "double",
        "approval",
        "driver",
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
    doc = json.loads(files["holding.json"])
    r = doc["proof"]["report"]
    s = r["states"][0]
    if case == "shift":
        s["interface"]["free"] += 0.5
    if case == "out":
        files["clear-20.step"] = files["held-20.step"]
    if case == "beam":
        s["work"]["beams"][0]["gap"] += 0.25
    if case == "contact":
        s["work"]["contacts"].pop()
    if case == "missing":
        files["held-20.step"] = files["d20/frame.step"]
    if case == "double":
        files["held-32.step"] = files["held-20.step"]
    if case == "approval":
        r["production"] = True
    if case == "driver":
        s["work"]["tool"]["gap"] += 0.2
    if case == "gap":
        s["path"]["witness"]["gap"] += 0.1
    if case == "opposite":
        s["interface"]["side"] *= -1
    if case == "note":
        doc["save"]["note"] = "未注明的新条件"
    if case == "released":
        r["pending"].remove("forces")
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
    files["holding.json"] = json.dumps(doc).encode()
    lines = "".join(f"{audit.sha(files[k])}  {k}\n" for k in sorted(files))
    dest = tmp_path / "tampered.zip"
    with ZipFile(dest, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
        z.writestr("sha256.txt", lines)
    rec["sha256"] = audit.sha(dest.read_bytes())
    with pytest.raises(AssertionError):
        audit.package(dest, j, "first")


@pytest.mark.parametrize("key", ["first", "at", "start", "end", "witness", "entry"])
def test_invented_endpoint_or_intersection(key):
    folder = ROOT / "service"
    j = json.loads((folder / "journal.json").read_bytes())
    files = audit.unpack((folder / "first.zip").read_bytes(), j["first"]["sha256"])
    meta = json.loads(files["holding.json"])
    upstream = audit.lineage(files, meta, j, j["first"])
    low = j["tests"]["short"]["report"]
    state = low["states"][0]
    ready = audit.installed(*upstream, 0, state)
    ready["end"] = audit.one(files["d20/end.step"])
    if key in ("first", "at"):
        state["path"][key] += 1
    else:
        state["path"][key]["volume"] += 1
    with pytest.raises(AssertionError):
        audit.verify_path(state, low["spec"], ready)
