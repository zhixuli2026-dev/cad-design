"""Audit the two station designs from STEP and signed measurements, without the application."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

from .check_changeover import DATA, signed
from .check_fence import near
from .check_reach import samples
from .check_station import check_tools, package, side
from .check_workpiece import load, profile, sha

ROOT = DATA / "v044"
LANDS = ("L2", "L4")
VALUES = {
    "C": [(4.7, 7.3, 2.3), (-5.425, 17.425, 2.175)],
    "D": [(5.7, 6.3, 1.3), (-5.8, 17.8, 1.8)],
}


def verify_proof(proof, raw, kind):
    r = proof["report"]
    assert proof["fingerprint"] == signed(r) and r["format"] == "cad-design/M12-duties-1"
    digest, _, center, lands = profile(raw)
    assert r["query"]["sha256"] == digest and r["query"]["size"] == len(raw)
    options = []
    names = []
    for receipt in r["tasks"]:
        t = receipt["report"]
        assert receipt["fingerprint"] == signed(t)
        assert (
            t["length"] == 72 and t["diameter"] == 32 and t["axis"] == "Z" and t["center"] == center
        )
        assert t["rotation"] == [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
        assert t["query"]["sha256"] == digest and t["query"]["size"] == len(raw)
        assert t["budget"] == {
            "part": 400,
            "mount": 100,
            "cut": 100,
            "repeat": 100,
            "beam": 50,
            "common": 200,
        }
        assert [(x["low"], x["high"], x["diameter"], x["face"]) for x in t["choices"]] == [
            lands[1],
            lands[3],
        ]
        failures = check_tools(t, {})
        if kind == "unclear":
            assert not t["alternatives"] and not t["target"] and t["outcome"] == "choose"
            continue
        name = t["target"]["name"]
        names.append(name)
        assert name in LANDS and t["target"] == t["choices"][LANDS.index(name)]
        idx = int(name[1]) - 1
        bounds = [
            side(raw, idx, sign, t, option, failures)
            for sign, option in zip((-1, 1), t["alternatives"], strict=True)
        ]
        options.append(bounds)
        if kind != "once":
            right = int(kind == "swap")
            assert t["requirements"]["side"] == ("right" if right else "left")
            assert t["chosen"] == t["alternatives"][right]
        if kind == "occupied":
            assert t["requirements"]["reach"] == 7.3 and t["outcome"] == (
                "ready" if name == "L2" else "blocked"
            )
            if name == "L4":
                assert t["chosen"]["issues"] == ["outside"]
        else:
            assert t["outcome"] == "ready" and not t["chosen"]["issues"]
    assert len(r["tasks"]) == 2
    a = r["advice"]
    if kind == "unclear":
        assert a["route"] == "choose" and a["ends"] == []
        return []
    assert names == (["L4", "L2"] if kind == "swap" else list(LANDS))
    assert a["route"] == {"occupied": "blocked", "once": "incompatible", "swap": "relocate"}.get(
        kind, "split"
    )
    if kind == "swap":
        assert r["intent"]["owners"] == a["owners"] == ["A", "A"]
    gaps = []
    for i, (l, h, pair) in enumerate(zip(*options, a["ends"], strict=True)):
        assert l["end"] == h["end"] == pair["end"]["name"]
        assert pair["windows"] == [[l["low"], l["high"]], [h["low"], h["high"]]]
        assert pair["permitted"] == (kind == "once" or i == int(kind == "swap"))
        if l["issues"] or h["issues"]:
            assert (
                not pair["usable"] and pair["gap"] is pair["intersection"] is pair["moves"] is None
            )
            continue
        gap = max(l["low"], h["low"]) - min(l["high"], h["high"])
        assert gap > 0 and pair["intersection"] is None and pair["usable"]
        near(gap, pair["gap"])
        near(pair["moves"], abs(l["reach"] - h["reach"]))
        gaps.append(pair["gap"])
    return gaps


def verify_board(board, key, prior, owners, *, successor=None):
    raw = samples()[key]
    form = board["form"]
    proof = board["proof"]
    r = proof["report"]
    seal = signed({k: board[k] for k in ("series", "revision", "form", "proof", "links")})
    assert board["ref"] == {"id": form["operation"], "seal": seal}
    assert str(UUID(form["operation"])) == form["operation"]
    assert board["source"] == form["query"]["sha256"] == sha(raw)
    assert proof["fingerprint"] == form["expected"] and r["query"] == form["query"]
    assert verify_proof(proof, raw, "assigned") == ([5.65, 5.65] if key == "C" else [8.4, 8.4])
    assert board["title"] == form["title"] and form["reason"].strip()
    assert board["targets"] == list(LANDS) and board["owners"] == owners
    decision = "partial" if None in owners else "relocate" if owners[0] == owners[1] else "split"
    assert board["decision"] == form["decision"] == decision
    if prior:
        assert board["series"] == prior["series"] and board["revision"] == prior["revision"] + 1
        assert form["base"] == prior["ref"]
        assert datetime.fromisoformat(board["created"]) >= datetime.fromisoformat(prior["created"])
    else:
        assert (
            form["base"] is None
            and board["revision"] == 1
            and board["series"] == board["ref"]["id"]
        )
    for i, (label, task, link, slot, work, owner) in enumerate(
        zip(
            LANDS,
            r["tasks"],
            board["links"],
            board["stations"],
            form["duties"],
            owners,
            strict=True,
        )
    ):
        t = task["report"]
        c = t["chosen"]
        assert t["basis"] == form["basis"] and t["axis"] == form["axis"]
        assert work["target"] == t["target"]["key"] and work["end"] == c["end"]["key"]
        assert work["owner"] == owner and (not work["link"] or work["link"] == link)
        assert (c["y"], c["reach"], c["slack"]) == VALUES[key][i]
        if not owner:
            assert slot is link is None
            continue
        assert slot is not None and link is not None
        entry = slot["item"]
        tip = successor["stations"][i]["item"] if successor else entry
        assert entry["ref"] == link and slot["latest"] == tip["ref"] | {"revision": tip["revision"]}
        assert entry["fingerprint"] == signed(entry["report"]) == c["fixed"]
        assert entry["dependencies"]["files"]["workpiece.step"] == sha(raw)
        assert entry["land"] == label and entry["datum"] == "F1" and not entry["issues"]
        p = entry["location"]
        assert p["targetKey"] == work["target"] and p["endKey"] == work["end"]
        assert p["window"] == c["window"] and p["rays"] == ["P01", "P02"]
        assert p["midY"] == c["y"] and p["slack"] == c["slack"]
        assert entry["report"]["request"]["parent"]["expected"] == c["parent"]
        assert entry["report"]["request"]["setup"] == t["setup"]
        assert entry["report"]["reach"] == c["reach"]


def inspect_run(folder, kind):
    s = load(folder / "journal.json")
    c = samples()["C"]
    boards = s["boards"]
    one, two = boards[:2]
    verify_board(one, "C", None, ["A", None])
    verify_board(two, "C", one, ["A", "B"])
    assert one["links"][0] == two["links"][0] and len({a["id"] for a in two["links"]}) == 2
    assert two["form"]["duties"][0]["link"] == one["links"][0]
    if kind == "service":
        assert len(boards) == 4
        three, four = boards[2:]
        verify_board(three, "C", two, ["B", "A"])
        verify_board(four, "D", three, ["B", "A"])
        assert three["links"] == two["links"] and not any(x in two["links"] for x in four["links"])
        assert s["refused"] == {
            "duplicate": 422,
            "negative": 422,
            "wrongPart": 409,
            "stale": 409,
            "mixed": 409,
        }
        for task in ("unclear", "occupied", "once", "swap"):
            verify_proof(s["proofs"][task], c, task)
        assert s["proofs"]["brief"] == two["proof"] and s["proofs"]["change"] == four["proof"]
        assert all(b["latest"] == four["ref"] | {"revision": 4} for b in boards)
        assert all(b["proof"]["report"]["intent"]["ordered"] for b in boards)
    elif kind == "transfer":
        assert s["upgraded"] and s["prior"] == "0.43.0"
        assert s["produced"] == {"L2": "nt", "L4": "linux"} and s["mixed"] == 409
        locked = two["stations"][0]["item"]
        assert locked["revision"] == 2 and locked["control"]["scope"] == "hard"
        assert locked["control"]["reach"] == 7.3
        near(locked["control"]["datumY"], locked["location"]["midY"] - 36)
        near(locked["control"]["datumY"], -24 - locked["control"]["reach"])
    else:
        assert len(boards) == 2 and s["cpu"] == (kind == "cpu")
        for board in boards:
            r = board["proof"]["report"]
            assert r["intent"]["names"] == [None, None] and not r["intent"]["ordered"]
            assert r["query"]["picks"]["targets"] == [
                v["report"]["target"]["key"] for v in r["tasks"]
            ]
        times = s["seconds"]
        ticks = [
            times[k]
            for k in ("read", "preview", "partial", "split", "submitted", "L2", "L4", "changed")
        ]
        assert sorted(set(ticks)) == ticks
    if kind in ("service", "transfer"):
        assert [b["ref"] for b in s["history"]["items"]] == [b["ref"] for b in reversed(boards)]
    archives = {}
    for label, slot, state in zip(LANDS, two["stations"], s["status"], strict=True):
        item = slot["item"]
        assert state["land"] == label and state["source"] == sha(c)
        assert state["design"] == item["fingerprint"] and state["base"] == item["ref"]
        assert state["series"] == item["series"] and state["revision"] == item["revision"]
        assert state["reach"] == item["report"]["reach"] and state["unit"] == "mm"
        job = state["job"]
        path = folder / (label + ".zip")
        assert job["phase"] == "ready" and job["failure"] is None
        assert job["file"] == {"sha256": sha(path.read_bytes()), "size": path.stat().st_size}
        assert job["attempt"] == job["runs"] == 1
        data = package(path, item, c)
        assert s["archives"][label] == data and data["neighborGap"] == 0.881198
        if "files" in s:
            assert (
                s["files"][label]
                == f"m12-{item['series'][:8]}-v01-{label}-{state['reach']}mm-{job['id'][:8]}.zip"
            )
        archives[label] = data
    a, b = archives.values()
    assert a["jaw"] != b["jaw"] and a["parent"] != b["parent"] and a["screw"] == b["screw"]
    return {
        "series": two["series"],
        "archives": archives,
        "jobs": [v["job"]["id"] for v in s["status"]],
        "assignments": [v["owners"] for v in boards],
        "source": [v["source"] for v in boards],
    }


def reuse_probe(root):
    study = load(root / "reuse" / "comparison.json")
    board = study["board"]
    verify_board(board, "C", None, ["A", "B"])
    c = samples()["C"]
    extra = (root / "reuse" / "E.step").read_bytes()
    _, _, center, sections = profile(extra)
    _, _, reference, d = profile(samples()["D"])
    assert center == reference and sections[0] == d[0] and sections[3] == d[3]
    assert sections[1] == (d[1][0], d[1][1] - 0.5, *d[1][2:])
    assert sections[2] == (d[2][0] - 0.5, *d[2][1:])
    rows = []
    for code, raw in (("D", samples()["D"]), ("E", extra)):
        q = study["changes"][code]
        expected = 8.4 if code == "D" else 8.9
        assert verify_proof(q["new"], raw, "assigned") == [expected] * 2
        for i, proof in enumerate(q["reuse"]):
            r = proof["report"]
            assert signed(r) == proof["fingerprint"]
            orig = board["stations"][i]["item"]
            assert r["source"] == orig["fingerprint"] and r["query"]["base"] == orig["ref"]
            assert r["old"]["sha256"] == sha(c) and r["new"]["sha256"] == sha(raw)
            y, reach, _ = VALUES["C"][i]
            assert r["current"]["center"][1] == y and r["reach"] == reach
            assert r["after"]["ok"] and r["before"]["ok"]
            chosen = q["new"]["report"]["tasks"][i]["report"]["chosen"]
            lo, hi = chosen["window"]
            assert r["limits"]["window"] == [lo, hi]
            slack = min(y - lo, hi - y)
            near(slack, r["limits"]["slack"])
            target = profile(raw)[3][2 * i + 1]
            for n, ray in enumerate(r["current"]["rays"]):
                assert (
                    ray["hit"] == "target" and ray["face"] == target[3] and ray["name"] == LANDS[i]
                )
                spot = 2 * n - y
                near(ray["edgeMargin"], min(spot - target[0], target[1] - spot))
            if code == "E" and i == 0:
                near(slack, -0.2)
                near(r["current"]["rays"][1]["edgeMargin"], 0.95)
                bad = r["limits"]["extremes"][1]
                near(bad["edges"][1], 0.3)
                assert bad["hits"] == ["target", "reserve"] and r["outcome"] == "rebuild"
                assert r["proposal"]["reach"] == 6.05
            else:
                assert slack > 0 and r["outcome"] == "keep" and r["proposal"]["reach"] == reach
            rows.append(
                {
                    "part": code,
                    "land": LANDS[i],
                    "current": reach,
                    "slack": round(slack, 6),
                    "new": chosen["reach"],
                    "outcome": r["outcome"],
                }
            )
    return rows


def verify_revision(folder):
    r = load(folder / "journal.json")
    assert r["stale"] == 409 and r["cpu"]
    a, b = r["old"], r["new"]
    assert a["proof"] == b["proof"] and a["stations"][1] == b["stations"][1]
    assert a["latest"] == b["latest"] == b["ref"] | {"revision": 2}
    verify_board(a, "C", None, ["A", "B"], successor=b)
    verify_board(b, "C", a, ["A", "A"])
    assert [s["link"] for s in b["form"]["duties"]] == b["links"]
    first = a["stations"][0]["item"]
    second = b["stations"][0]["item"]
    assert first["revision"] == 1 and second["revision"] == 2
    assert first["series"] == second["series"] and first["ref"] != second["ref"]
    assert first["fingerprint"] == second["fingerprint"] and not first.get("control")
    point = second["control"]
    assert point["base"] == second["base"] == first["ref"]
    assert point["scope"] == "hard" and point["updated"] == second["ref"]["id"]
    assert point["side"] == "left" and point["reach"] == 7.3 and point["datumY"] == -31.3
    return {"series": a["series"], "updated": point["updated"], "retained": b["links"][1]["id"]}


def audit(root):
    results = {key: inspect_run(root / key, key) for key in ("service", "cpu", "gl", "transfer")}
    assert len({v["series"] for v in results.values()}) == 4
    assert len({job for v in results.values() for job in v["jobs"]}) == 8
    for name in LANDS:
        for part in ("jaw", "screw", "parent", "neighborGap"):
            assert len({v["archives"][name][part] for v in results.values()}) == 1
    return {**results, "reuse": reuse_probe(root), "revision": verify_revision(root / "revision")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), indent=2, sort_keys=True))
