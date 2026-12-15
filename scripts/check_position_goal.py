"""Rebuild the C to D/E reserve test from STEP, tolerance extremes and the delivered files.

Offline reader only. No imports of the placement solver or service.
"""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from . import check_duty_change as d
from . import check_parts as files

ROOT = d.DATA / "v048"
TEXT = "B 别动。A 尽量少改，定位余量至少留 0.5 mm。"


def explore(lands, i, minimum, *, reaches=(7.3, 17.425)):
    """Independently sweep every 1 µm value of external length in the design space."""
    limits = d.envelope(lands, (1, 3)[i], -1, d.BUDGET)
    lower = max(limits, key=lambda k: limits[k][0])
    upper = min(limits, key=lambda k: limits[k][1])
    lo = limits[lower][0]
    hi = limits[upper][1]
    old = round(1000 * reaches[i])
    assert old / 1000 == reaches[i]
    candidates = []
    best = None
    for tick in range(4000, 20001):
        y = (12000 - tick) / 1000
        margin = round(min(y - lo, hi - y), 8)
        if best is None or margin > best:
            best = margin
        if margin >= minimum:
            candidates.append(tick)
    answer = min(candidates, key=lambda tick: abs(tick - old)) if candidates else None
    return {
        "lower": lower,
        "upper": upper,
        "maxReserve": best,
        "window": [lo, hi],
        "allowedReach": [candidates[0] / 1000, candidates[-1] / 1000] if candidates else None,
        "allowedY": [round(lo + minimum, 6), round(hi - minimum, 6)]
        if lo + minimum <= hi - minimum
        else None,
        "reach": answer / 1000 if answer is not None else None,
        "accepted": len(candidates),
        "evaluated": 16001,
    }


def confirm_choice(proof, key, minimum=0.5, i=0, *, text=TEXT, prior="C", reaches=(7.3, 17.425)):
    r = proof["report"]
    assert proof["fingerprint"] == d.signed(r)
    raw = d.part(key)
    assert d.sha(raw) == r["query"]["sha256"] and r["source"] == d.sha(d.part(prior))
    lands = d.profile(raw)[3]
    selected = r["slots"][i]
    other = r["slots"][1 - i]
    a = r["objective"]
    assert r["query"]["goal"] == {"target": selected["target"]["key"], "text": text}
    assert a["target"] == r["query"]["selection"]["targets"][i] == selected["target"]["key"]
    assert a["minimum"] == minimum and a["unit"] == "mm"
    assert a["explicitProtection"] == ("别动" in text or "保持不变" in text)
    assert a["end"] == selected["end"]["key"] and a["side"] == "left"
    assert (a["index"], a["land"], a["owner"], a["protected"]) == (i, d.LANDS[i], "AB"[i], "BA"[i])
    assert selected["owner"] == a["owner"] and other["owner"] == a["protected"]
    assert "byGoal" not in other
    summary = explore(lands, i, minimum, reaches=reaches)
    for field in ("lower", "upper", "maxReserve", "allowedReach", "allowedY", "reach"):
        assert a[field] == summary[field], field
    report = selected["check"]["report"]
    assert report["limits"]["window"] == summary["window"]
    assert report["reach"] == reaches[i]
    held = explore(lands, 1 - i, 0, reaches=reaches)
    allowed = held["reach"] == reaches[1 - i]
    assert (other["check"]["report"]["outcome"] == "keep") == allowed
    reach = summary["reach"]
    outcome = "protected" if not allowed else "insufficient" if reach is None else "ready"
    assert a["status"] == outcome
    if outcome != "ready":
        assert not a["worst"] and "byGoal" not in selected
        return summary | {"status": outcome}
    match = selected["byGoal"]
    c = match["report"]
    assert d.signed(c) == match["fingerprint"]
    assert c["criterion"] == {
        k: v for k, v in (a | {"status": "candidate"}).items() if k != "worst"
    }
    for k in ("limits", "source", "query", "axes", "control", "current", "reach", "setup"):
        assert c[k] == report[k]
    p = c["proposal"]
    y = round(12 - reach, 8)
    lo, hi = summary["window"]
    assert p["reach"] == reach and p["y"] == y and p["slack"] == round(min(y - lo, hi - y), 8)
    assert p["slack"] >= minimum and p["axes"] == c["axes"] and not p["fixedIssues"]
    assert p["at"]["center"][1] == y and p["at"]["target"] == selected["target"]
    assert a["worst"] == d.worst(lands[(1, 3)[i]], y)
    assert a["worst"]["hit"] == "target" and a["worst"]["distance"] >= 0.5
    proof = p["geometry"]
    assert proof["ok"] and proof["area"] > 0
    assert set(proof["contacts"]) == {"seat", "stop", "base", "carrier", "head", "neighbor"}
    for name, fact in proof["contacts"].items():
        assert fact["volume"] == 0
        if name in ("seat", "stop"):
            assert fact["status"] == "contact" and fact["gap"] == 0
        else:
            assert fact["status"] == "separate" and fact["gap"] > 0
    return summary | {"status": outcome, "slack": p["slack"], "worst": a["worst"], "midY": y}


def check_handover(folder, journal, selection):
    proof = journal["checked"]
    cmd = journal["command"]
    read = files.read_proof(proof)
    assert read["checked"] and read["complete"] and read["revision"] == 3
    assert read["previous"] == cmd["query"]["base"] | {"revision": 2}
    assert read["query"]["base"]["id"] == cmd["operation"]
    assert read["objective"] == journal["study"]["report"]["objective"]
    assert read["instruction"] == TEXT and read["reason"] == cmd["reason"]
    assert [a["decision"] for a in cmd["actions"]] == ["goal", "keep"]
    assert journal["study"]["fingerprint"] == cmd["expected"]
    assert journal["study"]["report"]["query"] == cmd["query"]
    values = files.sheet(folder / "handover.zip", proof)
    with ZipFile(folder / "handover.zip") as z:
        note = z.read("change-list.txt").decode("utf-8-sig")
        assert all(
            key in note
            for key in (
                TEXT,
                "工位 A · L2 定位余量 ≥ 0.5 mm",
                "外伸 6.6 mm",
                "工位 B 保持原挡",
                "最坏测线 P02 边距 1 mm",
            )
        )
    packages = {}
    for i, (s, action) in enumerate(zip(read["stations"], cmd["actions"], strict=True)):
        label = d.LANDS[i]
        assert s["decision"] == action["decision"] and s["amendment"] == action["amendment"]
        assert s["target"] == label and s["owner"] == "AB"[i]
        reach = (selection["reach"], 17.425)[i]
        assert action["reach"] == reach and action["prior"] == s["before"]["ref"]
        files.design(s["before"], "C", label, 2, (7.3, 17.425)[i])
        files.design(s["after"], "E", label, 3, reach)
        assert s["before"]["ref"] == s["after"]["base"]
        assert s["before"]["series"] == s["after"]["series"]
        if i:
            assert s["before"]["control"] == s["after"]["control"] and not action["amendment"]
        else:
            amend = action["amendment"]
            assert (amend["before"], amend["after"]) == (7.3, 6.6)
            assert amend["rule"] == s["before"]["control"]["updated"]
            assert amend["reason"] == s["after"]["control"]["reason"]
        files.expected(s, {"jaw", "fence"} if not i else set(), True)
        for when, part in (("before", "C"), ("after", "E")):
            key = when + "-" + label
            packages[key] = files.file_proof(folder / (key + ".zip"), s[when], d.part(part))
    assert len({p["sha256"] for p in packages.values()}) == 4
    return {"manifest": values, "packages": packages}


def inspect(folder):
    kind = folder.name
    j = d.load(folder / "journal.json")
    key = "D" if kind == "gl" else "E"
    proof = j["study"] if kind == "service" else j["board"]["change"]["review"]
    data = confirm_choice(proof, key)
    assert data["reach"] == (7.1 if key == "D" else 6.6)
    if kind == "service":
        assert j["reopened"] == {"command": j["command"], "review": proof}
        contrasts = {
            "over": confirm_choice(j["impossible"], key, 1.1, text=TEXT.replace("0.5", "1.1")),
            "maximum": confirm_choice(j["boundary"], key, 1.05, text="A 定位余量至少 1.05 mm"),
            "hold": confirm_choice(
                j["protected"], key, i=1, text="A 保持不变，B 定位余量不少于 0.5 毫米"
            ),
            "D": confirm_choice(j["D"], "D"),
        }
        return {"selection": data, "contrasts": contrasts, **check_handover(folder, j, data)}
    changes = d.verify_change(j, key, "goal", goal_reach=data["reach"])
    if kind == "transfer":
        assert j["prior"] == "0.47.0" and j["replayed"] and j["stale"] == 409
        assert j["restarted"] and j["membersEqual"] and j["study"] == proof
        assert j["command"] == j["board"]["change"]["command"]
        manual = j["manual"]
        assert manual["fingerprint"] == d.signed(manual["report"])
        assert "objective" not in manual["report"] and "goal" not in manual["report"]["query"]
        record = check_handover(folder, j, data)
        assert record["manifest"] == files.sheet(folder / "windows.zip", j["checked"])
        return {"selection": data, "changes": changes, **record}
    assert j["cpu"] == (kind == "cpu")
    events = (
        ["read", "intent", "solved"]
        + (["corrected"] if j["cpu"] else [])
        + ["confirmed", "saved", "reopened", "submitted", "L2", "L4"]
    )
    for keyframe in ("seconds", "clicks"):
        values = [j[keyframe][k] for k in events]
        assert values == sorted(set(values))
    packages = {}
    for station in j["board"]["stations"]:
        item = station["item"]
        label = item["land"]
        path = folder / (label + ".zip")
        packages[label] = d.package(path, item, d.part(key))
        steel = d.steel(path)
        previous = d.steel(d.PREVIOUS / "service" / path.name)
        assert {k for k in steel if previous[k] != steel[k]} == (
            {"jaw", "fence"} if label == "L2" else set()
        )
    return {"selection": data, "changes": changes, "packages": packages}


def audit(root):
    results = {k: inspect(root / k) for k in ("service", "cpu", "gl", "transfer")}
    assert (
        results["service"]["selection"]
        == results["cpu"]["selection"]
        == results["transfer"]["selection"]
    )
    assert results["service"]["contrasts"]["D"] == results["gl"]["selection"]
    assert sum(len(r["packages"]) for r in results.values()) == 12
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), indent=2, sort_keys=True))
