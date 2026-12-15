"""Re-edit only the two sealed, synthetic cross-platform test archives with the Windows CLI."""

import json
from io import BytesIO
from zipfile import ZipFile

from dev import find_cli
from server.engine import VERSION, digest

from .check_retainer import DATA, check_archive
from .check_workpiece import load
from .rebuild_local_transfer import files, rebuild

ROOT = DATA / "v041"

# Pins for trusted output archives only, never an allow-list for incoming user parts.
FIXTURES = {
    "C": "1072fd10e66faef718bf671c96ef73ece49ae9ca62450bcccdf2c7f495cd1458",
    "D": "50ce9759bcd1c9c7ff295e40069503d45222fe94cbcc896df696ea2569fefec9",
}


def inspect():
    find_cli()
    evidence = ROOT / "transfer"
    report = load(evidence / "handover.json")
    summary = {}
    for index, (key, sha) in enumerate(FIXTURES.items()):
        path = evidence / (key + ".zip")
        blob = path.read_bytes()
        assert digest(blob) == sha
        new = report["versions"][index]
        raw = (ROOT / (key + ".step")).read_bytes()
        label, reach = ("L4", 17.2) if key == "C" else ("L2", 6.3)
        actual = check_archive(path, local=(raw, label, reach))
        assert actual == report["artifacts"][key]
        reference = files((ROOT / path.name).read_bytes())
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
