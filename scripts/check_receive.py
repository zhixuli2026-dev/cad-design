"""Independent geometry and lineage checks for the trusted pilot evidence only."""

import argparse
import json
from pathlib import Path

from . import check_insert as original

ROOT = original.ROOT.parent / "v059"
PIN = "aae1c2d776d22f6951d8664a8541267c939ca9cd010cfba309a8e6dabbd63c79"


def inspect(raw, expected, blocked=None):
    files = original.m.unpack(raw, expected)
    doc = json.loads(files["rebuild.json"])
    holding = original.lineage(files, doc)
    r = doc["proof"]["report"]
    assert r["policy"]["fixedMargin"] < 0 and r["policy"]["original"]["axisMargin"] < 0
    assert doc["save"]["trial"]["height"] == r["geometry"]["height"]
    assert doc["save"]["note"].strip()
    geom = original.assembly(files, holding, r["geometry"], blocked)
    return doc, geom | {"sha256": expected, "revision": doc["revision"]}


def lineage(child, previous, root, source_sha):
    save = child["save"]
    assert child["revision"] == previous["revision"] + 1
    assert save["trial"]["base"]["id"] == previous["save"]["operation"]
    assert save["operation"] != previous["save"]["operation"]
    assert child["origin"] == {
        "operation": root["save"]["operation"],
        "height": root["save"]["trial"]["height"],
        "sha256": source_sha,
        "revision": root["revision"],
        "note": root["save"]["note"],
    }
    for k in ("commission", "project"):
        assert root[k] == child[k] == previous[k]
    r = child["proof"]["report"]
    prior = previous["proof"]["report"]
    for k in ("policy", "series", "source"):
        assert r[k] == prior[k]
    geometry = r["geometry"]
    before = prior["geometry"]
    assert {geometry["height"], before["height"]} == {41.52, 41.53}
    delta = geometry["height"] - before["height"]
    original.near(geometry["shiftZ"] - before["shiftZ"], delta)
    for k in (
        "small",
        "station",
        "prior",
        "origin",
        "bores",
        "datum",
        "land",
        "angle",
        "side",
        "locators",
    ):
        assert geometry[k] == before[k]
    for key, limits in geometry["bodies"].items():
        if key not in original.CHANGES:
            assert before["bodies"][key] == limits
    for key in ("shaft", "pad"):
        for i in (2, 5):
            original.near(geometry["bodies"][key][i] - before["bodies"][key][i], delta, 2e-5)


def manifest(path, name):
    raw = (path / (name + ".zip")).read_bytes()
    return raw, original.m.sha(raw)


def audit(root=ROOT):
    doc, source = inspect((root.parent / "v058" / "transfer" / "manual.zip").read_bytes(), PIN)
    assert doc["revision"] == 2 and doc["save"]["trial"]["height"] == 41.53
    result = {"source": source}
    for group in ("service", "cpu", "gl", "transfer"):
        path = root / group
        j = json.loads((path / "journal.json").read_bytes())
        assert j["empty"] and j["sourceUnchanged"]
        if group in ("cpu", "gl"):
            assert j["cpu"] == (group == "cpu") and j["input"] == PIN
            ids = j["ids"]
            assert j["seconds"]["latest"] >= j["seconds"]["changed"] > j["seconds"]["checked"] > 0
        else:
            assert j["stale"] == 409 and j["intake"]["source"]["sha256"] == PIN
            ids = [r["ref"]["id"] for r in j["records"]]
        assert len(ids) == len(set(ids)) == 3 and ids[0] == doc["save"]["operation"]
        previous = doc
        results = {}
        for i, key in enumerate(("changed", "restored"), start=1):
            raw, sha = manifest(path, key)
            current, measured = inspect(raw, sha, j.get("obstacle") if i == 1 else None)
            lineage(current, previous, doc, PIN)
            assert current["save"]["operation"] == ids[i]
            if "records" in j:
                rec = j["records"][i]
                assert rec["sha256"] == sha and current["save"] == rec["form"]
                assert current["save"]["trial"]["base"] == j["records"][i - 1]["ref"]
            if i == 1:
                assert measured["marginUm"] > source["marginUm"]
                edited = current
            else:
                assert current["proof"]["report"]["geometry"] == doc["proof"]["report"]["geometry"]
                assert measured["exit"] == source["exit"]
            previous = current
            results[key] = measured
        if group == "transfer":
            assert all(j[k] for k in ("restarted", "separateStores", "previousSiteOffline"))
            assert j["next"]["workspace"] != j["intake"]["workspace"]
            assert j["next"]["source"]["sha256"] == results["changed"]["sha256"]
            final, results["secondSite"] = inspect(*manifest(path, "second-site"))
            assert j["final"]["sha256"] == results["secondSite"]["sha256"]
            assert final["save"]["trial"]["base"] == j["next"]["source"]["ref"]
            assert final["proof"]["report"]["geometry"] == doc["proof"]["report"]["geometry"]
            lineage(final, edited, edited, j["next"]["source"]["sha256"])
        result[group] = results
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=ROOT)
    print(json.dumps(audit(parser.parse_args().root), indent=2))
