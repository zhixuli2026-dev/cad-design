"""Try to promote incomplete positions, unknown field conditions and losing trials."""

import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest
from test_guide import (
    BASE,
    FAT,
    PAIRS,
    PIN,
    ROOT,
    SHORT,
    SQUARE,
    URL,
    approve,
    args,
    ok,
    read,
    revised,
    solve,
    start,
    survey,
)

from server.engine import digest, encoded
from server.guide_plan import intent


def test_negative(web, tmp_path):
    destination = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    seed = start(revised())
    session = ok(web.post(URL + "/open", json=seed))
    q = args(session["source"])
    data = ok(read(web, q))
    assert solve(web, q, dict(PAIRS, bore=1)).status_code == 422
    assert solve(web, q, dict(PAIRS, pin=3)).status_code == 422
    assert solve(web, q, dict(PAIRS, shoulder=8)).status_code == 422
    assert solve(web, q, dict(PAIRS, clock=6)).status_code == 422
    assert solve(web, q, dict(PAIRS, dx=7)).status_code == 422
    assert solve(web, dict(q, sha256="0" * 64), PAIRS).status_code == 409
    assert ok(solve(web, q, dict(PAIRS, flip=True)))["state"] == "conflict"
    moved = ok(solve(web, q, dict(PAIRS, bore=8, seat=None, spin=32, slide=4)))
    assert moved["free"] == 1 and moved["center"] == [34, 11, 16]
    assert moved["matrix"][0] == 1
    assert data["tool"]["pin"] == 7 and data["fixed"]["seat"] == 6
    assert read(web, q, SHORT).status_code == 422
    other = (ROOT.parent / "v029" / "elbow.step").read_bytes()
    assert read(web, args(session["source"], other), other).status_code == 422
    for patch in [
        {"links": dict(PAIRS, seat=None)},
        {"links": dict(PAIRS, flip=True)},
        {"links": dict(PAIRS, side=None)},
        {"instruction": "扩大基座孔并移走横梁"},
        {"manual": 9},
        {"manual": 3},
        {"instruction": "只检查导向和抽出", "manual": 4.6},
        {"limits": dict(q["limits"], boreMin=2.81)},
        {"beam": dict(q["beam"], hi=[0, 0, 0])},
    ]:
        assert survey(web, dict(q, **patch), PIN, BASE).status_code == 422
    samples = {}
    cases = [
        ("occupied", {"phase": "occupied"}, "phase"),
        ("missing", {"limits": None}, "unknown"),
        ("bounds", {"beam": None}, "boundary"),
        ("near", {"manual": 4.9}, "rail"),
        ("tight", {"radial": 0.081}, "limits"),
        ("rattle", {"play": 0.23}, "limits"),
        ("retain", {"retain": 5}, "rail"),
        ("smallPad", {"area": 28}, "area"),
        ("offset", {"links": dict(PAIRS, dx=0.04)}, "limits"),
        ("shortStroke", {"travel": 8}, "stroke"),
        ("noChange", {"instruction": "只检查导向和抽出"}, "rail"),
        ("short", {}, "guide"),
        ("oversize", {"limits": dict(q["limits"], pinMin=2.89, pinMax=2.91)}, "diameter"),
    ]
    for name, patch, why in cases:
        raw = {"short": SHORT, "oversize": FAT}.get(name, PIN)
        params = {**q, "sha256": digest(raw), **patch}
        response = ok(survey(web, params, raw, BASE))
        review = response["review"]
        assert review["state"] in ("check", "review") and why in review["after"]["issues"], name
        samples[name] = review
        if name in ("occupied", "near", "missing", "noChange"):
            assert survey(web, dict(params, run=approve(response)), raw, BASE).status_code == 422
    assert samples["oversize"]["before"]["seat"] == "interference"
    assert samples["smallPad"]["before"]["pad"] == 27.7424784
    assert samples["near"]["after"]["rail"]["path"]["lower"] == 0.1
    for name, patch in [
        ("manual", {"manual": 4.7}),
        ("bore8", {"links": dict(PAIRS, bore=8)}),
        ("relief", {"links": dict(PAIRS, clock=3)}),
    ]:
        params = dict(q, **patch)
        response = ok(survey(web, params, PIN, BASE))
        samples[name] = response["review"]
        assert not response["review"]["after"]["issues"]
    assert samples["manual"]["state"] == "manual" and samples["relief"]["state"] == "keep"
    assert (
        survey(web, dict(params, run=dict(approve(response), remove=False)), PIN, BASE).status_code
        == 422
    )
    assert survey(web, dict(q, run=approve(response)), PIN, BASE).status_code == 409
    with ZipFile(ROOT / "square.zip") as z:
        old = json.loads(z.read("reopen.json"))

    def opened(old):
        return web.post(
            BASE + "/open",
            json={"parent": seed["parent"], "ticket": json.dumps(old), "confirmed": True},
        )

    restored = ok(opened(old))
    extra = SQUARE.replace(b"ISO-10303-21;", b"ISO-10303-21;\n", 1)
    alternative = ok(read(web, args(q["source"], extra), extra, restored["reference"]))
    assert alternative["history"] == {"state": "ambiguous", "links": None, "sides": [1, 2, 4, 6]}
    samples["symmetry"] = alternative["history"]
    old["request"]["links"]["side"] = 1
    assert opened(old).status_code == 409
    (destination / "failures.json").write_bytes(encoded(samples))


@pytest.mark.parametrize(
    "bad", ["修改基座孔", "可以变更横梁", "请自行扩大间隙", "任意修改", "只检查并出包"]
)
def test_scope(bad):
    with pytest.raises(ValueError):
        intent(bad)
