"""M12 first station. Test with raw, unregistered files and no prerequisite saved designs."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import uuid4

import pytest

from scripts.make_shaft import generate
from scripts.station_cases import BRIEF, PROFILE, URL, approval, design, edit, samples, send, task
from server import retainer_records as store
from server import shaft
from server.engine import digest, encoded
from server.projects import Projects
from server.station_start import interpret
from server.storage import ObjectUnavailable


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("", {}),
        ("请测 Ø32", {"diameter": 32}),
        ("测量 Φ３２ 的 l4 段，左端面定位", {"diameter": 32, "land": "L4", "side": "left"}),
        (
            "量 L1、只能从右侧安装、套筒外径 12.5 毫米",
            {"land": "L1", "access": "right", "tool": 12.5},
        ),
        (
            "检测直径20 mm，依次操作，右端为基准",
            {"diameter": 20, "drive": "separate", "side": "right"},
        ),
        (
            "选L4，锁定止挡外伸17.2，套筒Ø13，双套筒同时操作",
            {"land": "L4", "reach": 17.2, "tool": 13, "drive": "together"},
        ),
        ("测⌀32，右端禁装", {"diameter": 32, "access": "left"}),
        ("两端都不能安装", {"access": "none"}),
        ("端面定位，测L4", None),
        ("L1 或 L4", None),
        ("测L4，目标L2", None),
        ("测Ø20，测Ø32", None),
        ("左端定位，右端定位", None),
        ("同時操作，分开操作", None),
        ("同时操作，分开操作", None),
        ("只在左侧固定，其他随意", None),
        ("禁止测 L4", None),
        ("测L4，不许改止挡", None),
        ("测直径32，把结果保存", None),
        ("测L4，试着轻量化", None),
        ("套筒 1 3", None),
        ("止挡外伸20.001", None),
        ("外伸12.3333毫米", None),
        ("套筒 11μm", None),
        ("套筒外径 9", None),
        ("左端禁装，右端禁装", None),
        ("测L2，套筒11，套筒13", None),
        ("测L2，外伸7，外伸8", None),
    ],
)
def test_explicit_clauses(sentence, expected):
    if expected is None:
        with pytest.raises(ValueError):
            interpret(sentence)
    else:
        assert interpret(sentence) == expected


@pytest.fixture(scope="module")
def inputs():
    data = samples()
    assert not {digest(blob) for blob in data.values()}.intersection(shaft.PINS.values())
    return data


@pytest.fixture(scope="module")
def proof(web, inputs):
    raw = inputs["C"]
    pending = design(web, raw)["report"]
    assert pending["outcome"] == "choose" and pending["target"] is pending["chosen"] is None
    assert [l["name"] for l in pending["choices"]] == ["L2", "L4"]
    return design(web, raw, BRIEF, edit(pending, "L4", reach=17.2))


def test_no_writes_or_implicit_record(web, inputs, proof, isolated_settings):
    raw = inputs["C"]
    assert web.get(URL).json()["items"] == []
    r = proof["report"]
    assert r["basis"] not in shaft.CATALOG
    assert r["outcome"] == "ready" and r["chosen"]["end"]["name"] == "F1"
    assert r["chosen"]["reach"] == 17.2 and r["chosen"]["y"] == -5.2
    assert r["requirements"]["side"] == "left" and "reach" not in r["interpreted"]
    assert r["chosen"]["geometry"]["ok"] and r["chosen"]["axes"] == [[-6, -19.5], [6, -19.5]]
    for q, status in [
        (task(raw, "测L4，生成图纸"), 422),
        (task(raw, "测Ø20"), 422),
        (task(raw, "测L3"), 422),
        (task(raw, "测L2", edit(r, "L4")), 422),
        (task(raw, BRIEF, edit(r, "L4", side="right")), 422),
        (task(raw, BRIEF, edit(r, "L4", drive="separate")), 422),
        (task(raw, "", edit(r, "L4") | {"basis": "a" * 64}), 409),
        (task(raw, "", edit(r, "L4") | {"target": "a" * 64}), 409),
        (task(raw, "", edit(r, "L4", tool=12.0001)), 422),
        (task(raw) | {"size": len(raw) - 1}, 409),
        (task(raw) | {"base": None}, 422),
        (task(raw) | {"pathname": "shaft.step"}, 422),
        (task(inputs["shifted"]), 409),
    ]:
        assert send(web, raw, q, "plan").status_code == status
    for bad in (
        b"not a STEP",
        generate(32, [(-35, 4, 0), (4, 35, -2)]),
        generate(30, PROFILE),
        raw.replace(b".MILLI.", b".CENTI."),
    ):
        assert send(web, bad, task(bad), "plan").status_code == 422
    assert web.get(URL).json()["items"] == []
    backend = Projects(isolated_settings).store
    assert not backend.client.list_object_versions(
        Bucket=backend.bucket, Prefix=f"cad-incoming/v1/{store.SCOPE}/local/"
    ).get("Versions")


def test_constraints_never_silently_relaxed(web, inputs, proof):
    for key, brief, issue in [
        ("short", "测Ø32", "short"),
        ("clash", "测Ø32", "support"),
        ("C", "测L4，左端定位，仅从右侧安装", "access"),
        ("C", "测L4，左端定位，外伸7", "outside"),
        ("C", "测L4，同时操作，套筒13", "adjacent"),
        ("C", "测L4，两侧禁装", "access"),
    ]:
        raw = inputs[key]
        res = design(web, raw, brief)
        r = res["report"]
        assert r["outcome"] == "blocked" and issue in r["chosen"]["issues"]
        assert send(web, raw, approval(res), "create").status_code == 422
    a = design(web, inputs["C"], "测L2")["report"]
    assert (
        a["chosen"]["end"]["side"] == "right"
        and a["chosen"]["slack"] > a["alternatives"][0]["slack"]
    )
    b = design(web, inputs["small"], "测L4，右端定位")["report"]
    assert b["diameter"] == 20 and b["chosen"]["axes"] == [[-6, 19.5], [6, 19.5]]
    assert web.get(URL).json()["items"] == []


def test_mismatched_confirmation(web, inputs, proof):
    good = approval(proof)
    raw = inputs["C"]
    for patch, status in [
        ({"expected": "a" * 64}, 409),
        ({"axis": "X"}, 409),
        ({"query": task(raw, "测L4，左端定位")}, 409),
        ({"confirm": good["confirm"] | {"end": "f" * 64}}, 409),
        ({"confirm": good["confirm"] | {"target": "f" * 64}}, 409),
        ({"decision": "approve"}, 422),
        ({"title": ""}, 422),
        ({"report": {}}, 422),
    ]:
        assert send(web, raw, good | patch, "create").status_code == status
    assert send(web, inputs["D"], good, "create").status_code == 409
    assert send(web, raw, good, "adopt").status_code == 422
    assert web.get(URL).json()["items"] == []


def test_duplicate_save_and_truthful_history(web, inputs, proof, isolated_settings):
    raw = inputs["C"]
    cmd = approval(proof)
    with ThreadPoolExecutor(2) as pool:
        both = list(
            pool.map(lambda _: send(web, raw, cmd, "create").raise_for_status().json(), range(2))
        )
    assert sorted(r["replayed"] for r in both) == [False, True]
    v = both[0]["record"]
    assert v == both[1]["record"] and v["revision"] == 1 and v["base"] is None
    assert v["series"] == v["ref"]["id"] == cmd["operation"] and v["start"] == proof
    assert v["dependencies"]["files"]["workpiece.step"] == digest(raw)
    assert send(web, raw, cmd | {"reason": "已换依据"}, "create").status_code == 409
    assert len(web.get(URL).json()["items"]) == 1
    dbs = Projects(isolated_settings)
    with dbs.connect() as db:
        row = store.fetch(db, v["ref"]["id"])
    snapshot = store.unpack(row)
    direct = snapshot["save"] | {"operation": str(uuid4())}
    assert web.post(URL, json=direct).status_code == 409
    for key in ("origin", "missing", "location", "selection", "requirements"):
        altered = deepcopy(snapshot)
        if key == "origin":
            altered["object"]["origin"] = str(uuid4())
        elif key == "missing":
            del altered["start"]
        elif key == "location":
            altered["location"]["midY"] = 4
        elif key == "selection":
            altered["start"]["report"]["target"]["key"] = "f" * 64
        else:
            altered["start"]["report"]["requirements"]["reach"] = 7
        broken = encoded(altered)
        with pytest.raises(ObjectUnavailable):
            store.unpack({**row, "snapshot": broken, "seal": digest(broken)})
    scope = f"{store.SCOPE}/local/{v['series']}"
    assert dbs.store.read_review(scope, digest(raw), snapshot["object"], len(raw)) == raw
    dbs.store.save_review(scope, digest(raw), inputs["D"])
    assert web.post(URL + "/reopen", json=v["ref"]).raise_for_status().json()["record"] == v
    setup = v["report"]["request"]["setup"] | {"length": 10.5}
    revised = (
        web.post(URL + "/revise", json={"base": v["ref"], "setup": setup}).raise_for_status().json()
    )
    assert revised["delta"]["edits"] == {"length": [11, 10.5]}
    append = direct | {
        "mode": "append",
        "base": v["ref"],
        "job": {"request": revised["report"]["request"], "expected": revised["fingerprint"]},
    }
    v2 = web.post(URL, json=append).raise_for_status().json()["record"]
    assert (
        v2["revision"] == 2 and v2["base"] == v["ref"] and v2["dependencies"] == v["dependencies"]
    )
    assert web.post(URL + "/reopen", json=v2["ref"]).raise_for_status().json()["record"] == v2
    assert send(web, raw, cmd, "create").json() == {"record": v, "replayed": True}
    assert len(web.get(URL).json()["items"]) == 2
