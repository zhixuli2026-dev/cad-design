"""Synthetic fixture handover. Start on C, carry the stop dimension to shifted C, then D."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from .local_shaft_cases import check, query
from .station_cases import BRIEF, URL, approval, design, edit, samples, send
from .workpiece_cases import adoption, emit, package, select

SOURCE = "接口 IC-17，左端装配面 Y −41.2 mm"
WHY = "接口 IC-18 已协调，允许移动止挡并保持 F1 定位"


def first(web, raw):
    task = design(web, raw, BRIEF, edit(design(web, raw)["report"], "L4", reach=17.2))
    return send(web, raw, approval(task), "create").raise_for_status().json()["record"]


def declare(item, scope="hard", why=SOURCE):
    old = item.get("control")
    return {
        "operation": str(uuid4()),
        "base": item["ref"],
        "decision": "release" if old and old["scope"] == "hard" else "declare",
        "scope": scope,
        "previous": old and old["updated"],
        "side": "left" if item["report"]["sign"] < 0 else "right",
        "reach": item["report"]["reach"],
        "reason": why,
    }


def post(web, cmd, path=""):
    return web.post(URL + path, json=cmd, timeout=120).raise_for_status().json()["record"]


def copy_command(item, mode="fork"):
    return {
        "operation": str(uuid4()),
        "base": item["ref"],
        "mode": mode,
        "title": "备用安装方案" if mode == "fork" else item["title"],
        "reason": "按安装条件继续试改",
        "todo": item["todo"],
        "view": item["view"],
        "job": {"request": item["report"]["request"], "expected": item["fingerprint"]},
    }


def revise(web, item):
    setup = item["report"]["request"]["setup"] | {"length": 10.5}
    trial = (
        web.post(URL + "/revise", json={"base": item["ref"], "setup": setup}, timeout=120)
        .raise_for_status()
        .json()
    )
    cmd = copy_command(item, "append")
    cmd["job"] = {"request": trial["report"]["request"], "expected": trial["fingerprint"]}
    updated = post(web, cmd)
    assert updated["delta"]["edits"] == {"length": [11, 10.5]}
    return updated


def compare(web, item, raw, label, *, near=False):
    draft = check(web, item, raw)
    q = query(item, raw, select(draft, label))
    if near:
        q["strategy"] = "nearest"
    answer = send(web, raw, q).raise_for_status().json()
    return {k: answer[k] for k in ("report", "fingerprint")}


def amend(assessment, why=WHY):
    report = assessment["report"]
    return adoption(assessment) | {
        "decision": "amend-reach",
        "amendment": {
            "rule": report["control"]["updated"],
            "before": report["reach"],
            "after": report["proposal"]["reach"],
            "reason": why,
        },
    }


def reopen(web, item):
    result = web.post(URL + "/reopen", json=item["ref"], timeout=120).raise_for_status().json()
    assert result["record"] == item and result["design"]["report"] == item["report"]


def collect(web, out):
    raw = samples()
    c, m, d = (raw[k] for k in ("C", "shifted", "D"))
    times = {}

    def run(key, fn, *args, **kw):
        start = perf_counter()
        result = fn(*args, **kw)
        times[key] = round(perf_counter() - start, 4)
        print(key, times[key], flush=True)
        return result

    a = run("start", first, web, c)
    declare_cmd = declare(a)
    b = run("declare", post, web, declare_cmd, "/reach")
    f = run("fork", post, web, copy_command(b))
    n = run("revise", revise, web, b)
    shift = run("shifted", compare, web, n, m, "L4")
    assert shift["report"]["outcome"] == "keep"
    kept = run("keep", send, web, m, adoption(shift), "adopt").raise_for_status().json()["record"]
    assert kept["control"] == b["control"] == f["control"] == n["control"]
    review = run("review", compare, web, kept, d, "L2")
    near = run("nearest", compare, web, kept, d, "L2", near=True)
    for report in (near, review):
        r = report["report"]
        print(r["outcome"], r["impact"], r["proposal"] and r["proposal"]["slack"], flush=True)
        assert r["outcome"] == "rebuild" and r["impact"]["requiresChange"]
    assert near["report"]["proposal"]["reach"] == 7.6 and near["report"]["proposal"]["slack"] == 0
    assert (
        review["report"]["proposal"]["reach"] == 6.3
        and review["report"]["proposal"]["slack"] == 1.3
    )
    denied = run("ordinary", send, web, d, adoption(review), "adopt")
    assert denied.status_code == 409 and len(web.get(URL).json()["items"]) == 5
    action = amend(review)
    changed = run("confirm", send, web, d, action, "amend").raise_for_status().json()["record"]
    assert changed["control"]["reach"] == 6.3 and changed["control"]["origin"] == b["ref"]["id"]
    assert changed["control"]["scope"] == "hard" and changed["control"]["reason"] == WHY
    assert run("replay", send, web, d, action, "amend").json() == {
        "record": changed,
        "replayed": True,
    }
    assert post(web, declare_cmd, "/reach") == b
    follow = run("recheck", compare, web, changed, c, "L4")
    assert follow["report"]["impact"]["requiresChange"]
    for key, item in (("shifted", kept), ("D", changed)):
        run("open" + key, reopen, web, item)
        with (out / (key + ".zip")).open("xb") as stream:
            stream.write(run("export" + key, package, web, item))
    assert len(web.get(URL).json()["items"]) == 6
    emit(
        out,
        "series.json",
        {
            "versions": [a, b, n, kept, changed],
            "fork": f,
            "nearest": near,
            "refused": denied.json(),
            "return": follow,
        },
    )
    emit(out, "seconds.json", times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-reach-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers={"X-Cad-Intent": "local-workbench"}) as web,
    ):
        collect(web, out)


if __name__ == "__main__":
    main()
