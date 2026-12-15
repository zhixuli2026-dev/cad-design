"""Audit the published two-position study without a running server, database or preview memo."""

import argparse
import json
from math import isfinite
from pathlib import Path
from struct import unpack
from uuid import UUID

from . import check_mechanism as mechanical

ROOT = mechanical.DATA / "v052"
JOURNEY = ("open", "change", "repeat", "restore", "save", "reopen", "download")
TRIALS = (
    "reading",
    "waiting",
    "stopped",
    "replaced",
    "newer",
    "fresh",
    "truncated-320",
    "retry-320",
    "stale",
    "recovered",
)


def journal(path):
    return json.loads(path.read_bytes())


def workload(sample, old):
    """Count real calls rather than enforcing a machine-specific latency."""
    assert set(sample) == {"kernel", "common", "split"} and sample["kernel"] == "0.62.0"
    counts = {}
    for name in ("common", "split"):
        assert tuple(sample[name]) == JOURNEY
        geometry = []
        for stage, entry in sample[name].items():
            timed = entry["inside"]
            assert isfinite(entry["seconds"]) and entry["seconds"] > 0
            assert all(
                isfinite(v["seconds"])
                and v["seconds"] >= 0
                and type(v["calls"]) is int
                and v["calls"] > 0
                for v in timed.values()
            )
            writes = stage in ("save", "download")
            repeat = stage in ("repeat", "restore", "reopen")
            needs = 0 if repeat else 1 if name == "split" and stage == "change" else 2
            copies = 1 if old or writes else 2
            expected = {
                "readSource": copies,
                "upstreamPlan": int(old or writes or stage == "open"),
                "position": 2 if old else needs,
                "geometry": 2 if old else needs,
                "readArchive": copies if stage in ("reopen", "download") else 0,
                "withinGeometryAssemble": 2 if stage == "save" else 0,
            }
            for key, number in expected.items():
                assert timed.get(key, {}).get("calls", 0) == number, (name, stage, key, number)
            geometry.append(expected["geometry"])
        counts[name] = geometry
    return counts


def ratios(before, after):
    changes = {}
    for key in ("split", "common"):
        changes[key] = {}
        for stage in JOURNEY:
            old = before[key][stage]["seconds"]
            new = after[key][stage]["seconds"]
            changes[key][stage] = round((new / old - 1) * 100, 3)
    return changes


def duration(values):
    assert all(isfinite(v) and v > 0 for v in values)
    assert sorted(set(values)) == list(values)


def interaction(result, cpu):
    assert result["cpu"] is cpu and result["step"] == 6
    assert UUID(result["edition"]).version == 4
    assert tuple(result["seconds"]) == TRIALS
    duration(result["seconds"].values())
    values = {
        "interrupted": 16.801,
        "kept": 16.925,
        "replaced": 16.75,
        "superseded": 16.8,
        "next": 16.7,
        "received": 5,
        "retried": 16.625,
        "stale": 16.5,
        "latest": 16.75,
    }
    assert all(result[k] == v for k, v in values.items())
    return values


def browser(root, label):
    cpu = label == "cpu"
    before = journal(root / "before" / (label + ".json"))
    after = journal(root / label / "journal.json")
    path = root / ("ux-" + label)
    ux = journal(path / "journal.json")
    assert before["browser"] == after["browser"] == ux["browser"]
    assert before["clicks"] == after["clicks"] and before["clicks"]["assembly"] == 1
    assert tuple(before["seconds"]) == tuple(after["seconds"])
    totals = {}
    for stage, item in (("before", before), ("after", after)):
        assert item["cpu"] is cpu and item["reopened"]
        ts = item["seconds"]
        duration(ts.values())
        totals[stage] = {
            "entry": ts["assembly"],
            "throughHistory": ts["history"],
            "afterEntry": round(ts["history"] - ts["assembly"], 4),
            "reload": round(ts["reopened"] - ts["second"], 4),
        }
    for name in TRIALS:
        data = (path / (name + ".png")).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert unpack(">II", data[16:24]) == ((320, 844) if name.endswith("-320") else (1440, 900))
    return {"timing": totals, "clicks": after["clicks"]["history"], "actions": interaction(ux, cpu)}


def handoff(note):
    assert note["legacy"] == "0.51.0" and note["identical"] is True and note["stale"] == 409
    assert note["partial"] == {"20": False, "32": True}
    for key in ("restart", "forced", "independent"):
        assert note[key] == {"20": False, "32": False}
    a, b = note["first"], note["second"]
    assert a["revision"] == 1 and b["revision"] == 2
    assert a["form"]["base"] is None and b["form"]["base"] == a["ref"]
    assert a["ref"] != b["ref"] and a["sha256"] != b["sha256"]
    assert note["original"]["ref"] == a["form"]["spec"]["review"] == b["form"]["spec"]["review"]


def upgrade(path):
    note = journal(path / "journal.json")
    handoff(note)
    assert (path / "windows.zip").read_bytes() == (path / "second.zip").read_bytes()
    a, parts = mechanical.package(path / "first.zip", note["first"], note["original"])
    b, after = mechanical.package(path / "second.zip", note["second"], note["original"])
    assert parts == after and a["32"] == b["32"]
    assert a["20"]["reach"] == 16.925 and b["20"]["reach"] == 16.75
    assert a["20"]["bodyAndPosition"] != b["20"]["bodyAndPosition"]
    mechanical.almost(b["20"]["stopVolume"] - a["20"]["stopVolume"], -21)
    return {"first": a, "second": b}


def audit(root):
    before = journal(root / "before" / "latency.json")
    after = journal(root / "latency.json")
    checks = {"before": workload(before, True), "after": workload(after, False)}
    ui = {key: browser(root, key) for key in ("cpu", "gl")}
    assert ui["cpu"]["actions"] == ui["gl"]["actions"]
    results = {k: mechanical.inspect(root / k) for k in ("service", "cpu", "gl", "transfer")}
    results["upgrade"] = upgrade(root / "upgrade")
    for key in ("first", "second"):
        assert results["cpu"][key] == results["service"][key] == results["transfer"][key]
    assert results["gl"] == results["upgrade"]
    assert results["gl"]["second"] == results["service"]["split"]
    archives = {
        p.relative_to(root).as_posix(): mechanical.sha(p.read_bytes())
        for p in sorted(root.glob("*/*.zip"))
    }
    assert len(archives) == 14 and len(set(archives.values())) == 12
    return {
        "versions": results,
        "archiveSha256": archives,
        "distinctPackages": 12,
        "workingAssemblies": 24,
        "nominalSolids": 216,
        "contactPairs": 168,
        "stages": list(JOURNEY),
        "geometryCalls": checks,
        "latencyChangePercent": ratios(before, after),
        "actions": ui,
    }


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("folder", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(arg.parse_args().folder), ensure_ascii=False, indent=2))
