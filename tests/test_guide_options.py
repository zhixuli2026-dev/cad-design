"""Hard direction, review-only alternatives, insufficient travel and binding a chosen variant."""

import os
from pathlib import Path

import pytest
from test_guide import PIN, URL, ok, revised, start, survey
from test_guide_choices import PATH, accept, instruction, job, rows

from server.engine import encoded
from server.guide_choices import parse
from server.guide_plan import ComparisonRequest


@pytest.mark.parametrize(
    "text",
    [
        "方向可选",
        "先动孔再试",
        "沿用原孔，方向固定，可以切除",
        "沿用原孔，方向固定，方向可选，仅保留原件",
        "沿用原孔，优先不改料，换向需协商，自动同意",
        "不许换向，方向可选",
    ],
)
def test_ambiguous(text):
    with pytest.raises(ValueError):
        parse(text)


@pytest.mark.parametrize(
    "patch",
    [
        {"directions": ["+X", "+X"]},
        {"directions": []},
        {"directions": ["+Z"]},
        {"manual": 4.5},
        {"grip": {"owner": "x"}},
        {"unexpected": 1},
    ],
)
def test_contract(patch):
    with pytest.raises(ValueError):
        ComparisonRequest.model_validate_json(encoded({**job("f" * 64), **patch}))


def test_challenge(web, tmp_path):
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    session = ok(web.post(URL + "/open", json=start(revised())))
    q = job(session["source"])
    q["directions"] = ["+X", "-X"]
    samples = {}

    def trycase(name, **patch):
        trial = {**q, **patch}
        compare = ok(survey(web, trial, PIN, PATH))["comparison"]
        samples[name] = compare
        return compare

    def formal(study, pick, patch=None, **other):
        run = {**accept(study, pick), **(patch or {})}
        return survey(web, {**study["request"], **other, "run": run}, PIN, PATH)

    ask = trycase("ask", instruction=instruction("换向需协商"))
    assert ask["order"] == ["+X"] and ask["discuss"] == "-X"
    assert rows(ask)["-X"]["state"] == "ask"
    assert formal(ask, "-X").status_code == 422
    fixed = trycase("fixed", instruction=instruction("方向固定"), directions=["+X"])
    assert list(rows(fixed)) == ["+X"] and fixed["order"] == ["+X"]
    original = trycase("original", instruction=instruction("换向需协商", "不许改料"))
    assert not original["order"] and original["discuss"] == "-X"
    assert all(r["removed"] == 0 for r in original["rows"])
    assert formal(original, "+X").status_code == 422
    authorized = trycase("open")
    assert authorized["recommended"] == "-X"
    assert formal(authorized, "-X", {"veto": ["-X"]}).status_code == 422
    assert formal(authorized, "+X", {"pick": "-X"}).status_code == 409
    assert formal(authorized, "+X", {"remove": False}).status_code == 422
    assert formal(authorized, "-X", grip=dict(q["grip"], drop=1.6)).status_code == 409
    assert formal(authorized, "+X", instruction=instruction("换向需协商")).status_code == 409
    assert formal(authorized, "+X", {"veto": ["+Y"]}).status_code == 422
    assert formal(authorized, "+X", {"preview": "0" * 64}).status_code == 409
    for name, patch, issue in [
        ("shortGuide", {"axial": dict(q["axial"], pinMin=7.49)}, "shortGuide"),
        ("shortRelease", {"axial": dict(q["axial"], travelMin=8.29)}, "shortStroke"),
        ("recess", {"axial": dict(q["axial"], plateMin=9.59)}, "tip"),
        ("missingAxis", {"axial": None}, "noAxial"),
        ("missingGrip", {"grip": None}, "noGrip"),
        ("missingBeam", {"beam": None}, "boundary"),
        ("noPermit", {"phase": "unconfirmed"}, "phase"),
    ]:
        study = trycase(name, **patch)
        assert not study["order"] and not study["discuss"]
        assert all(issue in r["issues"] for r in study["rows"])
    assert formal(samples["shortRelease"], "-X").status_code == 422
    # The opposite raw tab itself still clears; only the tool leaves its permitted footprint.
    tight = trycase("window", grip=dict(q["grip"], window=[31, -16, 45, -6]))
    assert tight["recommended"] == "+X" and "window" in rows(tight)["-X"]["issues"]
    assert rows(tight)["-X"]["review"]["after"]["issues"] == []
    # A far-end obstacle outside nominal motion which only the longest stroke intersects.
    far = trycase("far", beam={"owner": "横梁 R2", "lo": [25, -13, 3.6], "hi": [28, -9, 4.0]})
    assert rows(far)["-X"]["review"]["after"]["issues"] == []
    assert rows(far)["-X"]["adjacent"]["gaps"]["tool"] < 0.2
    assert rows(far)["-X"]["review"]["after"]["reach"] == 5.4
    # A new placement away from all candidates should allow retention of the original orientation.
    free = trycase(
        "free",
        beam={"owner": "横梁 R3", "lo": [54, -20, 14], "hi": [60, 20, 15]},
        grip=dict(q["grip"], window=[14, -25, 54, 4]),
    )
    assert free["recommended"] == "+X" and rows(free)["+X"]["removed"] == 0
    for patch in [
        {"instruction": instruction("方向固定")},
        {"directions": ["-X"]},
        {"instruction": "沿原孔导向，能抽出，只许缩短手柄"},
        {"axial": dict(q["axial"], pinMax=7.8)},
        {"axial": dict(q["axial"], travelMin=13)},
        {"axial": dict(q["axial"], plateMin=10.2)},
        {"grip": dict(q["grip"], window=[10, 10, 1, 1])},
        {"links": dict(q["links"], clock=None)},
        {"links": dict(q["links"], flip=True)},
    ]:
        assert survey(web, {**q, **patch}, PIN, PATH).status_code == 422, patch
    (out / "cases.json").write_bytes(encoded(samples))
