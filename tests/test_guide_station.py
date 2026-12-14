"""A locally clear extraction tool can still sweep through the other driver."""

import json
import os
from pathlib import Path
from zipfile import ZipFile

from test_guide import BASE, PIN, ROOT, URL, ok, revised, start, survey
from test_guide_choices import PATH, accept, instruction, job

from server.engine import encoded


def test_driver_and_old_approval(web, tmp_path):
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    parent = start(revised())
    session = ok(web.post(URL + "/open", json=parent))
    q = job(session["source"])
    q.update(
        directions=["+X"],
        instruction=instruction("方向固定", "仅保留原件"),
        beam={"lo": [54, -20, 14], "hi": [60, 20, 15], "owner": "现场 R4"},
        grip=dict(q["grip"], width=45, bite=8, window=[-20, -50, 70, 30]),
    )
    local = ok(survey(web, q, PIN, PATH))["comparison"]
    assert local["recommended"] == "+X"
    run = accept(local, "+X")
    blocked = survey(web, dict(q, run=run), PIN, PATH)
    refusal = {
        "comparison": local,
        "detail": blocked.json().get("detail"),
        "status": blocked.status_code,
    }
    (out / "station.json").write_bytes(encoded(refusal))
    assert (
        blocked.status_code == 422
        and "grip" in refusal["detail"]
        and "driver1" in refusal["detail"]
    ), refusal["detail"]
    with ZipFile(ROOT.parent / "v032" / "kept.zip") as z:
        ticket = json.loads(z.read("reopen.json"))
        report = json.loads(z.read("guide.json"))
    for key, change in [("last", "+Y"), ("request", dict(ticket["request"], directions=["+X"]))]:
        res = web.post(
            BASE + "/open",
            json={
                "parent": parent["parent"],
                "ticket": json.dumps(dict(ticket, **{key: change})),
                "confirmed": True,
            },
        )
        assert res.status_code == 409
    # A comparison approval does not authorize a legacy, nominal-only check and vice versa.
    assert (
        survey(
            web, {**report["review"]["request"], "run": report["confirmation"]}, PIN, BASE
        ).status_code
        == 422
    )
    assert (
        survey(
            web,
            dict(q, run={k: v for k, v in run.items() if k not in ("witness", "pick", "veto")}),
            PIN,
            PATH,
        ).status_code
        == 422
    )
