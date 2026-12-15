"""Independently replay C → D → E and C → E → D, against STEP and the real archives."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from . import check_duty_change as d
from . import check_parts as files
from . import check_position_goal as g

ROOT = d.DATA / "v049"
TEXT = "B 保持不变，A 定位余量至少 0.5 mm"


def trace(previous, board, key, reach):
    """Validate the selected segment, changes in rule, assemblies and parentage."""
    raw = d.part(key)
    assert board["ref"]["seal"] == d.seal(board)
    assert board["form"]["base"] == previous["ref"] and board["series"] == previous["series"]
    assert board["revision"] == previous["revision"] + 1
    assert board["source"] == d.sha(raw) == board["form"]["query"]["sha256"]
    assert board["owners"] == ["A", "B"] and board["targets"] == ["L2", "L4"]
    cmd = board["change"]["command"]
    review = board["change"]["review"]
    r = review["report"]
    assert cmd["query"] == r["query"] and cmd["query"]["base"] == previous["ref"]
    assert cmd["operation"] == board["ref"]["id"] == board["form"]["operation"]
    assert cmd["expected"] == review["fingerprint"] == d.signed(r)
    assert cmd["reason"] == board["form"]["reason"] and r["source"] == previous["source"]
    assert r["axis"] == r["oldAxis"] == "Z" and r["basis"] == board["form"]["basis"]
    assert r["query"]["size"] == len(raw) and r["query"]["sha256"] == board["source"]
    assert (
        board["proof"]["fingerprint"]
        == d.signed(board["proof"]["report"])
        == board["form"]["expected"]
    )
    for i, (land, act, slot, task) in enumerate(
        zip(d.LANDS, cmd["actions"], r["slots"], board["proof"]["report"]["tasks"], strict=True)
    ):
        idx = (1, 3)[i]
        old = previous["stations"][i]["item"]
        item = board["stations"][i]["item"]
        amount = reach if i == 0 else 17.425
        assert item["base"] == previous["links"][i] == old["ref"] == act["prior"] == slot["prior"]
        assert item["ref"] == board["links"][i] and item["revision"] == board["revision"]
        assert (
            item["series"] == old["series"]
            and item["dependencies"]["files"]["workpiece.step"] == board["source"]
        )
        d.dimensions(item, amount)
        assert item["land"] == slot["target"]["name"] == land and slot["owner"] == "AB"[i]
        assert act["decision"] == ("goal" if i == 0 else "keep")
        assert item["change"] == slot["byGoal" if not i else "check"]
        assert item["change"]["fingerprint"] == d.signed(item["change"]["report"])
        assert act["reach"] == amount
        assert slot["old"]["key"] == old["location"]["targetKey"]
        assert (
            slot["target"]["key"]
            == act["target"]
            == item["location"]["targetKey"]
            == r["query"]["selection"]["targets"][i]
        )
        assert act["end"] == item["location"]["endKey"] == slot["end"]["key"]
        assert (
            tuple(slot["target"][k] for k in ("low", "high", "diameter", "face"))
            == d.profile(raw)[3][idx]
        )
        assert slot["worst"] == d.worst(d.profile(raw)[3][idx], old["location"]["midY"])
        t = task["report"]
        assert task["fingerprint"] == d.signed(t)
        assert t["center"] == d.profile(raw)[2] and t["rotation"] == [
            [1, 0, 0],
            [0, 0, 1],
            [0, -1, 0],
        ]
        assert t["chosen"]["fixed"] == item["fingerprint"] and t["chosen"]["reach"] == amount
        assert t["target"] == slot["target"] and t["chosen"]["end"] == slot["end"]
        d.side(raw, idx, -1, t, t["chosen"], d.check_tools(t, {}))
        amendment = act["amendment"]
        control = item["control"]
        if amount == old["report"]["reach"]:
            assert amendment is None and control == old["control"]
        else:
            assert amendment["rule"] == old["control"]["updated"] == control["prior"]["rule"]
            assert (amendment["before"], amendment["after"]) == (old["report"]["reach"], amount)
            assert control["event"] == "amend" and control["updated"] == item["ref"]["id"]
            assert control["reason"] == amendment["reason"] and control["reason"].strip()


def compare(previous, study, first, last, minimum=0.5):
    origin = previous["change"]["review"]
    was = g.confirm_choice(origin, first)
    current = g.confirm_choice(
        study,
        last,
        minimum,
        text=TEXT.replace("0.5", str(minimum)),
        prior=first,
        reaches=(was["reach"], 17.425),
    )
    r = study["report"]
    old = origin["report"]["objective"]
    assert "comparison" not in origin["report"] and "precedent" not in origin["report"]["query"]
    assert r["query"]["precedent"] == previous["ref"]
    previous_y = was["midY"]
    lo, hi = current["window"]
    held = round(min(previous_y - lo, hi - previous_y), 8)
    expected = {
        "basis": {
            "source": previous["ref"],
            "series": previous["series"],
            "revision": 3,
            "links": previous["links"],
            "workpiece": d.sha(d.part(first)),
            "evidence": "accepted-design",
            "index": 0,
            "owner": "A",
            "protected": "B",
            "land": "L2",
            "target": old["target"],
            "end": old["end"],
            "side": "left",
            "axis": "Z",
            "minimum": 0.5,
            "window": was["window"],
            "lower": was["lower"],
            "upper": was["upper"],
            "before": 7.3,
            "after": was["reach"],
            "achieved": was["slack"],
            "amended": True,
        },
        "atCurrent": held,
        "currentWindow": current["window"],
        "changedGoal": minimum != 0.5,
        "result": "adjust" if held < minimum else "keep",
    }
    assert r["comparison"] == expected
    assert r["slots"][0]["check"]["report"]["limits"]["slack"] == held
    assert r["objective"]["target"] != old["target"]
    assert (current["reach"] == was["reach"]) == (held >= minimum)
    return {"initial": was, "selection": current, "comparison": expected}


def handover(root, journal, first, last, data):
    proof = journal["checked"]
    r = files.read_proof(proof)
    previous = journal["prior"]
    board = journal["board"]
    assert r["checked"] and r["complete"] and r["instruction"] == TEXT
    assert (
        r["comparison"] == data["comparison"]
        and r["objective"] == board["change"]["review"]["report"]["objective"]
    )
    assert r["query"]["base"] == board["ref"] and r["previous"] == previous["ref"] | {"revision": 3}
    assert r["latest"] == board["ref"] | {"revision": 4}
    manifest = files.sheet(root / "handover.zip", proof)
    with ZipFile(root / "handover.zip") as z:
        text = z.read("change-list.txt").decode("utf-8-sig")
        for line in (
            TEXT,
            "参考分工第 3 版",
            previous["ref"]["id"],
            previous["ref"]["seal"],
            "实物待核",
            "本次原位余量 " + str(r["comparison"]["atCurrent"]) + " mm",
            "重新调整" if last == "E" else "保留原挡",
        ):
            assert line in text, line
    packages = {}
    for i, (land, s) in enumerate(zip(d.LANDS, r["stations"], strict=True)):
        assert s["owner"] == "AB"[i] and s["target"] == land
        assert s["decision"] == ("goal" if not i else "keep")
        assert s["amendment"] == board["change"]["command"]["actions"][i]["amendment"]
        files.expected(s, {"jaw", "fence"} if not i and last == "E" else set(), True)
        for when, key, b in (("before", first, previous), ("after", last, board)):
            name = when + "-" + land
            item = b["stations"][i]["item"]
            assert s[when]["ref"] == item["ref"]
            files.design(s[when], key, land, b["revision"], item["report"]["reach"])
            packages[name] = files.file_proof(root / (name + ".zip"), s[when], d.part(key))
    assert len({row["sha256"] for row in packages.values()}) == 4
    return {"manifest": manifest, "packages": packages}


def inspect(root):
    group = root.name
    j = d.load(root / "journal.json")
    old, prior, board, history = (j[k] for k in ("old", "prior", "board", "history"))
    first, last = ("D", "E") if group in ("service", "cpu") else ("E", "D")
    assert old["revision"] == 2 and old["source"] == d.sha(d.part("C"))
    assert d.seal(old) == old["ref"]["seal"]
    assert d.verify_proof(old["proof"], d.part("C"), "assigned") == [5.65, 5.65]
    for s, reach in zip(old["stations"], (7.3, 17.425), strict=True):
        d.dimensions(s["item"], reach)
    assert history["ref"] == prior["ref"] and d.seal(history) == d.seal(prior)
    assert history["latest"] == board["ref"] | {"revision": 4}
    for i, s in enumerate(history["stations"]):
        assert s == {
            "item": prior["stations"][i]["item"],
            "latest": board["links"][i] | {"revision": 4},
        }
    data = compare(prior, board["change"]["review"], first, last)
    trace(old, prior, first, data["initial"]["reach"])
    trace(prior, board, last, data["selection"]["reach"])
    assert data["selection"]["reach"] == 6.6
    if group in ("service", "transfer"):
        assert j["notice"] == {"status": "available", "basis": data["comparison"]["basis"]}
        assert j["stale"] == 409
        manual = j["ignored" if group == "service" else "manual"]
        assert manual["fingerprint"] == d.signed(manual["report"])
        assert "objective" not in manual["report"] and "comparison" not in manual["report"]
        data.update(handover(root, j, first, last, data))
        if group == "service":
            data["edited"] = compare(prior, j["changed"], first, last, 0.8)["selection"]
            assert data["edited"]["reach"] == 6.3
        else:
            assert (
                j["version"] == "0.48.0" and j["replayed"] and j["restarted"] and j["membersEqual"]
            )
            assert (
                j["latest"]["basis"]["source"] == board["ref"]
                and j["latest"]["status"] == "available"
            )
            assert data["manifest"] == files.sheet(root / "windows.zip", j["checked"])
        return data
    assert j["cpu"] == (group == "cpu")
    marks = (
        ["read", "selected", "solved"]
        + (["revised"] if j["cpu"] else [])
        + ["confirmed", "saved", "reopened", "submitted", "L2", "L4"]
    )
    for k in ("seconds", "clicks"):
        values = [j[k][m] for m in marks]
        assert values == sorted(set(values))
    data["packages"] = {
        land: d.package(root / (land + ".zip"), s["item"], d.part(last))
        for land, s in zip(d.LANDS, board["stations"], strict=True)
    }
    return data


def audit(root):
    result = {k: inspect(root / k) for k in ("service", "cpu", "gl", "transfer")}
    for name, ui in (("service", "cpu"), ("transfer", "gl")):
        for field in ("initial", "selection"):
            assert result[name][field] == result[ui][field]
        for land in d.LANDS:
            assert d.steel(root / name / ("after-" + land + ".zip")) == d.steel(
                root / ui / (land + ".zip")
            )
    assert len({r["comparison"]["basis"]["series"] for r in result.values()}) == 4
    assert sum(len(r["packages"]) for r in result.values()) == 12
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), indent=2, sort_keys=True))
