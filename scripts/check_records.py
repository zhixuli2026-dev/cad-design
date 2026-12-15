"""Read the public M12 handover trials without running a service, database or native files."""

import argparse
import json
from io import BytesIO
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

from .check_changeover import DATA, ROOT, sha, signed
from .check_retainer import check_archive, verify

SAMPLES = DATA / "v038"


def lineage(records, cpu):
    assert len(records) == (2 if cpu else 4)
    with ZipFile(DATA / "v037/32-left-separate.zip") as f:
        reference = json.loads(f.read("study.json"))
        with ZipFile(BytesIO(f.read("original.zip"))) as z:
            fence = json.loads(z.read("study.json"))
        seeds = {n + "Seed": sha(f.read(n + "-seed.json")) for n in ("jaw", "screw")}
    assert signed(fence) == reference["request"]["parent"]["expected"]
    opt = fence["options"][fence["selected"]]
    location = {
        "midY": fence["position"],
        "slack": fence["slack"],
        "window": opt["window"],
        "endKey": opt["end"]["key"],
        "targetKey": fence["target"]["key"],
        "rays": [r["code"] for r in fence["poses"][0]["rays"]],
    }
    assert location["midY"] == 4.575 and location["rays"] == ["P01", "P02"]
    assets = ROOT / "server/studies"
    files = ["shaft-32-groove.step", "fence-22-base.step", "fence-22-carrier.step"]
    deps = {
        **seeds,
        "engine": "0.62.0",
        "files": {k: sha((assets / k).read_bytes()) for k in files},
        "sample": files[0],
        "window": sha((assets / "changeover.json").read_bytes()),
        "station": fence["request"]["trial"]["source"],
    }
    checks = [
        (1, "new", None, {"drive": "together"}, []),
        (2, "append", 0, {"drive": "together", "diameter": 11.5}, ["tool"]),
        (
            3,
            "append",
            1,
            {"drive": "together", "diameter": 11.5, "length": 11.5},
            ["screw.step", "screw.sc", "A", "B"],
        ),
        (1, "fork", 0, {}, ["tool"]),
    ]
    ids = set()
    for index, rec in enumerate(records):
        number, mode, parent, patch, affected = checks[index]
        assert rec["format"] == "cad-design/M12-history-1"
        assert rec["location"] == location and rec["dependencies"] == deps
        assert all(rec[k] for k in ("reason", "title", "todo"))
        assert "object" not in rec and "bucket" not in rec
        ref = rec["ref"]
        assert str(UUID(ref["id"])) == ref["id"] and len(bytes.fromhex(ref["seal"])) == 32
        assert ref["id"] not in ids
        ids.add(ref["id"])
        assert rec["revision"] == number and rec["mode"] == mode
        assert rec["series"] == (records[0]["ref"]["id"] if mode == "append" else ref["id"])
        assert rec["base"] == (records[parent]["ref"] if parent is not None else None)
        t = rec["report"]
        verify(t)
        assert signed(t) == rec["fingerprint"]
        assert rec["view"] == {
            "index": 7 if index == 3 else 6,
            "reverse": False,
            "mode": 1,
            "picked": "toolA" if index == 0 else None,
        }
        assert t["request"]["parent"] == reference["request"]["parent"]
        assert t["request"]["setup"] == reference["request"]["setup"] | patch
        assert rec["issues"] == t["issues"] == (["adjacent"] if index == 0 else [])
        assert t["axes"] == reference["axes"] and t["witness"] == reference["witness"]
        assert (rec["diameter"], rec["land"], rec["datum"]) == (32, "L1", "F1")
        if parent is None:
            assert rec["delta"] is None
            continue
        previous = records[parent]["report"]
        old, new = (x["request"]["setup"] for x in (previous, t))
        slack = {}
        for p, q in zip(previous["checks"], t["checks"], strict=True):
            assert p["id"] == q["id"]
            if p["slack"] != q["slack"]:
                slack[p["id"]] = [p["slack"], q["slack"]]
        assert rec["delta"] == {
            "edits": {k: [old[k], new[k]] for k in old if old[k] != new[k]},
            "affected": affected,
            "slack": slack,
            "previousIssues": previous["issues"],
        }
    return [e["fingerprint"] for e in records]


def compare(folder):
    journal = json.loads((folder / "journal.json").read_bytes())
    rows = journal["records"]
    fingerprints = lineage(rows, journal["cpu"])
    files = {}
    with ZipFile(DATA / "v037/32-left-separate.zip") as z:
        original = json.loads(z.read("manifest.json"))["sha256"]
    for key, i in [("small", 1)] if journal["cpu"] else [("small", 1), ("long", 2)]:
        archive = folder / (key + ".zip")
        report = check_archive(archive)
        with ZipFile(archive) as z:
            assert json.loads(z.read("study.json")) == rows[i]["report"]
            assert sha(z.read("study.json")) == fingerprints[i]
            result = json.loads(z.read("checks.json"))
            assert report["jaw"] == original["jaw.step"]
            assert (report["screw"] == original["screw.step"]) == (i == 1)
            points = [p["xyz"] for p in result["screws"]]
            assert points == [[x, -19.5, 9 if i == 1 else 8.5] for x in (-6, 6)]
            assert report["neighborGap"] == 0.5
            files[key] = {**report, "centers": points}
    return {
        "studies": fingerprints,
        "files": files,
        "journal": sha((folder / "journal.json").read_bytes()),
    }


def audit(folder):
    desktop = compare(folder / "web")
    fallback = compare(folder / "cpu")
    assert desktop["studies"][:2] == fallback["studies"]
    a, b = (x["files"]["small"] for x in (desktop, fallback))
    assert all(a[k] == b[k] for k in a if k != "sha256")
    return {"web": desktop, "cpu": fallback}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=SAMPLES)
    print(json.dumps(audit(parser.parse_args().folder), sort_keys=True, indent=2))
