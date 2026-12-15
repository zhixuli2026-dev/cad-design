"""Replay real downloads and reject altered evidence even with new checksums."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_parts as c
from server import part_files, retainer_exports, retainer_plan, retainer_records, shaft
from server.engine import encoded
from server.storage import ObjectUnavailable

ROOT = c.ROOT / "service"


def example():
    return json.loads((ROOT / "journal.json").read_bytes())


def unpack(raw):
    with ZipFile(BytesIO(raw)) as z:
        return {k: z.read(k) for k in z.namelist()}


def pack(entries):
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for name, value in entries.items():
            z.writestr(name, value)
    return buf.getvalue()


def test_independent():
    assert c.audit(c.ROOT) == json.loads((c.ROOT / "independent.json").read_bytes())


@pytest.mark.parametrize(
    "tweak",
    [
        lambda s: s.update(owner="B"),
        lambda s: s["after"].update(source=s["before"]["source"]),
        lambda s: s["after"].update(base=s["after"]["ref"]),
        lambda s: s["after"]["control"].update(scope="preferred"),
        lambda s: s["after"].update(datumY=-31.3),
        lambda s: s["after"].update(axes=[[-6, -19.5]] * 2),
        lambda s: s["after"]["setup"].update(diameter=15),
        lambda s: s["amendment"].update(after=7.3),
        lambda s: s["lines"][2].update(quantity=1),
        lambda s: s["lines"][0].update(result="same"),
        lambda s: s["lines"][1].update(same=None),
        lambda s: s["after"].update(latest=s["before"]["ref"]),
        lambda s: s["after"].update(job=s["before"]["job"]),
    ],
)
def test_false_claims(tweak):
    x = example()["checked"]
    tweak(x["report"]["stations"][0])
    x["fingerprint"] = c.signed(x["report"])
    with pytest.raises(AssertionError):
        c.compare(x, "service", True)


def test_missing_screw_evidence():
    x = example()["missing"]
    s = x["report"]["stations"][0]
    s["lines"][1]["result"] = "same"
    x["fingerprint"] = c.signed(x["report"])
    with pytest.raises(AssertionError):
        c.compare(x, "service", False)


def test_sheet_rejects_false_text_and_unrelated_report(tmp_path):
    entries = unpack((ROOT / "handover.zip").read_bytes())
    note = "change-list.txt"
    entries[note] = entries[note].replace("螺钉 × 2".encode(), "螺钉 × 1".encode())
    entries["sha256.txt"] = "".join(
        f"{c.sha(entries[n])}  {n}\n" for n in (note, "parts.json")
    ).encode()
    path = tmp_path / "edited.zip"
    path.write_bytes(pack(entries))
    with pytest.raises(AssertionError):
        c.sheet(path, example()["checked"])
    with pytest.raises(AssertionError):
        c.sheet(ROOT / "handover.zip", example()["history"])


def test_both_installs_match_step_and_archive():
    x = example()["checked"]["report"]["stations"][0]["after"]
    x["evidence"]["parts"]["screw"]["poses"][1]["translate"][0] = -6
    with pytest.raises(AssertionError):
        c.file_proof(ROOT / "after-L2.zip", x, c.part("E"))
    with pytest.raises(AssertionError):
        c.file_proof(ROOT / "before-L2.zip", x, c.part("E"))


@pytest.fixture(scope="module")
def saved():
    entries = unpack((ROOT / "after-L2.zip").read_bytes())
    report = json.loads(entries["study.json"])
    value = {
        "report": report,
        "dependencies": {k + "Seed": c.sha(entries[k + "-seed.json"]) for k in ("screw", "jaw")},
    }
    request = retainer_plan.Ask.model_validate(report["request"])
    with shaft.record_session():
        retainer_records.inspect(request.parent.request.trial, c.part("E"), fresh=True)
        original = part_files.verify((ROOT / "after-L2.zip").read_bytes(), value, request)
        assert original == example()["checked"]["report"]["stations"][0]["after"]["evidence"]
        yield value, request


@pytest.mark.parametrize(
    "tweak", ["units", "amount", "extra", "name", "missing", "body", "position", "thread", "blank"]
)
def test_repacked_members_need_independent_checks(saved, tweak):
    value, request = saved
    entries = unpack((ROOT / "after-L2.zip").read_bytes())
    if tweak == "body":
        entries["screw.step"] = unpack((ROOT / "screw.zip").read_bytes())["screw.step"]
    elif tweak == "blank":
        parent = unpack(entries["original.zip"])
        parent["fence.step"] = unpack(
            unpack((ROOT / "before-L2.zip").read_bytes())["original.zip"]
        )["fence.step"]
        entries["original.zip"] = reseal(parent)
    elif tweak in ("thread", "position"):
        checks = json.loads(entries["checks.json"])
        if tweak == "position":
            checks["screws"][1]["xyz"] = checks["screws"][0]["xyz"]
        else:
            checks["threadRepresentation"] = "physical"
        entries["checks.json"] = encoded(checks)
    else:
        native = unpack(entries["jaw.sc"])
        doc = json.loads(native.pop("document.json"))
        (user,) = [p for p in doc["params"] if p["model"] is False]
        if tweak == "units":
            doc["units"] = "inch"
        elif tweak == "amount":
            user["expr"] = "7.3 mm"
        elif tweak == "extra":
            doc["params"].append(user)
        elif tweak == "name":
            user["name"] = "stem"
        if tweak != "missing":
            native["document.json"] = encoded(doc)
        entries["jaw.sc"] = pack(native)
    raw = reseal(entries)
    retainer_exports.verified_zip(raw, value)
    with pytest.raises(ObjectUnavailable):
        part_files.verify(raw, value, request)


def reseal(entries):
    m = json.loads(entries.pop("manifest.json"))
    m["sha256"] = {k: c.sha(v) for k, v in entries.items()}
    return pack(entries | {"manifest.json": encoded(m)})
