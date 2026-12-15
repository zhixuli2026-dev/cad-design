"""Re-edit only the two sealed, synthetic cross-platform test archives with the Windows CLI."""

import json
from io import BytesIO
from zipfile import ZipFile

from dev import find_cli
from server.engine import VERSION, digest

from .check_duties import ROOT
from .check_reach import PARTS
from .check_retainer import check_archive
from .check_workpiece import load
from .rebuild_local_transfer import files, rebuild

# Pins for trusted output archives only, never an allow-list for incoming user parts.
FIXTURES = {
    "L2": "db2ebb215b0b934cba45cf12bb104b8b9f814b9847a9866963d7d63ad4f0717a",
    "L4": "99b6af6fd568b814b03b3d90b47d72a4f313ff77a46852d9c67f02de54b836ff",
}


def inspect():
    find_cli()
    evidence = ROOT / "transfer"
    report = load(evidence / "journal.json")
    summary = {}
    for index, (key, sha) in enumerate(FIXTURES.items()):
        path = evidence / (key + ".zip")
        blob = path.read_bytes()
        assert digest(blob) == sha
        new = report["boards"][1]["stations"][index]["item"]
        raw = (PARTS / "C.step").read_bytes()
        label, reach = key, (7.3 if key == "L2" else 17.425)
        actual = check_archive(path, local=(raw, label, reach))
        assert actual == report["archives"][key]
        reference = files((ROOT / "service" / path.name).read_bytes())
        incoming = files(blob)
        for item in ("jaw.step", "screw.step", "fence.step", "study.json", "checks.json"):
            assert incoming[item] == reference[item]
        results = {}
        for item in ("jaw", "screw", "fence"):
            data = incoming[item + ".sc"]
            with ZipFile(BytesIO(data)) as a, ZipFile(BytesIO(reference[item + ".sc"])) as b:
                assert set(a.namelist()) == set(b.namelist())
                differences = sorted(s for s in a.namelist() if a.read(s) != b.read(s))
                assert all(n.startswith("cache/") for n in differences)
                document = digest(a.read("document.json"))
            parameter, amount = (
                ("stem", 11) if item == "screw" else ("reach", new["report"]["reach"])
            )
            results[item] = {
                "document": document,
                "cacheDifferences": differences,
                **rebuild(data, incoming[item + ".step"], parameter, amount),
            }
        summary[key] = results
    return {"cli": VERSION, "results": summary}


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2, sort_keys=True))
