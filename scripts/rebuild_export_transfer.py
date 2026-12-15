"""Re-edit only the two sealed, synthetic cross-platform test archives with the Windows CLI."""

import json
from io import BytesIO
from zipfile import ZipFile

from dev import find_cli
from server.engine import VERSION, digest

from .check_exports import ROOT
from .check_reach import PARTS
from .check_retainer import check_archive
from .check_workpiece import load
from .rebuild_local_transfer import files, rebuild

# Pins for trusted output archives only, never an allow-list for incoming user parts.
FIXTURES = {
    "shifted": "171e68e74a3c940454ecd8ec06508a8256b0a7434cfb2fe6d33dd1f866a505ad",
    "D": "e1e5625d64a3c7b7bfc35301f140254d233c682f098d7c3f2db5165c6b564a58",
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
        new = report["versions"][index]
        raw = (PARTS / (key + ".step")).read_bytes()
        label, reach = ("L4", 17.2) if key == "shifted" else ("L2", 6.3)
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
                ("stem", 10.5) if item == "screw" else ("reach", new["report"]["reach"])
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
