"""Replay the recorded handovers and compare actual check counts without starting the service."""

import argparse
import json
from copy import deepcopy
from math import isfinite
from pathlib import Path
from statistics import median

from . import check_parts as parts
from .check_changeover import signed

ROOT = parts.DATA / "v047"
SCENARIOS = ("D", "E", "stem")
STAGES = ("preview", "cold", "warm", "download", "outage", "restored")


def load(path):
    return json.loads(path.read_bytes())


def check_row(row, counts):
    assert {k: len(v) for k, v in row["calls"].items()} == counts
    assert len(bytes.fromhex(row["receipt"])) == 32
    t = row["seconds"]
    assert isfinite(t) and t > 0
    assert all(0 <= value <= t for call in row["calls"].values() for value in call)
    return t


def validate_trial(r, case, new):
    assert r["case"] == case and r["version"] == ("0.47.0" if new else "0.46.0")
    n = 2 if case == "stem" else 4
    assert len(r["inputs"]) == n
    assert r["missing"]["states"] == (["verified", "missing"] if n == 2 else ["missing"] * n)
    missing = r["missing"]
    assert missing["op"] == "missing"
    ready = int(n == 2)
    missing_seconds = check_row(
        missing,
        {
            "snapshot": 2,
            "read_review": ready,
            "read_export": ready,
            "material": ready,
            "inspect": ready,
            "calculate": ready,
            "verify": ready,
        },
    )
    assert len(r["trials"]) == 3
    fp = set()
    observations = {stage: [] for stage in STAGES}
    for trial in r["trials"]:
        for stage, row in zip(STAGES, trial, strict=True):
            assert row["op"] == stage
            preview = stage == "preview"
            outage = stage == "outage"
            reads = 0 if preview else n
            calculations = reads - int(new and outage)
            models = reads - int(outage)
            if new and stage in ("warm", "download", "outage", "restored"):
                calculations = models = int(stage == "restored")
            extracted = n // 2 if new and stage == "cold" else calculations
            counts = {
                "snapshot": 1 if preview else 2,
                "read_review": reads,
                "read_export": reads,
                "material": reads,
                "inspect": extracted,
                "calculate": calculations,
                "verify": models,
            }
            duration = check_row(row, counts)
            if preview:
                assert row["states"] == ["pending"] * n
            elif outage:
                assert row["states"] == ["unavailable"] + ["verified"] * (n - 1)
            else:
                assert row["states"] == ["verified"] * n
                fp.add(row["receipt"])
            observations[stage].append(duration)
    assert len(fp) == 1 and r["missing"]["receipt"] not in fp
    for trial in r["trials"]:
        assert all(row["receipt"] not in fp for row in trial if row["op"] in ("outage", "preview"))
    return {
        "missingOnce": missing_seconds,
        **{k: {"min": min(v), "median": median(v), "max": max(v)} for k, v in observations.items()},
    }


def benchmark(root):
    out = {}
    for case in SCENARIOS:
        a, b = [load(root / k / (case + ".json")) for k in ("before", "after")]
        assert a["inputs"] == b["inputs"]
        before = validate_trial(a, case, False)
        after = validate_trial(b, case, True)
        source = [x["source"] for x in b["inputs"]]
        assert source == (
            [parts.sha(parts.part("E"))] * 2
            if case == "stem"
            else [parts.sha(parts.part("C")), parts.sha(parts.part(case))] * 2
        )
        out[case] = {"input": signed(b["inputs"]), "before": before, "after": after}
    return out


def stream(frames, proof, mode):
    first, *steps, last = frames
    assert first["type"] == "start" and first["fresh"] == (mode == "force")
    assert last == {"type": "done", "proof": proof}
    final = parts.read_proof(proof)
    start = parts.read_proof(first["proof"])
    assert not start["checked"] and not start["complete"]
    observed = deepcopy(start)
    assert len(steps) == 4 and final["complete"]
    for i, f in enumerate(steps):
        k = ("before", "after")[i % 2]
        s = observed["stations"][i // 2]
        x = s[k]
        assert (f["type"], f["index"], f["when"]) == ("side", i // 2, k)
        assert f["mode"] == ("retained" if mode == "warm" else "computed")
        assert x["state"] == "pending" and f["state"] == "verified" and not x["evidence"]
        assert x["ref"] == f["ref"] and len(bytes.fromhex(x["packageSeal"])) == 32
        x.update(state="verified", evidence=f["evidence"])
        if k == "before":
            assert s["lines"] == f["lines"]
        s["lines"] = f["lines"]
    assert observed | {"checked": True, "complete": True} == final
    return [s["mode"] for s in steps]


def cross(path, journal):
    assert journal["prior"] == "0.46.0" and journal["restarted"] and journal["membersEqual"]
    assert journal["stale"] == 409
    legacy = parts.compare(journal["legacy"], "transfer", True)
    checked = parts.compare(journal["checked"], "transfer", True)
    old = deepcopy(checked)
    result = {"previous": parts.sheet(path / "legacy.zip", journal["legacy"])}
    for s in old["stations"]:
        for k in ("before", "after"):
            x = s[k]
            x.pop("packageSeal")
            stem = k + "-" + s["target"]
            result[stem] = parts.file_proof(
                path / (stem + ".zip"), x, parts.part("C" if k == "before" else "E")
            )
    assert old == legacy
    members = [
        parts.sheet(path / (name + ".zip"), journal["checked"])
        for name in ("windows", "handover", "restart")
    ]
    assert members[0] == members[1] == members[2]
    result["handover"] = members[0]
    return result


def audit(root):
    bench = benchmark(root)
    observations = {}
    for case in ("service", "cpu", "gl", "transfer"):
        p = root / case
        j = load(p / "journal.json")
        detail = cross(p, j) if case == "transfer" else parts.inspect(p, case)
        if case != "service":
            detail["progress"] = {
                tag: stream(load(p / (tag + ".json")), j["checked"], tag)
                for tag in ("cold", "warm", "force")
            }
        if case in ("cpu", "gl"):
            seconds = j["seconds"]
            assert (
                seconds["ready"]
                < seconds["stopped"]
                < seconds["cold"]
                < seconds["warm"]
                < seconds["force"]
                < seconds["saved"]
            )
        if case != "transfer":
            group = "D" if case == "gl" else "E"
            for name in [group, "stem"] if case == "service" else [group]:
                r = j["single" if name == "stem" else "checked"]["report"]
                inputs = [
                    {"study": x["fingerprint"], "source": x["source"], "evidence": x["evidence"]}
                    for s in r["stations"]
                    for x in (s["before"], s["after"])
                ]
                assert signed(inputs) == bench[name]["input"]
        observations[case] = detail
    return {"benchmark": bench, "observations": observations}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(p.parse_args().folder), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
