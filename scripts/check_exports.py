"""Independent replay of the synthetic V0.43 handover. No service, jobs or production solver."""

import argparse
import json
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from uuid import UUID

from .check_changeover import DATA
from .check_reach import ROOT as PRIOR
from .check_reach import samples
from .check_station import package
from .check_workpiece import load, sha

ROOT = DATA / "v043"
ORDER = ("queued", "original", "fence", "parts", "checking", "storing", "ready")
LABELS = ("shifted", "D")


def time(value):
    moment = datetime.fromisoformat(value)
    assert moment.tzinfo
    return moment


def identify(item, ref):
    assert item["report"] == ref["report"] and item["fingerprint"] == ref["fingerprint"]
    assert item["dependencies"] == ref["dependencies"]
    assert item["location"] == ref["location"]
    assert item["revision"] == ref["revision"] and item["mode"] == "append"
    assert item["land"] == ref["land"] and item["datum"] == ref["datum"]
    assert item["issues"] == []
    for field in ("scope", "side", "reach", "datumY", "reason", "event", "source", "unit"):
        assert item["control"][field] == ref["control"][field]


def validate(item, head, status):
    assert status["base"] == item["ref"] and status["design"] == item["fingerprint"]
    assert status["revision"] == item["revision"] and status["series"] == item["series"]
    assert status["latest"] == head["ref"] | {"revision": head["revision"]}
    assert status["source"] == item["dependencies"]["files"]["workpiece.step"]
    assert status["land"] == item["land"] and status["datum"] == item["datum"] == "F1"
    assert status["reach"] == item["report"]["reach"] == item["control"]["reach"]
    assert status["unit"] == "mm" and item["control"]["scope"] == "hard"
    task = status["job"]
    assert str(UUID(task["id"])) == task["id"] and task["id"] != item["ref"]["id"]
    assert time(task["updated"]) >= time(task["created"]) >= time(item["created"])
    assert task["failure"] is None
    assert (task["file"] is not None) == (task["phase"] == "ready")
    return task


def inspect_history(history, versions, states):
    assert not history["more"] and len(history["items"]) == 2
    for row, item, state in zip(
        history["items"], reversed(versions), reversed(states), strict=True
    ):
        assert row["id"] == state["job"]["id"] and row["phase"] == "ready"
        assert row["ref"] == item["ref"] and row["revision"] == item["revision"]
        assert row["series"] == item["series"] and row["title"] == item["title"]
        assert row["land"] == item["land"] and row["reach"] == item["report"]["reach"]
        assert row["updated"] == state["job"]["updated"]


def run(folder, kind):
    data = load(folder / "journal.json")
    versions = data["versions"]
    four, five = versions
    assert four["ref"] == five["base"] and four["series"] == five["series"]
    assert four["control"]["origin"] == five["control"]["origin"]
    assert five["control"]["prior"] == {
        "reach": 17.2,
        "rule": four["control"]["updated"],
        "scope": "hard",
    }
    assert five["control"]["updated"] == five["ref"]["id"]
    originals = load(PRIOR / "series.json")["versions"][3:]
    reference = load(PRIOR / "independent.json")["archives"]
    states = data["status"]
    parts = samples()
    archives = {}
    for name, item, ref, state in zip(LABELS, versions, originals, states, strict=True):
        identify(item, ref)
        task = validate(item, five, state)
        assert task["phase"] == "ready"
        path = folder / (name + ".zip")
        assert task["file"] == {"sha256": sha(path.read_bytes()), "size": path.stat().st_size}
        assert state["source"] == sha(parts[name])
        actual = package(path, item, parts[name])
        assert data["archives"][name] == actual
        for key in ("parent", "jaw", "screw", "neighborGap"):
            assert actual[key] == reference[name][key]
        archives[name] = actual
    a, b = (s["job"] for s in states)
    assert a["id"] != b["id"] and a["attempt"] == 1 and a["previous"] is None
    assert b["runs"] == 1
    assert time(a["created"]) <= time(five["created"])
    if kind != "transfer":
        assert time(five["created"]) < time(a["updated"])
    assert time(a["updated"]) <= time(b["updated"])
    if kind in ("transfer", "service"):
        inspect_history(data["history"], versions, states)
        assert b["attempt"] == 1 and b["previous"] is None
    if kind == "transfer":
        assert data["mixed"] == 409 and data["upgraded"] and data["oldVersion"] == "0.42.0"
        assert data["produced"] == {"shifted": "linux", "D": "nt"}
        assert data["downloaded"] == {"shifted": "nt", "D": "linux"}
        start = validate(four, four, data["started"])
        again = validate(four, four, data["resumed"])
        assert start["phase"] in ("original", "fence") and start["runs"] == 1
        assert (
            start["id"] == again["id"] == a["id"]
            and start["created"] == again["created"] == a["created"]
        )
        assert again["runs"] == a["runs"] == 2
    else:
        during = validate(four, five, data["during"])
        assert during["id"] == a["id"] and during["phase"] in ORDER[:-1] and a["runs"] == 1
        clock = data["seconds"]
        if kind == "service":
            assert data["refusedBeforeReady"] == data["refusedMixed"] == data["refusedReuse"] == 409
            assert (
                0
                < clock["accepted"]
                < clock["list"]
                < clock["running"]
                < clock["amended"]
                < clock["nextAccepted"]
            )
            for name in LABELS:
                stream = data["watch"][name]
                assert stream[-1]["phase"] == "ready"
                for x, y in pairwise(stream):
                    assert x["t"] < y["t"] and ORDER.index(x["phase"]) < ORDER.index(y["phase"])
            assert data["watch"]["D"][0]["phase"] == "queued"
            assert (
                data["watch"]["shifted"][-1]["t"]
                < clock["bothReady"]
                < clock["downloadshifted"]
                < clock["downloadD"]
            )
        else:
            assert data["cpu"] == (kind == "cpu") and data["alteredRejected"] == (kind == "gl")
            stopped = validate(five, five, data["cancelled"])
            assert stopped["phase"] == "cancelled" and stopped["attempt"] == 1
            assert b["previous"] == stopped["id"] != b["id"] and b["attempt"] == 2
            assert time(stopped["updated"]) <= time(b["created"])
            for key, x, job in zip(LABELS, versions, (a, b), strict=True):
                expected = f"m12-{x['series'][:8]}-v{x['revision']:02}-{x['land']}-{x['report']['reach']:g}mm-{job['id'][:8]}.zip"
                assert data["files"][key] == expected
            assert (
                0
                < clock["continued"]
                < clock["amended"]
                < clock["retryAccepted"]
                < clock["workspace"]
                < clock["draft"]
            )
            assert (
                clock["draft"]
                < clock["oldAvailable"]
                < clock["downloadshifted"]
                < clock["newAvailable"]
                < clock["downloadD"]
            )
    return {
        "series": four["series"],
        "archives": archives,
        "jobs": [a["id"], b["id"]],
        "seconds": [
            round((time(j["updated"]) - time(j["created"])).total_seconds(), 4) for j in (a, b)
        ],
    }


def audit(root):
    result = {key: run(root / key, key) for key in ("service", "gl", "cpu", "transfer")}
    assert len({x["series"] for x in result.values()}) == 4
    assert len({job for x in result.values() for job in x["jobs"]}) == 8
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), indent=2, sort_keys=True))
