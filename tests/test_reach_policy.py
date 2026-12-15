"""Exercise hardpoint enforcement at the API boundary, not just the confirmation form."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import UUID, uuid4

import pytest

from scripts.reach_cases import (
    URL,
    WHY,
    adoption,
    amend,
    compare,
    copy_command,
    declare,
    first,
    post,
    reopen,
    revise,
    samples,
    send,
)
from scripts.workpiece_cases import baseline, select
from scripts.workpiece_cases import compare as registered
from server.engine import digest, encoded
from server.projects import Projects
from server.reach_policy import nearest, window
from server.retainer_records import fetch, unpack
from server.storage import ObjectUnavailable


@pytest.fixture(scope="module")
def files():
    return samples()


@pytest.fixture(scope="module")
def seed(web, files):
    return first(web, files["C"])


@pytest.fixture(scope="module")
def hard(web, seed):
    return post(web, declare(seed), "/reach")


@pytest.fixture(scope="module")
def study(web, hard, files):
    return compare(web, hard, files["D"], "L2")


def fork(web, root):
    return post(web, copy_command(root))


def test_rigid_placement_and_replay(web, seed, hard):
    assert "control" not in seed
    c = hard["control"]
    assert c["origin"] == c["updated"] == hard["ref"]["id"]
    assert (
        c["base"] == seed["ref"]
        and c["side"] == "left"
        and c["unit"] == "mm"
        and c["datumY"] == -41.2
    )
    assert c["event"] == "declare" and c["prior"] is None
    assert hard["report"] == seed["report"] and hard["location"] == seed["location"]
    assert hard["dependencies"] == seed["dependencies"] and hard["base"] == seed["ref"]
    assert web.get(URL + "/" + seed["ref"]["id"]).json() == seed
    command = declare(seed) | {"operation": hard["ref"]["id"]}
    assert web.post(URL + "/reach", json=command).json() == {"record": hard, "replayed": True}
    for patch in (
        {"scope": "prefer"},
        {"reason": "换依据"},
        {"reach": 17.201},
        {"side": "right"},
        {"previous": str(uuid4())},
        {"decision": "release"},
    ):
        assert web.post(URL + "/reach", json=command | patch).status_code == 409
    for patch in (
        {"reason": " "},
        {"reason": "a\nb"},
        {"scope": "lock"},
        {"reach": "17.2"},
        {"reach": True},
        {"control": c},
    ):
        assert web.post(URL + "/reach", json=command | patch).status_code == 422
    forged = copy_command(seed, "append") | {
        "operation": hard["ref"]["id"],
        "reason": hard["reason"],
    }
    assert web.post(URL, json=forged).status_code == 409


def test_independent_series_and_branch(web, hard, seed, files):
    independent = first(web, files["C"])
    assert independent["report"] == hard["report"] and "control" not in independent
    assert independent["series"] != hard["series"]
    old_fork = fork(web, seed)
    assert "control" not in old_fork
    derived = fork(web, hard)
    assert derived["series"] != hard["series"] and derived["control"] == hard["control"]
    revised = revise(web, derived)
    assert revised["control"] == hard["control"] and revised["report"]["reach"] == 17.2
    reopened = web.get(URL + "/" + revised["ref"]["id"]).json()
    assert reopened == revised
    reopen(web, revised)
    q = compare(web, revised, files["D"], "L2")
    assert q["report"]["impact"]["requiresChange"]
    assert send(web, files["D"], adoption(q), "adopt").status_code == 409


def test_release_is_separate_and_trial_does_not_propagate(web, hard):
    item = fork(web, hard)
    change = declare(item, "trial", "同事确认不再限制后续换件")
    for patch in (
        {"decision": "declare"},
        {"previous": None},
        {"previous": str(uuid4())},
        {"scope": "hard"},
        {"base": item["ref"] | {"seal": "b" * 64}},
    ):
        assert web.post(URL + "/reach", json=change | patch).status_code == 409
    released = post(web, change, "/reach")
    assert (
        released["control"]["event"] == "release"
        and released["control"]["prior"]["scope"] == "hard"
    )
    assert released["report"] == hard["report"]
    assert "control" not in fork(web, released)
    assert "control" not in post(web, copy_command(released, "append"))
    assert web.get(URL + "/" + hard["ref"]["id"]).json() == hard


def test_preference_retains_then_adjusts_without_amendment(web, seed, files):
    base = post(web, declare(fork(web, seed), "prefer", "优先复用工装库存"), "/reach")
    held = compare(web, base, files["shifted"], "L4")
    assert held["report"]["outcome"] == "keep" and held["report"]["impact"]["delta"] == 0
    kept = send(web, files["shifted"], adoption(held), "adopt").raise_for_status().json()["record"]
    assert kept["control"] == base["control"]
    ask = compare(web, kept, files["D"], "L2", near=True)
    assert ask["report"]["impact"] == {
        "available": [5, 7.6],
        "nearest": 7.6,
        "delta": -9.6,
        "requiresChange": False,
    }
    assert send(web, files["D"], amend(ask), "amend").status_code == 409
    changed = send(web, files["D"], adoption(ask), "adopt").raise_for_status().json()["record"]
    assert changed["control"]["event"] == "adjust" and changed["control"]["scope"] == "prefer"
    assert changed["report"]["reach"] == 7.6 and changed["location"]["slack"] == 0
    reopen(web, changed)


def test_hardpoint_cannot_be_overridden_by_an_ordinary_command(web, files, hard, study):
    assert study["report"]["control"] == hard["control"]
    assert study["report"]["impact"] == {
        "available": [5, 7.6],
        "nearest": 7.6,
        "delta": -10.9,
        "requiresChange": True,
    }
    assert [r["name"] for r in study["report"]["current"]["rays"]] == ["L4", "L4"]
    ordinary = adoption(study)
    assert send(web, files["D"], ordinary, "adopt").status_code == 409
    assert send(web, files["D"], ordinary, "amend").status_code == 422
    cmd = amend(study)
    assert send(web, files["D"], cmd, "adopt").status_code == 422
    for key, v, status in [
        ("before", 17.21, 409),
        ("after", 7.6, 409),
        ("rule", str(uuid4()), 409),
        ("reason", "  ", 422),
        ("after", False, 422),
    ]:
        bad = cmd | {"amendment": cmd["amendment"] | {key: v}}
        assert send(web, files["D"], bad, "amend").status_code == status
    assert send(web, files["C"], cmd, "amend").status_code == 409
    assert send(web, files["D"], cmd | {"expected": "a" * 64}, "amend").status_code == 409
    branch = fork(web, hard)
    assert (
        send(
            web, files["D"], cmd | {"query": cmd["query"] | {"base": branch["ref"]}}, "amend"
        ).status_code
        == 409
    )
    assert (
        send(
            web, files["D"], cmd | {"query": cmd["query"] | {"strategy": "nearest"}}, "amend"
        ).status_code
        == 409
    )
    assert web.get(URL + "/" + cmd["operation"]).status_code == 409
    direct = deepcopy(copy_command(hard, "append"))
    direct["job"]["request"]["parent"]["request"]["reach"] = 6.3
    assert web.post(URL, json=direct).status_code == 409
    assert (
        web.post(URL + "/generate", json={"base": hard["ref"], "job": direct["job"]}).status_code
        == 409
    )


def test_hardpoint_concurrent_amend_and_stale_replay(web, files, hard, isolated_settings):
    base = fork(web, hard)
    proof = compare(web, base, files["D"], "L2")
    cmd = amend(proof)

    def submit(_):
        return send(web, files["D"], cmd, "amend").raise_for_status().json()

    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(submit, range(2)))
    assert sorted(x["replayed"] for x in both) == [False, True]
    saved = both[0]["record"]
    assert saved == both[1]["record"]
    c = saved["control"]
    assert c["event"] == "amend" and c["scope"] == "hard" and c["reason"] == WHY
    assert (
        c["base"] == base["ref"]
        and c["origin"] == hard["ref"]["id"]
        and c["updated"] == cmd["operation"]
    )
    assert c["prior"] == {"rule": hard["ref"]["id"], "reach": 17.2, "scope": "hard"}
    assert c["reach"] == 6.3 and c["datumY"] == -30.3
    assert send(web, files["D"], amend(proof), "amend").status_code == 409
    assert (
        send(
            web, files["D"], cmd | {"amendment": cmd["amendment"] | {"reason": "其他说明"}}, "amend"
        ).status_code
        == 409
    )
    assert web.post(URL + "/reach", json=declare(base, "trial")).status_code == 409
    assert fork(web, saved)["control"] == c
    assert revise(web, saved)["control"] == c
    assert submit(0) == {"record": saved, "replayed": True}
    with Projects(isolated_settings).connect() as db:
        row = fetch(db, UUID(cmd["operation"]))
    for field in (
        "reason",
        "source",
        "scope",
        "origin",
        "side",
        "prior",
        "reach",
        "datumY",
        "updated",
        None,
    ):
        snapshot = json.loads(bytes(row["snapshot"]))
        if field is None:
            del snapshot["control"]
        else:
            snapshot["control"][field] = "wrong"
        blob = encoded(snapshot)
        with pytest.raises(ObjectUnavailable):
            unpack(row | {"snapshot": blob, "seal": digest(blob)})


def test_hardpoint_kept_with_registered_change(web):
    base = post(web, declare(baseline(web)), "/reach")
    options = registered(web, base)
    ask = registered(web, base, pick=select(options, "L4"))
    assert ask["report"]["outcome"] == "rebuild" and ask["report"]["impact"]["requiresChange"]
    assert web.post(URL + "/adopt", json=adoption(ask)).status_code == 409
    saved = post(web, amend(ask), "/amend")
    assert saved["control"]["scope"] == "hard" and saved["control"]["reach"] == 16.925
    reopen(web, saved)


def test_mounting_side_and_concurrent_commands(web):
    base = baseline(web, right=True)
    cmd = declare(base, "hard", "右侧工位接口")
    other = declare(base, "prefer", "先保留原件")
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda body: web.post(URL + "/reach", json=body), [cmd, other]))
    assert sorted(x.status_code for x in replies) == [200, 409]
    rule = next(x for x in replies if x.is_success).json()["record"]["control"]
    assert rule["side"] == "right" and rule["datumY"] == round(24 + rule["reach"], 6)


@pytest.mark.parametrize(
    ("bounds", "sign", "band", "expected"),
    [
        ([4.4, 7], -1, [5, 7.6], 7.6),
        ([4.4, 7], 1, [16.4, 19], 17.2),
        ([-7.60001, -3.1502], -1, [15.151, 19.6], 17.2),
        ([0.0001, 0.0009], 1, None, None),
        ([0.001, 0.001], 1, [12.001, 12.001], 12.001),
        (None, -1, None, None),
    ],
)
def test_micron_rounding(bounds, sign, band, expected):
    actual = window(bounds, sign)
    assert actual == band
    if actual:
        assert nearest(actual, 17.2) == expected
