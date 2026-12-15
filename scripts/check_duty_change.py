"""Recalculate each two-stop change from the synthetic STEP boundaries and actual downloads."""

import argparse
import json
from io import BytesIO
from itertools import product
from pathlib import Path
from zipfile import ZipFile

from .check_changeover import DATA, signed
from .check_duties import LANDS, verify_proof
from .check_duties import ROOT as PREVIOUS
from .check_fence import envelope, near
from .check_reach import samples
from .check_station import BUDGET, check_tools, package, side
from .check_workpiece import load, profile, sha

ROOT = DATA / "v045"
SERIES = ("service", "cpu", "gl", "transfer")
SEAL_FIELDS = ("series", "revision", "form", "proof", "links", "change")


def part(key):
    return (PREVIOUS / "reuse" / "E.step").read_bytes() if key == "E" else samples()[key]


def seal(b):
    return signed({k: b[k] for k in SEAL_FIELDS if k in b})


def worst(land, origin):
    """Independently enumerate signed errors. Work relative to the fixture zero for F1."""
    a, b = land[:2]
    part, mount, cut, repeat, beam, frame = BUDGET
    results = []
    for m, k, g, x, b1, b2, f in product((-1, 1), repeat=7):
        zero = frame * f
        datum = zero + origin - 36 - mount * m - cut * k + repeat * (g + 1) / 2
        far = datum + 72 + part * x
        ends = [datum if v == -36 else far + v - 36 for v in (a, b)]
        for i, j in enumerate((b1, b2)):
            ray = zero + 2 * i + j * beam
            for index, coord in enumerate(ends):
                d = (ray - coord) * (1 if index == 0 else -1)
                results.append(
                    (round(d, 6), i, index, round(ray - zero, 6), round(coord - zero, 6))
                )
    distance, i, edge, ray_y, edge_y = min(results)
    assert distance >= 0
    return {
        "direction": 1 if edge == 0 else -1,
        "index": i,
        "edge": ("low", "high")[edge],
        "ray": f"P0{i + 1}",
        "edgeY": edge_y,
        "rayY": ray_y,
        "distance": distance,
        "reserve": 0.5,
        "nominal": round(min(2 * i - origin - a, origin + b - 2 * i), 6),
        "hit": "target" if distance >= 0.5 else "reserve",
    }


def dimensions(record, datum):
    assert record["datum"] == "F1" and record["diameter"] == 32 and not record["issues"]
    assert record["report"]["reach"] == record["control"]["reach"] == datum
    assert record["control"]["scope"] == "hard" and record["control"]["side"] == "left"
    near(record["location"]["midY"], 12 - datum)
    near(record["control"]["datumY"], -24 - datum)
    assert record["fingerprint"] == signed(record["report"])
    assert record["location"]["rays"] == ["P01", "P02"]


def verify_change(s, key, mode, *, goal_reach=None):
    old, b, history = s["before"], s["board"], s["history"]
    before = part("C")
    raw = part(key)
    for rev, obj, data in ((2, old, before), (3, b, raw), (2, history, before)):
        assert obj["revision"] == rev and obj["series"] == old["form"]["base"]["id"]
        assert obj["owners"] == ["A", "B"] and obj["targets"] == list(LANDS)
        assert obj["ref"] == {"id": obj["form"]["operation"], "seal": seal(obj)}
        assert obj["source"] == sha(data) == obj["form"]["query"]["sha256"]
        assert (
            obj["proof"]["fingerprint"] == signed(obj["proof"]["report"]) == obj["form"]["expected"]
        )
        assert obj["proof"]["report"]["query"] == obj["form"]["query"]
        assert obj["decision"] == obj["form"]["decision"] == "split"
        for i, slot in enumerate(obj["stations"]):
            assert obj["links"][i] == slot["item"]["ref"]
            assert slot["item"]["land"] == LANDS[i] and slot["item"]["revision"] == rev
            assert obj["form"]["duties"][i]["owner"] == obj["owners"][i]
            assert slot["item"]["dependencies"]["files"]["workpiece.step"] == obj["source"]
    assert history["ref"] == old["ref"] and history["latest"] == b["ref"] | {"revision": 3}
    assert verify_proof(old["proof"], before, "assigned") == [5.65, 5.65]
    change = b["change"]
    cmd, proof = change["command"], change["review"]
    r = proof["report"]
    assert proof["fingerprint"] == signed(r) == cmd["expected"]
    assert cmd["operation"] == b["ref"]["id"] and cmd["reason"] == b["form"]["reason"]
    assert r["format"] == "cad-design/M12-duty-change-1" and r["source"] == old["source"]
    assert cmd["query"] == r["query"] and cmd["query"]["base"] == b["form"]["base"] == old["ref"]
    assert cmd["query"]["sha256"] == sha(raw) and cmd["query"]["size"] == len(raw)
    assert r["axis"] == r["oldAxis"] == "Z" and r["basis"] == b["form"]["basis"]
    _, _, center, lands = profile(raw)
    assert center == [102, 36, 75]
    assert profile(before)[2] == [116, 45, -91]
    picks = b["form"]["query"]["picks"]
    assert picks["targets"] == cmd["query"]["selection"]["targets"]
    out = []
    for i, (name, check, action, task) in enumerate(
        zip(LANDS, r["slots"], cmd["actions"], b["proof"]["report"]["tasks"], strict=True)
    ):
        prior = old["stations"][i]["item"]
        fresh = b["stations"][i]["item"]
        assert history["stations"][i] == {"item": prior, "latest": fresh["ref"] | {"revision": 3}}
        assert prior["ref"] == fresh["base"] == action["prior"] == check["prior"]
        assert fresh["series"] == prior["series"] and fresh["ref"] != prior["ref"]
        assert action["decision"] == (mode if i == 0 else "keep")
        expected = (7.3, 17.425)[i]
        dimensions(prior, expected)
        origin = prior["location"]["midY"]
        idx = (1, 3)[i]
        t = task["report"]
        assert task["fingerprint"] == signed(t)
        assert t["center"] == center and t["axis"] == "Z" and t["basis"] == r["basis"]
        assert t["query"]["sha256"] == sha(raw) and t["query"]["size"] == len(raw)
        assert t["rotation"] == [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
        assert t["target"] == check["target"] and t["target"]["name"] == name
        assert (
            t["target"]["key"]
            == picks["targets"][i]
            == action["target"]
            == fresh["location"]["targetKey"]
        )
        assert check["owner"] == b["owners"][i]
        bounds = lands[idx]
        assert tuple(t["target"][k] for k in ("low", "high", "diameter", "face")) == bounds
        original = profile(before)[3][idx]
        assert tuple(check["old"][k] for k in ("low", "high", "diameter", "face")) == original
        overlap = min(bounds[1], original[1]) - max(bounds[0], original[0])
        assert overlap > 0 and check["overlap"] == overlap
        assert check["worst"] == worst(bounds, origin)
        constraints = envelope(lands, idx, -1, BUDGET)
        lo = max(a for a, _ in constraints.values())
        hi = min(a for _, a in constraints.values())
        slack = round(min(origin - lo, hi - origin), 6)
        nearest = round(12 - min(max(origin, lo), hi), 3)
        middle = round(12 - (lo + hi) / 2, 3)
        reach = {"keep": expected, "nearest": nearest, "margin": middle, "goal": goal_reach}[
            action["decision"]
        ]
        assert reach is not None
        assert action["reach"] == reach == t["requirements"]["reach"]
        assert picks["installations"][i] == {"initialY": origin, "reach": reach, "side": "left"}
        dimensions(fresh, reach)
        assert (
            t["outcome"] == "ready"
            and t["setup"]
            == prior["report"]["request"]["setup"]
            == fresh["report"]["request"]["setup"]
        )
        chosen = t["chosen"]
        assert chosen == t["alternatives"][0] and chosen["end"] == check["end"]
        assert chosen["end"]["key"] == action["end"] == fresh["location"]["endKey"]
        side(raw, idx, -1, t, chosen, check_tools(t, {}))
        assert chosen["window"] == [lo, hi] == fresh["location"]["window"]
        assert chosen["reach"] == reach and chosen["fixed"] == fresh["fingerprint"]
        assert chosen["slack"] == fresh["location"]["slack"]
        kind = {"goal": "byGoal", "nearest": "near"}.get(action["decision"], "check")
        assert fresh["change"] == check[kind]
        for kind in ("check", "near"):
            receipt = check[kind]
            if not receipt:
                assert kind == "near" and slack >= 0
                continue
            witness = receipt["report"]
            assert signed(witness) == receipt["fingerprint"]
            assert witness["source"] == prior["fingerprint"] and witness["new"]["sha256"] == sha(
                raw
            )
            assert witness["limits"]["window"] == [lo, hi] and witness["limits"]["slack"] == slack
            assert (
                witness["current"]["target"] == t["target"]
                and witness["current"]["center"][1] == origin
            )
            assert witness["outcome"] == ("keep" if slack >= 0 else "rebuild")
            assert witness["proposal"]["reach"] == (
                expected if slack >= 0 else nearest if kind == "near" else middle
            )
        rule = fresh["control"]
        if expected == reach:
            assert rule == prior["control"] and not action["amendment"] and slack >= 0
        else:
            amend = action["amendment"]
            required = r["objective"]["minimum"] if action["decision"] == "goal" else 0
            assert (
                slack < required and rule["event"] == "amend" and rule["reason"] == amend["reason"]
            )
            assert amend["rule"] == prior["control"]["updated"] == rule["prior"]["rule"]
            assert (
                amend["before"] == expected and amend["after"] == reach and amend["reason"].strip()
            )
        out.append(
            {
                "land": name,
                "before": expected,
                "after": reach,
                "window": [lo, hi],
                "priorSlack": slack,
                "newSlack": chosen["slack"],
                "worst": check["worst"],
                "overlap": overlap,
            }
        )
    return out


def steel(path):
    with ZipFile(path) as z, ZipFile(BytesIO(z.read("original.zip"))) as p:
        return {
            k: sha((p if k == "fence" else z).read(k + ".step")) for k in ("jaw", "fence", "screw")
        }


def inspect(folder):
    kind = folder.name
    s = load(folder / "journal.json")
    key = "D" if kind == "gl" else "E"
    mode = {"gl": "keep", "transfer": "nearest"}.get(kind, "margin")
    raw = part(key)
    checks = verify_change(s, key, mode)
    b = s["board"]
    if kind == "service":
        assert s["refused"] == dict.fromkeys(("missing", "wrong", "same", "stale", "mixed"), 409)
        assert all(v["overlap"] == 0 for v in s["wrong"]["report"]["slots"])
        assert all(v["check"]["report"]["outcome"] == "keep" for v in s["D"]["report"]["slots"])
    elif kind == "transfer":
        assert (
            s["prior"] == "0.44.0"
            and s["produced"] == {"L2": "nt", "L4": "linux"}
            and s["mixed"] == 409
        )
    else:
        assert s["cpu"] == (kind == "cpu")
        ticks = [
            s["seconds"][key]
            for key in ("read", "retain", "confirmed", "saved", "submitted", "L2", "L4", "history")
        ]
        assert ticks == sorted(set(ticks)) and ("conflict" in s["seconds"]) == s["cpu"]
    for summary, slot, state in zip(checks, b["stations"], s["status"], strict=True):
        item = slot["item"]
        label = item["land"]
        path = folder / (label + ".zip")
        job = state["job"]
        assert state["series"] == item["series"] and state["revision"] == 3
        assert state["land"] == label and state["source"] == sha(raw)
        assert state["design"] == item["fingerprint"] and state["base"] == item["ref"]
        assert state["reach"] == item["report"]["reach"] and state["unit"] == "mm"
        assert job["phase"] == "ready" and not job["failure"] and job["attempt"] == job["runs"] == 1
        assert job["file"] == {"size": path.stat().st_size, "sha256": sha(path.read_bytes())}
        if "files" in s:
            assert (
                s["files"][label]
                == f"m12-{item['series'][:8]}-v03-{label}-{state['reach']}mm-{job['id'][:8]}.zip"
            )
        data = package(path, item, raw)
        assert data == s["archives"][label] and data["neighborGap"] == 0.881198
        # Compare actual component solids separately from the assy evidence of the new source.
        baseline = steel(PREVIOUS / "service" / path.name)
        current = steel(path)
        changed = sorted(k for k in current if current[k] != baseline[k])
        assert changed == (["fence", "jaw"] if summary["before"] != summary["after"] else [])
        assert current["jaw"] == data["jaw"] and current["screw"] == data["screw"]
        summary.update(components=current, changed=changed, archive=data, job=job["id"])
    return {
        "source": b["source"],
        "series": b["series"],
        "revision": b["revision"],
        "mode": mode,
        "checks": checks,
    }


def audit(root):
    results = {group: inspect(root / group) for group in SERIES}
    assert len({x["series"] for x in results.values()}) == 4
    assert len({row["job"] for x in results.values() for row in x["checks"]}) == 8
    for i in range(2):
        rows = [x["checks"][i] for x in results.values()]
        assert rows[0]["components"] == rows[1]["components"]
        assert len({v["components"]["jaw"] for v in rows}) == (3 if i == 0 else 1)
        assert len({v["archive"]["parent"] for v in rows}) == (3 if i == 0 else 2)
    assert len({v["components"]["screw"] for x in results.values() for v in x["checks"]}) == 1
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), indent=2, sort_keys=True))
