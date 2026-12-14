"""Re-edit only the two sealed, synthetic cross-platform test archives with the Windows CLI."""

import json
from io import BytesIO
from zipfile import ZipFile

from dev import find_cli
from server.engine import VERSION, digest

from .check_duty_change import ROOT, part
from .check_retainer import check_archive
from .check_workpiece import load
from .rebuild_local_transfer import files, rebuild

# Pins for trusted output archives only, never an allow-list for incoming user parts.
FIXTURES = {
    "L2": "41d242070fa9154aa6c49dcc8bfc4eac21cb3817a4ec254bd62faf6f569b05fa",
    "L4": "ed294b9ea0dd5e45d30f9c90483e3b1291346155b6b0fb6f50de5c482e549c57",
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
        new = report["board"]["stations"][index]["item"]
        raw = part("E")
        label, reach = key, (7.1 if key == "L2" else 17.425)
        actual = check_archive(path, local=(raw, label, reach))
        assert actual == report["archives"][key]
        reference = files((ROOT / "service" / path.name).read_bytes())
        incoming = files(blob)
        for item in ("jaw.step", "screw.step", "fence.step", "study.json", "checks.json"):
            assert (incoming[item] == reference[item]) == (key == "L4" or item == "screw.step")
        results = {}
        for item in ("jaw", "screw", "fence"):
            data = incoming[item + ".sc"]
            with ZipFile(BytesIO(data)) as a, ZipFile(BytesIO(reference[item + ".sc"])) as b:
                assert set(a.namelist()) == set(b.namelist())
                differences = sorted(s for s in a.namelist() if a.read(s) != b.read(s))
                same = key == "L4" or item == "screw"
                assert ("document.json" not in differences) == same
                assert all(n.startswith("cache/") or n == "document.json" for n in differences)
                document = digest(a.read("document.json"))
            parameter, amount = (
                ("stem", 11) if item == "screw" else ("reach", new["report"]["reach"])
            )
            results[item] = {
                "document": document,
                "sameAsMargin": same,
                "cacheDifferences": [n for n in differences if n.startswith("cache/")],
                **rebuild(data, incoming[item + ".step"], parameter, amount),
            }
        summary[key] = results
    return {"cli": VERSION, "results": summary}


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2, sort_keys=True))
