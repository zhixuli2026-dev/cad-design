"""Keep two design problems separate through competing edits, use, restore and exchange."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from dev import find_cli, isolated
from scripts.check_task import compare
from scripts.verify_support import verify
from server.api import BoundaryStudy, BriefStudy, BriefTurn, TaskSave
from server.boundary import release
from server.engine import digest, encoded
from server.projects import Conflict
from server.support import PROJECT, Supports
from server.tasks import compare_bases

CTRL = {
    "key": "travel",
    "gain": 1,
    "low": -0.95,
    "high": 0.15,
    "owner": "控制组",
    "reference": "CTRL-B",
}
EDGE = {"key": "edge", "gain": 1, "low": -0.2, "high": 0.1, "owner": "量测组", "reference": "H01-B"}
END = {
    "key": "locate",
    "gain": -1,
    "low": -0.1,
    "high": 0.2,
    "owner": "机械组",
    "reference": "MT-02",
}


def inputs(*links):
    return {"datum": "end", "direction": "+Y", "links": list(links)}


def station(srv):
    srv.initialize()
    srv.current()
    client = uuid4()
    args = {
        "client": client,
        "epoch": 1,
        "base": 1,
        "revision": "B",
        "sha256": release("B")["sha256"],
        "accept_blocked": True,
    }
    ret = srv.compare_boundary(BoundaryStudy(**args, action="check"))
    pick = srv.compare_boundary(BoundaryStudy(**args, action="prepare", proof=ret["proof"]))
    srv.commit(PROJECT, 1, client, 1, uuid4(), candidate=pick["candidate"])


def test_versioned_work(tmp_path):
    find_cli()
    with isolated(tmp_path / "data", temporary=True) as cfg:
        svc = Supports(cfg)
        station(svc)
        initial = svc.current()
        user = uuid4()
        args = {
            "base": 2,
            "epoch": 1,
            "client": user,
            "conditions": {"clearance": 1, "maximum": 85, "stroke": 2, "preference": "short"},
            "changes": inputs(CTRL),
        }

        def check(d):
            return svc.compare_brief(BriefStudy(**d, action="check"))

        def saving(d, proof, title="控制变更"):
            return TaskSave(**d, title=title, operation=uuid4(), proof=proof)

        checked = check(args)
        first = saving(args, checked["proof"])
        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(svc.keep_task, [first, first]))
        assert sorted(item["replayed"] for item in results) == [False, True]
        a = results[0]
        assert a["ref"] == results[1]["ref"]
        assert [r["key"] for r in a["missing"]] == ["edge", "locate"]
        assert a["best"] is None
        with pytest.raises(Conflict):
            svc.keep_task(first.model_copy(update={"title": "另一个名称"}))
        with pytest.raises(Conflict):
            svc.keep_task(saving(args, checked["proof"]))
        with pytest.raises(ValueError):
            svc.keep_task(saving(args, checked["proof"], "  "))
        b = svc.keep_task(saving(args, checked["proof"], "旁线对照"))
        assert a["proof"] != b["proof"] and b["ref"]["id"] != a["ref"]["id"]
        svc = Supports(cfg)
        assert svc.current() == initial
        assert len(svc.task_list()["tasks"]) == 2
        complete = {**args, "task": a["ref"], "changes": inputs(CTRL, EDGE, END)}
        study = check(complete)
        assert not study["synced"] and study["result"]["best"] == "short"
        with pytest.raises(Conflict):
            svc.keep_task(saving({**complete, "task": b["ref"]}, study["proof"], "旁线对照"))

        def prepare(d, token):
            return svc.compare_brief(
                BriefStudy(**d, action="prepare", proof=token, choice="short", concept_only=True)
            )["candidate"]

        with pytest.raises(ValueError):
            prepare(complete, study["proof"])
        late = saving({**complete, "client": uuid4()}, study["proof"])
        a2 = svc.keep_task(saving(complete, study["proof"]))
        assert a2["ref"]["version"] == 2 and not a2["missing"]
        with pytest.raises(Conflict):
            svc.keep_task(late)
        with pytest.raises(Conflict):
            check(complete)
        updated = {**complete, "task": a2["ref"]}
        assert check(updated)["synced"]
        preview = prepare(updated, a2["proof"])
        other = {
            **updated,
            "client": uuid4(),
            "conditions": {**args["conditions"], "maximum": 84.8},
        }
        a3 = svc.keep_task(saving(other, check(other)["proof"]))
        # An already prepared preview cannot commit after a newer task generation is saved.
        with pytest.raises(Conflict):
            svc.commit(PROJECT, 2, user, 1, uuid4(), candidate=preview)
        assert svc.current() == initial
        latest = {**other, "task": a3["ref"]}
        candidate = prepare(latest, a3["proof"])
        apply = (PROJECT, 2, other["client"], 1, uuid4())
        assert svc.commit(*apply, candidate=candidate)["revision"] == 3
        assert svc.commit(*apply, candidate=candidate)["replayed"]
        assert svc.keep_task(first)["replayed"]
        assert svc.current()["brief"]["task"] == a3["ref"]

        def by_name():
            return {s["ref"]["title"]: s for s in svc.task_list()["tasks"]}

        cards = by_name()
        assert cards["控制变更"]["active"] and cards["控制变更"]["lastUsed"] == 3
        assert cards["旁线对照"]["lastUsed"] is None and not cards["旁线对照"]["carry"]
        assert "实际让位" in {d["field"] for d in cards["旁线对照"]["delta"]}
        with pytest.raises(Conflict):
            check({**args, "task": b["ref"], "base": 3})
        assert verify(BytesIO(svc.export(3)))
        svc.commit(PROJECT, 3, user, 2, uuid4(), restore=2)
        cards = by_name()
        assert not cards["控制变更"]["active"] and cards["控制变更"]["lastUsed"] == 3
        assert cards["旁线对照"]["carry"] and not cards["旁线对照"]["delta"]
        assert svc.current()["brief"] is None
        svc.commit(PROJECT, 4, user, 3, uuid4(), restore=3)
        assert by_name()["控制变更"]["active"]


def test_compare_inputs():
    current = {
        "boundary": release("B"),
        "locked": False,
        "dev": 0.032,
        "spec": {"32": {"angle": 120, "height": 41.52}},
        "axial": {"inputs": inputs({**CTRL, "source": "project"})},
    }
    edited = deepcopy(current)
    edited["spec"]["32"]["height"] = 41.53
    edited["axial"]["inputs"]["links"][0]["reference"] = "CTRL-C"
    delta = compare_bases(current, edited)
    assert len(delta) == 2
    assert "41.53" in delta[0]["after"] and "CTRL-C" in delta[1]["after"]


def test_task_handoff():
    folder = Path(__file__).resolve().parents[1] / "docs/evidence/data/v09"
    source = folder / "task-v09.zip"
    assert compare(source) == (folder / "decisions.csv").read_text(encoding="ascii")
    with ZipFile(source) as z:
        files = {n: z.read(n) for n in z.namelist()}
    path = "current/brief.json"
    assert all("短程备选".encode() not in data for data in files.values())
    for field in ("title", "version", "source", "choice"):
        # Repair the file and decision hashes too. A matching outer digest alone is insufficient.
        manifest = json.loads(files["manifest.json"])
        decision = json.loads(files[path])
        current = manifest["versions"]["current"]
        if field in ("title", "version"):
            decision["task"][field] = "其他方案" if field == "title" else 1
            current["task"] = decision["task"]
        elif field == "source":
            decision["context"]["inputs"]["links"][1]["reference"] = "CTRL-C"
        else:
            decision["choice"] = "margin"
        del decision["digest"]
        current["brief"] = decision["digest"] = digest(encoded(decision))
        manifest["sha256"][path] = digest(encoded(decision))
        out = BytesIO()
        with ZipFile(out, "w") as altered:
            for name, data in {
                **files,
                path: encoded(decision),
                "manifest.json": encoded(manifest),
            }.items():
                altered.writestr(name, data)
        for validate in (verify, compare):
            with pytest.raises(ValueError):
                validate(BytesIO(out.getvalue()))


def test_readonly_discussion(tmp_path):
    find_cli()
    with isolated(tmp_path / "data", temporary=True) as cfg:
        svc = Supports(cfg)
        station(svc)
        initial = svc.current()
        common = {"base": 2, "epoch": 1, "client": uuid4()}
        start = {
            **common,
            "conditions": {"clearance": 1, "maximum": 85, "stroke": 2, "preference": "short"},
            "changes": inputs(CTRL),
        }
        fresh = svc.compare_brief(BriefStudy(**start, action="check"))
        a, b = [
            svc.keep_task(TaskSave(**start, title=name, operation=uuid4(), proof=fresh["proof"]))
            for name in ("主线取轴", "短程备选")
        ]
        before = svc.task_list()
        first = {**start, "proof": a["proof"], "task": a["ref"], "choice": "nominal"}

        def ask(base, text, **overrides):
            return svc.discuss(BriefTurn(text=text, **{**base, **overrides}))

        def using(reply):
            trial = reply["trial"]
            ctx = trial["result"]["context"]
            return {
                **common,
                "proof": trial["proof"],
                "conditions": ctx["requirements"],
                "changes": ctx["amendment"]["changes"],
                "task": trial["task"],
                "choice": reply["focus"],
            }

        assert "量测组" in ask(first, "还差谁的条件")["message"]
        assert "CTRL-B" in str(ask(first, "当前来源是什么")["details"])
        pending = ask(first, "折边 -0.2 至 +0.1 mm")["pending"]
        with pytest.raises(Conflict):
            ask(first, "量测组 H01-B", task=b["ref"], pending=pending)
        with pytest.raises(Conflict):
            ask(first, "量测组 H01-B", task=b["ref"], proof=b["proof"], pending=pending)
        with pytest.raises(Conflict):
            ask(first, "为什么不能用", changes=inputs(EDGE))
        second = using(ask(first, "量测组 H01-B", pending=pending))
        third = using(ask(second, "机械组 MT-02 端面定位 −0.1 到 +0.2 mm"))
        assert third["choice"] == "short"
        assert third["changes"] == inputs(EDGE, CTRL, END)
        assert "新的版本" in ask(third, "控制组 CTRL-B 实际让位 -0.85 至 +0.15 mm")["message"]
        fourth = using(ask(third, "退销别动，上限收紧到 84.7 呢"))
        why = ask(fourth, "为什么不能用")
        assert "超出 0.1 mm" in why["message"] and "1.05 mm" in str(why["details"])
        assert fourth["choice"] == "short" and fourth["conditions"]["stroke"] == 2
        probe = why["probe"]
        assert (probe["bound"], probe["offset"], probe["travel"]) == (10.35, 10.3, 84.6)
        assert (probe["pose"]["gap"], probe["deficit"]) == (0.95, 0.05)
        assert "MT-02" in probe["advice"] and "+0.15 mm" in probe["advice"]
        assert ask(third, "还能怎么改")["probe"] is None
        assert using(ask(fourth, "更正，上限改回 85 mm")) == third
        revised = using(ask(third, "控制组 CTRL-C 实际让位 -0.85 至 +0.15 mm"))
        assert revised["changes"]["links"][1]["reference"] == "CTRL-C"
        assert svc.current() == initial and svc.task_list() == before
        save = {k: v for k, v in third.items() if k != "choice"}
        saved = svc.keep_task(TaskSave(**save, title="主线取轴", operation=uuid4()))
        with pytest.raises(Conflict):
            ask(first, "还差谁的条件")
        new = {**third, "task": saved["ref"], "proof": saved["proof"]}
        candidate = svc.compare_brief(BriefStudy(**new, action="prepare", concept_only=True))[
            "candidate"
        ]
        assert (
            svc.commit(PROJECT, 2, common["client"], 1, uuid4(), candidate=candidate)["revision"]
            == 3
        )
        assert svc.current()["brief"]["task"] == saved["ref"]
        with pytest.raises(Conflict):
            ask(new, "还差谁的条件")
