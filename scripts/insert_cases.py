"""Carry one new commission through all five existing editions into a real insert redesign."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app
from server.engine import digest

from . import concept_cases as brief
from . import holding_cases as hold
from . import mechanism_cases as mech
from . import metrology_cases as meter
from . import mounting_cases as mount
from . import takeover_cases as impact
from .workpiece_cases import emit

URL = "/api/practice/inserts/"
HEADERS = impact.HEADERS


def new_station(web):
    raw = brief.b.files()
    proposal = brief.post(web, raw, brief.request(raw))
    review = brief.post(web, raw, brief.command(proposal))["edition"]
    design = mech.compact(mech.opening(web, review)["preview"])
    engineering = mech.save(web, mech.command(design))
    mounted, _ = mount.open_at(web, engineering)
    anchors = mount.save(web, mount.command(mounted))
    holding, _ = hold.opening(web, anchors)
    parent = hold.save(web, hold.command(holding))
    original, _ = meter.opening(web, parent)
    edition = meter.save(web, meter.command(original, note="原测头保留，量程不足，待量测组协调。"))

    def notice(text):
        reply = impact.ask(web, impact.query(edition, text))
        assert reply["analysis"]["report"]["primary"] == "height"
        return impact.save(web, impact.command(reply))

    locked = notice(impact.ROOT + "必须共角。")
    assert impact.opening(web, edition, locked)["selected"]["analysis"]["report"]["hardpoints"][
        "common"
    ]
    free = notice(impact.ROOT)
    return {"series": review["series"], "meter": edition, "locked": locked, "notice": free}


def post(web, name, req):
    return web.post(URL + name, json=req)


def send(web, name, req):
    res = post(web, name, req)
    assert res.status_code == 200, (res.status_code, res.text[:160])
    return res.json()


def opening(web, notice, record=None):
    return send(
        web, "open", {"notice": notice["ref"], "identity": record["ref"]["id"] if record else None}
    )


def trial(notice, record=None, height=41.52, **opts):
    return {
        "notice": notice["ref"],
        "base": record["ref"] if record else None,
        "authorization": "allow-split",
        "height": height,
        "obstacle": False,
    } | opts


def preview(web, q):
    p = send(web, "preview", q)
    assert p["report"]["trial"] == q
    assert len(p.pop("view")) == 24 + int(q["obstacle"])
    return p


def command(p, reason="同意大轴单独用 120°。保留原件、安装面及小轴定位。"):
    return {
        "trial": p["report"]["trial"],
        "expected": p["fingerprint"],
        "operation": str(uuid4()),
        "confirm": True,
        "note": reason,
    }


def save(web, cmd):
    data = send(web, "save", cmd)
    assert not data["replayed"] and data["record"]["form"] == cmd
    return data["record"]


def download(web, rec):
    r = post(web, "handover", rec["ref"])
    assert r.status_code == 200 and digest(r.content) == rec["sha256"]
    return r.content


def exercise(web, out):
    t = perf_counter()
    times = {}

    def mark(k):
        times[k] = round(perf_counter() - t, 3)
        print(k, times[k], flush=True)

    ctx = new_station(web)
    notice = ctx["notice"]
    mark("station")
    locked = opening(web, ctx["locked"])
    assert locked["policy"]["common"] and not locked["record"]
    before = opening(web, notice)
    policy = before["policy"]
    assert policy["concept"] and not before["history"] and policy["grid"] == [41.52, 41.53]
    for rejected in [
        trial(ctx["locked"]),
        trial(notice, authorization="inspect"),
        trial(notice, authorization="common"),
        trial(notice, height=41.51),
    ]:
        assert post(web, "preview", rejected).status_code == 409
    mark("locks")
    bad = preview(web, trial(notice, obstacle=True))
    assert bad["report"]["geometry"]["issues"] == ["exit"]
    assert post(web, "save", command(bad)).status_code == 409
    mark("obstacle")
    first = preview(web, trial(notice))
    cmd = command(first)
    one = save(web, cmd)
    assert send(web, "save", cmd)["replayed"]
    packet = download(web, one)
    (out / "first.zip").write_bytes(packet)
    mark("first")
    manual = preview(web, trial(notice, one, 41.53))
    late = command(preview(web, trial(notice, one, 41.52)))
    assert opening(web, notice)["record"] == one
    two = save(web, command(manual, "人工改为 41.53 mm，保留小轴及固定接口。"))
    assert post(web, "save", late).status_code == 409
    assert opening(web, notice)["record"] == two
    (out / "manual.zip").write_bytes(download(web, two))
    mark("manual")
    revert = preview(web, trial(notice, two))
    assert revert["report"]["geometry"] == first["report"]["geometry"]
    three = save(web, command(revert, "恢复大轴 41.52 mm，人工改版继续留档。"))
    (out / "return.zip").write_bytes(download(web, three))
    assert opening(web, notice)["record"] == three
    assert opening(web, notice, two)["record"] == two and download(web, one) == packet
    mark("return")
    emit(
        out,
        "journal.json",
        {
            "context": ctx,
            "records": [one, two, three],
            "blocked": bad,
            "policy": policy,
            "seconds": times,
            "replay": True,
            "stale": 409,
            "priorUnchanged": True,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-insert-case-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=HEADERS) as web,
    ):
        exercise(web, out)


if __name__ == "__main__":
    main()
