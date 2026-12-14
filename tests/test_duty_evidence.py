"""Try wrong assignments and poses even with recalculated snapshot checksums."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts.check_duties import ROOT, audit, inspect_run, load, sha, signed, verify_board


def test_compare_all_eight_archives_and_two_changeovers():
    assert audit(ROOT) == load(ROOT / "independent.json")


@pytest.mark.parametrize(
    "error",
    [
        "gap",
        "shift",
        "permitted",
        "pose",
        "partial",
        "owner",
        "reversed",
        "source",
        "revision",
        "design",
        "ray",
        "end",
    ],
)
def test_inconsistent_duty_after_resealing(error):
    a, b, _, changed = load(ROOT / "service" / "journal.json")["boards"]
    r = b["proof"]["report"]
    first = b["stations"][0]["item"]
    left = r["advice"]["ends"][0]
    match error:
        case "gap":
            left["gap"] = left["moves"]
        case "shift":
            left["moves"] = left["gap"]
        case "permitted":
            r["advice"]["ends"][1]["permitted"] = True
        case "pose":
            first["location"]["midY"] = -4.7
        case "partial":
            b["stations"][1] = b["links"][1] = None
        case "owner":
            b["form"]["duties"][0]["owner"] = "B"
        case "reversed":
            b["links"].reverse()
            b["stations"].reverse()
            for i, link in enumerate(b["links"]):
                b["form"]["duties"][i]["link"] = link
        case "source":
            b["stations"][1] = changed["stations"][1]
            b["links"][1] = changed["links"][1]
        case "revision":
            first["revision"] += 1
        case "design":
            first["report"]["reach"] = 6.3
            first["fingerprint"] = signed(first["report"])
        case "ray":
            first["location"]["rays"].pop()
        case "end":
            b["form"]["duties"][0]["end"] = r["advice"]["ends"][1]["end"]["key"]
    b["proof"]["fingerprint"] = b["form"]["expected"] = signed(r)
    b["ref"]["seal"] = signed({k: b[k] for k in ("series", "revision", "form", "proof", "links")})
    with pytest.raises(AssertionError):
        verify_board(b, "C", a, ["A", "B"])


def test_wrong_datum_in_upgraded_hardpoint(monkeypatch):
    folder = ROOT / "transfer"
    data = load(folder / "journal.json")
    data["boards"][1]["stations"][0]["item"]["control"]["datumY"] = -28.7
    monkeypatch.setattr("scripts.check_duties.load", lambda _: data)
    with pytest.raises(AssertionError):
        inspect_run(folder, "transfer")


def test_rebuilt_six_native_parts_restore_delivery():
    transfer = ROOT / "transfer"
    results = load(transfer / "rebuild.json")["results"]
    for key, reach in (("L2", 7.3), ("L4", 17.425)):
        with (
            ZipFile(transfer / (key + ".zip")) as z,
            ZipFile(BytesIO(z.read("original.zip"))) as parent,
        ):
            for name in ("jaw", "screw", "fence"):
                f = parent if name == "fence" else z
                row = results[key][name]
                amount = 11 if name == "screw" else reach
                assert row["parameter"] == ("stem" if name == "screw" else "reach")
                assert row["amount"] == [amount, amount - 0.5, amount]
                with ZipFile(BytesIO(f.read(name + ".sc"))) as native:
                    assert row["document"] == sha(native.read("document.json"))
                first, modified, restored = row["step"]
                assert first == restored == sha(f.read(name + ".step")) != modified
                assert all(s.startswith("cache/") for s in row["cacheDifferences"])
